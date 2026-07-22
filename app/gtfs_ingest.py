"""Download/read GTFS static feeds and load stations + lines into SQLite.

Run once (or to refresh):  python -m app.gtfs_ingest

For each feed we compute which rail/subway routes serve which station, using
stops.txt + trips.txt + stop_times.txt, collapsing platform-level stops into
their parent station.  Ids are prefixed with a per-feed slug so ids stay unique
across agencies.
"""
import csv
import io
import re
import sys
import zipfile
from typing import Optional

import httpx

from . import db
from .config import FEEDS_DIR, GTFS_FEEDS, RAIL_ROUTE_TYPES


def _slug(label: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", label.lower())[:6] or "feed"


def _ensure_feed(filename: str, url: Optional[str]) -> Optional[zipfile.ZipFile]:
    path = FEEDS_DIR / filename
    if not path.exists():
        if not url:
            print(f"  ! {filename} missing and has no download url — skipping "
                  f"(place the zip in {FEEDS_DIR} to include it)")
            return None
        print(f"  downloading {url}")
        try:
            with httpx.stream("GET", url, follow_redirects=True, timeout=120) as r:
                r.raise_for_status()
                with open(path, "wb") as f:
                    for chunk in r.iter_bytes():
                        f.write(chunk)
        except Exception as exc:  # noqa: BLE001
            print(f"  ! download failed ({exc}) — skipping {filename}")
            return None
    try:
        return zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        print(f"  ! {filename} is not a valid zip — skipping")
        return None


def _read_csv(zf: zipfile.ZipFile, name: str):
    """Yield dict rows from a GTFS text file, or nothing if absent."""
    try:
        raw = zf.read(name)
    except KeyError:
        return
    # GTFS files are UTF-8, sometimes with a BOM.
    text = io.StringIO(raw.decode("utf-8-sig"))
    yield from csv.DictReader(text)


def _load_feed(label: str, zf: zipfile.ZipFile) -> tuple[list, list, list]:
    slug = _slug(label)
    pid = lambda x: f"{slug}:{x}"  # noqa: E731  namespaced id

    # routes: keep only rail/subway types
    routes, keep_routes = [], set()
    for r in _read_csv(zf, "routes.txt"):
        try:
            rtype = int(r.get("route_type") or -1)
        except ValueError:
            rtype = -1
        if rtype not in RAIL_ROUTE_TYPES:
            continue
        rid = pid(r["route_id"])
        keep_routes.add(rid)
        routes.append((rid, r.get("route_short_name") or "", r.get("route_long_name") or "",
                       label, rtype))

    # trip_id -> route_id (only for kept routes)
    trip_route = {}
    for t in _read_csv(zf, "trips.txt"):
        rid = pid(t["route_id"])
        if rid in keep_routes:
            trip_route[pid(t["trip_id"])] = rid

    # stop_id -> set(route_id) via stop_times
    stop_routes: dict[str, set] = {}
    for st in _read_csv(zf, "stop_times.txt"):
        rid = trip_route.get(pid(st["trip_id"]))
        if rid is None:
            continue
        stop_routes.setdefault(pid(st["stop_id"]), set()).add(rid)

    # stops: collapse platforms into parent stations
    raw_stops = {}
    for s in _read_csv(zf, "stops.txt"):
        try:
            lat, lng = float(s["stop_lat"]), float(s["stop_lon"])
        except (KeyError, ValueError):
            continue
        raw_stops[pid(s["stop_id"])] = {
            "name": s.get("stop_name") or "",
            "lat": lat, "lng": lng,
            "parent": pid(s["parent_station"]) if s.get("parent_station") else None,
            "loctype": s.get("location_type") or "0",
        }

    def station_of(stop_id: str) -> str:
        st = raw_stops.get(stop_id)
        if st and st["parent"] and st["parent"] in raw_stops:
            return st["parent"]
        return stop_id

    stations, station_routes = {}, set()
    for stop_id, rids in stop_routes.items():
        sid = station_of(stop_id)
        info = raw_stops.get(sid) or raw_stops.get(stop_id)
        if not info:
            continue
        stations[sid] = (sid, info["name"], info["lat"], info["lng"], label)
        for rid in rids:
            station_routes.add((sid, rid))

    return routes, list(stations.values()), list(station_routes)


def ingest() -> None:
    db.init_db()
    all_routes, all_stations, all_sr = [], [], []
    for label, filename, url in GTFS_FEEDS:
        print(f"- {label}")
        zf = _ensure_feed(filename, url)
        if zf is None:
            continue
        with zf:
            routes, stations, sr = _load_feed(label, zf)
        print(f"    {len(stations)} stations, {len(routes)} lines")
        all_routes += routes
        all_stations += stations
        all_sr += sr

    with db.connect() as conn:
        conn.execute("DELETE FROM stations")
        conn.execute("DELETE FROM routes")
        conn.execute("DELETE FROM station_routes")
        conn.executemany("INSERT OR REPLACE INTO routes VALUES (?,?,?,?,?)", all_routes)
        conn.executemany("INSERT OR REPLACE INTO stations VALUES (?,?,?,?,?)", all_stations)
        conn.executemany("INSERT OR IGNORE INTO station_routes VALUES (?,?)", all_sr)
    print(f"\nLoaded {len(all_stations)} stations across {len(all_routes)} lines.")


if __name__ == "__main__":
    ingest()
    sys.exit(0)
