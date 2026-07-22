"""Discover residences near reachable stations and enrich with contact info.

Broad residential net: Places (New) `searchNearby` on residential building
types + a few `searchText` passes for types Places has no category for
(townhomes, lofts, homes).  Results are deduped by place_id, enriched with
phone/website via Place Details, and (optionally) filtered by a precise
door-to-door transit check.
"""
import math
from typing import Optional

from . import gmaps
from .config import WALK_SPEED_M_PER_MIN

RESIDENTIAL_TYPES = [
    "apartment_complex",
    "apartment_building",
    "condominium_complex",
    "housing_complex",
]
# One text pass to catch types Places has no category for (houses/townhomes/
# lofts); kept to a single query to limit Places cost. The nearby-search above
# already covers apartment/condo/housing buildings.
TEXT_QUERIES = ["townhomes and houses for rent"]


def _haversine_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    R = 6371000.0
    dlat = math.radians(b[0] - a[0])
    dlng = math.radians(b[1] - a[1])
    lat1, lat2 = math.radians(a[0]), math.radians(b[0])
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlng / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


def _loc(place: dict) -> Optional[tuple[float, float]]:
    loc = place.get("location") or {}
    if "latitude" in loc and "longitude" in loc:
        return (loc["latitude"], loc["longitude"])
    return None


def discover(
    work: tuple[float, float],
    stations: list[dict],
    max_walk_min: float,
    max_commute_min: float,
    verify_commute: bool = False,
) -> list[dict]:
    """Return residences near the reachable stations, enriched + filtered."""
    walk_radius_m = max_walk_min * WALK_SPEED_M_PER_MIN

    # 1. Gather raw candidates near each station, remembering the nearest station.
    raw: dict[str, dict] = {}  # place_id -> minimal place + station link
    for st in stations:
        center = (st["lat"], st["lng"])
        found = gmaps.places_nearby(center[0], center[1], walk_radius_m, RESIDENTIAL_TYPES)
        for q in TEXT_QUERIES:
            found += gmaps.places_text(q, center[0], center[1], walk_radius_m)
        for p in found:
            pid = p.get("id")
            loc = _loc(p)
            if not pid or loc is None:
                continue
            walk_m = _haversine_m(center, loc)
            if walk_m > walk_radius_m:
                continue
            walk_min = round(walk_m / WALK_SPEED_M_PER_MIN, 1)
            prev = raw.get(pid)
            if prev is None or walk_min < prev["walkMin"]:
                raw[pid] = {
                    "place": p,
                    "loc": loc,
                    "walkMin": walk_min,
                    "station": st["name"],
                    "lines": st["lines"],
                    "stationTransitMin": st["transitMin"],
                }

    # 2. Build results from the (free-with-the-search) fields only.  Contact
    # details (phone/website — the priciest Places SKU) are fetched lazily per
    # listing via place_contact() when the user opens one, not for every result.
    results = []
    for pid, item in raw.items():
        loc = item["loc"]
        commute_min = round(item["stationTransitMin"] + item["walkMin"], 1)
        if verify_commute:
            precise = gmaps.transit_minutes(loc, work)
            if precise is not None:
                commute_min = precise
                if commute_min > max_commute_min:
                    continue
        place = item["place"]
        name = (place.get("displayName") or {}).get("text", "")
        results.append({
            "placeId": pid,
            "name": name,
            "address": place.get("formattedAddress", ""),
            "lat": loc[0],
            "lng": loc[1],
            "types": place.get("types", []),
            "station": item["station"],
            "lines": item["lines"],
            "walkMin": item["walkMin"],
            "commuteMin": commute_min,
        })

    results.sort(key=lambda r: r["commuteMin"])
    return results


def place_contact(place_id: str) -> dict:
    """Lazily fetch contact/detail fields for a single place (called on demand
    when the user opens a listing) — this is the only place we hit the pricey
    Place Details SKU."""
    d = gmaps.place_details(place_id)
    return {
        "placeId": place_id,
        "phone": d.get("nationalPhoneNumber") or d.get("internationalPhoneNumber"),
        "website": d.get("websiteUri"),
        "mapsUri": d.get("googleMapsUri"),
        "rating": d.get("rating"),
        "ratingCount": d.get("userRatingCount"),
        "name": (d.get("displayName") or {}).get("text"),
        "address": d.get("formattedAddress"),
    }
