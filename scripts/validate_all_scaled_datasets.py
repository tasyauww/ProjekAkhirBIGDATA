
import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from pathlib import Path

# =====================================================
# 1. KONFIGURASI
# =====================================================

BASE_DIR = Path(__file__).resolve().parent.parent

DATA_DIR = BASE_DIR / "07_BENCHMARK" / "simulated_data"
REPORT_DIR = BASE_DIR / "02_INSPECTION"

REPORT_DIR.mkdir(parents=True, exist_ok=True)

BASE_ROWS = 2_113_533
SCALES = [1, 10, 25, 50, 100]

results = []

print("=" * 70)
print("VALIDASI SELURUH DATASET SIMULASI ERA5")
print("=" * 70)

# =====================================================
# 2. VALIDASI SETIAP SKALA
# =====================================================

for scale in SCALES:

    print("\n" + "-" * 70)
    print(f"MEMERIKSA DATASET {scale}x")
    print("-" * 70)

    file = DATA_DIR / f"era5_{scale}x.parquet"

    if not file.exists():
        raise FileNotFoundError(
            f"File tidak ditemukan: {file}"
        )

    reader = pq.ParquetFile(file)

    expected_rows = BASE_ROWS * scale
    expected_columns = 19
    expected_row_groups = 54 * scale

    actual_rows = reader.metadata.num_rows
    actual_columns = reader.metadata.num_columns
    actual_row_groups = reader.metadata.num_row_groups

    # -------------------------------------------------
    # Pemeriksaan metadata
    # -------------------------------------------------

    if actual_rows != expected_rows:
        raise ValueError(
            f"Jumlah baris tidak sesuai pada {scale}x"
        )

    if actual_columns != expected_columns:
        raise ValueError(
            f"Jumlah kolom tidak sesuai pada {scale}x"
        )

    if actual_row_groups != expected_row_groups:
        raise ValueError(
            f"Row group tidak sesuai pada {scale}x"
        )

    if "replica_id" not in reader.schema_arrow.names:
        raise ValueError(
            f"replica_id tidak ditemukan pada {scale}x"
        )

    # -------------------------------------------------
    # Hitung distribusi replica_id
    # Menggunakan pembacaan bertahap agar hemat RAM
    # -------------------------------------------------

    replica_counts = np.zeros(
        scale,
        dtype=np.int64
    )

    total_scanned = 0

    for batch in reader.iter_batches(
        batch_size=250_000,
        columns=["replica_id"]
    ):

        values = batch.column(0).to_numpy(
            zero_copy_only=False
        )

        if np.any(values < 0) or np.any(values >= scale):
            raise ValueError(
                f"Replica ID tidak valid pada {scale}x"
            )

        replica_counts += np.bincount(
            values.astype(np.int64),
            minlength=scale
        )

        total_scanned += len(values)

    # -------------------------------------------------
    # Pemeriksaan distribusi
    # -------------------------------------------------

    if total_scanned != expected_rows:
        raise ValueError(
            f"Jumlah hasil scan tidak sesuai pada {scale}x"
        )

    if not np.all(replica_counts == BASE_ROWS):
        raise ValueError(
            f"Distribusi replica tidak sesuai pada {scale}x"
        )

    file_size = file.stat().st_size

    results.append({
        "skala": f"{scale}x",
        "jumlah_baris": actual_rows,
        "jumlah_kolom": actual_columns,
        "row_group": actual_row_groups,
        "jumlah_replica": scale,
        "baris_per_replica": BASE_ROWS,
        "ukuran_mb": round(
            file_size / (1024 ** 2), 2
        ),
        "status": "LULUS"
    })

    print("Jumlah baris     :", f"{actual_rows:,}")
    print("Jumlah kolom     :", actual_columns)
    print("Row group        :", actual_row_groups)
    print("Jumlah replica   :", scale)
    print("Baris per replica:", f"{BASE_ROWS:,}")
    print("Ukuran file      :", f"{file_size / (1024**2):.2f} MB")
    print("Status           : LULUS")

    del reader

# =====================================================
# 3. SIMPAN LAPORAN
# =====================================================

report = pd.DataFrame(results)

report_path = (
    REPORT_DIR / "all_scaled_validation_report.csv"
)

report.to_csv(
    report_path,
    index=False,
    encoding="utf-8-sig"
)

# =====================================================
# 4. RINGKASAN AKHIR
# =====================================================

print("\n" + "=" * 70)
print("RINGKASAN VALIDASI SELURUH SKALA")
print("=" * 70)

print(report.to_string(index=False))

print("\nTotal file diperiksa:", len(report))
print("File lulus:", (report["status"] == "LULUS").sum())

print("\nLaporan tersimpan:")
print(report_path)

print("\nSELURUH VALIDASI SELESAI!")
print("=" * 70)
