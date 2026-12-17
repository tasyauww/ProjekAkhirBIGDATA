
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from pathlib import Path

# =========================================================
# 1. KONFIGURASI DIREKTORI
# =========================================================

BASE_DIR = Path(__file__).resolve().parent.parent

INPUT_DIR = BASE_DIR / "04_CLEANED"
OUTPUT_DIR = BASE_DIR / "04_PARQUET"
REPORT_DIR = BASE_DIR / "02_INSPECTION"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
REPORT_DIR.mkdir(parents=True, exist_ok=True)

EXPECTED_FILES = 27

EXPECTED_COLUMNS = [
    "location_id",
    "timestamp",
    "latitude",
    "longitude",
    "swh",
    "mwd",
    "mwp",
    "sst",
    "sp",
    "msl",
    "u10",
    "v10",
    "t2m",
    "d2m",
    "cape",
    "fg10",
    "tp_m",
    "tp_mm"
]

# =========================================================
# 2. PERSIAPAN
# =========================================================

files = sorted(INPUT_DIR.glob("era5_*.csv"))

print("=" * 70)
print("KONVERSI DATASET ERA5: CSV KE PARQUET")
print("=" * 70)

print("Folder sumber :", INPUT_DIR)
print("Folder output :", OUTPUT_DIR)
print("Versi Pandas  :", pd.__version__)
print("Versi PyArrow :", pa.__version__)
print("Jumlah file   :", len(files))

if not INPUT_DIR.exists():
    raise FileNotFoundError(
        f"Folder sumber tidak ditemukan: {INPUT_DIR}"
    )

if len(files) != EXPECTED_FILES:
    raise ValueError(
        f"Seharusnya ada {EXPECTED_FILES} file, "
        f"tetapi ditemukan {len(files)} file."
    )

# =========================================================
# 3. PROSES KONVERSI
# =========================================================

results = []

total_csv_bytes = 0
total_parquet_bytes = 0
total_rows = 0

for index, file in enumerate(files, start=1):

    year = file.stem.split("_")[1]

    print("\n" + "-" * 70)
    print(f"[{index}/{len(files)}] MEMPROSES TAHUN {year}")
    print("-" * 70)

    # -----------------------------------------------------
    # Baca CSV
    # -----------------------------------------------------

    df = pd.read_csv(
        file,
        parse_dates=["timestamp"]
    )

    original_rows = len(df)
    original_columns = list(df.columns)

    # -----------------------------------------------------
    # Validasi struktur kolom
    # -----------------------------------------------------

    missing_columns = [
        col for col in EXPECTED_COLUMNS
        if col not in original_columns
    ]

    extra_columns = [
        col for col in original_columns
        if col not in EXPECTED_COLUMNS
    ]

    if missing_columns or extra_columns:
        raise ValueError(
            f"Struktur kolom tidak sesuai pada {file.name}\n"
            f"Kolom hilang: {missing_columns}\n"
            f"Kolom tambahan: {extra_columns}"
        )

    # -----------------------------------------------------
    # Konversi ke Arrow Table
    # -----------------------------------------------------

    table = pa.Table.from_pandas(
        df,
        preserve_index=False
    )

    # -----------------------------------------------------
    # Simpan sebagai Parquet
    # -----------------------------------------------------

    output_file = OUTPUT_DIR / f"era5_{year}.parquet"

    pq.write_table(
        table,
        output_file,
        compression="snappy",
        row_group_size=50000
    )

    # -----------------------------------------------------
    # Validasi hasil Parquet
    # -----------------------------------------------------

    parquet_reader = pq.ParquetFile(output_file)

    parquet_rows = parquet_reader.metadata.num_rows
    parquet_columns = parquet_reader.metadata.num_columns

    parquet_size = output_file.stat().st_size
    csv_size = file.stat().st_size

    # Periksa jumlah baris
    if parquet_rows != original_rows:
        raise ValueError(
            f"Jumlah baris berubah pada tahun {year}!"
        )

    # Periksa jumlah kolom
    if parquet_columns != len(original_columns):
        raise ValueError(
            f"Jumlah kolom berubah pada tahun {year}!"
        )

    # Baca kembali Parquet untuk memeriksa kolom
    parquet_table = pq.read_table(output_file)

    if parquet_table.column_names != original_columns:
        raise ValueError(
            f"Nama atau urutan kolom berubah pada tahun {year}!"
        )

    # -----------------------------------------------------
    # Hitung ukuran
    # -----------------------------------------------------

    total_csv_bytes += csv_size
    total_parquet_bytes += parquet_size
    total_rows += parquet_rows

    compression_ratio = csv_size / parquet_size

    reduction = (
        (1 - parquet_size / csv_size) * 100
    )

    results.append({
        "tahun": int(year),
        "jumlah_baris": parquet_rows,
        "jumlah_kolom": parquet_columns,
        "ukuran_csv_mb": round(
            csv_size / (1024 ** 2), 3
        ),
        "ukuran_parquet_mb": round(
            parquet_size / (1024 ** 2), 3
        ),
        "rasio_ukuran": round(
            compression_ratio, 3
        ),
        "pengurangan_persen": round(
            reduction, 2
        ),
        "status": "BERHASIL"
    })

    # -----------------------------------------------------
    # Tampilkan hasil
    # -----------------------------------------------------

    print("File CSV       :", file.name)
    print("File Parquet   :", output_file.name)
    print("Jumlah baris   :", f"{parquet_rows:,}")
    print("Jumlah kolom   :", parquet_columns)

    print(
        f"Ukuran CSV     : "
        f"{csv_size / (1024 ** 2):.2f} MB"
    )

    print(
        f"Ukuran Parquet : "
        f"{parquet_size / (1024 ** 2):.2f} MB"
    )

    print(
        f"Rasio ukuran   : "
        f"{compression_ratio:.2f}x"
    )

    print(
        f"Pengurangan   : "
        f"{reduction:.2f}%"
    )

    print("Status         : BERHASIL")

# =========================================================
# 4. RINGKASAN SELURUH KONVERSI
# =========================================================

total_csv_mb = total_csv_bytes / (1024 ** 2)
total_parquet_mb = total_parquet_bytes / (1024 ** 2)

overall_ratio = (
    total_csv_bytes / total_parquet_bytes
)

overall_reduction = (
    (1 - total_parquet_bytes / total_csv_bytes)
    * 100
)

report = pd.DataFrame(results)

report_path = (
    REPORT_DIR / "parquet_conversion_report.csv"
)

report.to_csv(
    report_path,
    index=False,
    encoding="utf-8-sig"
)

# =========================================================
# 5. TAMPILKAN HASIL AKHIR
# =========================================================

print("\n" + "=" * 70)
print("RINGKASAN KONVERSI DATASET ERA5")
print("=" * 70)

print("Jumlah file berhasil :", len(results))
print("Total observasi      :", f"{total_rows:,}")
print("Total ukuran CSV     :", f"{total_csv_mb:.2f} MB")
print("Total ukuran Parquet :", f"{total_parquet_mb:.2f} MB")

print(
    f"Rasio ukuran         : {overall_ratio:.2f}x"
)

print(
    f"Pengurangan ukuran   : {overall_reduction:.2f}%"
)

print("\nLOKASI HASIL:")
print("Parquet :", OUTPUT_DIR)
print("Laporan :", report_path)

print("\n" + "=" * 70)
print("SELURUH PROSES KONVERSI SELESAI!")
print("=" * 70)
