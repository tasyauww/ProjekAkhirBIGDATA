
import cfgrib
import pandas as pd
from pathlib import Path

# =========================================
# 1. LOKASI PROYEK
# =========================================

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "01_RAW_GRIB"
OUTPUT_DIR = PROJECT_DIR / "02_INSPECTION"

OUTPUT_DIR.mkdir(exist_ok=True)

# =========================================
# 2. MENYIAPKAN LAPORAN
# =========================================

results = []

files = sorted(DATA_DIR.glob("*.grib"))

print("Jumlah file:", len(files))

# =========================================
# 3. MEMERIKSA SELURUH FILE
# =========================================

for file in files:

    year = file.stem

    print("\nMemeriksa tahun:", year)

    try:

        datasets = cfgrib.open_datasets(
            str(file),
            backend_kwargs={"indexpath": ""}
        )

        for group_no, ds in enumerate(datasets, start=1):

            time_count = ds.sizes.get("time", 0)
            step_count = ds.sizes.get("step", 1)

            total_time_step = time_count * step_count

            lat_count = ds.sizes.get("latitude", 0)
            lon_count = ds.sizes.get("longitude", 0)

            time_start = str(
                pd.Timestamp(ds.time.values.min())
            )

            time_end = str(
                pd.Timestamp(ds.time.values.max())
            )

            for var in ds.data_vars:

                da = ds[var]

                missing = int(da.isnull().sum().values)
                total = int(da.size)

                results.append({
                    "tahun_file": year,
                    "group": group_no,
                    "variabel": var,
                    "time_count": time_count,
                    "step_count": step_count,
                    "total_time_step": total_time_step,
                    "latitude_count": lat_count,
                    "longitude_count": lon_count,
                    "time_awal": time_start,
                    "time_akhir": time_end,
                    "total_nilai": total,
                    "missing": missing,
                    "missing_persen": round(
                        missing / total * 100, 2
                    )
                })

            print(
                f"  Group {group_no}: "
                f"{list(ds.data_vars)}"
            )

    except Exception as e:

        print("ERROR:", file.name, str(e))

# =========================================
# 4. MENYIMPAN LAPORAN
# =========================================

df = pd.DataFrame(results)

output = OUTPUT_DIR / "all_years_inventory.csv"

df.to_csv(
    output,
    index=False,
    encoding="utf-8-sig"
)

print("\n======================================")
print("PEMERIKSAAN SELURUH TAHUN SELESAI")
print("Jumlah baris laporan:", len(df))
print("Laporan:", output)
print("======================================")
