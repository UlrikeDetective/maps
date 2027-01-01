# see .env file for bash commands

# Example CLI usage:
# python travelroutes_with_km.py \
#   --csv /path/to/your/file.csv \
#   --land-shapefile /path/to/your/file.shp \
#   --year 2026 \
#   --mode all \
#   --travel all

from __future__ import annotations

import argparse
import os
from pathlib import Path
import geopandas as gpd
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties, fontManager
import numpy as np
import pandas as pd
from pyproj import Geod

geod = Geod(ellps="WGS84")

MODE_STYLES = {
    "flight": {"color": "#ff8a00", "weight": 2.4, "linestyle": "-", "dash_array": None},
    "train": {"color": "#0f766e", "weight": 2.2, "linestyle": "-", "dash_array": None},
    "bus": {"color": "#9ed670", "weight": 2.2, "linestyle": "--", "dash_array": "6, 6"},
    "boat": {"color": "#6D82D9", "weight": 2.2, "linestyle": "--", "dash_array": "6, 6"},
}


def resolve_csv_source(csv_source: str | Path | None = None):
    """Accept a path, env var (TRAVEL_ROUTES_CSV), or file-like object—no hardcoded path."""
    if csv_source is not None:
        return csv_source
    env_path = os.environ.get("TRAVEL_ROUTES_CSV")
    if env_path:
        return Path(env_path)
    raise ValueError(
        "Provide a CSV path/file-like object or set the TRAVEL_ROUTES_CSV environment variable."
    )


def load_routes_csv(csv_source) -> pd.DataFrame:
    df = pd.read_csv(resolve_csv_source(csv_source))
    required = {
        "year",
        "transportation_mode",
        "travel_from",
        "travel_to",
        "latitude_from",
        "longitude_from",
        "latitude_to",
        "longitude_to",
    }
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"CSV missing required columns: {sorted(missing)}")

    df["year_str"] = df["year"].astype(str).str.strip()
    df["mode_norm"] = df["transportation_mode"].astype(str).str.strip().str.lower()
    df["travel_from"] = df["travel_from"].astype(str).str.strip()
    df["travel_to"] = df["travel_to"].astype(str).str.strip()
    df["tour_id_str"] = df["tour_id"].astype(str).str.strip() if "tour_id" in df.columns else ""
    df["region_str"] = df["region"].astype(str).str.strip() if "region" in df.columns else ""
    df["state_str"] = df["state"].astype(str).str.strip() if "state" in df.columns else ""

    for col in ("latitude_from", "longitude_from", "latitude_to", "longitude_to"):
        df[col] = pd.to_numeric(df[col], errors="raise")
    return df


def add_distance_km(routes_df: pd.DataFrame) -> pd.DataFrame:
    """Compute WGS84 geodesic distance in km for each route leg."""
    out = routes_df.copy()
    distances = []
    for _, row in out.iterrows():
        _, _, dist_m = geod.inv(
            row["longitude_from"],
            row["latitude_from"],
            row["longitude_to"],
            row["latitude_to"],
        )
        distances.append(dist_m / 1000.0)
    out["distance_km"] = distances
    return out


def load_optional_offsets(offsets_csv: str | Path | None) -> dict[str, tuple[float, float, str, str]]:
    """Optional CSV with columns: place,dx,dy,ha,va (keeps the Python file free of place names)."""
    if not offsets_csv:
        return {}
    p = Path(offsets_csv)
    if not p.exists():
        return {}
    odf = pd.read_csv(p)
    out = {}
    for _, r in odf.iterrows():
        out[str(r["place"]).strip()] = (
            float(r.get("dx", 7.0)),
            float(r.get("dy", 3.0)),
            str(r.get("ha", "left")).strip(),
            str(r.get("va", "center")).strip(),
        )
    return out


def filter_routes(
    df: pd.DataFrame,
    year: str | int = "all",
    transportation_mode: str = "all",
    travel: str = "all",
) -> pd.DataFrame:
    out = df.copy()
    if str(year).strip().lower() != "all":
        out = out[out["year_str"].str.lower() == str(year).strip().lower()]
    if str(transportation_mode).strip().lower() != "all":
        out = out[out["mode_norm"] == str(transportation_mode).strip().lower()]
    travel_val = str(travel).strip().lower()
    if travel_val != "all":
        mask = (
            (out["tour_id_str"].str.lower() == travel_val)
            | (out["region_str"].str.lower() == travel_val)
            | (out["state_str"].str.lower() == travel_val)
            | (out["travel_from"].str.lower() == travel_val)
            | (out["travel_to"].str.lower() == travel_val)
        )
        out = out[mask]
    return out.reset_index(drop=True)


def great_circle_points(lat1: float, lon1: float, lat2: float, lon2: float, npts: int = 100):
    pts = geod.npts(lon1, lat1, lon2, lat2, npts)
    return [lat1] + [lat for _, lat in pts] + [lat2], [lon1] + [lon for lon, _ in pts] + [lon2]


def load_land_gdf(land_shapefile: str | Path | None = None):
    src = land_shapefile or os.environ.get("LAND_SHAPEFILE")
    if not src:
        return None
    p = Path(src)
    return gpd.read_file(p).to_crs("EPSG:4326") if p.exists() else None


def _pick_font(size: int) -> FontProperties:
    available = {f.name for f in fontManager.ttflist}
    for name in ("Menlo", "Geneva"):
        if name in available:
            return FontProperties(family=name, size=size)
    return FontProperties(size=size)


def _auto_offsets(places: dict[str, tuple[float, float]], threshold_deg: float = 0.8):
    """Spread nearby points vertically/horizontally without naming any specific city."""
    items = sorted(places.items(), key=lambda kv: (kv[1][0], kv[1][1]))
    offsets = {}
    cluster = []

    def flush(grp):
        if len(grp) == 1:
            offsets[grp[0][0]] = (7.0, 3.0, "left", "center", False)
            return
        mid = (len(grp) - 1) / 2.0
        for idx, (name, _) in enumerate(grp):
            dy = (idx - mid) * 16.0
            dx = -10.0 if idx % 2 == 0 else 10.0
            ha = "right" if dx < 0 else "left"
            offsets[name] = (dx, dy, ha, "center", True)

    for item in items:
        if not cluster:
            cluster = [item]
            continue
        prev_lat, prev_lon = cluster[-1][1]
        lat, lon = item[1]
        if abs(lat - prev_lat) <= threshold_deg and abs(lon - prev_lon) <= threshold_deg:
            cluster.append(item)
        else:
            flush(cluster)
            cluster = [item]
    if cluster:
        flush(cluster)
    return offsets


def render_png(
    routes_df: pd.DataFrame,
    out_png: Path,
    title: str,
    subtitle: str,
    land_gdf=None,
    offsets_override: dict[str, tuple[float, float, str, str]] | None = None,
    bg_color: str = "#c0e6e1",
    land_color: str = "#f4efe6",
    figsize: tuple[float, float] = (14, 7.5),
    show_route_km: bool = True,
    world_extent: bool = False,
):
    fig, ax = plt.subplots(figsize=figsize)
    fig.patch.set_facecolor(bg_color)
    ax.set_facecolor(bg_color)
    fig.subplots_adjust(left=0.02, right=0.98, top=0.86, bottom=0.03)

    if land_gdf is not None and not land_gdf.empty:
        land_gdf.plot(ax=ax, facecolor=land_color, edgecolor="#9aa5b1", linewidth=0.4, zorder=1)

    places: dict[str, tuple[float, float]] = {}
    all_lats, all_lons = [], []

    for _, row in routes_df.iterrows():
        lat1, lon1 = row["latitude_from"], row["longitude_from"]
        lat2, lon2 = row["latitude_to"], row["longitude_to"]
        style = MODE_STYLES.get(row["mode_norm"], {"color": "#103aac", "weight": 2.2, "linestyle": "-"})

        lats, lons = great_circle_points(lat1, lon1, lat2, lon2)
        ax.plot(
            lons,
            lats,
            color=style["color"],
            linewidth=style["weight"],
            linestyle=style["linestyle"],
            zorder=3,
        )

        if show_route_km and "distance_km" in row and len(lats) >= 2:
            mid_idx = len(lats) // 2
            ax.text(
                lons[mid_idx],
                lats[mid_idx],
                f"{row['distance_km']:,.0f} km",
                fontsize=7.2,
                color=style["color"],
                ha="center",
                va="center",
                bbox=dict(
                    boxstyle="round,pad=0.14",
                    facecolor="#fffdf7",
                    edgecolor=style["color"],
                    linewidth=0.5,
                    alpha=0.88,
                ),
                zorder=5,
            )

        places[row["travel_from"]] = (lat1, lon1)
        places[row["travel_to"]] = (lat2, lon2)
        all_lats.extend(lats)
        all_lons.extend(lons)

    auto_off = _auto_offsets(places)
    overrides = offsets_override or {}

    for name, (lat, lon) in places.items():
        ax.scatter([lon], [lat], s=34, color="#111827", zorder=4)
        if name in overrides:
            dx, dy, ha, va = overrides[name]
            use_leader = True
        else:
            dx, dy, ha, va, use_leader = auto_off.get(name, (7.0, 3.0, "left", "center", False))

        ax.annotate(
            name,
            xy=(lon, lat),
            xytext=(dx, dy),
            textcoords="offset points",
            ha=ha,
            va=va,
            fontsize=8.3,
            color="#111827",
            bbox=dict(boxstyle="round,pad=0.16", facecolor="#fffdf7", edgecolor="none", alpha=0.85),
            arrowprops=(
                dict(arrowstyle="-", color="#64748b", lw=0.7, shrinkA=0, shrinkB=3)
                if use_leader
                else None
            ),
            zorder=6,
        )

    if "distance_km" in routes_df.columns and not routes_df.empty:
        total_km = routes_df["distance_km"].sum()
        by_mode = routes_df.groupby("mode_norm")["distance_km"].sum()
        summary_lines = [f"Total: {total_km:,.0f} km"]
        for mode, km in by_mode.items():
            summary_lines.append(f"{mode}: {km:,.0f} km")

        ax.text(
            0.015,
            0.022,
            "\n".join(summary_lines),
            transform=ax.transAxes,
            ha="left",
            va="top",
            fontsize=7.8,
            family="monospace",
            color="#102a43",
            bbox=dict(
                boxstyle="round,pad=0.35",
                facecolor="#fffdf7",
                edgecolor="#cbd5e1",
                alpha=0.9,
            ),
            zorder=7,
        )

    if world_extent:
        ax.set_xlim(-180.0, 180.0)
        ax.set_ylim(-60.0, 85.0)
        ax.set_aspect("equal")
    elif all_lons and all_lats:
        lon_span = max(all_lons) - min(all_lons)
        lat_span = max(all_lats) - min(all_lats)
        pad_x = max(lon_span * 0.06, 2.0)
        pad_y = max(lat_span * 0.10, 4.0)

        x_min = max(-180.0, min(all_lons) - pad_x)
        x_max = min(180.0, max(all_lons) + pad_x)
        y_min = max(-60.0, min(all_lats) - pad_y)
        y_max = min(85.0, max(all_lats) + pad_y)

        ax.set_xlim(x_min, x_max)
        ax.set_ylim(y_min, y_max)

        mean_lat = sum(all_lats) / len(all_lats)
        aspect = max(np.cos(np.radians(mean_lat)), 0.45)
        ax.set_aspect(aspect)
    else:
        ax.set_aspect("equal")

    ax.set_axis_off()

    fig.suptitle(title, fontproperties=_pick_font(24), color="#102a43", ha="center", y=0.985)
    fig.text(0.5, 0.895, subtitle, fontproperties=_pick_font(12), color="#334e68", ha="center")

    out_png.parent.mkdir(parents=True, exist_ok=True)
    plt.savefig(out_png, dpi=300, bbox_inches="tight", facecolor=bg_color)
    plt.close(fig)


def build_map(
    csv_source=None,
    year: str | int = "all",
    transportation_mode: str = "all",
    travel: str = "all",
    out_dir: str | Path = "TravelRoutes/maps/",
    land_shapefile: str | Path | None = None,
    offsets_csv: str | Path | None = None,
    show_route_km: bool = True,
    world_extent: bool = False,
):
    df = load_routes_csv(csv_source)
    filtered = filter_routes(df, year=year, transportation_mode=transportation_mode, travel=travel)
    if filtered.empty:
        print("No matching routes to plot.")
        return filtered, None

    filtered = add_distance_km(filtered)
    total_km = filtered["distance_km"].sum()
    print(f"Filtered legs: {len(filtered)} | Total distance: {total_km:,.0f} km")
    for _, row in filtered.iterrows():
        print(
            f"  {row['mode_norm']:6s} | {row['travel_from']} -> {row['travel_to']}: "
            f"{row['distance_km']:,.0f} km"
        )

    slug = f"routes_year-{year}_mode-{transportation_mode}_travel-{travel}".replace(" ", "_")
    out_png = Path(out_dir) / f"{slug}.png"
    render_png(
        filtered,
        out_png=out_png,
        title=f"Travel Routes · {year}" if str(year).lower() != "all" else "Travel Routes · All Years",
        subtitle=(
            f"Mode: {transportation_mode}  |  Travel: {travel}  |  "
            f"Legs: {len(filtered)}  |  Total: {total_km:,.0f} km"
        ),
        land_gdf=load_land_gdf(land_shapefile),
        offsets_override=load_optional_offsets(offsets_csv),
        show_route_km=show_route_km,
        world_extent=world_extent,
    )
    print(f"Saved PNG: {out_png}")
    return filtered, out_png


def main():
    parser = argparse.ArgumentParser(description="Generate filtered travel route maps from a CSV.")
    parser.add_argument("--csv", default=None, help="Path to CSV (or set TRAVEL_ROUTES_CSV).")
    parser.add_argument("--year", default="all")
    parser.add_argument("--mode", default="all")
    parser.add_argument("--travel", default="all")
    parser.add_argument("--out-dir", default="Travelroutes/maps")
    parser.add_argument("--land-shapefile", default=None)
    parser.add_argument("--offsets-csv", default=None)
    parser.add_argument(
        "--no-route-labels",
        action="store_true",
        help="Hide per-route km labels on the map (keeps total/mode summary box).",
    )
    parser.add_argument(
        "--world",
        action="store_true",
        help="Plot a full-globe frame (-180..180 lon, -60..85 lat) instead of fitting to routes.",
    )
    args = parser.parse_args()

    build_map(
        csv_source=args.csv,
        year=args.year,
        transportation_mode=args.mode,
        travel=args.travel,
        out_dir=args.out_dir,
        land_shapefile=args.land_shapefile,
        offsets_csv=args.offsets_csv,
        show_route_km=not args.no_route_labels,
        world_extent=args.world,
    )


if __name__ == "__main__":
    main()
