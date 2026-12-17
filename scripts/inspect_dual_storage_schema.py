
from pathlib import Path
import pyarrow.parquet as pq
import pandas as pd

# Lokasi proyek
BASE_DIR = Path(__file__).resolve().parents[1]

# Dataset induk 1x
FILE = (
    BASE_DIR
    / "07_BENCHMARK"
    / "simulated_data"
    / "era5_1x.parquet"
)

print("=" * 65)
print("VALIDASI STRUKTUR DUAL-STORAGE ERA5")
print("=" * 65)

if not FILE.exists():
    raise FileNotFoundError(FILE)

parquet = pq.ParquetFile(FILE)

print("\n1. INFORMASI DATASET")
print("Jumlah baris :", f"{parquet.metadata.num_rows:,}")
print("Jumlah kolom :", parquet.metadata.num_columns)

print("\n2. NAMA KOLOM")
print(parquet.schema.names)

# Baca hanya kolom identitas
table = pq.read_table(
    FILE,
    columns=[
        "location_id",
        "latitude",
        "longitude",
        "timestamp",
        "replica_id"
    ]
)

df = table.to_pandas()

print("\n3. IDENTITAS GRID")

grid = (
    df[["location_id", "latitude", "longitude"]]
    .drop_duplicates()
    .sort_values("location_id")
)

print(grid.to_string(index=False))

print("\nJumlah kombinasi grid:", len(grid))

print("\n4. VALIDASI KOORDINAT")

check = (
    df.groupby("location_id")
    [["latitude", "longitude"]]
    .nunique()
)

print(check)

print(
    "\nGrid dengan koordinat tidak konsisten:",
    int((check > 1).any(axis=1).sum())
)

print("\n5. INFORMASI TIMESTAMP")
print("Awal :", df["timestamp"].min())
print("Akhir:", df["timestamp"].max())

print(
    "Timestamp kosong:",
    df["timestamp"].isna().sum()
)

print("\n6. INFORMASI REPLICA")

print(
    df["replica_id"]
    .value_counts()
    .sort_index()
    .to_string()
)

print("\n7. IDENTITAS KOSONG")

print(
    df[
        ["location_id", "latitude",
         "longitude", "timestamp", "replica_id"]
    ].isna().sum()
)

print("\n" + "=" * 65)
print("VALIDASI SELESAI")
print("=" * 65)
