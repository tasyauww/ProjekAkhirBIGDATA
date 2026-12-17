
import cfgrib
import pandas as pd
import numpy as np
from pathlib import Path

# ==================================================
# 1. KONFIGURASI FOLDER
# ==================================================

PROJECT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = PROJECT_DIR / "01_RAW_GRIB"
OUTPUT_DIR = PROJECT_DIR / "02_INSPECTION"

OUTPUT_DIR.mkdir(exist_ok=True)

files = sorted(DATA_DIR.glob("*.grib"))

results = []
overlap_results = []

# Menyimpan timestamp setiap tahun dan group
yearly_times = {}

print("=" * 65)
print("VALIDASI TIME, STEP, DAN VALID_TIME ERA5")
print("=" * 65)
print("Jumlah file:", len(files))


# ==================================================
# 2. MEMERIKSA SELURUH FILE GRIB
# ==================================================

for file in files:

    year = int(file.stem)

    print("\n" + "=" * 65)
    print("MEMERIKSA TAHUN:", year)
    print("=" * 65)

    datasets = cfgrib.open_datasets(
        str(file),
        backend_kwargs={"indexpath": ""}
    )

    for group_no, ds in enumerate(datasets, start=1):

        print(f"\nGROUP {group_no}")
        print("Variabel:", list(ds.data_vars))

        # ------------------------------------------
        # GROUP 1 DAN 2
        # ------------------------------------------

        if group_no in [1, 2]:

            time_values = pd.DatetimeIndex(
                pd.to_datetime(ds["time"].values)
            )

            step_values = ds["step"].values

            expected = (
                time_values.to_numpy()
                + step_values
            )

            actual = pd.DatetimeIndex(
                pd.to_datetime(ds["valid_time"].values)
            )

            match = np.array_equal(
                expected,
                actual.to_numpy()
            )

            valid_times = actual

        # ------------------------------------------
        # GROUP 3
        # ------------------------------------------

        elif group_no == 3:

            time_values = pd.DatetimeIndex(
                pd.to_datetime(ds["time"].values)
            ).to_numpy()

            step_values = ds["step"].values

            # Menghitung time + step
            expected = (
                time_values[:, None]
                + step_values[None, :]
            )

            expected_flat = pd.DatetimeIndex(
                pd.to_datetime(expected.ravel())
            )

            actual = pd.DatetimeIndex(
                pd.to_datetime(
                    ds["valid_time"].values.ravel()
                )
            )

            match = np.array_equal(
                expected_flat.to_numpy(),
                actual.to_numpy()
            )

            valid_times = actual

        else:

            print("Group tidak dikenali.")
            continue

        # ------------------------------------------
        # VALIDASI TIMESTAMP
        # ------------------------------------------

        valid_times = valid_times[~valid_times.isna()]

        total_timestamp = len(valid_times)
        unique_timestamp = valid_times.nunique()
        duplicate_timestamp = valid_times.duplicated().sum()

        timestamp_in_year = valid_times[
            valid_times.year == year
        ]

        timestamp_out_year = valid_times[
            valid_times.year != year
        ]

        # ------------------------------------------
        # SIMPAN TIMESTAMP
        # ------------------------------------------

        yearly_times[(year, group_no)] = set(
            valid_times
        )

        # ------------------------------------------
        # HASIL VALIDASI WAKTU
        # ------------------------------------------

        results.append({
            "tahun": year,
            "group": group_no,
            "variabel": ",".join(ds.data_vars),
            "time_step_sesuai_valid_time": bool(match),
            "timestamp_awal": str(valid_times.min()),
            "timestamp_akhir": str(valid_times.max()),
            "total_timestamp": total_timestamp,
            "timestamp_unik": unique_timestamp,
            "duplikasi": int(duplicate_timestamp),
            "timestamp_dalam_tahun": len(timestamp_in_year),
            "timestamp_luar_tahun": len(timestamp_out_year)
        })

        print(
            "time + step = valid_time:",
            "SESUAI" if match else "TIDAK SESUAI"
        )

        print("Timestamp awal:", valid_times.min())
        print("Timestamp akhir:", valid_times.max())
        print("Total timestamp:", total_timestamp)
        print("Timestamp unik:", unique_timestamp)
        print("Duplikasi:", duplicate_timestamp)
        print("Dalam tahun:", len(timestamp_in_year))
        print("Luar tahun:", len(timestamp_out_year))

        # ------------------------------------------
        # PEMERIKSAAN MISSING GROUP 3
        # ------------------------------------------

        if group_no == 3:

            for var in ["tp", "fg10"]:

                if var not in ds.data_vars:
                    continue

                da = ds[var]

                valid_count = int(
                    da.notnull().sum().values
                )

                missing_count = int(
                    da.isnull().sum().values
                )

                results.append({
                    "tahun": year,
                    "group": group_no,
                    "variabel": var,
                    "time_step_sesuai_valid_time": None,
                    "timestamp_awal": None,
                    "timestamp_akhir": None,
                    "total_timestamp": da.size,
                    "timestamp_unik": None,
                    "duplikasi": None,
                    "timestamp_dalam_tahun": None,
                    "timestamp_luar_tahun": None,
                    "nilai_valid": valid_count,
                    "nilai_missing": missing_count
                })

                print(
                    f"{var}: valid={valid_count}, "
                    f"missing={missing_count}"
                )


# ==================================================
# 3. MEMERIKSA OVERLAP ANTAR FILE TAHUNAN
# ==================================================

print("\n" + "=" * 65)
print("PEMERIKSAAN TIMESTAMP ANTAR TAHUN")
print("=" * 65)

for group_no in [1, 2, 3]:

    for year in range(2000, 2026):

        current = yearly_times.get(
            (year, group_no), set()
        )

        next_year = yearly_times.get(
            (year + 1, group_no), set()
        )

        overlap = current.intersection(next_year)

        overlap_results.append({
            "group": group_no,
            "tahun_pertama": year,
            "tahun_kedua": year + 1,
            "jumlah_overlap": len(overlap),
            "timestamp_overlap": "; ".join(
                str(x) for x in sorted(overlap)
            )
        })

        if overlap:

            print(
                f"Group {group_no} | "
                f"{year}-{year + 1} | "
                f"Overlap: {len(overlap)}"
            )


# ==================================================
# 4. MENYIMPAN LAPORAN
# ==================================================

df_results = pd.DataFrame(results)

df_overlap = pd.DataFrame(overlap_results)

file_validation = (
    OUTPUT_DIR / "forecast_time_validation.csv"
)

file_overlap = (
    OUTPUT_DIR / "yearly_timestamp_overlap.csv"
)

df_results.to_csv(
    file_validation,
    index=False,
    encoding="utf-8-sig"
)

df_overlap.to_csv(
    file_overlap,
    index=False,
    encoding="utf-8-sig"
)


# ==================================================
# 5. RINGKASAN HASIL
# ==================================================

print("\n" + "=" * 65)
print("PEMERIKSAAN SELESAI")
print("=" * 65)

print("Jumlah file diperiksa:", len(files))

print(
    "Jumlah pemeriksaan group:",
    len(df_results)
)

print("\nLaporan berhasil disimpan:")

print(file_validation)
print(file_overlap)

print("\nSelesai!")
