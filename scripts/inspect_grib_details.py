
import cfgrib
import numpy as np
import pandas as pd
from pathlib import Path

# ==========================================
# 1. LOKASI FILE
# ==========================================

PROJECT_DIR = Path(__file__).resolve().parent.parent
GRIB_FILE = PROJECT_DIR / "01_RAW_GRIB" / "2000.grib"

print("FILE:", GRIB_FILE)

# ==========================================
# 2. MEMBACA DATASET
# ==========================================

datasets = cfgrib.open_datasets(
    str(GRIB_FILE),
    backend_kwargs={"indexpath": ""}
)

# ==========================================
# 3. MEMERIKSA SETIAP GROUP
# ==========================================

for i, ds in enumerate(datasets, start=1):

    print("\n" + "=" * 60)
    print(f"DATASET GROUP {i}")
    print("=" * 60)

    # Dimensi
    print("\nDIMENSI:")
    print(dict(ds.sizes))

    # Rentang waktu referensi
    if "time" in ds.coords:
        times = pd.to_datetime(ds["time"].values.ravel())
        print("\nTIME AWAL:", times.min())
        print("TIME AKHIR:", times.max())
        print("JUMLAH TIME:", len(times))

    # Step
    if "step" in ds.coords:
        print("\nSTEP:")
        print(ds["step"].values)

    # Valid time
    if "valid_time" in ds.coords:

        valid = pd.to_datetime(
            ds["valid_time"].values.ravel()
        )

        valid = valid[~valid.isna()]

        print("\nVALID TIME AWAL:", valid.min())
        print("VALID TIME AKHIR:", valid.max())
        print("TOTAL VALID TIME:", len(valid))
        print("VALID TIME UNIK:", valid.nunique())
        print("DUPLIKASI VALID TIME:", valid.duplicated().sum())

    # Metadata variabel
    print("\nMETADATA VARIABEL:")

    for var in ds.data_vars:

        da = ds[var]

        print("\nVariabel:", var)
        print("Dimensi:", da.dims)
        print("Satuan:", da.attrs.get("units", "Tidak tersedia"))
        print("Deskripsi:", da.attrs.get("long_name", "Tidak tersedia"))
        print("GRIB stepType:", da.attrs.get("GRIB_stepType"))
        print("GRIB stepRange:", da.attrs.get("GRIB_stepRange"))

        # Missing values
        values = da.values
        missing = np.isnan(values).sum()

        print("Total nilai:", values.size)
        print("Missing values:", int(missing))
        print(
            "Persentase missing:",
            round(missing / values.size * 100, 2), "%"
        )

print("\nPEMERIKSAAN METADATA SELESAI!")
