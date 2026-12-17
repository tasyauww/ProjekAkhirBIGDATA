
from eccodes import codes_grib_new_from_file, codes_get, codes_release
from pathlib import Path
from collections import Counter

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "01_RAW_GRIB"

YEARS = [2000, 2001, 2026]

for year in YEARS:

    filepath = DATA_DIR / f"{year}.grib"

    print("\n" + "=" * 65)
    print("TAHUN:", year)
    print("=" * 65)

    summaries = {}

    with open(filepath, "rb") as f:

        while True:

            gid = codes_grib_new_from_file(f)

            if gid is None:
                break

            try:

                short_name = codes_get(gid, "shortName")

                if short_name not in ["tp", "10fg"]:
                    continue

                if short_name not in summaries:
                    summaries[short_name] = {
                        "stepType": Counter(),
                        "startStep": Counter(),
                        "endStep": Counter(),
                        "stepRange": Counter(),
                        "jumlah_pesan": 0
                    }

                s = summaries[short_name]
                s["jumlah_pesan"] += 1

                for key in [
                    "stepType",
                    "startStep",
                    "endStep",
                    "stepRange"
                ]:

                    try:
                        value = str(codes_get(gid, key))
                    except Exception:
                        value = "N/A"

                    s[key][value] += 1

            finally:
                codes_release(gid)

    for variable, data in summaries.items():

        print("\nVARIABEL:", variable)
        print("Jumlah pesan:", data["jumlah_pesan"])

        for key in [
            "stepType",
            "startStep",
            "endStep",
            "stepRange"
        ]:

            print("\n", key)

            for value, count in sorted(
                data[key].items(),
                key=lambda x: x[0]
            ):
                print(f"  {value}: {count}")

print("\nPEMERIKSAAN DISTRIBUSI STEP SELESAI!")
