
import cfgrib
import pandas as pd
from pathlib import Path

# =========================================
# 1. LOKASI DATA
# =========================================

PROJECT_DIR = Path(__file__).resolve().parent.parent
GRIB_FILE = PROJECT_DIR / "01_RAW_GRIB" / "2000.grib"
OUTPUT_DIR = PROJECT_DIR / "02_INSPECTION"

# =========================================
# 2. MEMBACA GROUP 3
# =========================================

datasets = cfgrib.open_datasets(
    str(GRIB_FILE),
    backend_kwargs={"indexpath": ""}
)

ds = datasets[2]

# =========================================
# 3. MEMERIKSA TIMESTAMP MISSING
# =========================================

for var in ["tp", "fg10"]:

    da = ds[var]

    missing_per_time = da.isnull().sum(
        dim=["latitude", "longitude"]
    )

    records = []

    for idx in range(len(ds.time)):

        for step_idx in range(len(ds.step)):

            missing_count = int(
                missing_per_time.isel(
                    time=idx,
                    step=step_idx
                ).values
            )

            if missing_count > 0:

                records.append({
                    "variabel": var,
                    "time": str(
                        pd.Timestamp(
                            ds.time.values[idx]
                        )
                    ),
                    "step": str(
                        ds.step.values[step_idx]
                    ),
                    "valid_time": str(
                        pd.Timestamp(
                            ds.valid_time.values[idx, step_idx]
                        )
                    ),
                    "jumlah_grid_missing": missing_count
                })

    df = pd.DataFrame(records)

    print("\n==============================")
    print("VARIABEL:", var)
    print("==============================")

    print(df.to_string(index=False))

    print("\nJumlah kombinasi waktu-step bermasalah:",
          len(df))

    output = OUTPUT_DIR / f"missing_time_{var}.csv"

    df.to_csv(
        output,
        index=False,
        encoding="utf-8-sig"
    )

    print("Laporan tersimpan:", output)

print("\nPEMERIKSAAN SELESAI!")
