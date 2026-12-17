
import cfgrib
import numpy as np
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "01_RAW_GRIB"

years = range(2021, 2027)

for year in years:

    file = DATA_DIR / f"{year}.grib"

    print("\n" + "=" * 60)
    print("TAHUN:", year)
    print("=" * 60)

    datasets = cfgrib.open_datasets(
        str(file),
        backend_kwargs={"indexpath": ""}
    )

    for group_no, ds in enumerate(datasets, start=1):

        if "cape" not in ds.data_vars:
            continue

        da = ds["cape"]

        print("\nGROUP:", group_no)
        print("DIMENSI:", dict(ds.sizes))
        print("DIMENSI CAPE:", da.dims)
        print("KOORDINAT:", list(ds.coords))

        print("LATITUDE:", ds.latitude.values)
        print("LONGITUDE:", ds.longitude.values)

        print("JUMLAH NILAI:", da.size)
        print("MISSING:", int(da.isnull().sum().values))

        print("SATUAN:", da.attrs.get("units"))
        print("DESKRIPSI:", da.attrs.get("long_name"))

        if "time" in ds.coords:
            print("TIME AWAL:", ds.time.values.min())
            print("TIME AKHIR:", ds.time.values.max())

        if "valid_time" in ds.coords:
            valid = ds.valid_time.values.ravel()
            valid = valid[~np.isnat(valid)]

            print("VALID TIME AWAL:", valid.min())
            print("VALID TIME AKHIR:", valid.max())

print("\nPEMERIKSAAN CAPE SELESAI!")
