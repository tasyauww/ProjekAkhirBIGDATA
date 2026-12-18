
from cassandra.cluster import Cluster
from cassandra.query import SimpleStatement
import sys

print("=" * 65)
print("PENGUJIAN KONEKSI PYTHON - SCYLLADB ERA5")
print("=" * 65)

cluster = None
session = None

try:
    # 1. Koneksi ke ScyllaDB
    print("\n1. Menghubungkan ke ScyllaDB...")

    cluster = Cluster(
        contact_points=["127.0.0.1"],
        port=9042
    )

    session = cluster.connect()

    print("Koneksi ScyllaDB berhasil!")

    # 2. Memeriksa informasi server
    print("\n2. Memeriksa informasi server...")

    query_server = """
        SELECT cluster_name, release_version,
               data_center, host_id
        FROM system.local
    """

    server = session.execute(query_server).one()

    print("Cluster name   :", server.cluster_name)
    print("Release version:", server.release_version)
    print("Datacenter     :", server.data_center)
    print("Host ID        :", server.host_id)

    # 3. Memeriksa keyspace
    print("\n3. Memeriksa keyspace ERA5...")

    session.set_keyspace("era5_weather")

    print("Keyspace aktif : era5_weather")

    # 4. Memeriksa tabel
    print("\n4. Memeriksa tabel observasi...")

    query_table = """
        SELECT table_name
        FROM system_schema.tables
        WHERE keyspace_name = 'era5_weather'
    """

    tables = session.execute(query_table)

    for table in tables:
        print("Tabel ditemukan:", table.table_name)

    # 5. Memeriksa struktur tabel
    print("\n5. Memeriksa struktur tabel...")

    query_columns = """
        SELECT column_name, type, kind
        FROM system_schema.columns
        WHERE keyspace_name = 'era5_weather'
          AND table_name = 'weather_observations'
    """

    columns = session.execute(query_columns)

    for column in columns:
        print(
            f"{column.column_name:25} "
            f"{column.type:12} "
            f"{column.kind}"
        )

    print("\n" + "=" * 65)
    print("PENGUJIAN KONEKSI BERHASIL")
    print("=" * 65)

except Exception as e:
    print("\nPENGUJIAN GAGAL!")
    print("Jenis error:", type(e).__name__)
    print("Pesan      :", str(e))
    sys.exit(1)

finally:
    if session is not None:
        session.shutdown()

    if cluster is not None:
        cluster.shutdown()
