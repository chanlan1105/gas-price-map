"""
Entry point for the automated build: fetches the station feed once, records price history, and renders the three maps.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from scripts import freeze_clusters, history, stats
from scripts.interactive_map import REGIONS, MapData, MapRenderer

# Maps each gas type to the page it is rendered on.
MAP_FILES: dict[str, str] = {"Régulier": "index.html", "Super": "super.html", "Diesel": "diesel.html"}
BUILD_DIR: Path = Path("build")
HEADERS_PATH: Path = Path(__file__).parent / "assets" / "_headers"
VERSION_FILE: str = "version.json"


def copy_headers(output_dir: Path = BUILD_DIR) -> None:
    """
    Copies ``assets/_headers`` into the build output for Cloudflare Pages.

    Parameters
    ----------
    output_dir : Path, default=Path("build")
        Directory to copy ``_headers`` into.
    """
    if HEADERS_PATH.exists():
        output_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy(HEADERS_PATH, output_dir / "_headers")


def write_version_file(built_at_ms: int, output_dir: Path = BUILD_DIR) -> Path:
    """
    Writes a tiny manifest used by open tabs to detect newer builds without re-downloading full HTML pages.

    Parameters
    ----------
    built_at_ms : int
        Build timestamp in Unix epoch milliseconds.
    output_dir : Path, default=Path("build")
        Directory to write ``version.json`` into.

    Returns
    -------
    Path
        Path of the written manifest file.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / VERSION_FILE
    path.write_text(json.dumps({"built_at": built_at_ms}), encoding="utf-8")
    return path


def record_history(map_data: MapData, fetched_at: datetime) -> None:
    """
    Records the filtered stations in the history database, then prunes old data and takes the daily backup.

    Parameters
    ----------
    map_data : MapData
        Fetched, parsed and region-filtered station data.
    fetched_at : datetime
        Time the feed was fetched.
    """
    conn = history.connect()
    try:
        summary = history.record_run(conn, map_data.df, fetched_at)
        placed = freeze_clusters.assign_new_stations(conn)
        if placed:
            print(f"History: placed {placed} new stations in frozen clusters")
        print(
            f"History: {summary.stations_seen} stations, {summary.new_stations} new, "
            f"{summary.renamed_stations} renamed, {summary.price_changes} price changes"
        )
        history.prune(conn)
        backup_path = history.backup(conn)
        if backup_path is not None:
            print(f"History backup written to {backup_path}")
    finally:
        conn.close()


def render_statistics(built_at_ms: int) -> None:
    """
    Builds ``stats.html`` from the history database, which is only read.

    Parameters
    ----------
    built_at_ms : int
        Build timestamp in Unix epoch milliseconds embedded for client-side freshness checks.
    """
    conn = history.connect()
    try:
        data = stats.build_stats(conn)
    finally:
        conn.close()
    if data is None:
        print("Statistics page skipped: no history recorded yet")
        return
    print(f"Statistics page saved to {stats.render_stats_page(data, built_at_ms=built_at_ms)}")


def main() -> int:
    """
    Runs the full build.

    Returns
    -------
    int
        Process exit code: 1 if recording the history failed (the maps are still rendered), otherwise 0.
    """
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--no-history", action="store_true", help="render the maps without touching the history database")
    args = ap.parse_args()

    # --- Fetch and parse the feed (once) -----------------------------------------------
    map_data = MapData()
    map_data.fetch_data()
    fetched_at = datetime.now(timezone.utc)
    map_data.parse_data()
    map_data.filter_regions(REGIONS)

    # --- Record history ----------------------------------------------------------------
    # A history failure must never block the deploy, so it is reported and reflected in the exit code only.
    exit_code = 0
    if not args.no_history:
        try:
            record_history(map_data, fetched_at)
        except Exception as exc:  # noqa: BLE001 - any failure here (sqlite, disk, pandas) must not stop the maps
            print(f"History recording failed: {exc!r}", file=sys.stderr)
            exit_code = 1

    built_at_ms = int(fetched_at.timestamp() * 1000)

    # --- Render the maps ---------------------------------------------------------------
    for gas_type, filename in MAP_FILES.items():
        print(f"Rendering {gas_type} map...")
        MapRenderer(map_data.df, gas_type=gas_type, filename=filename, built_at_ms=built_at_ms).render()

    # --- Render the statistics page ----------------------------------------------------
    # Also runs with --no-history (it only reads the database), but a failure must not stop the deploy.
    try:
        render_statistics(built_at_ms)
    except Exception as exc:  # noqa: BLE001 - sqlite, disk or pandas failures must not stop the maps
        print(f"Statistics page failed: {exc!r}", file=sys.stderr)
        exit_code = 1

    # Copy headers and write version manifest last so clients never see a new version before HTML files exist.
    copy_headers()
    write_version_file(built_at_ms)

    return exit_code


if __name__ == "__main__":
    sys.exit(main())
