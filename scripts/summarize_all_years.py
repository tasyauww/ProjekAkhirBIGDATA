
import pandas as pd
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent
INPUT = PROJECT_DIR / "02_INSPECTION" / "all_years_inventory.csv"
OUTPUT = PROJECT_DIR / "02_INSPECTION"

df = pd.read_csv(INPUT)

# Ringkasan setiap tahun
summary = df.groupby("tahun_file").agg(
    jumlah_group=("group", "nunique"),
    jumlah_variabel=("variabel", "count"),
    jumlah_jam=("time_count", "first"),
    total_missing=("missing", "sum"),
    rata_missing_persen=("missing_persen", "mean")
).reset_index()

# Menentukan status kelengkapan tahun
summary["status"] = summary.apply(
    lambda r: "Parsial" if r["tahun_file"] == 2026
    else "Tahun penuh", axis=1
)

# Menyimpan laporan
summary.to_csv(
    OUTPUT / "yearly_summary.csv",
    index=False,
    encoding="utf-8-sig"
)

# Ringkasan variabel
variables = df.groupby("variabel").agg(
    jumlah_tahun=("tahun_file", "nunique"),
    rata_missing_persen=("missing_persen", "mean")
).reset_index()

variables.to_csv(
    OUTPUT / "variable_summary.csv",
    index=False,
    encoding="utf-8-sig"
)

print("\nRINGKASAN TAHUN")
print(summary.to_string(index=False))

print("\nRINGKASAN VARIABEL")
print(variables.to_string(index=False))

print("\nLaporan berhasil disimpan:")
print(OUTPUT / "yearly_summary.csv")
print(OUTPUT / "variable_summary.csv")
