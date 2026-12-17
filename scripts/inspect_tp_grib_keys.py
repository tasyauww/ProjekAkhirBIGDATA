
from eccodes import (
    codes_grib_new_from_file,
    codes_get,
    codes_release
)
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "01_RAW_GRIB"

YEARS = [2000, 2001, 2026]

keys = [
    "shortName",
    "dataType",
    "stepType",
    "dataDate",
    "dataTime",
    "step",
    "startStep",
    "endStep",
    "stepRange",
    "validityDate",
    "validityTime"
]

for year in YEARS:

    filepath = DATA_DIR / f"{year}.grib"

    print("\n" + "=" * 75)
    print("TAHUN:", year)
    print("=" * 75)

    seen = set()
    count = 0

    with open(filepath, "rb") as f:

        while True:

            gid = codes_grib_new_from_file(f)

            if gid is None:
                break

            try:

                short_name = codes_get(gid, "shortName")

                if short_name not in ["tp", "10fg"]:
                    continue

                values = {}

                for key in keys:

                    try:
                        values[key] = codes_get(gid, key)
                    except Exception:
                        values[key] = "N/A"

                record = tuple(values.items())

                if record not in seen:

                    seen.add(record)
                    count += 1

                    print("\nPesan:", count)

                    for key, value in values.items():
                        print(f"{key}: {value}")

            finally:
                codes_release(gid)

    print("\nJumlah kombinasi metadata:", count)

print("\nPEMERIKSAAN GRIB KEYS SELESAI!")
