
import cfgrib
from pathlib import Path

# ==================================
# 1. MENENTUKAN FILE GRIB
# ==================================

PROJECT_DIR = Path(__file__).resolve().parent.parent

GRIB_FILE = PROJECT_DIR / "01_RAW_GRIB" / "2000.grib"

print("FILE YANG DIPERIKSA:", GRIB_FILE)

# ==================================
# 2. MEMBACA GRIB
# ==================================

print("\nMembaca struktur GRIB...")

datasets = cfgrib.open_datasets(
    str(GRIB_FILE),
    backend_kwargs={
        "indexpath": ""
    }
)

print("\nJumlah kelompok dataset:", len(datasets))

# ==================================
# 3. MENAMPILKAN INFORMASI
# ==================================

for i, ds in enumerate(datasets, start=1):

    print("\n" + "=" * 50)
    print(f"DATASET GROUP {i}")
    print("=" * 50)

    print("\nDIMENSI:")
    print(ds.sizes)

    print("\nKOORDINAT:")
    print(list(ds.coords))

    print("\nVARIABEL:")
    print(list(ds.data_vars))

    print("\nDETAIL DATA:")
    print(ds)

    print("\nATRIBUT:")
    print(ds.attrs)

    print("\n" + "-" * 50)

# ==================================
# 4. SELESAI
# ==================================

print("\nEKSPLORASI GRIB SELESAI!")
