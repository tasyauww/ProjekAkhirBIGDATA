
from pathlib import Path
from collections import Counter
import pyarrow.parquet as pq
from cassandra.cluster import Cluster

ROOT = Path(__file__).resolve().parents[3]

SOURCE = (
    ROOT / "07_BENCHMARK"
    / "simulated_data"
    / "era5_100x.parquet"
)

LOG_DIR = (
    ROOT / "05_DATABASE"
    / "scylladb"
    / "logs"
)

LOG_DIR.mkdir(parents=True, exist_ok=True)

print("=" * 65)
print("VALIDASI DATA ERA5 - SCYLLADB")
print("=" * 65)

# 1. Baca sumber Parquet dan hitung per lokasi-bulan
print("\n1. Membaca data sumber Parquet...")

parquet = pq.ParquetFile(SOURCE)

source_counts = Counter()

for batch in parquet.iter_batches(
    batch_size=100_000,
    columns=["location_id", "timestamp"]
):
    for row in batch.to_pylist():
        month = row["timestamp"].strftime("%Y-%m")
        key = (row["location_id"], month)
        source_counts[key] += 1

source_total = sum(source_counts.values())

print("Jumlah sumber :", f"{source_total:,}")
print("Jumlah partisi:", len(source_counts))

# 2. Koneksi ScyllaDB
cluster = None
session = None

try:
    print("\n2. Menghubungkan ke ScyllaDB...")

    cluster = Cluster(
        contact_points=["127.0.0.1"],
        port=9042
    )

    session = cluster.connect("era5_weather")

    print("Koneksi berhasil!")

    # 3. Siapkan query validasi per partisi
    query = """
        SELECT COUNT(*)
        FROM weather_observations
        WHERE location_id = ?
          AND observation_month = ?
    """

    prepared = session.prepare(query)

    print("\n3. Membandingkan jumlah observasi...")

    results = []
    mismatches = []

    for index, (key, expected) in enumerate(
        sorted(source_counts.items()), start=1
    ):
        location, month = key

        result = session.execute(
            prepared, (location, month)
        ).one()

        actual = result.count

        status = "SESUAI" if actual == expected else "BERBEDA"

        results.append(
            (location, month, expected, actual, status)
        )

        if actual != expected:
            mismatches.append(
                (location, month, expected, actual)
            )

        if index % 100 == 0:
            print(
                f"Diperiksa: {index}/"
                f"{len(source_counts)} partisi"
            )

    # 4. Ringkasan
    expected_total = sum(row[2] for row in results)
    actual_total = sum(row[3] for row in results)

    print("\n" + "=" * 65)
    print("RINGKASAN VALIDASI")
    print("=" * 65)

    print("Jumlah data sumber :", f"{expected_total:,}")
    print("Jumlah data database:", f"{actual_total:,}")
    print("Jumlah partisi      :", len(results))
    print("Partisi berbeda     :", len(mismatches))

    if not mismatches and expected_total == actual_total:
        print("\nSTATUS: VALIDASI BERHASIL")
    else:
        print("\nSTATUS: PERLU PEMERIKSAAN")

    # 5. Simpan laporan
    report = LOG_DIR / "scylla_validation_100x.csv"

    with report.open("w", encoding="utf-8") as f:
        f.write(
            "location_id,observation_month,"
            "jumlah_sumber,jumlah_database,status\n"
        )

        for row in results:
            f.write(",".join(map(str, row)) + "\n")

    print("\nLaporan:", report)

    if mismatches:
        print("\nPartisi yang berbeda:")
        for item in mismatches[:20]:
            print(item)

finally:
    if session is not None:
        session.shutdown()

    if cluster is not None:
        cluster.shutdown()
