
import cfgrib
import pandas as pd
from pathlib import Path

# ==========================================
# 1. LOKASI PROYEK
# ==========================================

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "01_RAW_GRIB"
OUTPUT_DIR = PROJECT_DIR / "02_INSPECTION"

OUTPUT_DIR.mkdir(exist_ok=True)

files = sorted(DATA_DIR.glob("*.grib"))

results = []

# ==========================================
# 2. MEMERIKSA SELURUH FILE
# ==========================================

for file in files:

    year = int(file.stem)

    print("\n" + "=" * 55)
    print("MEMERIKSA TAHUN:", year)
    print("=" * 55)

    datasets = cfgrib.open_datasets(
        str(file),
        backend_kwargs={"indexpath": ""}
    )

    for group_no, ds in enumerate(datasets, start=1):

        # Mengambil valid_time
        if "valid_time" in ds.coords:

            valid = pd.DatetimeIndex(
                pd.to_datetime(
                    ds["valid_time"].values.ravel()
                )
            )

        else:
            valid = pd.DatetimeIndex(
                pd.to_datetime(ds["time"].values.ravel())
            )

        # Menghapus NaT jika ada
        valid = valid[~valid.isna()]

        # Menghitung waktu unik
        unique_count = valid.nunique()
        duplicate_count = valid.duplicated().sum()

        # Memeriksa waktu dalam tahun file
        year_mask = valid.year == year

        valid_in_year = valid[year_mask]
        valid_out_year = valid[~year_mask]

        # Rentang waktu
        start_time = valid.min()
        end_time = valid.max()

        print(f"\nGROUP {group_no}")
        print("Variabel:", list(ds.data_vars))
        print("Dimensi:", dict(ds.sizes))
        print("Waktu awal:", start_time)
        print("Waktu akhir:", end_time)
        print("Total timestamp:", len(valid))
        print("Timestamp unik:", unique_count)
        print("Duplikasi:", duplicate_count)
        print("Timestamp dalam tahun:", len(valid_in_year))
        print("Timestamp luar tahun:", len(valid_out_year))

        results.append({
            "tahun_file": year,
            "group": group_no,
            "variabel": ",".join(ds.data_vars),
            "timestamp_awal": str(start_time),
            "timestamp_akhir": str(end_time),
            "total_timestamp": len(valid),
            "timestamp_unik": unique_count,
            "duplikasi": duplicate_count,
            "timestamp_dalam_tahun": len(valid_in_year),
            "timestamp_luar_tahun": len(valid_out_year)
        })

# ==========================================
# 3. MENYIMPAN HASIL
# ==========================================

df = pd.DataFrame(results)

output = OUTPUT_DIR / "timestamp_validation.csv"

df.to_csv(
    output,
    index=False,
    encoding="utf-8-sig"
)

print("\n" + "=" * 55)
print("PEMERIKSAAN TIMESTAMP SELESAI")
print("Jumlah laporan:", len(df))
print("File:", output)
print("=" * 55)
