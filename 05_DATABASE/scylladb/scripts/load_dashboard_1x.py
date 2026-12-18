from __future__ import annotations

import math
import os
from collections import Counter
from datetime import datetime
from pathlib import Path

import pyarrow.parquet as pq
from cassandra.cluster import Cluster
from cassandra.concurrent import execute_concurrent_with_args


PROJECT_ROOT = Path(__file__).resolve().parents[3]
SOURCE_FILE = (
    PROJECT_ROOT
    / "07_BENCHMARK"
    / "simulated_data"
    / "era5_1x.parquet"
)

SCYLLA_HOST = os.environ.get("ERA5_SCYLLA_HOST", "127.0.0.1")
SCYLLA_PORT = int(os.environ.get("ERA5_SCYLLA_PORT", "9042"))
KEYSPACE = "era5_weather"
TABLE = "weather_observations_1x"
BATCH_SIZE = 1000
CONCURRENCY = 64

VARIABLES = [
    "swh",
    "mwd",
    "mwp",
    "sst",
    "sp",
    "msl",
    "u10",
    "v10",
    "t2m",
    "d2m",
    "cape",
    "fg10",
    "tp_m",
    "tp_mm",
]
SOURCE_COLUMNS = ["location_id", "timestamp", "replica_id", *VARIABLES]
TABLE_COLUMNS = [
    "location_id",
    "observation_month",
    "timestamp",
    "replica_id",
    *VARIABLES,
]


def clean_number(value: object) -> float | None:
    if value is None:
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def prepare_row(row: dict[str, object]) -> tuple[object, ...]:
    location_id = row["location_id"]
    timestamp = row["timestamp"]
    replica_id = int(row["replica_id"])

    if not location_id:
        raise ValueError("Source row has an empty location_id")
    if not isinstance(timestamp, datetime):
        raise ValueError(f"Invalid source timestamp: {timestamp!r}")
    if replica_id != 0:
        raise ValueError(
            "The 1x source must contain only replica_id=0; "
            f"found {replica_id}"
        )

    values: list[object] = [
        str(location_id),
        timestamp.strftime("%Y-%m"),
        timestamp,
        replica_id,
    ]
    values.extend(clean_number(row[name]) for name in VARIABLES)
    return tuple(values)


def write_rows(session, prepared, parameters: list[tuple[object, ...]]) -> int:
    remaining = parameters
    for attempt in range(3):
        if not remaining:
            break
        results = execute_concurrent_with_args(
            session,
            prepared,
            remaining,
            concurrency=CONCURRENCY,
            raise_on_first_error=False,
        )
        remaining = [
            row
            for row, (succeeded, _) in zip(remaining, results)
            if not succeeded
        ]
        if remaining and attempt < 2:
            print(
                f"Retrying {len(remaining)} failed writes "
                f"(attempt {attempt + 2}/3)"
            )

    if remaining:
        raise RuntimeError(
            f"{len(remaining)} row writes failed after three attempts; "
            f"sample key: {remaining[0][:3]}"
        )
    return len(parameters)


def validate_partition_counts(session, expected: Counter[tuple[str, str]]) -> None:
    count_query = session.prepare(
        f"""
        SELECT COUNT(*) FROM {TABLE}
        WHERE location_id = ? AND observation_month = ?
        """
    )
    mismatches = []
    for index, ((location_id, month), expected_count) in enumerate(
        sorted(expected.items()),
        start=1,
    ):
        row = session.execute(
            count_query,
            (location_id, month),
        ).one()
        actual_count = int(row[0])
        if actual_count != expected_count:
            mismatches.append(
                (location_id, month, expected_count, actual_count)
            )
        if index % 250 == 0 or index == len(expected):
            print(f"Validated {index}/{len(expected)} location-month partitions")

    if mismatches:
        raise RuntimeError(
            "1x table partition counts do not match the source; "
            f"first mismatches: {mismatches[:5]}"
        )


def main() -> None:
    if not SOURCE_FILE.is_file():
        raise FileNotFoundError(f"1x Parquet source not found: {SOURCE_FILE}")

    parquet_file = pq.ParquetFile(SOURCE_FILE)
    missing_columns = set(SOURCE_COLUMNS) - set(
        parquet_file.schema_arrow.names
    )
    if missing_columns:
        raise ValueError(
            f"1x Parquet is missing columns: {sorted(missing_columns)}"
        )

    expected_rows = parquet_file.metadata.num_rows
    if expected_rows == 0:
        raise ValueError("The 1x Parquet source is empty")

    cluster = Cluster(
        contact_points=[SCYLLA_HOST],
        port=SCYLLA_PORT,
    )
    try:
        session = cluster.connect(KEYSPACE)
        variable_definitions = ",\n".join(
            f"{variable} double" for variable in VARIABLES
        )
        session.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {TABLE} (
                location_id text,
                observation_month text,
                timestamp timestamp,
                replica_id int,
                {variable_definitions},
                PRIMARY KEY ((location_id, observation_month), timestamp)
            ) WITH CLUSTERING ORDER BY (timestamp ASC)
            """
        )

        placeholders = ", ".join("?" for _ in TABLE_COLUMNS)
        insert_query = session.prepare(
            f"""
            INSERT INTO {TABLE} ({", ".join(TABLE_COLUMNS)})
            VALUES ({placeholders})
            """
        )

        expected_partitions: Counter[tuple[str, str]] = Counter()
        inserted_rows = 0
        pending: list[tuple[object, ...]] = []
        read_rows = 0

        print(f"Source: {SOURCE_FILE}")
        print(f"Target: {KEYSPACE}.{TABLE}")
        print(f"Rows: {expected_rows:,}")

        for batch in parquet_file.iter_batches(
            batch_size=BATCH_SIZE,
            columns=SOURCE_COLUMNS,
        ):
            for row in batch.to_pylist():
                parameters = prepare_row(row)
                pending.append(parameters)
                expected_partitions[(str(parameters[0]), str(parameters[1]))] += 1

            read_rows += len(pending)
            if pending:
                inserted_rows += write_rows(session, insert_query, pending)
                pending.clear()

            if read_rows and read_rows % 100_000 < BATCH_SIZE:
                print(f"Loaded {read_rows:,}/{expected_rows:,} rows")

        if pending:
            inserted_rows += write_rows(session, insert_query, pending)

        if read_rows != expected_rows or inserted_rows != expected_rows:
            raise RuntimeError(
                f"Source/write counts differ: source={expected_rows}, "
                f"read={read_rows}, written={inserted_rows}"
            )

        print("Checking row counts by location-month partition...")
        validate_partition_counts(session, expected_partitions)
        print(
            f"Dashboard 1x table is ready: "
            f"{inserted_rows:,} rows in {len(expected_partitions):,} partitions"
        )
    finally:
        cluster.shutdown()


if __name__ == "__main__":
    main()
