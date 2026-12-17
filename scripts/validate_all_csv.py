
import pandas as pd
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "04_CLEANED"
REPORT_DIR = BASE_DIR / "02_INSPECTION"

REPORT_DIR.mkdir(exist_ok=True)

EXPECTED_COLUMNS = [
    "location_id", "timestamp", "latitude", "longitude",
    "swh", "mwd", "mwp",
    "sst", "sp", "msl", "u10", "v10",
    "t2m", "d2m", "cape", "fg10",
    "tp_m", "tp_mm"
]

WEATHER_COLUMNS = EXPECTED_COLUMNS[4:]

results = []

files = sorted(DATA_DIR.glob("era5_*.csv"))

print("JUMLAH FILE:", len(files))

for file in files:

    year = int(file.stem.split("_")[1])

    df = pd.read_csv(file)

    df["timestamp"] = pd.to_datetime(
        df["timestamp"]
    )

    duplicate_count = df.duplicated(
        ["location_id", "timestamp"]
    ).sum()

    empty_rows = df[WEATHER_COLUMNS].isna().all(axis=1).sum()

    locations = df["location_id"].nunique()

    wrong_year = (
        df["timestamp"].dt.year != year
    ).sum()

    missing_columns = [
        col for col in EXPECTED_COLUMNS
        if col not in df.columns
    ]

    cape_missing = df["cape"].isna().sum()

    result = {
        "tahun": year,
        "jumlah_baris": len(df),
        "jumlah_kolom": len(df.columns),
        "jumlah_timestamp": df["timestamp"].nunique(),
        "jumlah_lokasi": locations,
        "duplikasi": duplicate_count,
        "baris_kosong": empty_rows,
        "timestamp_salah_tahun": wrong_year,
        "cape_missing": cape_missing,
        "kolom_hilang": len(missing_columns)
    }

    results.append(result)

    print(
        f"{year} | "
        f"Baris: {len(df)} | "
        f"Kolom: {len(df.columns)} | "
        f"Grid: {locations} | "
        f"Duplikasi: {duplicate_count} | "
        f"Baris kosong: {empty_rows}"
    )

report = pd.DataFrame(results)

report.to_csv(
    REPORT_DIR / "validation_all_years.csv",
    index=False,
    encoding="utf-8-sig"
)

print("\n" + "=" * 65)
print("RINGKASAN VALIDASI")
print("=" * 65)

print("Jumlah file:", len(report))
print("Total observasi:", report["jumlah_baris"].sum())
print("Total duplikasi:", report["duplikasi"].sum())
print("Total baris kosong:", report["baris_kosong"].sum())
print("Total timestamp salah tahun:",
      report["timestamp_salah_tahun"].sum())
print("Total kolom hilang:", report["kolom_hilang"].sum())

print("\nLAPORAN TERSIMPAN:")
print(REPORT_DIR / "validation_all_years.csv")
