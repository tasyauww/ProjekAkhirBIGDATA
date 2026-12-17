
import pandas as pd
from pathlib import Path

# =====================================================
# 1. KONFIGURASI
# =====================================================

BASE_DIR = Path(__file__).resolve().parent.parent

DATA_DIR = BASE_DIR / "04_CLEANED"
REPORT_DIR = BASE_DIR / "02_INSPECTION"

REPORT_DIR.mkdir(exist_ok=True)

EXPECTED_COLUMNS = [
    "location_id", "timestamp",
    "latitude", "longitude",
    "swh", "mwd", "mwp",
    "sst", "sp", "msl",
    "u10", "v10", "t2m", "d2m",
    "cape", "fg10", "tp_m", "tp_mm"
]

WEATHER_COLUMNS = [
    "swh", "mwd", "mwp",
    "sst", "sp", "msl",
    "u10", "v10", "t2m", "d2m",
    "cape", "fg10", "tp_m"
]

EXPECTED_LOCATIONS = {
    "GRID_001", "GRID_002", "GRID_003",
    "GRID_004", "GRID_005", "GRID_006",
    "GRID_007", "GRID_008", "GRID_009"
}

# =====================================================
# 2. TEMUKAN FILE
# =====================================================

files = sorted(DATA_DIR.glob("era5_*.csv"))

print("=" * 65)
print("VALIDASI DATASET ERA5")
print("=" * 65)

print("Jumlah file ditemukan:", len(files))

if len(files) != 27:
    raise ValueError(
        f"Seharusnya ada 27 file, ditemukan {len(files)}"
    )

results = []
total_rows = 0
all_passed = True

# =====================================================
# 3. VALIDASI SETIAP TAHUN
# =====================================================

for file in files:

    year = int(file.stem.split("_")[1])

    print("\n" + "=" * 65)
    print("MEMERIKSA TAHUN:", year)
    print("=" * 65)

    df = pd.read_csv(file)

    # Periksa kolom
    missing_columns = [
        col for col in EXPECTED_COLUMNS
        if col not in df.columns
    ]

    extra_columns = [
        col for col in df.columns
        if col not in EXPECTED_COLUMNS
    ]

    # Pastikan kolom timestamp valid
    if "timestamp" not in df.columns:
        raise ValueError(
            f"Kolom timestamp tidak ditemukan: {file.name}"
        )

    df["timestamp"] = pd.to_datetime(
        df["timestamp"],
        errors="coerce"
    )

    # Pemeriksaan identitas
    duplicate_count = 0
    if {"location_id", "timestamp"}.issubset(df.columns):
        duplicate_count = df.duplicated(
            ["location_id", "timestamp"]
        ).sum()

    # Pemeriksaan lokasi
    actual_locations = set(
        df["location_id"].dropna().unique()
    )

    missing_locations = (
        EXPECTED_LOCATIONS - actual_locations
    )

    unexpected_locations = (
        actual_locations - EXPECTED_LOCATIONS
    )

    # Pemeriksaan timestamp
    invalid_timestamp = df["timestamp"].isna().sum()

    wrong_year = (
        df["timestamp"].dt.year != year
    ).sum()

    # Pemeriksaan baris kosong
    available_weather = [
        col for col in WEATHER_COLUMNS
        if col in df.columns
    ]

    empty_weather_rows = (
        df[available_weather].isna().all(axis=1).sum()
    )

    # Missing values per variabel
    missing_values = df[
        available_weather
    ].isna().sum().sum()

    # Pemeriksaan koordinat
    invalid_coordinates = 0

    if {"latitude", "longitude"}.issubset(df.columns):
        invalid_coordinates = (
            df["latitude"].isna()
            | df["longitude"].isna()
        ).sum()

    # Evaluasi
    checks = {
        "Kolom wajib lengkap": len(missing_columns) == 0,
        "Jumlah lokasi 9": len(actual_locations) == 9,
        "Tidak ada duplikasi": duplicate_count == 0,
        "Timestamp valid": invalid_timestamp == 0,
        "Tahun timestamp sesuai": wrong_year == 0,
        "Tidak ada baris kosong": empty_weather_rows == 0,
        "Koordinat lengkap": invalid_coordinates == 0,
        "Lokasi sesuai": len(missing_locations) == 0
                          and len(unexpected_locations) == 0
    }

    file_passed = all(checks.values())

    if not file_passed:
        all_passed = False

    total_rows += len(df)

    # Tampilkan hasil
    print("Jumlah baris:", len(df))
    print("Jumlah kolom:", len(df.columns))
    print("Timestamp unik:", df["timestamp"].nunique())
    print("Jumlah lokasi:", len(actual_locations))
    print("Duplikasi:", duplicate_count)
    print("Timestamp tidak valid:", invalid_timestamp)
    print("Timestamp salah tahun:", wrong_year)
    print("Baris seluruh variabel kosong:", empty_weather_rows)
    print("Total missing values:", missing_values)

    print("\nHASIL PEMERIKSAAN:")

    for name, passed in checks.items():
        print(
            ("[OK] " if passed else "[GAGAL] ") + name
        )

    if missing_columns:
        print("Kolom hilang:", missing_columns)

    if extra_columns:
        print("Kolom tambahan:", extra_columns)

    if missing_locations:
        print("Lokasi tidak ditemukan:", missing_locations)

    if unexpected_locations:
        print("Lokasi tidak dikenal:", unexpected_locations)

    results.append({
        "tahun": year,
        "jumlah_baris": len(df),
        "jumlah_kolom": len(df.columns),
        "timestamp_unik": df["timestamp"].nunique(),
        "jumlah_lokasi": len(actual_locations),
        "duplikasi": duplicate_count,
        "timestamp_invalid": invalid_timestamp,
        "timestamp_salah_tahun": wrong_year,
        "baris_kosong": empty_weather_rows,
        "missing_values": missing_values,
        "status": "LULUS" if file_passed else "PERLU_PERBAIKAN"
    })

# =====================================================
# 4. SIMPAN LAPORAN
# =====================================================

report = pd.DataFrame(results)

report_path = (
    REPORT_DIR / "validation_all_years.csv"
)

report.to_csv(
    report_path,
    index=False,
    encoding="utf-8-sig"
)

# =====================================================
# 5. RINGKASAN AKHIR
# =====================================================

print("\n" + "=" * 65)
print("RINGKASAN VALIDASI SELURUH DATASET")
print("=" * 65)

print("Jumlah file:", len(files))
print("Total observasi:", f"{total_rows:,}")
print("Total duplikasi:", report["duplikasi"].sum())
print("Total timestamp tidak valid:",
      report["timestamp_invalid"].sum())
print("Total baris kosong:",
      report["baris_kosong"].sum())

print("\nSTATUS SETIAP TAHUN:")
print(report[["tahun", "jumlah_baris", "status"]].to_string(index=False))

if all_passed:
    print("\n[BERHASIL] SELURUH PEMERIKSAAN LOLOS!")
else:
    print("\n[PERHATIAN] ADA PEMERIKSAAN YANG BELUM LOLOS.")

print("\nLaporan disimpan di:")
print(report_path)
