# Transit Apartment Finder

Find apartments (and condos, townhomes, lofts) to rent based on your **commute**,
not just what's listed on Zillow. Give it your work address; it discovers the
transit stations you can reach within a time budget — **including cross-state
options** (NYC ↔ NJ ↔ CT via PATH, NJ Transit, Metro-North, LIRR) — finds real
residential buildings within a short walk of those stations using Google Places,
and shows them on a map plus a filterable dashboard with phone/website so you can
contact leasing offices directly.

## How it works

1. **Free GTFS feeds** (MTA subway, Metro-North, LIRR, PATH, NJ Transit) are
   loaded once into SQLite → authoritative list of stations + the lines serving them.
2. **Google Geocoding** turns your work address into a point.
3. **Google Routes (transit)** computes travel time from work to each nearby
   station → the **reachable stations** (cached to avoid re-billing).
4. The **reachable zone** = walk-radius circles around those stations, drawn on the map.
5. **Google Places (New)** finds residential buildings within each circle
   (apartment/condo/housing types + a text search for townhomes/houses). Phone/
   website (the priciest Places SKU) are fetched **on demand** — only when you
   open a listing — so a search itself costs no Place Details calls.
6. A **FastAPI dashboard** renders the map + a sortable/filterable table with
   contact links and a per-place status/notes tracker.

## Setup

### 1. Install
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

### 2. Google Maps Platform key
Create a Google Cloud project with **billing enabled** and an API key, then enable:
**Geocoding API**, **Routes API**, **Places API (New)**, **Maps JavaScript API**.
Copy `.env.example` to `.env` and paste the key:
```bash
cp .env.example .env
# edit .env → GOOGLE_MAPS_API_KEY=...
```

> ⚠️ **Set hard spending caps first.** Google requires a card even for the free
> tier, and Cloud *budgets only email you — they don't stop spending*. Follow
> **[docs/google-cloud-setup.md](docs/google-cloud-setup.md)** to create the
> project on the free tier and set per-API **quota caps** (the real hard stop),
> so you're never charged pay-as-you-go.

### 3. Load transit data
```bash
python -m app.gtfs_ingest
```
This auto-downloads everything — **~978 stations across 71 lines**: MTA subway,
Metro-North, LIRR, **PATH**, and **NJ Transit Rail**. The PATH and NJ Transit
feeds come from MobilityData's stable public mirror (the agencies don't publish a
stable direct URL of their own), so full NJ ↔ NYC cross-state coverage works out
of the box — Hoboken, Journal Square, Newark, Secaucus, Metropark, etc.

(To use a manually downloaded GTFS zip instead of the mirror, drop it in
`app/data/feeds/` under the filename in `GTFS_FEEDS` — a local file takes
precedence over the download.)

### 4. Run
```bash
uvicorn app.main:app --reload
```
Open <http://localhost:8000>, enter your work address, set max walk/commute, and
click **Find apartments**.

## Notes
- **Transit toggles:** the dashboard has per-agency checkboxes (Subway, PATH,
  NJ Transit, LIRR, Metro-North). They control which stations apartments are
  searched around — default is **Subway + PATH + NJ Transit** (NJ/NYC commute,
  CT/LIRR off). Commute *times* still come from Google, which routes multi-leg
  trips (e.g. PATH→subway) automatically. Edit `DEFAULT_AGENCY_GROUPS` in
  `app/config.py` to change the defaults.
- **NJ Transit is limited to the NYC-gateway hubs** — Newark (Penn & Broad St),
  Secaucus, and Hoboken — since the other ~220 NJ Transit stations run too deep
  into New Jersey to commute from. Adjust the hub list in `AGENCY_STATION_FILTERS`
  in `app/config.py`.
- **Subway is limited to the commuter core** — Manhattan below 125th St, Long
  Island City, and Downtown Brooklyn (164 of 496 stations) — excluding the Bronx,
  Staten Island, and deep Brooklyn/Queens. Zones are lat/lng boxes in
  `AGENCY_GEO_ZONES` in `app/config.py`; add a box to include another area.
- Google Places has no rent/beds filter for residential types — those come from
  the leasing office, so the app surfaces buildings + contact info, not per-unit
  rents. Single-family homes have thinner Places coverage than apartment/condo buildings.
- Every Google call is cached in `app/data/transit.sqlite`, so re-running a
  search is fast and cheap. Delete that file to reset the cache.
- Region-agnostic by design: add other cities by putting their GTFS zips in
  `app/data/feeds/` and listing them in `app/config.py` (`GTFS_FEEDS`).

### Future
- Smoother isochrone polygons via TravelTime API or self-hosted OpenTripPlanner.
- Pluggable per-unit listing connectors (Craigslist RSS, listing APIs) to add
  live rents/availability on top of the building discovery.
