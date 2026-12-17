
from pathlib import Path
import pandas as pd
import hashlib

# ==========================================
# 1. MENENTUKAN LOKASI PROYEK
# ==========================================

PROJECT_DIR = Path(__file__).resolve().parent.parent

DATA_DIR = PROJECT_DIR / "01_RAW_GRIB"
OUTPUT_DIR = PROJECT_DIR / "02_INSPECTION"

OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

print("LOKASI PROYEK:", PROJECT_DIR)
print("FOLDER DATA:", DATA_DIR)

# ==========================================
# 2. MENCARI FILE GRIB
# ==========================================

valid_extensions = {".grib", ".grb", ".grib2", ".grb2"}

files = sorted(
    file for file in DATA_DIR.iterdir()
    if file.is_file() and file.suffix.lower() in valid_extensions
)

print("\nJumlah file ditemukan:", len(files))

# ==========================================
# 3. MEMERIKSA SETIAP FILE
# ==========================================

results = []

for index, file in enumerate(files, start=1):

    size_bytes = file.stat().st_size

    # Menghitung SHA-256
    sha256 = hashlib.sha256()

    with open(file, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            sha256.update(chunk)

    results.append({
        "nomor": index,
        "nama_file": file.name,
        "format": file.suffix,
        "ukuran_bytes": size_bytes,
        "ukuran_MB": round(size_bytes / (1024 ** 2), 2),
        "ukuran_GB": round(size_bytes / (1024 ** 3), 4),
        "sha256": sha256.hexdigest(),
        "status": "Kosong" if size_bytes == 0 else "Tersedia"
    })

    print(f"[{index}/{len(files)}] {file.name} selesai diperiksa")

# ==========================================
# 4. MEMBUAT LAPORAN INVENTARISASI
# ==========================================

columns = [
    "nomor",
    "nama_file",
    "format",
    "ukuran_bytes",
    "ukuran_MB",
    "ukuran_GB",
    "sha256",
    "status"
]

df = pd.DataFrame(results, columns=columns)

# ==========================================
# 5. MENGHITUNG RINGKASAN
# ==========================================

total_bytes = df["ukuran_bytes"].sum()

print("\n========== HASIL INVENTARISASI ==========")

print("Jumlah file       :", len(df))
print("Total ukuran (MB) :", round(total_bytes / (1024 ** 2), 2))
print("Total ukuran (GB) :", round(total_bytes / (1024 ** 3), 4))

if not df.empty:
    print("File kosong       :", (df["status"] == "Kosong").sum())
    print("File duplikat     :", df["sha256"].duplicated().sum())

# ==========================================
# 6. MENYIMPAN HASIL
# ==========================================

output_file = OUTPUT_DIR / "inventory_grib.csv"

df.to_csv(
    output_file,
    index=False,
    encoding="utf-8-sig"
)

print("\nLaporan berhasil disimpan!")
print("Lokasi:", output_file)

print("=========================================")
