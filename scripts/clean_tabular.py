
import pandas as pd
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

INPUT_DIR = BASE_DIR / "03_TABULAR"
OUTPUT_DIR = BASE_DIR / "04_CLEANED"

OUTPUT_DIR.mkdir(exist_ok=True)

weather_columns = [
    "swh", "mwd", "mwp",
    "sst", "sp", "msl",
    "u10", "v10", "t2m", "d2m",
    "cape", "fg10", "tp_m"
]

files = sorted(INPUT_DIR.glob("era5_*.csv"))

for file in files:

    print("\nMemproses:", file.name)

    df = pd.read_csv(file)

    before = len(df)

    # Menghapus baris yang seluruh variabel
    # cuacanya kosong
    empty_rows = df[weather_columns].isna().all(axis=1)

    df_clean = df.loc[~empty_rows].copy()

    removed = before - len(df_clean)

    # Validasi duplikasi
    duplicates = df_clean.duplicated(
        ["location_id", "timestamp"]
    ).sum()

    if duplicates > 0:
        raise ValueError("Ditemukan duplikasi!")

    output = OUTPUT_DIR / file.name

    df_clean.to_csv(
        output,
        index=False,
        encoding="utf-8-sig",
        na_rep=""
    )

    print("Baris awal:", before)
    print("Baris dihapus:", removed)
    print("Baris akhir:", len(df_clean))
    print("Duplikasi:", duplicates)
    print("Output:", output)

print("\nPEMBERSIHAN SELESAI!")
