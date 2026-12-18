
from pathlib import Path
from collections import deque
from datetime import datetime
import argparse
import math
import time

import pyarrow.parquet as pq
from cassandra.cluster import Cluster
from cassandra.concurrent import execute_concurrent_with_args


# ============================================================
# KONFIGURASI PROYEK
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parents[3]

DATA_FOLDER = (
    PROJECT_ROOT
    / "07_BENCHMARK"
    / "simulated_data"
)

LOG_FOLDER = (
    PROJECT_ROOT
    / "05_DATABASE"
    / "scylladb"
    / "logs"
)

HOST = "127.0.0.1"
PORT = 9042

KEYSPACE = "era5_weather"
TABLE = "weather_observations"

BATCH_SIZE = 1000
MAX_CONCURRENT = 100

VARIABLES = [
    "swh", "mwd", "mwp", "sst",
    "sp", "msl", "u10", "v10",
    "t2m", "d2m", "cape", "fg10",
    "tp_m", "tp_mm"
]

REQUIRED_COLUMNS = [
    "location_id",
    "timestamp",
    "replica_id",
    *VARIABLES
]


# ============================================================
# FUNGSI KONVERSI DATA
# ============================================================

def clean_number(value):
    if value is None:
        return None

    value = float(value)

    if not math.isfinite(value):
        return None

    return value


def prepare_row(row):
    timestamp = row["timestamp"]

    if hasattr(timestamp, "to_pydatetime"):
        timestamp = timestamp.to_pydatetime()

    if not isinstance(timestamp, datetime):
        raise ValueError(
            f"Timestamp tidak valid: {timestamp}"
        )

    location_id = row["location_id"]

    if location_id is None:
        raise ValueError("location_id kosong")

    replica_id = row["replica_id"]

    if replica_id is None:
        raise ValueError("replica_id kosong")

    values = [
        str(location_id),
        timestamp.strftime("%Y-%m"),
        timestamp,
        int(replica_id)
    ]

    values.extend(
        clean_number(row[name])
        for name in VARIABLES
    )

    return tuple(values)


# ============================================================
# ARGUMEN PROGRAM
# ============================================================

parser = argparse.ArgumentParser(
    description="Ingestion ERA5 ke ScyllaDB"
)

parser.add_argument(
    "--scale",
    type=int,
    choices=[1, 10, 25, 50, 100],
    default=1
)

parser.add_argument(
    "--limit",
    type=int,
    default=1000,
    help="Jumlah maksimum baris. Gunakan 0 untuk seluruh data."
)

args = parser.parse_args()

source_file = DATA_FOLDER / f"era5_{args.scale}x.parquet"

LOG_FOLDER.mkdir(parents=True, exist_ok=True)


# ============================================================
# PEMERIKSAAN FILE
# ============================================================

print("=" * 65)
print("INGESTION DATA ERA5 - SCYLLADB")
print("=" * 65)

print("Skala       :", f"{args.scale}x")
print("Sumber      :", source_file)
print("Database    :", KEYSPACE)
print("Tabel       :", TABLE)
print("Batas data  :", args.limit or "Seluruh data")

if not source_file.exists():
    raise FileNotFoundError(
        f"File sumber tidak ditemukan: {source_file}"
    )

parquet_file = pq.ParquetFile(source_file)

available_columns = parquet_file.schema_arrow.names

missing_columns = [
    column
    for column in REQUIRED_COLUMNS
    if column not in available_columns
]

if missing_columns:
    raise ValueError(
        f"Kolom sumber tidak lengkap: {missing_columns}"
    )

total_source = parquet_file.metadata.num_rows

target_rows = (
    min(args.limit, total_source)
    if args.limit > 0
    else total_source
)

print("Jumlah sumber:", f"{total_source:,}")
print("Target ingest:", f"{target_rows:,}")


# ============================================================
# KONEKSI SCYLLADB
# ============================================================

cluster = None
session = None

start_time = time.perf_counter()

inserted = 0
failed = 0
pending = deque()

try:
    print("\nMenghubungkan ke ScyllaDB...")

    cluster = Cluster(
        contact_points=[HOST],
        port=PORT
    )

    session = cluster.connect(KEYSPACE)

    print("Koneksi berhasil!")

    # Prepared statement untuk efisiensi ingestion.
    columns = [
        "location_id",
        "observation_month",
        "timestamp",
        "replica_id",
        *VARIABLES
    ]

    placeholders = ", ".join(
        ["?"] * len(columns)
    )

    query = f"""
        INSERT INTO {TABLE}
        ({", ".join(columns)})
        VALUES ({placeholders})
    """

    prepared = session.prepare(query)

    print("\nMulai membaca Parquet...")
    print("Batas konkurensi:", MAX_CONCURRENT)

    def wait_one():
        global inserted, failed

        future, _ = pending.popleft()

        try:
            future.result()
            inserted += 1
        except Exception as error:
            failed += 1
            print("\nGagal menulis data:", error)

    # Membaca data secara bertahap.
    for record_batch in parquet_file.iter_batches(
        batch_size=BATCH_SIZE,
        columns=REQUIRED_COLUMNS
    ):
        rows = record_batch.to_pylist()

        for row in rows:
            if inserted + failed + len(pending) >= target_rows:
                break

            values = prepare_row(row)

            future = session.execute_async(
                prepared,
                values
            )

            pending.append((future, values))

            if len(pending) >= MAX_CONCURRENT:
                wait_one()

        while (
            inserted + failed + len(pending) >= target_rows
            and pending
        ):
            wait_one()

        if inserted + failed >= target_rows:
            break

        print(
            f"Progres: {inserted + failed:,}/"
            f"{target_rows:,}"
        )

    # Menyelesaikan seluruh penulisan yang masih berjalan.
    while pending:
        wait_one()

    elapsed = time.perf_counter() - start_time

    throughput = (
        inserted / elapsed
        if elapsed > 0
        else 0
    )

    # Laporan proses.
    report_file = (
        LOG_FOLDER
        / f"ingestion_{args.scale}x_report.txt"
    )

    report = f"""
=================================================
LAPORAN INGESTION SCYLLADB
=================================================
Tanggal              : {datetime.now()}
Skala                : {args.scale}x
File sumber          : {source_file}
Jumlah data sumber   : {total_source}
Target ingestion     : {target_rows}
Data berhasil ditulis: {inserted}
Data gagal ditulis   : {failed}
Waktu ingestion      : {elapsed:.2f} detik
Throughput           : {throughput:.2f} baris/detik
Database             : {KEYSPACE}
Tabel                : {TABLE}
=================================================
"""

    report_file.write_text(
        report,
        encoding="utf-8"
    )

    print(report)

    print("Laporan tersimpan:", report_file)

    if failed:
        raise RuntimeError(
            f"Ingestion selesai dengan {failed} kegagalan."
        )

    if inserted != target_rows:
        raise RuntimeError(
            "Jumlah data tertulis tidak sesuai target."
        )

    print("STATUS INGESTION: BERHASIL")

finally:
    if session is not None:
        session.shutdown()

    if cluster is not None:
        cluster.shutdown()
