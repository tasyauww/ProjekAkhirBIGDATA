
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "04_CLEANED"

total_bytes = 0
files = sorted(DATA_DIR.glob("era5_*.csv"))

print("JUMLAH FILE:", len(files))
print("\nUKURAN FILE:")

for file in files:

    size = file.stat().st_size
    total_bytes += size

    print(
        f"{file.name}: "
        f"{size / (1024**2):.2f} MB"
    )

print("\n" + "=" * 55)
print("TOTAL UKURAN DATA 1x")
print("=" * 55)

size_mb = total_bytes / (1024**2)
size_gb = total_bytes / (1024**3)

print(f"Ukuran 1x : {size_mb:.2f} MB")
print(f"Ukuran 1x : {size_gb:.3f} GB")

for scale in [1, 10, 25, 50, 100]:

    estimate = size_gb * scale

    print(
        f"Estimasi {scale}x: "
        f"{estimate:.2f} GB"
    )
