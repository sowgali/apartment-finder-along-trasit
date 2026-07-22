"""Given a work location + budgets, find the transit stations you can reach.

A station is "reachable" if the TRANSIT time work->station is within the total
commute budget minus the walk allowance (so there's time left to walk from the
station to an apartment).  Each reachable station gets a walk radius = the
distance you can cover on foot in max_walk_min; the union of those circles is
the "reachable zone" drawn on the map.
"""
import math
from typing import Optional

from . import db, gmaps
from .config import (MAX_STATION_SEARCH_KM, PRIORITY_AGENCIES,
                     WALK_SPEED_M_PER_MIN)


def _haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    R = 6371.0
    dlat = math.radians(b[0] - a[0])
    dlng = math.radians(b[1] - a[1])
    lat1, lat2 = math.radians(a[0]), math.radians(b[0])
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def _station_lines(conn, station_id: str) -> list[str]:
    # Subway (route_type 1) reads best by its short letter/number (A, E, 7);
    # commuter rail + PATH read best by their line name (Montclair-Boonton Line,
    # "Newark - World Trade Center") since their short names are codes or blank.
    rows = conn.execute(
        """SELECT r.short_name, r.long_name, r.route_type
           FROM station_routes sr JOIN routes r ON r.id = sr.route_id
           WHERE sr.station_id = ?""",
        (station_id,),
    ).fetchall()
    labels = set()
    for row in rows:
        short, long = (row["short_name"] or "").strip(), (row["long_name"] or "").strip()
        if row["route_type"] == 1:
            label = short or long
        else:
            label = long or short
        if label:
            labels.add(label)
    return sorted(labels)


def _in_any_zone(lat: float, lng: float, zones: list) -> bool:
    for _name, la, lb, ga, gb in zones:
        if la <= lat <= lb and ga <= lng <= gb:
            return True
    return False


def reachable_stations(
    work: tuple[float, float],
    max_commute_min: float,
    max_walk_min: float,
    max_candidates: int = 120,
    agency_constraints: Optional[dict[str, dict]] = None,
) -> list[dict]:
    """Return reachable stations sorted by transit time, capped for cost.

    `agency_constraints` maps a station.agency label to a dict with optional
    keys `names` (list of name substrings) and `zones` (list of lat/lng boxes).
    A station of that agency must match the name filter (if any) AND fall in a
    zone (if any) to qualify.  agency_constraints itself None means all agencies.
    """
    walk_budget = max_walk_min          # minutes reserved for the final walk
    transit_budget = max_commute_min - walk_budget
    if transit_budget <= 0:
        return []
    walk_radius_m = max_walk_min * WALK_SPEED_M_PER_MIN

    with db.connect() as conn:
        if agency_constraints:
            agencies = list(agency_constraints)
            placeholders = ",".join("?" for _ in agencies)
            rows = conn.execute(
                f"SELECT id, name, lat, lng, agency FROM stations "
                f"WHERE agency IN ({placeholders})", agencies
            ).fetchall()
            stations = []
            for s in rows:
                c = agency_constraints[s["agency"]]
                names, zones = c.get("names"), c.get("zones")
                if names and not any(n.upper() in s["name"].upper() for n in names):
                    continue
                if zones and not _in_any_zone(s["lat"], s["lng"], zones):
                    continue
                stations.append(s)
        else:
            stations = conn.execute(
                "SELECT id, name, lat, lng, agency FROM stations"
            ).fetchall()

        # Pre-filter by straight-line distance to bound Routes API spend.
        # A rough upper bound on how far transit could take you in the budget.
        max_km = min(MAX_STATION_SEARCH_KM, transit_budget * 1.5)
        within = []
        for s in stations:
            d = _haversine_km(work, (s["lat"], s["lng"]))
            if d <= max_km:
                within.append((d, s))
        within.sort(key=lambda x: x[0])
        # Always keep the (few) priority cross-state hubs; cap the rest so the
        # large subway set can't crowd NJ/PATH out of the candidate list.
        priority = [t for t in within if t[1]["agency"] in PRIORITY_AGENCIES]
        other = [t for t in within if t[1]["agency"] not in PRIORITY_AGENCIES]
        candidates = priority + other[: max(0, max_candidates - len(priority))]

        reachable = []
        for _d, s in candidates:
            minutes = gmaps.transit_minutes(work, (s["lat"], s["lng"]))
            if minutes is None or minutes > transit_budget:
                continue
            reachable.append({
                "id": s["id"],
                "name": s["name"],
                "lat": s["lat"],
                "lng": s["lng"],
                "agency": s["agency"],
                "lines": _station_lines(conn, s["id"]),
                "transitMin": minutes,
                "walkRadius": walk_radius_m,
            })

    reachable.sort(key=lambda r: r["transitMin"])
    return reachable
