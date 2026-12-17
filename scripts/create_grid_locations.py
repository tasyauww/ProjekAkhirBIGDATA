
import pandas as pd
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent

OUTPUT_DIR = PROJECT_DIR / "03_PROCESSED"
OUTPUT_DIR.mkdir(exist_ok=True)

locations = []

latitudes = [-7.00, -7.25, -7.50]
longitudes = [112.50, 112.75, 113.00]

number = 1

for lat in latitudes:
    for lon in longitudes:

        locations.append({
            "location_id": f"GRID_{number:03d}",
            "latitude": lat,
            "longitude": lon
        })

        number += 1

df = pd.DataFrame(locations)

output = OUTPUT_DIR / "grid_locations.csv"

df.to_csv(
    output,
    index=False,
    encoding="utf-8-sig"
)

print("IDENTITAS GRID BERHASIL DIBUAT")
print(df.to_string(index=False))
print("\nJumlah titik:", len(df))
print("Lokasi file:", output)
