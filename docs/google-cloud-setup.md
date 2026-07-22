# Google Cloud setup — free tier + hard budget stops

This app calls the Google Maps Platform (Geocoding, Routes, Places, Maps
JavaScript). Google **requires a billing account with a credit card** even to
use the free tier — but you can configure things so you are **never actually
charged**. This guide sets that up.

> **The one thing to understand:** In Google Cloud, a **Budget** only sends
> *email alerts*. It does **not** stop spending. The real hard stop is a
> per-API **Quota cap** (requests/day). This guide uses quota caps as the
> primary control and adds an optional automated billing kill-switch for total
> peace of mind.

---

## 1. How Maps Platform billing works now (since March 1, 2025)

- The old **$200/month credit is gone**. Instead, **each API SKU has its own
  free monthly cap**, resetting on the 1st (Pacific time):
  - **Essentials** SKUs (Maps JavaScript / Dynamic Maps, Geocoding, Routes:
    Compute Routes): **~10,000 free calls/month**
  - **Pro** SKUs (Places Nearby Search, Text Search): **~5,000 free calls/month**
  - **Enterprise** SKUs (Place Details when you request contact fields like
    phone/website): **~1,000 free calls/month**
- Above the free cap you pay per 1,000 calls (a few $ to ~$32/1,000 depending on
  SKU). The exact free numbers are shown live on the **Quotas** page — trust that
  page over any blog.

**What this means for us:** Geocoding / Routes / the map are comfortably free.
The tight one is **Places** (especially Place Details with phone/website). The
plan below caps everything so worst case is either $0 or a tiny bounded amount.

---

## 2. Create the project

1. Go to <https://console.cloud.google.com> and sign in.
2. Top bar → project dropdown → **New Project**. Name it e.g. `apartment-finder`.
   Create, then make sure it's selected.
3. Enable the four APIs (APIs & Services → **Library**, search each → **Enable**):
   - **Geocoding API**
   - **Routes API**
   - **Places API (New)**   ← the "(New)" one, not the legacy Places API
   - **Maps JavaScript API**

## 3. Attach billing (required, card needed)

1. **Billing** → **Link a billing account** → create one, add a card.
2. If offered the **$300 / 90-day free trial**, take it — while active you
   *cannot* be auto-charged (spending stops at $300 until you manually upgrade).
   This is the safest state to start in.

## 4. Create the API key(s)

1. APIs & Services → **Credentials** → **Create credentials → API key**.
2. Click the key → **Edit**:
   - **Application restrictions:** *None* for local dev (or *IP addresses* → your
     IP). This key stays server-side in your `.env`.
   - **API restrictions:** *Restrict key* → select **Geocoding, Routes,
     Places API (New), Maps JavaScript**. This prevents a leaked key from being
     used for anything else.
3. Put it in `.env` as `GOOGLE_MAPS_API_KEY`.
4. *(Optional, more secure)* Make a **second** key restricted by **HTTP referrer**
   = `http://localhost:8000/*` and to **Maps JavaScript API** only, and set it as
   `GOOGLE_MAPS_BROWSER_KEY`. The browser map uses this one (browser keys are
   visible in page source, so scoping it tightly limits abuse).

---

## 5. THE HARD STOP: per-API quota caps

This is what actually prevents runaway charges.

1. Go to **Google Maps Platform → Quotas**
   (<https://console.cloud.google.com/google/maps-apis/quotas>).
2. Use the **API** dropdown to pick each API, and set **"Requests per day"**
   (and per-minute if shown). When a daily cap is hit, the API returns errors
   (429 / `OVER_QUERY_LIMIT`) for the rest of the day instead of billing.

### Option A — "never pay a cent" (conservative)
Set daily caps so a full month stays under each free cap (≈ free cap ÷ 30):

| API | Free ~/month | Daily cap to stay free |
|---|---|---|
| Maps JavaScript API | 10,000 | **300/day** |
| Geocoding API | 10,000 | **100/day** |
| Routes API | 10,000 | **300/day** |
| Places API (New) | 5,000 (details lower) | **150/day** |

Trade-off: a big first-time search can use a few hundred Places calls, so 150/day
may only allow one large search per day. Caching makes repeats free, so in
practice you tune a search once and re-run it for free.

### Option B — "tiny bounded budget" (more usable)
Allow a little overage but cap the daily damage. Set, e.g., Places **400/day**,
Routes **800/day**, Geocoding **200/day**, Maps JS **1,000/day**. Even if you
blew entirely past the free tier (you usually won't), the daily *cost* is bounded
by `cap × per-call price` — a few dollars/day maximum, and it physically stops at
the cap. Combine with Option C so it can never run for many days unnoticed.

> Quota enforcement has slight latency, so leave a little headroom vs. the exact
> free number.

---

## 6. Budget alert (notification only — still set it)

Budgets don't stop spending, but they tell you fast:

1. **Billing → Budgets & alerts → Create budget**.
2. Scope to this project, amount **$1** (or $5).
3. Alert thresholds at **50 / 90 / 100%** → emails you.
4. Check the box **"Connect a Pub/Sub topic to this budget"** if you plan to do
   Option C — it feeds the kill-switch.

## 7. (Optional) Nuclear kill-switch: auto-disable billing

The *only* way to make spending truly stop everything (not just one API) is to
disable the billing account programmatically when the budget is exceeded:

1. Budget (step 6) → connect a **Pub/Sub topic**, e.g. `billing-stop`.
2. Deploy a small **Cloud Function** subscribed to that topic that calls
   `billingAccounts.projects.updateBillingInfo` with an empty billing account to
   **detach billing** from the project. Google's official sample:
   <https://cloud.google.com/billing/docs/how-to/notify#cap_disable_billing_to_stop_usage>
3. Grant the function's service account the **Billing Account Administrator** role.

When the budget trips, billing detaches and *all* paid API calls stop. (You
re-link billing manually to resume.) Overkill for personal use if you've set
quota caps in step 5, but it's the belt-and-suspenders option.

---

## 8. Reduce this app's usage (so caps are rarely hit)

The app is already optimized for the free tier:

- **Contact details (phone/website) are fetched only when you open a listing** —
  a search costs **zero** Place Details calls (the priciest SKU). You spend one
  detail call per listing you actually click.
- **One** text search per station (not three), plus the nearby search.
- **"Verify each commute" is off by default** — uses a fast station+walk estimate
  and skips per-listing Routes calls. Turn it on only when you want exact times.
- Every Google response is cached in `app/data/transit.sqlite`, so re-running the
  same search costs **$0**. Delete that file only to force-refresh.
- Station anchors are already limited (Manhattan <125th, LIC, Downtown Brooklyn,
  NJ gateway hubs), which keeps searches small. Lower **max commute / max walk**
  to shrink them further.

---

## Quick checklist

- [ ] Project created, 4 APIs enabled
- [ ] Billing linked (ideally on the $300 free-trial credit to start)
- [ ] API key(s) created, **API-restricted**, saved in `.env`
- [ ] **Quota caps set per API** (step 5) ← the real hard stop
- [ ] $1 budget alert created (step 6)
- [ ] *(optional)* billing kill-switch function (step 7)
