
import cfgrib
import pandas as pd
import numpy as np
from pathlib import Path

# =====================================================
# 1. KONFIGURASI
# =====================================================

BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "01_RAW_GRIB"
OUTPUT_DIR = BASE_DIR / "03_TABULAR"

OUTPUT_DIR.mkdir(exist_ok=True)

GRID_MAP = {
    (-7.00, 112.50): "GRID_001",
    (-7.00, 112.75): "GRID_002",
    (-7.00, 113.00): "GRID_003",
    (-7.25, 112.50): "GRID_004",
    (-7.25, 112.75): "GRID_005",
    (-7.25, 113.00): "GRID_006",
    (-7.50, 112.50): "GRID_007",
    (-7.50, 112.75): "GRID_008",
    (-7.50, 113.00): "GRID_009",
}

ALL_VARIABLES = [
    "swh", "mwd", "mwp",
    "sst", "sp", "msl",
    "u10", "v10", "t2m", "d2m",
    "cape", "fg10", "tp"
]

OUTPUT_VARIABLES = [
    "swh", "mwd", "mwp",
    "sst", "sp", "msl",
    "u10", "v10", "t2m", "d2m",
    "cape", "fg10", "tp_m", "tp_mm"
]

# =====================================================
# 2. FUNGSI EKSTRAKSI
# =====================================================

def extract_group(ds, year):

    variables = [
        v for v in ALL_VARIABLES
        if v in ds.data_vars
    ]

    if not variables:
        return None

    df = ds[variables].to_dataframe().reset_index()

    # Gunakan waktu validasi
    if "valid_time" not in df.columns:
        raise ValueError(
            "Koordinat valid_time tidak ditemukan"
        )

    df["timestamp"] = pd.to_datetime(
        df["valid_time"]
    )

    df["latitude"] = df["latitude"].round(2)
    df["longitude"] = df["longitude"].round(2)

    df["location_id"] = [
        GRID_MAP.get((lat, lon))
        for lat, lon in zip(
            df["latitude"], df["longitude"]
        )
    ]

    if df["location_id"].isna().any():
        raise ValueError("Koordinat tidak dikenal")

    # Filter berdasarkan tahun valid_time
    df = df[
        df["timestamp"].dt.year == year
    ].copy()

    result = df[
        ["location_id", "timestamp"] + variables
    ].copy()

    duplicates = result.duplicated(
        ["location_id", "timestamp"]
    ).sum()

    if duplicates:
        raise ValueError(
            f"Ditemukan {duplicates} duplikasi "
            "dalam satu group"
        )

    return result


# =====================================================
# 3. PROSES FILE GRIB
# =====================================================

files = sorted(RAW_DIR.glob("*.grib"))

if not files:
    raise FileNotFoundError("File GRIB tidak ditemukan")

for file in files:

    year = int(file.stem)

    print("\n" + "=" * 65)
    print("MEMPROSES TAHUN:", year)
    print("=" * 65)

    datasets = cfgrib.open_datasets(
        str(file),
        backend_kwargs={"indexpath": ""}
    )

    tables = []
    found_variables = set()

    for number, ds in enumerate(datasets, start=1):

        variables = [
            v for v in ALL_VARIABLES
            if v in ds.data_vars
        ]

        if not variables:
            continue

        print(f"GROUP {number}: {variables}")

        table = extract_group(ds, year)

        if table is not None:
            tables.append(table)
            found_variables.update(variables)

    # Validasi variabel wajib
    required = set(ALL_VARIABLES) - {"cape"}

    missing = required - found_variables

    if missing:
        raise ValueError(
            f"Variabel wajib hilang: {missing}"
        )

    # Gabungkan semua group
    merged = tables[0]

    for table in tables[1:]:

        merged = merged.merge(
            table,
            on=["location_id", "timestamp"],
            how="outer",
            validate="one_to_one"
        )

    # Tambahkan variabel CAPE jika belum tersedia
    if "cape" not in merged.columns:
        merged["cape"] = np.nan

    # Tambahkan koordinat
    location_df = pd.DataFrame([
        {
            "location_id": loc,
            "latitude": lat,
            "longitude": lon
        }
        for (lat, lon), loc in GRID_MAP.items()
    ])

    merged = merged.merge(
        location_df,
        on="location_id",
        how="left",
        validate="many_to_one"
    )

    # Konversi presipitasi
    merged["tp_m"] = merged["tp"]
    merged["tp_mm"] = merged["tp_m"] * 1000

    # Urutan kolom
    columns = [
        "location_id",
        "timestamp",
        "latitude",
        "longitude"
    ] + OUTPUT_VARIABLES

    for col in columns:
        if col not in merged.columns:
            merged[col] = np.nan

    merged = merged[columns]

    merged = merged.sort_values(
        ["timestamp", "location_id"]
    ).reset_index(drop=True)

    # Validasi
    duplicate_count = merged.duplicated(
        ["location_id", "timestamp"]
    ).sum()

    if duplicate_count:
        raise ValueError("Ditemukan duplikasi!")

    # Simpan CSV
    output = OUTPUT_DIR / f"era5_{year}.csv"

    merged.to_csv(
        output,
        index=False,
        encoding="utf-8-sig",
        na_rep=""
    )

    print("\nHASIL:")
    print("Tahun:", year)
    print("Jumlah baris:", len(merged))
    print("Jumlah kolom:", len(merged.columns))
    print("Jumlah timestamp:", merged.timestamp.nunique())
    print("Jumlah lokasi:", merged.location_id.nunique())
    print("Duplikasi:", duplicate_count)

    print("\nMISSING VALUES:")
    print(merged.isna().sum())

    print("\nTERSIMPAN:", output)

print("\nSELURUH EKSTRAKSI SELESAI!")
