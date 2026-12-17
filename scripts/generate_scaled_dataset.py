
import sys
import gc
import time
import shutil
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from pathlib import Path

# =====================================================
# 1. KONFIGURASI
# =====================================================

BASE_DIR = Path(__file__).resolve().parent.parent

INPUT_DIR = BASE_DIR / "04_PARQUET"
OUTPUT_DIR = BASE_DIR / "07_BENCHMARK" / "simulated_data"
REPORT_DIR = BASE_DIR / "02_INSPECTION"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
REPORT_DIR.mkdir(parents=True, exist_ok=True)

EXPECTED_ROWS_1X = 2_113_533
VALID_SCALES = [1, 10, 25, 50, 100]

SOURCE_FILES = sorted(INPUT_DIR.glob("era5_*.parquet"))

# =====================================================
# 2. PILIH SKALA
# =====================================================

if len(sys.argv) != 2:
    raise ValueError(
        "Gunakan: python .\\scripts\\generate_scaled_dataset.py 1"
    )

SCALE = int(sys.argv[1])

if SCALE not in VALID_SCALES:
    raise ValueError(f"Skala tidak valid: {SCALE}")

print("=" * 65)
print("GENERATOR DATASET ERA5")
print("=" * 65)

print("Skala          :", f"{SCALE}x")
print("Jumlah sumber  :", len(SOURCE_FILES))
print("Folder output  :", OUTPUT_DIR)

if len(SOURCE_FILES) != 27:
    raise ValueError("Jumlah file sumber harus 27.")

# =====================================================
# 3. VALIDASI DATA SUMBER
# =====================================================

source_rows = 0
source_bytes = 0

for file in SOURCE_FILES:

    metadata = pq.ParquetFile(file).metadata

    source_rows += metadata.num_rows
    source_bytes += file.stat().st_size

    del metadata
    gc.collect()

if source_rows != EXPECTED_ROWS_1X:
    raise ValueError(
        f"Jumlah baris sumber salah: {source_rows:,}"
    )

target_rows = source_rows * SCALE

print("\nJumlah data induk :", f"{source_rows:,}")
print("Target observasi  :", f"{target_rows:,}")

# =====================================================
# 4. PERIKSA KAPASITAS DISK
# =====================================================

disk = shutil.disk_usage(BASE_DIR)

estimated_size = source_bytes * SCALE * 1.5

print("\nRuang kosong disk :",
      f"{disk.free / (1024**3):.2f} GB")

print("Estimasi output   :",
      f"{estimated_size / (1024**3):.2f} GB")

if estimated_size > disk.free:
    raise RuntimeError("Ruang penyimpanan tidak mencukupi.")

# =====================================================
# 5. KONFIGURASI FILE
# =====================================================

output_file = OUTPUT_DIR / f"era5_{SCALE}x.parquet"
temp_file = OUTPUT_DIR / f"era5_{SCALE}x.tmp"

if temp_file.exists():
    raise RuntimeError(
        f"File sementara masih ada: {temp_file}\n"
        "Pastikan tidak ada proses Python lain yang berjalan."
    )

if output_file.exists():
    raise RuntimeError(
        f"Output sudah ada: {output_file}\n"
        "Jangan menimpa hasil lama secara otomatis."
    )

writer = None
total_written = 0

# =====================================================
# 6. PROSES REPLIKASI
# =====================================================

try:

    for file_index, file in enumerate(
        SOURCE_FILES, start=1
    ):

        print(
            f"\n[{file_index}/27] Membaca {file.name}"
        )

        # Baca satu file saja agar hemat RAM
        table = pq.read_table(file)

        if "replica_id" in table.column_names:
            raise ValueError(
                "Kolom replica_id sudah ada pada sumber."
            )

        for replica_id in range(SCALE):

            replica_column = pa.array(
                [replica_id] * table.num_rows,
                type=pa.int16()
            )

            replica_table = table.append_column(
                "replica_id",
                replica_column
            )

            replica_table = (
                replica_table.replace_schema_metadata(None)
            )

            if writer is None:

                writer = pq.ParquetWriter(
                    temp_file,
                    replica_table.schema,
                    compression="snappy"
                )

            writer.write_table(
                replica_table,
                row_group_size=50000
            )

            total_written += replica_table.num_rows

            del replica_column
            del replica_table

        print(
            "Total baris:",
            f"{total_written:,}"
        )

        del table
        gc.collect()

    # =================================================
    # 7. TUTUP WRITER SEBELUM VALIDASI
    # =================================================

    if writer is not None:
        writer.close()
        writer = None

    gc.collect()

    print("\nWriter berhasil ditutup.")

    # =================================================
    # 8. VALIDASI FILE TEMPORER
    # =================================================

    print("Memvalidasi hasil...")

    with pq.ParquetFile(temp_file) as parquet_reader:

        actual_rows = (
            parquet_reader.metadata.num_rows
        )

        actual_columns = (
            parquet_reader.metadata.num_columns
        )

        column_names = (
            parquet_reader.schema_arrow.names
        )

        if actual_rows != target_rows:
            raise ValueError(
                f"Baris tidak sesuai: {actual_rows:,}"
            )

        if actual_columns != 19:
            raise ValueError(
                f"Jumlah kolom salah: {actual_columns}"
            )

        if "replica_id" not in column_names:
            raise ValueError(
                "replica_id tidak ditemukan."
            )

    gc.collect()

    # =================================================
    # 9. PINDAHKAN FILE
    # =================================================

    time.sleep(1)

    temp_file.rename(output_file)

    print("File berhasil dipindahkan.")

    # =================================================
    # 10. SIMPAN LAPORAN
    # =================================================

    output_size = output_file.stat().st_size

    result = {
        "skala": f"{SCALE}x",
        "jumlah_observasi": actual_rows,
        "jumlah_kolom": actual_columns,
        "ukuran_mb": round(
            output_size / (1024**2), 2
        ),
        "status": "BERHASIL"
    }

    report_file = (
        REPORT_DIR / "scaled_dataset_report.csv"
    )

    new_report = pd.DataFrame([result])

    if report_file.exists():

        old_report = pd.read_csv(report_file)

        old_report = old_report[
            old_report["skala"] != f"{SCALE}x"
        ]

        new_report = pd.concat(
            [old_report, new_report],
            ignore_index=True
        )

    new_report.to_csv(
        report_file,
        index=False,
        encoding="utf-8-sig"
    )

    # =================================================
    # 11. HASIL AKHIR
    # =================================================

    print("\n" + "=" * 65)
    print("SIMULASI BERHASIL")
    print("=" * 65)

    print("Skala            :", f"{SCALE}x")
    print("Jumlah observasi :", f"{actual_rows:,}")
    print("Jumlah kolom     :", actual_columns)

    print(
        "Ukuran file      :",
        f"{output_size / (1024**2):.2f} MB"
    )

    print("Status           : BERHASIL")
    print("Output           :", output_file)

    print("\nPROSES SELESAI!")

except Exception:

    if writer is not None:
        writer.close()
        writer = None

    gc.collect()

    print("\nPROSES GAGAL.")
    print(
        "File sementara dipertahankan jika masih ada "
        "agar dapat diperiksa."
    )

    raise
