from __future__ import annotations

import html
import json
import os
from datetime import datetime, time, timedelta
from pathlib import Path

import altair as alt
import pandas as pd
import pydeck as pdk
import streamlit as st
from cassandra.cluster import Cluster
from pymongo import MongoClient
from shapely.geometry import Point, box, mapping, shape


MONGO_URI = os.environ.get("ERA5_MONGO_URI", "mongodb://localhost:27017/")
SCYLLA_HOST = os.environ.get("ERA5_SCYLLA_HOST", "127.0.0.1")
SCYLLA_PORT = int(os.environ.get("ERA5_SCYLLA_PORT", "9042"))
DATABASE_NAME = "era5_metadata"
KEYSPACE = "era5_weather"
WEATHER_TABLE = "weather_observations_1x"
GRID_STEP_DEGREES = 0.25
CITY_BOUNDARY_PATH = (
    Path(__file__).parent / "data" / "surabaya_boundary_osm.geojson"
)

VARIABLES = {
    "fg10": "Gust maksimum (m/s)",
    "u10": "Angin timur-barat (m/s)",
    "v10": "Angin utara-selatan (m/s)",
    "t2m": "Suhu 2 m (K)",
    "d2m": "Titik embun (K)",
    "sst": "Suhu permukaan laut (K)",
    "tp_mm": "Curah hujan per jam (mm)",
    "tp_m": "Curah hujan per jam (m)",
    "sp": "Tekanan permukaan (Pa)",
    "msl": "Tekanan permukaan laut (Pa)",
    "swh": "Tinggi gelombang signifikan (m)",
    "mwd": "Arah gelombang rata-rata (derajat)",
    "mwp": "Periode gelombang rata-rata (s)",
    "cape": "CAPE (satuan sumber)",
}

MAP_MODES = {
    "Semua 9 grid di sekitar Surabaya": "all",
    "GRID_005 saja": "grid005",
    "Area Kota Surabaya": "city",
}


@st.cache_resource
def get_clients():
    mongo_client = MongoClient(
        MONGO_URI,
        serverSelectionTimeoutMS=5000,
    )
    mongo_client.admin.command("ping")

    cluster = Cluster(
        contact_points=[SCYLLA_HOST],
        port=SCYLLA_PORT,
    )
    session = cluster.connect(KEYSPACE)
    return mongo_client, cluster, session


def get_dataset_metadata(mongo_client) -> dict:
    metadata = mongo_client[DATABASE_NAME]["dataset_metadata"].find_one(
        {"_id": "ERA5_SURABAYA_2000_2026"}
    )
    if metadata is None:
        raise RuntimeError(
            "ERA5 dataset metadata is missing from MongoDB "
            "era5_metadata.dataset_metadata"
        )
    if not metadata.get("start_timestamp") or not metadata.get("end_timestamp"):
        raise ValueError("Dataset metadata has no available time range")
    return metadata


def get_grid_documents(mongo_client) -> list[dict]:
    documents = list(
        mongo_client[DATABASE_NAME]["grid_locations"]
        .find(
            {},
            {
                "_id": 1,
                "location_id": 1,
                "latitude": 1,
                "longitude": 1,
                "region": 1,
            },
        )
        .sort("_id", 1)
    )
    if not documents:
        raise RuntimeError(
            "No grid metadata found in MongoDB era5_metadata.grid_locations"
        )
    return documents


def month_ranges(start: datetime, end_exclusive: datetime):
    month_start = datetime(start.year, start.month, 1)
    while month_start < end_exclusive:
        if month_start.month == 12:
            next_month = datetime(month_start.year + 1, 1, 1)
        else:
            next_month = datetime(
                month_start.year,
                month_start.month + 1,
                1,
            )
        yield (
            month_start.strftime("%Y-%m"),
            max(start, month_start),
            min(end_exclusive, next_month),
        )
        month_start = next_month


@st.cache_data(show_spinner=False)
def load_city_boundary() -> dict:
    if not CITY_BOUNDARY_PATH.is_file():
        raise FileNotFoundError(
            f"Surabaya boundary file is missing: {CITY_BOUNDARY_PATH}"
        )
    with CITY_BOUNDARY_PATH.open(encoding="utf-8") as boundary_file:
        boundary_data = json.load(boundary_file)
    features = boundary_data.get("features", [])
    if len(features) != 1:
        raise ValueError("Expected one Surabaya boundary feature in GeoJSON")
    feature = features[0]
    properties = feature.get("properties", {})
    if properties.get("osm_id") != 8225862:
        raise ValueError("Unexpected OpenStreetMap boundary relation")
    boundary_geometry = shape(feature["geometry"])
    if boundary_geometry.is_empty or not boundary_geometry.is_valid:
        raise ValueError("Surabaya boundary geometry is empty or invalid")
    return {
        "feature": feature,
        "geometry": feature["geometry"],
        "license": boundary_data.get("licence", ""),
    }


def grid_cell(latitude: float, longitude: float):
    half_step = GRID_STEP_DEGREES / 2
    return box(
        longitude - half_step,
        latitude - half_step,
        longitude + half_step,
        latitude + half_step,
    )


def classify_grids(
    grids: list[dict],
    city_geometry,
) -> pd.DataFrame:
    classifications = []
    for grid in grids:
        latitude = float(grid["latitude"])
        longitude = float(grid["longitude"])
        cell = grid_cell(latitude, longitude)
        overlap = cell.intersection(city_geometry)
        overlap_percent = overlap.area / cell.area * 100
        center_inside = city_geometry.covers(Point(longitude, latitude))
        if center_inside:
            status = "Titik pusat di dalam"
        elif not overlap.is_empty:
            status = "Sel beririsan sebagian"
        else:
            status = "Di luar batas"
        classifications.append(
            {
                "Grid": grid["location_id"],
                "Lintang": latitude,
                "Bujur": longitude,
                "Klasifikasi": status,
                "Perkiraan irisan sel (%)": overlap_percent,
            }
        )
    return pd.DataFrame(classifications).sort_values("Grid")


def summarize_weather_frame(frame: pd.DataFrame, variable: str) -> dict:
    values = frame[variable].dropna()
    if values.empty:
        return {"valid_count": 0, "map_value": None}
    if variable in {"tp_mm", "tp_m"}:
        map_value = float(values.sum())
    elif variable == "fg10":
        map_value = float(values.max())
    else:
        map_value = float(values.mean())
    return {"valid_count": int(values.size), "map_value": map_value}


@st.cache_data(
    ttl=300,
    show_spinner="Menghitung ringkasan grid dari ScyllaDB...",
)
def load_map_summaries(
    location_ids: tuple[str, ...],
    start_iso: str,
    end_exclusive_iso: str,
    variable: str,
) -> pd.DataFrame:
    if variable not in VARIABLES:
        raise ValueError(f"Unsupported weather variable: {variable}")
    if not location_ids:
        return pd.DataFrame(
            columns=["location_id", "valid_count", "map_value"]
        )

    start = datetime.fromisoformat(start_iso)
    end_exclusive = datetime.fromisoformat(end_exclusive_iso)
    mongo_client, _, session = get_clients()
    locations = list(
        mongo_client[DATABASE_NAME]["grid_locations"].find(
            {"location_id": {"$in": list(location_ids)}},
            {"_id": 1, "location_id": 1},
        )
    )
    location_by_id = {
        document["location_id"]: document for document in locations
    }
    missing_locations = set(location_ids) - set(location_by_id)
    if missing_locations:
        raise ValueError(
            f"Grid metadata missing for: {', '.join(sorted(missing_locations))}"
        )

    prepared = session.prepare(
        f"""
        SELECT replica_id, {variable}
        FROM {WEATHER_TABLE}
        WHERE location_id = ?
          AND observation_month = ?
          AND timestamp >= ?
          AND timestamp < ?
        """
    )
    prepared.fetch_size = 5000

    summaries = []
    for location_id in location_ids:
        value_count = 0
        value_sum = 0.0
        value_max = None
        for month, month_start, month_end in month_ranges(
            start,
            end_exclusive,
        ):
            rows = session.execute(
                prepared,
                (
                    location_by_id[location_id]["location_id"],
                    month,
                    month_start,
                    month_end,
                ),
            )
            for row in rows:
                if row.replica_id != 0:
                    raise RuntimeError(
                        "The dashboard 1x table contains a non-zero replica_id"
                    )
                value = getattr(row, variable)
                if value is None:
                    continue
                value_count += 1
                value_sum += value
                value_max = value if value_max is None else max(value_max, value)

        if variable in {"tp_mm", "tp_m"}:
            map_value = value_sum if value_count else None
        elif variable == "fg10":
            map_value = value_max
        else:
            map_value = value_sum / value_count if value_count else None
        summaries.append(
            {
                "location_id": location_id,
                "valid_count": value_count,
                "map_value": map_value,
            }
        )
    return pd.DataFrame(summaries)


def value_color(value: float | None, minimum: float, maximum: float) -> list[int]:
    if value is None:
        return [148, 163, 184, 145]
    if maximum <= minimum:
        ratio = 0.5
    else:
        ratio = (value - minimum) / (maximum - minimum)
    stops = [
        (0.0, (37, 99, 235)),
        (0.5, (250, 204, 21)),
        (1.0, (220, 38, 38)),
    ]
    for index in range(len(stops) - 1):
        lower_position, lower_color = stops[index]
        upper_position, upper_color = stops[index + 1]
        if ratio <= upper_position:
            fraction = (ratio - lower_position) / (
                upper_position - lower_position
            )
            return [
                round(
                    lower_color[channel]
                    + fraction
                    * (upper_color[channel] - lower_color[channel])
                )
                for channel in range(3)
            ] + [185]
    return [220, 38, 38, 185]


def render_grid_map(
    map_mode: str,
    grids: list[dict],
    classifications: pd.DataFrame,
    summaries: pd.DataFrame,
    boundary_feature: dict,
    variable: str,
    start_date,
    end_date,
) -> None:
    summary_by_id = summaries.set_index("location_id").to_dict("index")
    classification_by_id = classifications.set_index("Grid").to_dict("index")
    available_values = [
        summary["map_value"]
        for summary in summary_by_id.values()
        if summary["map_value"] is not None
    ]
    if available_values:
        minimum = min(available_values)
        maximum = max(available_values)
    else:
        minimum = maximum = 0.0

    if variable in {"tp_mm", "tp_m"}:
        statistic = "akumulasi selama periode"
    elif variable == "fg10":
        statistic = "maksimum selama periode"
    else:
        statistic = "rata-rata selama periode"

    boundary_geometry = shape(boundary_feature["geometry"])
    boundary_layer = pdk.Layer(
        "GeoJsonLayer",
        id="surabaya-boundary",
        data=boundary_feature,
        stroked=True,
        filled=True,
        get_fill_color=[16, 185, 129, 18],
        get_line_color=[5, 95, 78, 230],
        line_width_min_pixels=3,
        pickable=False,
    )
    layers = []
    grid_features = []
    for grid in grids:
        grid_id = grid["location_id"]
        classification = classification_by_id[grid_id]
        cell = grid_cell(
            float(grid["latitude"]),
            float(grid["longitude"]),
        )
        if map_mode == "grid005" and grid_id != "GRID_005":
            continue
        if map_mode == "city":
            geometry = cell.intersection(boundary_geometry)
            if geometry.is_empty:
                continue
        else:
            geometry = cell

        summary = summary_by_id.get(
            grid_id,
            {"valid_count": 0, "map_value": None},
        )
        color = value_color(
            summary["map_value"],
            minimum,
            maximum,
        )
        display_value = (
            f"{summary['map_value']:.4g}"
            if summary["map_value"] is not None
            else "Tidak ada data"
        )
        grid_features.append(
            {
                "type": "Feature",
                "geometry": mapping(geometry),
                "properties": {
                    "location_id": grid_id,
                    "map_value": display_value,
                    "statistic": statistic,
                    "valid_count": summary["valid_count"],
                    "classification": classification["Klasifikasi"],
                    "fill_color": color,
                },
            }
        )

    if grid_features:
        layers.append(
            pdk.Layer(
                "GeoJsonLayer",
                id="era5-grid-values",
                data={"type": "FeatureCollection", "features": grid_features},
                stroked=True,
                filled=True,
                get_fill_color="properties.fill_color",
                get_line_color=[255, 255, 255, 235],
                line_width_min_pixels=2,
                pickable=True,
                auto_highlight=True,
            )
        )
    layers.append(boundary_layer)

    center_latitude = sum(float(grid["latitude"]) for grid in grids) / len(grids)
    center_longitude = sum(float(grid["longitude"]) for grid in grids) / len(grids)
    zoom = 9 if map_mode == "all" else 12
    if map_mode == "grid005":
        selected = next(
            (grid for grid in grids if grid["location_id"] == "GRID_005"),
            None,
        )
        if selected is not None:
            center_latitude = float(selected["latitude"])
            center_longitude = float(selected["longitude"])
            zoom = 12
    deck = pdk.Deck(
        layers=layers,
        initial_view_state=pdk.ViewState(
            latitude=center_latitude,
            longitude=center_longitude,
            zoom=zoom,
            pitch=0,
            bearing=0,
        ),
        map_style=pdk.map_styles.LIGHT,
        tooltip={
            "html": (
                "<b>{location_id}</b><br/>"
                "{statistic}: {map_value}<br/>"
                "Observasi valid: {valid_count}<br/>"
                "{classification}"
            ),
            "style": {
                "backgroundColor": "#17324d",
                "color": "white",
            },
        },
    )
    st.pydeck_chart(
        deck,
        width="stretch",
        height=600,
        key=f"era5-grid-map-{map_mode}",
    )

    if available_values:
        unit = (
            VARIABLES[variable].rsplit("(", 1)[-1].rstrip(")")
            if "(" in VARIABLES[variable]
            else ""
        )
        unit_suffix = f" {unit}" if unit else ""
        st.markdown(
            (
                '<div style="font-size:0.88rem;font-weight:600;margin-top:-0.4rem;">'
                f"Skala warna &nbsp; "
                f'<span style="color:#2563EB;">●</span> '
                f"{minimum:,.4g}{unit_suffix} &nbsp; "
                '<span style="color:#FACC15;">●</span> sedang &nbsp; '
                '<span style="color:#DC2626;">●</span> '
                f"{maximum:,.4g}{unit_suffix}"
                "</div>"
            ),
            unsafe_allow_html=True,
        )
    else:
        st.info("Tidak ada nilai valid untuk grid pada periode yang dipilih.")

    start_text = start_date.strftime("%Y-%m-%d")
    end_text = end_date.strftime("%Y-%m-%d")
    st.caption(
        f"Pewarnaan menunjukkan {statistic} untuk {VARIABLES[variable]} "
        f"dari {start_text} sampai {end_text}. Sel ERA5 berukuran 0,25°; "
        "nilai yang sama berlaku pada seluruh sel, bukan rincian lokal."
    )
    st.caption(
        "Batas administratif: OpenStreetMap relation 8225862, "
        "© OpenStreetMap contributors, ODbL 1.0. "
        "Peta dasar: CARTO Positron."
    )


@st.cache_data(ttl=300, show_spinner="Mengambil observasi dari ScyllaDB...")
def load_weather(
    location_id: str,
    start_iso: str,
    end_exclusive_iso: str,
    variable: str,
) -> pd.DataFrame:
    if variable not in VARIABLES:
        raise ValueError(f"Unsupported weather variable: {variable}")

    start = datetime.fromisoformat(start_iso)
    end_exclusive = datetime.fromisoformat(end_exclusive_iso)
    mongo_client, _, session = get_clients()

    location = mongo_client[DATABASE_NAME]["grid_locations"].find_one(
        {"_id": location_id},
        {"location_id": 1},
    )
    if location is None:
        raise ValueError(f"Grid metadata not found for {location_id}")

    prepared = session.prepare(
        f"""
        SELECT timestamp, replica_id, {variable}
        FROM {WEATHER_TABLE}
        WHERE location_id = ?
          AND observation_month = ?
          AND timestamp >= ?
          AND timestamp < ?
        """
    )
    prepared.fetch_size = 5000

    records = []
    for month, month_start, month_end in month_ranges(
        start,
        end_exclusive,
    ):
        rows = session.execute(
            prepared,
            (
                location["location_id"],
                month,
                month_start,
                month_end,
            ),
        )
        for row in rows:
            if row.replica_id != 0:
                raise RuntimeError(
                    "The dashboard 1x table contains a non-zero replica_id"
                )
            records.append(
                {
                    "timestamp": row.timestamp,
                    variable: getattr(row, variable),
                }
            )

    frame = pd.DataFrame.from_records(
        records,
        columns=["timestamp", variable],
    )
    if not frame.empty:
        frame["timestamp"] = pd.to_datetime(frame["timestamp"])
        frame = frame.sort_values("timestamp")
        if frame["timestamp"].duplicated().any():
            raise ValueError(
                "Duplicate timestamps found in the 1x ScyllaDB table"
            )
    return frame


@st.cache_data(ttl=300, show_spinner=False)
def load_catalog(
    location_id: str,
    start_iso: str,
    end_exclusive_iso: str,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    start = datetime.fromisoformat(start_iso)
    end_exclusive = datetime.fromisoformat(end_exclusive_iso)
    mongo_client, _, _ = get_clients()
    db = mongo_client[DATABASE_NAME]

    daily = list(
        db["extreme_weather_daily"]
        .find(
            {
                "location_id": location_id,
                "date": {"$gte": start, "$lt": end_exclusive},
            },
            {"_id": 0},
        )
        .sort("date", 1)
    )
    episodes = list(
        db["extreme_weather_events"]
        .find(
            {
                "location_id": location_id,
                "start": {"$gte": start, "$lt": end_exclusive},
            },
            {"_id": 0},
        )
        .sort("start", 1)
    )
    return pd.DataFrame(daily), pd.DataFrame(episodes)


def make_chart_series(frame: pd.DataFrame, variable: str) -> tuple[pd.Series, str]:
    series = frame.set_index("timestamp")[variable].dropna()
    if series.empty:
        return series, "Tidak ada nilai valid untuk variabel pada periode ini."

    span_days = (series.index.max() - series.index.min()).days
    if span_days <= 31:
        return series, "Resolusi grafik: per jam."

    if variable == "fg10":
        aggregation = "max"
        description = "maksimum harian"
    elif variable in {"tp_mm", "tp_m"}:
        aggregation = "sum"
        description = "total harian"
    else:
        aggregation = "mean"
        description = "rata-rata harian"

    if span_days <= 730:
        return (
            series.resample("D").agg(aggregation),
            f"Resolusi grafik: {description}.",
        )

    if variable == "fg10":
        aggregation = "max"
        description = "maksimum bulanan"
    elif variable in {"tp_mm", "tp_m"}:
        aggregation = "sum"
        description = "total bulanan"
    else:
        aggregation = "mean"
        description = "rata-rata bulanan"
    return (
        series.resample("MS").agg(aggregation),
        f"Resolusi grafik: {description}.",
    )


def render_catalog(
    location_id: str,
    start_iso: str,
    end_exclusive_iso: str,
) -> None:
    daily, episodes = load_catalog(
        location_id,
        start_iso,
        end_exclusive_iso,
    )
    if daily.empty and episodes.empty:
        st.info(
            "Belum ada katalog kejadian untuk grid/periode ini. "
            "Katalog ekstrem yang saat ini tersedia hanya untuk GRID_005."
        )
        return

    if not daily.empty:
        st.markdown("#### Ringkasan harian")
        daily["date"] = pd.to_datetime(daily["date"])
        daily_columns = [
            column
            for column in [
                "date",
                "event_types",
                "wind_extreme_hours",
                "wind_daily_max_ms",
                "rain_p99_hours",
                "rain_daily_total_mm",
                "has_hot_day",
                "t2m_daily_max_c",
            ]
            if column in daily.columns
        ]
        st.dataframe(
            daily[daily_columns],
            width="stretch",
            hide_index=True,
        )

    if not episodes.empty:
        st.markdown("#### Episode angin")
        episode_columns = [
            column
            for column in [
                "start",
                "end",
                "duration_hours",
                "max_fg10_ms",
                "mean_fg10_ms",
            ]
            if column in episodes.columns
        ]
        st.dataframe(
            episodes[episode_columns],
            width="stretch",
            hide_index=True,
        )


def render_summary_card(
    label: str,
    value: str,
    detail: str,
    color: str,
) -> None:
    st.markdown(
        (
            f'<div class="summary-card {color}">'
            f'<div class="summary-label">{html.escape(label)}</div>'
            f'<div class="summary-value">{html.escape(value)}</div>'
            f'<div class="summary-detail">{html.escape(detail)}</div>'
            "</div>"
        ),
        unsafe_allow_html=True,
    )


def make_month_hour_heatmap(frame: pd.DataFrame, variable: str) -> alt.Chart:
    month_names = {
        1: "Jan",
        2: "Feb",
        3: "Mar",
        4: "Apr",
        5: "Mei",
        6: "Jun",
        7: "Jul",
        8: "Agu",
        9: "Sep",
        10: "Okt",
        11: "Nov",
        12: "Des",
    }
    profile = (
        frame.assign(
            month=frame["timestamp"].dt.month,
            hour=frame["timestamp"].dt.hour,
        )
        .groupby(["month", "hour"], as_index=False)[variable]
        .mean()
    )
    profile["bulan"] = profile["month"].map(month_names)
    return (
        alt.Chart(profile)
        .mark_rect(cornerRadius=2)
        .encode(
            x=alt.X(
                "hour:O",
                title="Jam (UTC)",
                sort=[str(hour) for hour in range(24)],
                axis=alt.Axis(labelAngle=0, labelOverlap=False),
            ),
            y=alt.Y(
                "bulan:N",
                title="Bulan",
                sort=list(month_names.values()),
            ),
            color=alt.Color(
                f"{variable}:Q",
                title=VARIABLES[variable],
                scale=alt.Scale(scheme="blues"),
            ),
            tooltip=[
                alt.Tooltip("bulan:N", title="Bulan"),
                alt.Tooltip("hour:O", title="Jam UTC"),
                alt.Tooltip(
                    f"{variable}:Q",
                    title=VARIABLES[variable],
                    format=".4g",
                ),
            ],
        )
        .properties(height=280)
        .configure_view(stroke=None)
        .configure_axis(
            labelFontSize=12,
            titleFontSize=13,
            labelColor="#334155",
            titleColor="#1B2A41",
        )
    )


def main() -> None:
    st.set_page_config(
        page_title="ERA5 Grid Dashboard",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(
        """
        <style>
        .stApp {
            background: linear-gradient(135deg, #f3f8ff 0%, #edf3fb 100%);
        }
        .block-container {
            padding-top: 2.5rem;
            padding-bottom: 2rem;
        }
        .dashboard-header {
            padding: 1.15rem 1.5rem;
            margin-bottom: 1rem;
            border-radius: 1rem;
            color: white;
            background: linear-gradient(110deg, #114b91 0%, #147db5 72%, #14a6b0 100%);
            box-shadow: 0 0.35rem 1rem rgba(20, 75, 145, 0.16);
        }
        .dashboard-header-title {
            font-size: 1.65rem;
            font-weight: 750;
            letter-spacing: -0.02em;
        }
        .dashboard-header-subtitle {
            margin-top: 0.25rem;
            color: #dceeff;
            font-size: 0.88rem;
        }
        .summary-card {
            min-height: 6rem;
            padding: 0.85rem 0.95rem 0.75rem;
            margin-bottom: 0.5rem;
            border-radius: 0.9rem;
            color: white;
            box-shadow: 0 0.25rem 0.7rem rgba(24, 55, 87, 0.12);
        }
        .summary-card.neutral {
            color: #19304a;
            background: linear-gradient(135deg, #ffffff 0%, #e8f1ff 100%);
            border: 1px solid #b9d1ef;
        }
        .summary-card.blue {
            background: linear-gradient(135deg, #174b9b 0%, #117ebc 100%);
        }
        .summary-card.cyan {
            background: linear-gradient(135deg, #0879a8 0%, #0ba8c4 100%);
        }
        .summary-card.teal {
            background: linear-gradient(135deg, #07978f 0%, #18b891 100%);
        }
        .summary-card.purple {
            background: linear-gradient(135deg, #6547ad 0%, #9560bf 100%);
        }
        .summary-card.orange {
            background: linear-gradient(135deg, #d46b36 0%, #eb9a3e 100%);
        }
        .summary-label {
            font-size: 0.78rem;
            opacity: 0.9;
        }
        .summary-value {
            margin: 0.15rem 0;
            font-size: 1.55rem;
            font-weight: 700;
            line-height: 1.2;
        }
        .summary-detail {
            font-size: 0.72rem;
            opacity: 0.85;
        }
        div[data-testid="stForm"] {
            padding: 0.7rem 0.9rem 0.65rem;
            border: 1px solid #d5e2f1;
            border-radius: 0.85rem;
            background: rgba(255, 255, 255, 0.84);
        }
        </style>
        <div class="dashboard-header">
            <div class="dashboard-header-title">ERA5 Weather Analytics</div>
            <div class="dashboard-header-subtitle">
                Ringkasan cuaca interaktif · metadata dan katalog dari MongoDB
                · observasi per jam dari ScyllaDB
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    mongo_client, _, session = get_clients()
    metadata = get_dataset_metadata(mongo_client)
    grids = get_grid_documents(mongo_client)

    table_exists = session.execute(
        """
        SELECT table_name
        FROM system_schema.tables
        WHERE keyspace_name = %s
        """,
        (KEYSPACE,),
    )
    if WEATHER_TABLE not in {row.table_name for row in table_exists}:
        st.error(
            f"Tabel {KEYSPACE}.{WEATHER_TABLE} belum tersedia. "
            "Jalankan 05_DATABASE\\scylladb\\scripts\\load_dashboard_1x.py "
            "terlebih dahulu."
        )
        st.stop()

    available_start = metadata["start_timestamp"].date()
    available_end = metadata["end_timestamp"].date()
    default_start = max(
        available_start,
        available_end - timedelta(days=30),
    )

    grid_by_id = {
        document["location_id"]: document
        for document in grids
    }
    with st.form("dashboard_filters"):
        filter_grid, filter_dates, filter_variable, filter_submit = st.columns(
            [1.4, 1.7, 1.3, 0.7],
            vertical_alignment="bottom",
        )
        selected_grid = filter_grid.selectbox(
            "Grid",
            options=list(grid_by_id),
            format_func=lambda grid_id: (
                f"{grid_id} "
                f"({grid_by_id[grid_id]['latitude']}, "
                f"{grid_by_id[grid_id]['longitude']})"
            ),
        )
        selected_dates = filter_dates.date_input(
            "Rentang tanggal",
            value=(default_start, available_end),
            min_value=available_start,
            max_value=available_end,
        )
        variable = filter_variable.selectbox(
            "Variabel cuaca",
            options=list(VARIABLES),
            format_func=lambda name: VARIABLES[name],
        )
        submitted = filter_submit.form_submit_button(
            "Tampilkan",
            width="stretch",
        )

    if submitted:
        st.session_state["dashboard_applied_filters"] = {
            "grid": selected_grid,
            "dates": selected_dates,
            "variable": variable,
        }

    applied_filters = st.session_state.get("dashboard_applied_filters")
    if applied_filters is None:
        st.info(
            "Atur grid, rentang tanggal, dan variabel cuaca di atas, "
            "lalu pilih **Tampilkan**."
        )
        return

    selected_grid = applied_filters["grid"]
    selected_dates = applied_filters["dates"]
    variable = applied_filters["variable"]
    st.markdown(f"### {selected_grid}")

    if not isinstance(selected_dates, (tuple, list)) or len(selected_dates) != 2:
        st.warning("Pilih tanggal awal dan tanggal akhir.")
        return

    start_date, end_date = selected_dates
    if start_date > end_date:
        st.error("Tanggal awal harus sama dengan atau lebih awal dari tanggal akhir.")
        return

    start = datetime.combine(start_date, time.min)
    end_exclusive = datetime.combine(end_date + timedelta(days=1), time.min)
    start_iso = start.isoformat()
    end_exclusive_iso = end_exclusive.isoformat()

    frame = load_weather(
        selected_grid,
        start_iso,
        end_exclusive_iso,
        variable,
    )
    valid_values = frame[variable].dropna()
    unit = (
        VARIABLES[variable].rsplit("(", 1)[-1].rstrip(")")
        if "(" in VARIABLES[variable]
        else ""
    )
    unit_suffix = f" {unit}" if unit else ""
    summary_values = [
        ("Jumlah observasi", f"{len(frame):,}", "baris dari ScyllaDB", "neutral"),
        ("Nilai valid", f"{len(valid_values):,}", "observasi non-null", "blue"),
        (
            "Rata-rata",
            f"{valid_values.mean():,.4g}{unit_suffix}" if not valid_values.empty else "N/A",
            VARIABLES[variable],
            "cyan",
        ),
        (
            "Maksimum",
            f"{valid_values.max():,.4g}{unit_suffix}" if not valid_values.empty else "N/A",
            VARIABLES[variable],
            "teal",
        ),
        (
            "Minimum",
            f"{valid_values.min():,.4g}{unit_suffix}" if not valid_values.empty else "N/A",
            VARIABLES[variable],
            "purple",
        ),
        (
            "Persentil ke-95",
            f"{valid_values.quantile(0.95):,.4g}{unit_suffix}" if not valid_values.empty else "N/A",
            "nilai ambang atas periode",
            "orange",
        ),
    ]
    metric_columns = st.columns(6)
    for column, (label, value, detail, color) in zip(metric_columns, summary_values):
        with column:
            render_summary_card(label, value, detail, color)

    boundary_data = load_city_boundary()
    city_geometry = shape(boundary_data["geometry"])
    grid_classifications = classify_grids(grids, city_geometry)
    map_mode_options = list(MAP_MODES)
    default_map_mode = "Area Kota Surabaya"
    st.markdown("### Peta Kota Surabaya")
    map_card = st.container(border=True)
    with map_card:
        map_filter, map_description = st.columns([1.2, 3.8])
        map_mode_label = map_filter.selectbox(
            "Tampilan peta",
            options=map_mode_options,
            index=map_mode_options.index(default_map_mode),
            key="city_map_mode",
        )
        map_description.caption(
            f"Peta menggunakan {VARIABLES[variable]} dari "
            f"{start_date:%Y-%m-%d} sampai {end_date:%Y-%m-%d}. "
            "Pilih cakupan peta di sini; filter cuaca di atas tetap berlaku."
        )
    map_mode = MAP_MODES[map_mode_label]
    if map_mode == "grid005":
        map_grid_ids = ["GRID_005"] if "GRID_005" in grid_by_id else []
    elif map_mode == "city":
        map_grid_ids = grid_classifications.loc[
            grid_classifications["Perkiraan irisan sel (%)"] > 0,
            "Grid",
        ].tolist()
    else:
        map_grid_ids = list(grid_by_id)

    map_summaries = []
    if selected_grid in map_grid_ids:
        selected_summary = summarize_weather_frame(frame, variable)
        map_summaries.append(
            {
                "location_id": selected_grid,
                **selected_summary,
            }
        )
    remaining_map_ids = tuple(
        grid_id for grid_id in map_grid_ids if grid_id != selected_grid
    )
    other_summaries = load_map_summaries(
        remaining_map_ids,
        start_iso,
        end_exclusive_iso,
        variable,
    )
    if not other_summaries.empty:
        map_summaries.extend(other_summaries.to_dict("records"))
    map_summary_frame = pd.DataFrame(
        map_summaries,
        columns=["location_id", "valid_count", "map_value"],
    )
    with map_card:
        st.markdown("#### Persebaran grid ERA5 di Surabaya")
        st.caption(
            "Arahkan kursor ke sel untuk melihat ringkasan nilai per grid."
        )
        render_grid_map(
            map_mode,
            grids,
            grid_classifications,
            map_summary_frame,
            boundary_data["feature"],
            variable,
            start_date,
            end_date,
        )
        with st.expander("Klasifikasi grid terhadap batas kota"):
            classification_table = grid_classifications.copy()
            classification_table["Perkiraan irisan sel (%)"] = (
                classification_table["Perkiraan irisan sel (%)"]
                .map(lambda percent: round(percent, 2))
            )
            st.dataframe(
                classification_table,
                width="stretch",
                hide_index=True,
            )

    if frame.empty:
        st.warning("Tidak ada observasi pada grid terpilih dan rentang tanggal ini.")
        st.subheader("Katalog kejadian ekstrem")
        render_catalog(selected_grid, start_iso, end_exclusive_iso)
        return

    if valid_values.empty:
        st.warning(
            f"Kolom {variable} tidak memiliki nilai valid pada rentang ini."
        )
    else:
        chart_series, chart_note = make_chart_series(frame, variable)
        st.markdown("### Tren cuaca")
        trend_column, profile_column = st.columns([1.7, 1])
        with trend_column, st.container(border=True):
            st.markdown(f"#### {VARIABLES[variable]} dari waktu ke waktu")
            st.caption(
                f"ScyllaDB · {KEYSPACE}.{WEATHER_TABLE} · {chart_note} "
                "Suhu ditampilkan dalam Kelvin sesuai nilai sumber."
            )
            st.line_chart(
                chart_series.rename(VARIABLES[variable]),
                y_label=VARIABLES[variable],
                height=330,
            )

        with profile_column, st.container(border=True):
            st.markdown("#### Pola bulanan dan jam")
            st.caption("Warna menunjukkan rata-rata nilai untuk bulan dan jam UTC.")
            st.altair_chart(
                make_month_hour_heatmap(frame, variable),
                width="stretch",
            )

        st.markdown("### Pola dan sebaran")
        trend_column, distribution_column = st.columns(2)
        span_days = (end_date - start_date).days
        aggregation_rule = "D" if span_days <= 120 else "MS"
        if variable == "fg10":
            trend_aggregation = "max"
            trend_label = "Maksimum"
        elif variable in {"tp_mm", "tp_m"}:
            trend_aggregation = "sum"
            trend_label = "Total"
        else:
            trend_aggregation = "mean"
            trend_label = "Rata-rata"
        trend_frequency = "harian" if aggregation_rule == "D" else "bulanan"
        trend = (
            frame.set_index("timestamp")[variable]
            .resample(aggregation_rule)
            .agg(trend_aggregation)
            .dropna()
            .rename(f"{trend_label} {VARIABLES[variable]}")
        )
        with trend_column, st.container(border=True):
            st.markdown(f"#### Ringkasan {trend_frequency}")
            st.bar_chart(
                trend,
                x_label="Waktu",
                y_label=trend.name,
                height=280,
            )

        with distribution_column, st.container(border=True):
            st.markdown("#### Distribusi nilai")
            if valid_values.nunique() == 1:
                distribution = pd.Series(
                    [len(valid_values)],
                    index=[f"{valid_values.iloc[0]:,.4g}"],
                    name="Jumlah observasi",
                )
            else:
                bin_count = min(20, max(5, int(len(valid_values) ** 0.5)))
                distribution = pd.cut(
                    valid_values,
                    bins=bin_count,
                    include_lowest=True,
                ).value_counts(sort=False)
                distribution.index = distribution.index.astype(str)
                distribution.name = "Jumlah observasi"
            st.bar_chart(
                distribution,
                x_label=VARIABLES[variable],
                y_label="Jumlah observasi",
                height=280,
            )

    st.markdown("### Katalog kejadian ekstrem")
    render_catalog(selected_grid, start_iso, end_exclusive_iso)

    with st.expander("Lihat data observasi dan unduh CSV"):
        st.caption(
            "Tabel menampilkan maksimal 1.000 baris terbaru; CSV berisi "
            "seluruh hasil."
        )
        st.dataframe(
            frame.tail(1000),
            width="stretch",
            hide_index=True,
        )
        st.download_button(
            "Unduh seluruh hasil sebagai CSV",
            data=frame.to_csv(index=False).encode("utf-8"),
            file_name=f"{selected_grid}_{variable}_{start_date}_{end_date}.csv",
            mime="text/csv",
        )


if __name__ == "__main__":
    main()
