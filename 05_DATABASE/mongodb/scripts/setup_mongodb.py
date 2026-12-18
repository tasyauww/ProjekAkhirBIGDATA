
from pathlib import Path
from collections import defaultdict
from datetime import datetime
import json
import math
import traceback

import pandas as pd
import pyarrow.parquet as pq

from pymongo import (
    MongoClient,
    GEOSPHERE,
    ASCENDING
)

# ============================================================
# 1. KONFIGURASI
# ============================================================

BASE_DIR = Path(__file__).resolve().parents[3]

PARQUET_FILE = (
    BASE_DIR
    / "07_BENCHMARK"
    / "simulated_data"
    / "era5_1x.parquet"
)

LOG_DIR = (
    BASE_DIR
    / "05_DATABASE"
    / "mongodb"
    / "logs"
)

LOG_DIR.mkdir(parents=True, exist_ok=True)

MONGO_URI = "mongodb://localhost:27017"
DATABASE_NAME = "era5_metadata"

BATCH_SIZE = 100_000
EXPECTED_GRID_COUNT = 9

VARIABLES = [
    "swh", "mwd", "mwp",
    "sst", "sp", "msl",
    "u10", "v10", "t2m",
    "d2m", "cape", "fg10",
    "tp_m", "tp_mm"
]

REQUIRED_COLUMNS = [
    "location_id",
    "timestamp",
    "latitude",
    "longitude"
] + VARIABLES

# ============================================================
# 2. FUNGSI BANTU
# ============================================================

def print_section(title):
    print("\n" + "=" * 65)
    print(title)
    print("=" * 65)


def write_log(message, log_lines):
    print(message)
    log_lines.append(str(message))


def validate_file():
    if not PARQUET_FILE.exists():
        raise FileNotFoundError(
            f"File Parquet tidak ditemukan:\n{PARQUET_FILE}"
        )

    print("File sumber ditemukan:", PARQUET_FILE)


def validate_columns(parquet):
    available = set(parquet.schema.names)
    missing = set(REQUIRED_COLUMNS) - available

    if missing:
        raise ValueError(
            f"Kolom wajib tidak ditemukan: {sorted(missing)}"
        )


def validate_coordinate(latitude, longitude, location_id):
    if pd.isna(latitude) or pd.isna(longitude):
        raise ValueError(
            f"Koordinat kosong pada {location_id}"
        )

    latitude = float(latitude)
    longitude = float(longitude)

    if not (-90 <= latitude <= 90):
        raise ValueError(
            f"Latitude tidak valid: {location_id}"
        )

    if not (-180 <= longitude <= 180):
        raise ValueError(
            f"Longitude tidak valid: {location_id}"
        )

    return latitude, longitude


def safe_percentage(valid, total):
    if total == 0:
        return 0.0

    return round(valid / total * 100, 4)


# ============================================================
# 3. MEMBACA DAN MEMVALIDASI DATASET
# ============================================================

def inspect_dataset(log_lines):

    print_section("PEMERIKSAAN DATASET PARQUET")

    parquet = pq.ParquetFile(PARQUET_FILE)

    validate_columns(parquet)

    expected_rows = parquet.metadata.num_rows

    write_log(
        f"Jumlah observasi: {expected_rows:,}",
        log_lines
    )

    write_log(
        f"Jumlah kolom: {parquet.metadata.num_columns}",
        log_lines
    )

    grid_info = {}

    grid_stats = defaultdict(
        lambda: {
            "total_observations": 0,
            "variables": {
                variable: {
                    "valid": 0,
                    "missing": 0
                }
                for variable in VARIABLES
            }
        }
    )

    total_rows = 0
    global_min = None
    global_max = None

    batch_number = 0

    print("\nMulai membaca Parquet secara bertahap...")

    for batch in parquet.iter_batches(
        batch_size=BATCH_SIZE,
        columns=REQUIRED_COLUMNS
    ):

        batch_number += 1

        df = batch.to_pandas()

        if df.empty:
            continue

        # Validasi identitas
        identity_columns = [
            "location_id",
            "timestamp",
            "latitude",
            "longitude"
        ]

        if df[identity_columns].isna().any().any():
            raise ValueError(
                f"Identitas kosong ditemukan pada batch {batch_number}"
            )

        df["location_id"] = df["location_id"].astype(str)

        df["timestamp"] = pd.to_datetime(
            df["timestamp"],
            errors="coerce"
        )

        if df["timestamp"].isna().any():
            raise ValueError(
                f"Timestamp tidak valid pada batch {batch_number}"
            )

        total_rows += len(df)

        batch_min = df["timestamp"].min().to_pydatetime()
        batch_max = df["timestamp"].max().to_pydatetime()

        if global_min is None or batch_min < global_min:
            global_min = batch_min

        if global_max is None or batch_max > global_max:
            global_max = batch_max

        # Memeriksa koordinat setiap lokasi
        for location_id, group in df.groupby(
            "location_id",
            sort=False
        ):

            first = group.iloc[0]

            latitude, longitude = validate_coordinate(
                first["latitude"],
                first["longitude"],
                location_id
            )

            # Pastikan koordinat dalam satu batch konsisten
            unique_coordinates = group[
                ["latitude", "longitude"]
            ].drop_duplicates()

            if len(unique_coordinates) != 1:
                raise ValueError(
                    f"Koordinat tidak konsisten dalam batch: {location_id}"
                )

            if location_id in grid_info:

                old_latitude = grid_info[location_id]["latitude"]
                old_longitude = grid_info[location_id]["longitude"]

                if (
                    not math.isclose(
                        old_latitude,
                        latitude,
                        abs_tol=1e-9
                    )
                    or not math.isclose(
                        old_longitude,
                        longitude,
                        abs_tol=1e-9
                    )
                ):
                    raise ValueError(
                        f"Koordinat berubah untuk {location_id}"
                    )

            else:
                grid_info[location_id] = {
                    "latitude": latitude,
                    "longitude": longitude
                }

            stats = grid_stats[location_id]

            stats["total_observations"] += len(group)

            # Menghitung nilai tersedia dan missing
            for variable in VARIABLES:

                valid = int(group[variable].notna().sum())
                missing = len(group) - valid

                stats["variables"][variable]["valid"] += valid
                stats["variables"][variable]["missing"] += missing

        write_log(
            f"Batch {batch_number}: "
            f"{total_rows:,}/{expected_rows:,} baris",
            log_lines
        )

    # Validasi akhir
    if total_rows != expected_rows:
        raise ValueError(
            f"Jumlah baris tidak sesuai: "
            f"{total_rows} != {expected_rows}"
        )

    if len(grid_info) != EXPECTED_GRID_COUNT:
        raise ValueError(
            f"Jumlah grid seharusnya {EXPECTED_GRID_COUNT}, "
            f"ditemukan {len(grid_info)}"
        )

    if total_rows == 0:
        raise ValueError("Dataset kosong.")

    return {
        "parquet": parquet,
        "total_rows": total_rows,
        "grid_info": grid_info,
        "grid_stats": grid_stats,
        "start_timestamp": global_min,
        "end_timestamp": global_max
    }


# ============================================================
# 4. MEMBANGUN DOKUMEN MONGODB
# ============================================================

def build_grid_documents(grid_info):

    documents = []

    for location_id, info in sorted(grid_info.items()):

        latitude = info["latitude"]
        longitude = info["longitude"]

        documents.append({
            "_id": location_id,
            "location_id": location_id,

            "latitude": latitude,
            "longitude": longitude,

            "location": {
                "type": "Point",
                "coordinates": [
                    longitude,
                    latitude
                ]
            },

            "region": "Surabaya",
            "source": "ERA5",
            "coordinate_reference_system": "EPSG:4326"
        })

    return documents


def build_availability_documents(grid_stats):

    documents = []

    for location_id, stats in sorted(grid_stats.items()):

        variable_details = {}

        for variable, counts in stats["variables"].items():

            valid = counts["valid"]
            missing = counts["missing"]
            total = valid + missing

            variable_details[variable] = {
                "valid_observations": valid,
                "missing_observations": missing,
                "availability_percentage": safe_percentage(
                    valid,
                    total
                )
            }

        documents.append({
            "_id": location_id,
            "location_id": location_id,

            "total_observations": stats[
                "total_observations"
            ],

            "variables": variable_details
        })

    return documents


def build_dataset_document(result):

    return {
        "_id": "ERA5_SURABAYA_2000_2026",

        "dataset_name": "ERA5 Single Levels",
        "provider": "Copernicus Climate Data Store",

        "source_format": "GRIB",
        "processed_format": "Parquet",

        "region": "Surabaya",
        "source_file_count": 27,

        "total_observations": result["total_rows"],
        "total_grid_points": len(result["grid_info"]),

        "total_columns": result["parquet"].metadata.num_columns,

        "weather_variables": VARIABLES,

        "start_timestamp": result["start_timestamp"],
        "end_timestamp": result["end_timestamp"],

        "storage_role": "Metadata and geospatial index",

        "storage_architecture": (
            "Dual-Storage MongoDB and ScyllaDB"
        ),

        "created_at": datetime.now()
    }


# ============================================================
# 5. MENYIMPAN KE MONGODB
# ============================================================

def save_documents(collection, documents):

    for document in documents:

        collection.replace_one(
            {"_id": document["_id"]},
            document,
            upsert=True
        )

    return len(documents)


def setup_mongodb(result, client, log_lines):

    print_section("MENYIMPAN DATA KE MONGODB")

    db = client[DATABASE_NAME]

    grid_collection = db["grid_locations"]
    dataset_collection = db["dataset_metadata"]
    availability_collection = db["variable_availability"]

    # Collection 1
    grid_documents = build_grid_documents(
        result["grid_info"]
    )

    grid_saved = save_documents(
        grid_collection,
        grid_documents
    )

    write_log(
        f"Grid locations tersimpan: {grid_saved}",
        log_lines
    )

    # Collection 2
    availability_documents = build_availability_documents(
        result["grid_stats"]
    )

    availability_saved = save_documents(
        availability_collection,
        availability_documents
    )

    write_log(
        f"Variable availability tersimpan: {availability_saved}",
        log_lines
    )

    # Collection 3
    dataset_document = build_dataset_document(result)

    dataset_collection.replace_one(
        {"_id": dataset_document["_id"]},
        dataset_document,
        upsert=True
    )

    write_log(
        "Dataset metadata tersimpan: 1",
        log_lines
    )

    # Indeks
    print("\nMembuat indeks MongoDB...")

    grid_collection.create_index(
        [("location", GEOSPHERE)],
        name="idx_location_2dsphere"
    )

    grid_collection.create_index(
        [("location_id", ASCENDING)],
        unique=True,
        name="idx_location_id"
    )

    availability_collection.create_index(
        [("location_id", ASCENDING)],
        unique=True,
        name="idx_availability_location"
    )

    dataset_collection.create_index(
        [("dataset_name", ASCENDING)],
        name="idx_dataset_name"
    )

    write_log(
        "Indeks MongoDB berhasil dibuat.",
        log_lines
    )

    return {
        "database": db,
        "grid": grid_collection,
        "dataset": dataset_collection,
        "availability": availability_collection
    }


# ============================================================
# 6. VALIDASI HASIL MONGODB
# ============================================================

def validate_mongodb(collections, result, log_lines):

    print_section("VALIDASI HASIL MONGODB")

    grid_collection = collections["grid"]
    dataset_collection = collections["dataset"]
    availability_collection = collections["availability"]

    grid_count = grid_collection.count_documents({})
    dataset_count = dataset_collection.count_documents({})
    availability_count = availability_collection.count_documents({})

    print("Database:", DATABASE_NAME)
    print("Grid locations:", grid_count)
    print("Dataset metadata:", dataset_count)
    print("Variable availability:", availability_count)

    # Validasi jumlah dokumen
    if grid_count != EXPECTED_GRID_COUNT:
        raise ValueError("Jumlah dokumen grid tidak sesuai.")

    if dataset_count != 1:
        raise ValueError("Jumlah dataset metadata tidak sesuai.")

    if availability_count != EXPECTED_GRID_COUNT:
        raise ValueError(
            "Jumlah dokumen availability tidak sesuai."
        )

    # Validasi GeoJSON
    print("\nPemeriksaan GeoJSON:")

    for doc in grid_collection.find().sort(
        "location_id",
        ASCENDING
    ):

        geometry = doc["location"]

        if geometry["type"] != "Point":
            raise ValueError(
                f"GeoJSON tidak valid: {doc['location_id']}"
            )

        if len(geometry["coordinates"]) != 2:
            raise ValueError(
                f"Koordinat GeoJSON tidak valid: {doc['location_id']}"
            )

        print(
            doc["location_id"],
            "|",
            geometry["coordinates"]
        )

    # Validasi indeks
    indexes = grid_collection.index_information()

    if "idx_location_2dsphere" not in indexes:
        raise ValueError("Indeks 2dsphere belum tersedia.")

    # Validasi total observasi
    metadata = dataset_collection.find_one(
        {"_id": "ERA5_SURABAYA_2000_2026"}
    )

    if metadata["total_observations"] != result["total_rows"]:
        raise ValueError(
            "Jumlah observasi pada metadata tidak sesuai."
        )

    write_log(
        "Seluruh validasi MongoDB berhasil.",
        log_lines
    )

    return {
        "grid_count": grid_count,
        "dataset_count": dataset_count,
        "availability_count": availability_count
    }


# ============================================================
# 7. PROGRAM UTAMA
# ============================================================

def main():

    log_lines = []

    client = None

    print_section(
        "IMPLEMENTASI MONGODB - ERA5 DUAL STORAGE"
    )

    try:

        validate_file()

        # Koneksi
        client = MongoClient(
            MONGO_URI,
            serverSelectionTimeoutMS=5000,
            connectTimeoutMS=5000
        )

        client.admin.command("ping")

        write_log(
            "Koneksi MongoDB berhasil.",
            log_lines
        )

        # Pemeriksaan dataset
        result = inspect_dataset(log_lines)

        # Penyimpanan MongoDB
        collections = setup_mongodb(
            result,
            client,
            log_lines
        )

        # Validasi
        validation = validate_mongodb(
            collections,
            result,
            log_lines
        )

        print_section("RINGKASAN HASIL")

        print("Status: BERHASIL")
        print("Database:", DATABASE_NAME)

        print(
            "Jumlah observasi sumber:",
            f"{result['total_rows']:,}"
        )

        print(
            "Jumlah grid:",
            len(result["grid_info"])
        )

        print("Grid documents:", validation["grid_count"])
        print("Dataset documents:", validation["dataset_count"])

        print(
            "Availability documents:",
            validation["availability_count"]
        )

        print(
            "Timestamp awal:",
            result["start_timestamp"]
        )

        print(
            "Timestamp akhir:",
            result["end_timestamp"]
        )

        print("\nMONGODB SETUP BERHASIL!")

        log_lines.append("STATUS: BERHASIL")

    except Exception as error:

        print_section("PROSES GAGAL")

        print("Jenis error:", type(error).__name__)
        print("Pesan:", error)

        traceback.print_exc()

        log_lines.append("STATUS: GAGAL")
        log_lines.append(str(error))

        raise

    finally:

        if client is not None:
            client.close()

        log_file = LOG_DIR / "mongodb_setup_report.txt"

        with open(
            log_file,
            "w",
            encoding="utf-8"
        ) as file:

            file.write(
                "\n".join(log_lines)
            )

        print("\nLaporan proses:", log_file)


if __name__ == "__main__":
    main()
