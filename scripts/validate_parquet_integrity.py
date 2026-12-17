
import pandas as pd
import pyarrow.parquet as pq

from pathlib import Path
from pandas.testing import assert_frame_equal

# =====================================================
# 1. KONFIGURASI
# =====================================================

BASE_DIR = Path(__file__).resolve().parent.parent

CSV_DIR = BASE_DIR / "04_CLEANED"
PARQUET_DIR = BASE_DIR / "04_PARQUET"
REPORT_DIR = BASE_DIR / "02_INSPECTION"

REPORT_DIR.mkdir(parents=True, exist_ok=True)

EXPECTED_FILES = 27

csv_files = sorted(CSV_DIR.glob("era5_*.csv"))

results = []

print("=" * 70)
print("VALIDASI INTEGRITAS CSV DAN PARQUET")
print("=" * 70)

print("Folder CSV     :", CSV_DIR)
print("Folder Parquet :", PARQUET_DIR)
print("Jumlah CSV     :", len(csv_files))

if len(csv_files) != EXPECTED_FILES:
    raise ValueError("Jumlah CSV tidak sesuai!")

# =====================================================
# 2. PEMERIKSAAN SETIAP FILE
# =====================================================

for index, csv_file in enumerate(csv_files, start=1):

    year = csv_file.stem.split("_")[1]

    parquet_file = (
        PARQUET_DIR / f"era5_{year}.parquet"
    )

    print("\n" + "-" * 70)
    print(f"[{index}/{EXPECTED_FILES}] TAHUN {year}")
    print("-" * 70)

    try:

        # Pastikan file Parquet tersedia
        if not parquet_file.exists():
            raise FileNotFoundError(
                f"File Parquet tidak ditemukan: {parquet_file}"
            )

        # Baca kedua format
        df_csv = pd.read_csv(
            csv_file,
            parse_dates=["timestamp"]
        )

        df_parquet = pd.read_parquet(
            parquet_file,
            engine="pyarrow"
        )

        df_csv["timestamp"] = df_csv["timestamp"].astype("datetime64[us]")
        df_parquet["timestamp"] = df_parquet["timestamp"].astype("datetime64[us]")

        # Pemeriksaan jumlah baris
        row_match = (
            len(df_csv) == len(df_parquet)
        )

        # Pemeriksaan jumlah kolom
        column_match = (
            len(df_csv.columns) == len(df_parquet.columns)
        )

        # Pemeriksaan nama dan urutan kolom
        column_name_match = (
            df_csv.columns.tolist()
            == df_parquet.columns.tolist()
        )

        # Pemeriksaan missing values
        missing_match = (
            df_csv.isna().sum().equals(
                df_parquet.isna().sum()
            )
        )

        # Pemeriksaan tipe data
        dtype_match = (
            df_csv.dtypes.astype(str).equals(
                df_parquet.dtypes.astype(str)
            )
        )

        # Pemeriksaan seluruh nilai
        try:

            assert_frame_equal(
                df_csv,
                df_parquet,
                check_dtype=True,
                check_exact=True,
                check_like=False
            )

            value_match = True

        except AssertionError as error:

            value_match = False

            print("PERBEDAAN DATA:")
            print(str(error)[:1000])

        # Status akhir
        checks = [
            row_match,
            column_match,
            column_name_match,
            missing_match,
            dtype_match,
            value_match
        ]

        passed = all(checks)

        status = (
            "LULUS" if passed
            else "PERLU_DIPERIKSA"
        )

        # Simpan hasil
        results.append({
            "tahun": int(year),
            "baris_csv": len(df_csv),
            "baris_parquet": len(df_parquet),
            "kolom_csv": len(df_csv.columns),
            "kolom_parquet": len(df_parquet.columns),
            "jumlah_missing_csv": int(
                df_csv.isna().sum().sum()
            ),
            "jumlah_missing_parquet": int(
                df_parquet.isna().sum().sum()
            ),
            "struktur_sesuai": column_name_match,
            "tipe_data_sesuai": dtype_match,
            "missing_sesuai": missing_match,
            "nilai_sesuai": value_match,
            "status": status
        })

        print("Baris CSV          :", len(df_csv))
        print("Baris Parquet      :", len(df_parquet))
        print("Kolom              :", len(df_csv.columns))

        print(
            "Struktur sesuai    :",
            column_name_match
        )

        print(
            "Tipe data sesuai   :",
            dtype_match
        )

        print(
            "Missing values     :",
            missing_match
        )

        print(
            "Seluruh nilai sama :",
            value_match
        )

        print("STATUS             :", status)

    except Exception as error:

        print("ERROR:", error)

        results.append({
            "tahun": int(year),
            "baris_csv": None,
            "baris_parquet": None,
            "kolom_csv": None,
            "kolom_parquet": None,
            "jumlah_missing_csv": None,
            "jumlah_missing_parquet": None,
            "struktur_sesuai": False,
            "tipe_data_sesuai": False,
            "missing_sesuai": False,
            "nilai_sesuai": False,
            "status": "GAGAL"
        })

# =====================================================
# 3. SIMPAN LAPORAN
# =====================================================

report = pd.DataFrame(results)

report_path = (
    REPORT_DIR / "parquet_integrity_report.csv"
)

report.to_csv(
    report_path,
    index=False,
    encoding="utf-8-sig"
)

# =====================================================
# 4. RINGKASAN AKHIR
# =====================================================

passed_count = (
    report["status"] == "LULUS"
).sum()

failed_count = len(report) - passed_count

total_csv_rows = report["baris_csv"].sum()
total_parquet_rows = report["baris_parquet"].sum()

print("\n" + "=" * 70)
print("RINGKASAN VALIDASI INTEGRITAS")
print("=" * 70)

print("Jumlah file       :", len(report))
print("File LULUS        :", passed_count)
print("File bermasalah   :", failed_count)

print("Total baris CSV   :", f"{total_csv_rows:,}")
print("Total baris Parquet:", f"{total_parquet_rows:,}")

print("\nHASIL PER TAHUN:")
print(
    report[["tahun", "status"]].to_string(
        index=False
    )
)

print("\nLaporan tersimpan:")
print(report_path)

if passed_count == EXPECTED_FILES:
    print("\nSELURUH FILE PARQUET VALID!")
else:
    print("\nADA FILE YANG PERLU DIPERIKSA!")

print("=" * 70)
