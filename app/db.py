"""SQLite schema + connection + cache/notes helpers.

Tables:
  stations        - one row per (parent) station, with lat/lng and agency
  routes          - one row per GTFS route (subway/rail line)
  station_routes  - which routes serve which station
  api_cache       - cached Google API responses keyed by (kind, key)
  listing_notes   - user's per-place status/notes (contacted, etc.)
"""
import json
import sqlite3
import time
from typing import Any, Optional

from .config import DB_PATH

_SCHEMA = """
CREATE TABLE IF NOT EXISTS stations (
    id       TEXT PRIMARY KEY,
    name     TEXT NOT NULL,
    lat      REAL NOT NULL,
    lng      REAL NOT NULL,
    agency   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS routes (
    id         TEXT PRIMARY KEY,
    short_name TEXT,
    long_name  TEXT,
    agency     TEXT NOT NULL,
    route_type INTEGER
);
CREATE TABLE IF NOT EXISTS station_routes (
    station_id TEXT NOT NULL,
    route_id   TEXT NOT NULL,
    PRIMARY KEY (station_id, route_id)
);
CREATE TABLE IF NOT EXISTS api_cache (
    kind      TEXT NOT NULL,
    key       TEXT NOT NULL,
    value     TEXT NOT NULL,
    created   REAL NOT NULL,
    PRIMARY KEY (kind, key)
);
CREATE TABLE IF NOT EXISTS listing_notes (
    place_id  TEXT PRIMARY KEY,
    status    TEXT,
    notes     TEXT,
    updated   REAL NOT NULL
);
"""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


def init_db() -> None:
    with connect() as conn:
        conn.executescript(_SCHEMA)


# --- API response cache --------------------------------------------------
def cache_get(kind: str, key: str, max_age_sec: Optional[float] = None) -> Optional[Any]:
    with connect() as conn:
        row = conn.execute(
            "SELECT value, created FROM api_cache WHERE kind=? AND key=?",
            (kind, key),
        ).fetchone()
    if row is None:
        return None
    if max_age_sec is not None and (time.time() - row["created"]) > max_age_sec:
        return None
    return json.loads(row["value"])


def cache_put(kind: str, key: str, value: Any) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO api_cache (kind, key, value, created) VALUES (?,?,?,?)",
            (kind, key, json.dumps(value), time.time()),
        )


# --- Listing notes -------------------------------------------------------
def get_notes(place_id: str) -> dict:
    with connect() as conn:
        row = conn.execute(
            "SELECT place_id, status, notes, updated FROM listing_notes WHERE place_id=?",
            (place_id,),
        ).fetchone()
    return dict(row) if row else {"place_id": place_id, "status": None, "notes": None}


def get_all_notes() -> dict[str, dict]:
    with connect() as conn:
        rows = conn.execute("SELECT place_id, status, notes FROM listing_notes").fetchall()
    return {r["place_id"]: {"status": r["status"], "notes": r["notes"]} for r in rows}


def set_notes(place_id: str, status: Optional[str], notes: Optional[str]) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO listing_notes (place_id, status, notes, updated) VALUES (?,?,?,?)",
            (place_id, status, notes, time.time()),
        )
