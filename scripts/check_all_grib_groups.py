
import cfgrib
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "01_RAW_GRIB"

YEARS = [2000, 2021, 2026]

for year in YEARS:

    filepath = DATA_DIR / f"{year}.grib"

    print("\n" + "=" * 65)
    print("TAHUN:", year)
    print("=" * 65)

    datasets = cfgrib.open_datasets(
        str(filepath),
        backend_kwargs={"indexpath": ""}
    )

    print("JUMLAH GROUP:", len(datasets))

    for i, ds in enumerate(datasets, start=1):

        print("\nGROUP:", i)
        print("VARIABEL:", list(ds.data_vars))
        print("DIMENSI:", dict(ds.sizes))

        for var in ds.data_vars:

            print(
                var,
                "| satuan:",
                ds[var].attrs.get("units"),
                "| stepType:",
                ds[var].attrs.get("GRIB_stepType")
            )

print("\nPEMERIKSAAN SELESAI!")
