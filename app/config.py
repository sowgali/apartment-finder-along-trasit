"""Configuration: paths, API key, GTFS feed sources, tuning constants."""
import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# --- Paths ---------------------------------------------------------------
APP_DIR = Path(__file__).resolve().parent
DATA_DIR = APP_DIR / "data"
FEEDS_DIR = DATA_DIR / "feeds"           # downloaded/placed GTFS zips
DB_PATH = DATA_DIR / "transit.sqlite"
WEB_DIR = APP_DIR.parent / "web"

DATA_DIR.mkdir(exist_ok=True)
FEEDS_DIR.mkdir(exist_ok=True)

# --- Google Maps Platform ------------------------------------------------
GOOGLE_MAPS_API_KEY = os.getenv("GOOGLE_MAPS_API_KEY", "")
GOOGLE_MAPS_BROWSER_KEY = os.getenv("GOOGLE_MAPS_BROWSER_KEY") or GOOGLE_MAPS_API_KEY

# --- GTFS feeds ----------------------------------------------------------
# Each feed: (agency label, filename in FEEDS_DIR, download url or None).
# All feeds auto-download.  MTA comes from its own S3; PATH and NJ Transit have
# no stable public URL of their own (NJ Transit moved behind a developer login),
# so we pull them from MobilityData's stable public mirror (mdb-latest), which
# tracks the agency feeds daily.  To use a manually downloaded zip instead, just
# drop it in app/data/feeds/ under the given filename and it takes precedence.
_MDB = "https://storage.googleapis.com/storage/v1/b/mdb-latest/o/{}?alt=media"
GTFS_FEEDS = [
    ("MTA Subway", "mta_subway.zip",
     "https://rrgtfsfeeds.s3.amazonaws.com/gtfs_subway.zip"),
    ("Metro-North", "mnr.zip",
     "https://rrgtfsfeeds.s3.amazonaws.com/gtfsmnr.zip"),
    ("LIRR", "lirr.zip",
     "https://rrgtfsfeeds.s3.amazonaws.com/gtfslirr.zip"),
    ("PATH", "path.zip",
     _MDB.format("us-new-jersey-port-authority-trans-hudson-path-gtfs-517.zip")),
    ("NJ Transit Rail", "njt_rail.zip",
     _MDB.format("us-new-jersey-new-jersey-transit-nj-transit-gtfs-509.zip")),
]

# Only these GTFS route_type values are treated as "rapid/rail" transit for
# station-catchment discovery (0 tram, 1 subway, 2 rail, 12 monorail).
# Buses (type 3) generate too many low-value catchment circles for v1.
RAIL_ROUTE_TYPES = {0, 1, 2, 12}

# Which agencies' stations can anchor apartment searches, grouped into the
# toggles shown in the UI.  Keys are the labels the user picks; values are the
# station.agency labels from GTFS_FEEDS.  Commute *times* still come from Google
# (which routes multi-leg trips like PATH->subway automatically); this only
# controls which stations we search apartments around.
AGENCY_GROUPS = {
    "Subway": ["MTA Subway"],
    "PATH": ["PATH"],
    "NJ Transit": ["NJ Transit Rail"],
    "LIRR": ["LIRR"],
    "Metro-North (CT)": ["Metro-North"],
}
# Default focus: live in NJ / NYC and commute via NJ Transit or PATH + subway.
# Metro-North (CT) and LIRR are available but off by default.
DEFAULT_AGENCY_GROUPS = ["Subway", "PATH", "NJ Transit"]

# Restrict a group to a subset of its stations by name (case-insensitive
# substring).  NJ Transit has ~230 stations, but only the NYC-gateway hubs are
# worth commuting from — the rest run deep into NJ.  A group absent here uses all
# its stations.  Edit this list to add/remove NJ hubs.
AGENCY_STATION_FILTERS = {
    "NJ Transit": ["NEWARK PENN", "NEWARK BROAD", "SECAUCUS", "HOBOKEN"],
}

# Geographic zones (lat_min, lat_max, lng_min, lng_max) restricting a group's
# stations to specific areas.  Subway is limited to the commuter-friendly core:
# Manhattan below 125th St, Long Island City, and Downtown Brooklyn — excluding
# the Bronx, Staten Island, and deep Brooklyn/Queens.  A station passes if it
# falls in ANY zone.  A group absent here uses all its stations.
AGENCY_GEO_ZONES = {
    "Subway": [
        ("Lower/Mid Manhattan",   40.700, 40.770, -74.020, -73.960),
        ("Upper Manhattan <125th", 40.770, 40.813, -74.000, -73.933),
        ("Long Island City",      40.735, 40.762, -73.960, -73.918),
        ("Downtown Brooklyn",     40.680, 40.702, -74.000, -73.972),
    ],
}

# --- Tuning defaults (overridable per request) ---------------------------
DEFAULT_MAX_WALK_MIN = 10
DEFAULT_MAX_COMMUTE_MIN = 45
WALK_SPEED_M_PER_MIN = 80.0        # ~4.8 km/h
# Bound cost: only consider stations within this straight-line km of work
# before spending Routes API calls on them.
MAX_STATION_SEARCH_KM = 60.0

# Agencies whose stations must never be dropped by the candidate cap.  The
# cross-state hubs (PATH, NJ Transit) are few but are the whole point of the NJ
# option; without this they lose to the ~160 Manhattan subway stops that fill
# the nearest-N cap for a Manhattan office.
PRIORITY_AGENCIES = {"PATH", "NJ Transit Rail"}
