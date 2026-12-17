
import cfgrib
import pandas as pd
import numpy as np
from pathlib import Path

# ==========================================
# 1. KONFIGURASI
# ==========================================

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "01_RAW_GRIB"
OUTPUT_DIR = PROJECT_DIR / "02_INSPECTION"

OUTPUT_DIR.mkdir(exist_ok=True)

YEARS = [2000, 2001, 2026]

sample_results = []
metadata_results = []

# ==========================================
# 2. PEMERIKSAAN FILE
# ==========================================

for year in YEARS:

    file = DATA_DIR / f"{year}.grib"

    print("\n" + "=" * 70)
    print("TAHUN:", year)
    print("=" * 70)

    datasets = cfgrib.open_datasets(
        str(file),
        backend_kwargs={"indexpath": ""}
    )

    # Cari group yang memiliki tp
    ds = next(
        (group for group in datasets
         if "tp" in group.data_vars),
        None
    )

    if ds is None:
        print("Variabel tp tidak ditemukan!")
        continue

    # ======================================
    # 3. INFORMASI DATASET
    # ======================================

    print("\nDIMENSI:")
    print(dict(ds.sizes))

    print("\nKOORDINAT:")
    print(list(ds.coords))

    print("\nATRIBUT DATASET:")
    for key, value in ds.attrs.items():
        print(key, ":", value)

    # ======================================
    # 4. METADATA TP DAN FG10
    # ======================================

    for var in ["tp", "fg10"]:

        if var not in ds.data_vars:
            continue

        da = ds[var]

        print("\n" + "-" * 50)
        print("VARIABEL:", var)
        print("-" * 50)

        print("Dimensi:", da.dims)
        print("Satuan:", da.attrs.get("units"))
        print("Deskripsi:", da.attrs.get("long_name"))

        print("Atribut variabel:")
        for key, value in da.attrs.items():
            print(key, ":", value)

        metadata_results.append({
            "tahun": year,
            "variabel": var,
            "dimensi": str(da.dims),
            "satuan": da.attrs.get("units"),
            "deskripsi": da.attrs.get("long_name"),
            "atribut": str(da.attrs)
        })

    # ======================================
    # 5. MEMILIH WAKTU SAMPEL
    # ======================================

    time_values = pd.to_datetime(
        ds["time"].values
    )

    total_times = len(time_values)

    sample_indices = sorted(set([
        0,
        1,
        total_times // 2,
        total_times - 2,
        total_times - 1
    ]))

    step_values = ds["step"].values

    valid_times = ds["valid_time"].values

    latitudes = ds["latitude"].values
    longitudes = ds["longitude"].values

    tp_values = ds["tp"].values
    fg_values = ds["fg10"].values

    # ======================================
    # 6. MENGAMBIL NILAI SAMPEL
    # ======================================

    print("\nCONTOH NILAI TP DAN FG10:")

    for ti in sample_indices:

        reference_time = time_values[ti]

        print("\nREFERENCE TIME:", reference_time)

        for si, step in enumerate(step_values):

            step_hours = (
                pd.Timedelta(step).total_seconds() / 3600
            )

            valid_time = pd.Timestamp(
                valid_times[ti, si]
            )

            print(
                "\nStep:", step_hours,
                "| Valid time:", valid_time
            )

            for lati, lat in enumerate(latitudes):

                for loni, lon in enumerate(longitudes):

                    tp = tp_values[
                        ti, si, lati, loni
                    ]

                    fg = fg_values[
                        ti, si, lati, loni
                    ]

                    sample_results.append({
                        "tahun_file": year,
                        "reference_time": reference_time,
                        "step_hours": step_hours,
                        "valid_time": valid_time,
                        "latitude": lat,
                        "longitude": lon,
                        "tp_m": tp,
                        "fg10_ms": fg
                    })

                    if lati == 0 and loni == 0:
                        print(
                            f"Grid ({lat}, {lon}) | "
                            f"tp={tp} m | fg10={fg} m/s"
                        )

# ==========================================
# 7. MENYIMPAN LAPORAN
# ==========================================

sample_df = pd.DataFrame(sample_results)
metadata_df = pd.DataFrame(metadata_results)

sample_file = (
    OUTPUT_DIR / "tp_accumulation_samples.csv"
)

metadata_file = (
    OUTPUT_DIR / "tp_fg10_metadata.csv"
)

sample_df.to_csv(
    sample_file,
    index=False,
    encoding="utf-8-sig"
)

metadata_df.to_csv(
    metadata_file,
    index=False,
    encoding="utf-8-sig"
)

print("\n" + "=" * 70)
print("PEMERIKSAAN TP DAN FG10 SELESAI")
print("=" * 70)

print("Jumlah data sampel:", len(sample_df))
print("Laporan sampel:", sample_file)
print("Laporan metadata:", metadata_file)
