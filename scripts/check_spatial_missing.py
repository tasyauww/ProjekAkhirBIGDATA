
import cfgrib
import pandas as pd
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
GRIB_FILE = PROJECT_DIR / "01_RAW_GRIB" / "2000.grib"
OUTPUT_DIR = PROJECT_DIR / "02_INSPECTION"

OUTPUT_DIR.mkdir(exist_ok=True)

datasets = cfgrib.open_datasets(
    str(GRIB_FILE),
    backend_kwargs={"indexpath": ""}
)

results = []

for group_no, ds in enumerate(datasets, start=1):

    print(f"\nMEMERIKSA GROUP {group_no}")

    for var in ds.data_vars:

        da = ds[var]

        # Menghitung missing per koordinat
        missing_map = (
            da.isnull()
            .sum(dim=[d for d in da.dims
                     if d not in ["latitude", "longitude"]])
        )

        total_map = (
            da.sizes.get("time", 1)
            * da.sizes.get("step", 1)
        )

        for lat in ds.latitude.values:
            for lon in ds.longitude.values:

                missing = int(
                    missing_map.sel(
                        latitude=lat,
                        longitude=lon
                    ).values
                )

                total = total_map

                results.append({
                    "group": group_no,
                    "variabel": var,
                    "latitude": float(lat),
                    "longitude": float(lon),
                    "total_data": total,
                    "missing": missing,
                    "tersedia": total - missing,
                    "missing_persen": round(
                        missing / total * 100, 2
                    )
                })

                print(
                    f"{var} | Lat: {lat} | Lon: {lon} "
                    f"| Missing: {missing}/{total}"
                )

# Membuat laporan
df = pd.DataFrame(results)

output = OUTPUT_DIR / "spatial_missing.csv"

df.to_csv(output, index=False, encoding="utf-8-sig")

print("\n================================")
print("PEMERIKSAAN MISSING SELESAI")
print("Laporan:", output)
print("================================")
