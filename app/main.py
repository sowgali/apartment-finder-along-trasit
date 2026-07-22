"""FastAPI app: serves the dashboard and the /search + /notes API."""
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import db, gmaps, places, reachability
from .config import (AGENCY_GEO_ZONES, AGENCY_GROUPS, AGENCY_STATION_FILTERS,
                     DEFAULT_AGENCY_GROUPS, DEFAULT_MAX_COMMUTE_MIN,
                     DEFAULT_MAX_WALK_MIN, GOOGLE_MAPS_BROWSER_KEY, WEB_DIR)

app = FastAPI(title="Transit Apartment Finder")


@app.on_event("startup")
def _startup() -> None:
    db.init_db()


# --- Models --------------------------------------------------------------
class SearchRequest(BaseModel):
    address: str
    maxWalkMin: float = DEFAULT_MAX_WALK_MIN
    maxCommuteMin: float = DEFAULT_MAX_COMMUTE_MIN
    verifyCommute: bool = False
    maxStations: int = 120
    agencyGroups: Optional[list[str]] = None   # e.g. ["Subway","PATH","NJ Transit"]


class NotesRequest(BaseModel):
    status: Optional[str] = None
    notes: Optional[str] = None


# --- API -----------------------------------------------------------------
@app.get("/api/config")
def api_config() -> dict:
    """Expose the browser Maps key + defaults to the frontend."""
    return {
        "browserKey": GOOGLE_MAPS_BROWSER_KEY,
        "defaults": {"maxWalkMin": DEFAULT_MAX_WALK_MIN,
                     "maxCommuteMin": DEFAULT_MAX_COMMUTE_MIN},
        "agencyGroups": list(AGENCY_GROUPS.keys()),
        "defaultAgencyGroups": DEFAULT_AGENCY_GROUPS,
    }


@app.post("/api/search")
def api_search(req: SearchRequest) -> dict:
    with db.connect() as conn:
        (n_stations,) = conn.execute("SELECT COUNT(*) FROM stations").fetchone()
    if not n_stations:
        raise HTTPException(400, "No transit data loaded. Run: python -m app.gtfs_ingest")

    try:
        work = gmaps.geocode(req.address)
    except RuntimeError as exc:
        raise HTTPException(400, str(exc))
    if not work:
        raise HTTPException(404, f"Could not geocode address: {req.address!r}")
    work_pt = (work["lat"], work["lng"])

    # Expand the picked toggle groups into GTFS agency labels, applying any
    # per-group restriction: NJ Transit -> gateway hubs (by name), Subway ->
    # commuter-core zones (by geo box).
    groups = req.agencyGroups if req.agencyGroups is not None else DEFAULT_AGENCY_GROUPS
    agency_constraints: dict = {}
    for g in groups:
        constraint = {"names": AGENCY_STATION_FILTERS.get(g),
                      "zones": AGENCY_GEO_ZONES.get(g)}
        for a in AGENCY_GROUPS.get(g, []):
            agency_constraints[a] = constraint

    stations = reachability.reachable_stations(
        work_pt, req.maxCommuteMin, req.maxWalkMin, req.maxStations,
        agency_constraints or None)
    apartments = places.discover(
        work_pt, stations, req.maxWalkMin, req.maxCommuteMin, req.verifyCommute)

    notes = db.get_all_notes()
    for a in apartments:
        a.update(notes.get(a["placeId"], {"status": None, "notes": None}))

    return {
        "work": {"lat": work["lat"], "lng": work["lng"], "formatted": work["formatted"]},
        "reachableStations": stations,
        "apartments": apartments,
    }


@app.get("/api/place/{place_id}")
def api_place_contact(place_id: str) -> dict:
    """On-demand contact/detail lookup for one listing (Place Details SKU)."""
    try:
        return places.place_contact(place_id)
    except RuntimeError as exc:
        raise HTTPException(400, str(exc))


@app.get("/api/notes/{place_id}")
def api_get_notes(place_id: str) -> dict:
    return db.get_notes(place_id)


@app.post("/api/notes/{place_id}")
def api_set_notes(place_id: str, body: NotesRequest) -> dict:
    db.set_notes(place_id, body.status, body.notes)
    return db.get_notes(place_id)


# --- Static frontend -----------------------------------------------------
@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


app.mount("/", StaticFiles(directory=WEB_DIR), name="web")
