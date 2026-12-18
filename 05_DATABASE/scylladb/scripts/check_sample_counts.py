
from pathlib import Path
from collections import Counter
import pyarrow.parquet as pq

root = Path(__file__).resolve().parents[3]

source = (
    root / "07_BENCHMARK"
    / "simulated_data"
    / "era5_1x.parquet"
)

parquet = pq.ParquetFile(source)

counts = Counter()

for batch in parquet.iter_batches(
    batch_size=1000,
    columns=["location_id", "timestamp"]
):
    data = batch.to_pylist()

    for row in data:
        month = row["timestamp"].strftime("%Y-%m")
        key = (row["location_id"], month)
        counts[key] += 1

    break

print("=" * 60)
print("VALIDASI 1.000 BARIS PERTAMA PARQUET")
print("=" * 60)

for (location, month), total in sorted(counts.items()):
    print(f"{location:12} {month:12} {total:6}")

print("-" * 60)
print("TOTAL:", sum(counts.values()))
