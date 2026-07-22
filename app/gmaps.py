"""Thin, cached client for the Google Maps Platform APIs we use.

Every outbound call is cached in SQLite (api_cache) so re-running a search
doesn't re-bill.  Kinds: geocode, transit, nearby, text, details.
"""
from typing import Optional

import httpx

from . import db
from .config import GOOGLE_MAPS_API_KEY

_TIMEOUT = 30
_CACHE_TTL = 60 * 60 * 24 * 14  # 14 days


def _key_required() -> str:
    if not GOOGLE_MAPS_API_KEY:
        raise RuntimeError("GOOGLE_MAPS_API_KEY is not set (see .env.example)")
    return GOOGLE_MAPS_API_KEY


# --- Geocoding -----------------------------------------------------------
def geocode(address: str) -> Optional[dict]:
    """Return {lat, lng, formatted} for an address, or None."""
    cached = db.cache_get("geocode", address, _CACHE_TTL)
    if cached is not None:
        return cached or None
    r = httpx.get(
        "https://maps.googleapis.com/maps/api/geocode/json",
        params={"address": address, "key": _key_required()},
        timeout=_TIMEOUT,
    )
    r.raise_for_status()
    data = r.json()
    status = data.get("status")
    if status == "OK" and data.get("results"):
        top = data["results"][0]
        loc = top["geometry"]["location"]
        result = {"lat": loc["lat"], "lng": loc["lng"],
                  "formatted": top.get("formatted_address", address)}
        db.cache_put("geocode", address, result)
        return result
    if status == "ZERO_RESULTS":            # definitive "no such place" — cache it
        db.cache_put("geocode", address, {})
        return None
    return None                              # transient error (quota etc.) — don't cache


# --- Transit time (Routes API) ------------------------------------------
def transit_minutes(origin: tuple[float, float], dest: tuple[float, float]) -> Optional[float]:
    """Door-to-door TRANSIT duration in minutes between two lat/lng points."""
    key = f"{origin[0]:.5f},{origin[1]:.5f}->{dest[0]:.5f},{dest[1]:.5f}"
    cached = db.cache_get("transit", key, _CACHE_TTL)
    if cached is not None:
        return cached.get("minutes")
    body = {
        "origin": {"location": {"latLng": {"latitude": origin[0], "longitude": origin[1]}}},
        "destination": {"location": {"latLng": {"latitude": dest[0], "longitude": dest[1]}}},
        "travelMode": "TRANSIT",
    }
    r = httpx.post(
        "https://routes.googleapis.com/directions/v2:computeRoutes",
        headers={"X-Goog-Api-Key": _key_required(),
                 "X-Goog-FieldMask": "routes.duration"},
        json=body, timeout=_TIMEOUT,
    )
    if r.status_code != 200:                 # quota/error — don't cache, allow retry
        return None
    routes = r.json().get("routes") or []
    minutes = None
    if routes:
        dur = routes[0].get("duration", "")  # e.g. "1234s"
        if dur.endswith("s"):
            minutes = round(int(dur[:-1]) / 60, 1)
    db.cache_put("transit", key, {"minutes": minutes})
    return minutes


# --- Places (New) --------------------------------------------------------
_PLACE_FIELDS = "places.id,places.displayName,places.location,places.formattedAddress,places.types"


def places_nearby(lat: float, lng: float, radius_m: float, included_types: list[str]) -> list[dict]:
    key = f"{lat:.5f},{lng:.5f},{int(radius_m)},{','.join(sorted(included_types))}"
    cached = db.cache_get("nearby", key, _CACHE_TTL)
    if cached is not None:
        return cached
    body = {
        "includedTypes": included_types,
        "maxResultCount": 20,
        "locationRestriction": {"circle": {
            "center": {"latitude": lat, "longitude": lng}, "radius": radius_m}},
    }
    r = httpx.post(
        "https://places.googleapis.com/v1/places:searchNearby",
        headers={"X-Goog-Api-Key": _key_required(), "X-Goog-FieldMask": _PLACE_FIELDS},
        json=body, timeout=_TIMEOUT,
    )
    if r.status_code != 200:                 # quota/error — don't cache, allow retry
        return []
    places = r.json().get("places", [])
    db.cache_put("nearby", key, places)
    return places


def places_text(query: str, lat: float, lng: float, radius_m: float) -> list[dict]:
    key = f"{query}|{lat:.5f},{lng:.5f},{int(radius_m)}"
    cached = db.cache_get("text", key, _CACHE_TTL)
    if cached is not None:
        return cached
    body = {
        "textQuery": query,
        "maxResultCount": 20,
        "locationBias": {"circle": {
            "center": {"latitude": lat, "longitude": lng}, "radius": radius_m}},
    }
    r = httpx.post(
        "https://places.googleapis.com/v1/places:searchText",
        headers={"X-Goog-Api-Key": _key_required(), "X-Goog-FieldMask": _PLACE_FIELDS},
        json=body, timeout=_TIMEOUT,
    )
    if r.status_code != 200:                 # quota/error — don't cache, allow retry
        return []
    places = r.json().get("places", [])
    db.cache_put("text", key, places)
    return places


_DETAIL_FIELDS = ("id,displayName,formattedAddress,location,internationalPhoneNumber,"
                  "nationalPhoneNumber,websiteUri,rating,userRatingCount,googleMapsUri")


def place_details(place_id: str) -> dict:
    cached = db.cache_get("details", place_id, _CACHE_TTL)
    if cached is not None:
        return cached
    r = httpx.get(
        f"https://places.googleapis.com/v1/places/{place_id}",
        headers={"X-Goog-Api-Key": _key_required(), "X-Goog-FieldMask": _DETAIL_FIELDS},
        timeout=_TIMEOUT,
    )
    if r.status_code != 200:                 # quota/error — don't cache, allow retry
        return {}
    data = r.json()
    db.cache_put("details", place_id, data)
    return data
