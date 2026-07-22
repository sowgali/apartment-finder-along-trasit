/* Transit Apartment Finder — dashboard logic. */
"use strict";

let map, workMarker;
let stationCircles = [];
let aptMarkers = {};       // placeId -> google.maps.Marker
let infoWindow;
let lastData = null;
let sortKey = "commuteMin", sortDir = 1;
let selectedId = null;

const $ = (id) => document.getElementById(id);

// --- Bootstrap: load config, then the Google Maps JS API ----------------
async function boot() {
  const cfg = await (await fetch("/api/config")).json();
  $("walk").value = cfg.defaults.maxWalkMin; $("walkVal").textContent = cfg.defaults.maxWalkMin;
  $("commute").value = cfg.defaults.maxCommuteMin; $("commuteVal").textContent = cfg.defaults.maxCommuteMin;
  renderAgencies(cfg.agencyGroups || [], cfg.defaultAgencyGroups || []);

  window.__initMap = initMap;
  const s = document.createElement("script");
  s.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(cfg.browserKey)}&callback=__initMap`;
  s.async = true;
  document.head.appendChild(s);
}

function renderAgencies(groups, defaults) {
  const box = $("agencies");
  box.innerHTML = "";
  for (const g of groups) {
    const lab = document.createElement("label");
    const cb = document.createElement("input");
    cb.type = "checkbox"; cb.value = g; cb.checked = defaults.includes(g);
    lab.appendChild(cb);
    lab.appendChild(document.createTextNode(g));
    box.appendChild(lab);
  }
}

function selectedAgencies() {
  return [...document.querySelectorAll("#agencies input:checked")].map((c) => c.value);
}

function initMap() {
  map = new google.maps.Map($("map"), {
    center: { lat: 40.7128, lng: -74.006 }, zoom: 11,
    mapTypeControl: false, streetViewControl: false,
    styles: [{ elementType: "geometry", stylers: [{ color: "#1d2433" }] },
             { elementType: "labels.text.fill", stylers: [{ color: "#8a97b2" }] },
             { elementType: "labels.text.stroke", stylers: [{ color: "#0f1420" }] },
             { featureType: "water", stylers: [{ color: "#0c1120" }] },
             { featureType: "road", elementType: "geometry", stylers: [{ color: "#2a3552" }] },
             { featureType: "poi", stylers: [{ visibility: "off" }] }] ,
  });
  infoWindow = new google.maps.InfoWindow();
  wireInputs();
}

// --- UI wiring ----------------------------------------------------------
function wireInputs() {
  $("walk").oninput = (e) => ($("walkVal").textContent = e.target.value);
  $("commute").oninput = (e) => ($("commuteVal").textContent = e.target.value);
  $("go").onclick = runSearch;
  $("address").addEventListener("keydown", (e) => { if (e.key === "Enter") runSearch(); });
  $("fText").oninput = render;
  $("fStatus").onchange = render;
  // "show contact" in a row → fetch that listing's details on demand.
  $("rows").addEventListener("click", (e) => {
    const el = e.target.closest(".loadc");
    if (!el) return;
    e.stopPropagation();
    const a = lastData && lastData.apartments.find((x) => x.placeId === el.dataset.id);
    if (a) loadDetails(a);
  });
  document.querySelectorAll("th[data-k]").forEach((th) => {
    th.onclick = () => {
      const k = th.dataset.k;
      if (sortKey === k) sortDir = -sortDir; else { sortKey = k; sortDir = 1; }
      render();
    };
  });
}

async function runSearch() {
  const address = $("address").value.trim();
  if (!address) { $("address").focus(); return; }
  $("go").disabled = true;
  setStatus("Searching transit lines, reachable stations, and apartments… (first run can take a bit)");
  try {
    const res = await fetch("/api/search", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        address,
        maxWalkMin: Number($("walk").value),
        maxCommuteMin: Number($("commute").value),
        verifyCommute: $("verify").checked,
        agencyGroups: selectedAgencies(),
      }),
    });
    if (!res.ok) { const e = await res.json().catch(() => ({})); throw new Error(e.detail || res.statusText); }
    lastData = await res.json();
    drawMap();
    render();
  } catch (err) {
    setStatus("⚠️ " + err.message);
  } finally {
    $("go").disabled = false;
  }
}

// --- Map drawing --------------------------------------------------------
function drawMap() {
  stationCircles.forEach((c) => c.setMap(null)); stationCircles = [];
  Object.values(aptMarkers).forEach((m) => m.setMap(null)); aptMarkers = {};
  if (workMarker) workMarker.setMap(null);

  const w = lastData.work;
  workMarker = new google.maps.Marker({
    position: { lat: w.lat, lng: w.lng }, map,
    title: "Work: " + w.formatted,
    icon: { path: google.maps.SymbolPath.CIRCLE, scale: 9, fillColor: "#ff5c7a",
            fillOpacity: 1, strokeColor: "#fff", strokeWeight: 2 },
  });

  const bounds = new google.maps.LatLngBounds();
  bounds.extend(workMarker.getPosition());

  lastData.reachableStations.forEach((st) => {
    const c = new google.maps.Circle({
      map, center: { lat: st.lat, lng: st.lng }, radius: st.walkRadius,
      fillColor: "#4f8cff", fillOpacity: 0.10, strokeColor: "#4f8cff",
      strokeOpacity: 0.35, strokeWeight: 1,
    });
    stationCircles.push(c);
    bounds.union(c.getBounds());
  });

  lastData.apartments.forEach((a) => {
    const m = new google.maps.Marker({
      position: { lat: a.lat, lng: a.lng }, map, title: a.name,
      icon: { path: google.maps.SymbolPath.CIRCLE, scale: 5, fillColor: "#2ecc71",
              fillOpacity: 0.95, strokeColor: "#0f1420", strokeWeight: 1 },
    });
    m.addListener("click", () => selectApt(a.placeId, true));
    aptMarkers[a.placeId] = m;
    bounds.extend(m.getPosition());
  });

  if (!bounds.isEmpty()) map.fitBounds(bounds, 60);
}

function infoHtml(a) {
  let contact;
  if (a._details) {
    const site = a.website ? `<a href="${a.website}" target="_blank" rel="noopener">website</a>` : "";
    const tel = a.phone ? `<a href="tel:${a.phone}">${a.phone}</a>` : "";
    const gm = a.mapsUri ? `<a href="${a.mapsUri}" target="_blank" rel="noopener">maps</a>` : "";
    contact = [tel, site, gm].filter(Boolean).join(" · ") || "no contact info listed";
  } else {
    contact = "<span style='color:#888'>loading contact…</span>";
  }
  return `<div style="color:#111;max-width:230px">
    <b>${escapeHtml(a.name || "Residence")}</b><br>
    <span style="color:#555">${escapeHtml(a.address || "")}</span><br>
    ~${a.commuteMin} min commute · ${a.walkMin} min walk<br>
    ${contact}</div>`;
}

// Contact links for a table row: a cheap "show contact" trigger until the
// per-listing Place Details call has run, then the actual phone/website/map.
function contactLinks(a) {
  if (!a._details) {
    return a._loading ? '<span class="muted">loading…</span>'
                      : `<span class="loadc" data-id="${a.placeId}">show contact</span>`;
  }
  const parts = [
    a.phone ? `<a href="tel:${a.phone}">${escapeHtml(a.phone)}</a>` : "",
    a.website ? `<a href="${a.website}" target="_blank" rel="noopener">site</a>` : "",
    a.mapsUri ? `<a href="${a.mapsUri}" target="_blank" rel="noopener">map</a>` : "",
  ].filter(Boolean).join("<br>");
  return parts || '<span class="muted">none listed</span>';
}

function ratingHtml(a) {
  return a.rating ? `${a.rating}★ <span class="muted">(${a.ratingCount || 0})</span>` : "—";
}

async function loadDetails(a) {
  if (a._details || a._loading) return;
  a._loading = true; updateRowContact(a);
  try {
    const d = await (await fetch(`/api/place/${encodeURIComponent(a.placeId)}`)).json();
    Object.assign(a, { phone: d.phone, website: d.website, mapsUri: d.mapsUri,
                       rating: d.rating, ratingCount: d.ratingCount, _details: true });
  } catch (e) { a._details = true; }
  a._loading = false;
  updateRowContact(a);
  if (selectedId === a.placeId && aptMarkers[a.placeId]) infoWindow.setContent(infoHtml(a));
}

function updateRowContact(a) {
  const tr = document.querySelector(`tr.apt[data-id="${CSS.escape(a.placeId)}"]`);
  if (!tr) return;
  tr.children[4].innerHTML = ratingHtml(a);   // rating cell
  tr.children[5].innerHTML = contactLinks(a); // contact cell
}

function selectApt(placeId, fromMap) {
  selectedId = placeId;
  const a = lastData.apartments.find((x) => x.placeId === placeId);
  if (!a) return;
  const m = aptMarkers[placeId];
  if (m) { infoWindow.setContent(infoHtml(a)); infoWindow.open(map, m); if (fromMap) map.panTo(m.getPosition()); }
  document.querySelectorAll("tr.apt").forEach((tr) =>
    tr.classList.toggle("sel", tr.dataset.id === placeId));
  const row = document.querySelector(`tr.apt[data-id="${CSS.escape(placeId)}"]`);
  if (row && !fromMap) row.scrollIntoView({ block: "nearest" });
  if (row && fromMap) row.scrollIntoView({ block: "center" });
  // Opening a listing IS the signal to spend a Place Details call.
  loadDetails(a);
}

// --- Table rendering ----------------------------------------------------
function currentRows() {
  if (!lastData) return [];
  const q = $("fText").value.trim().toLowerCase();
  const stat = $("fStatus").value;
  let rows = lastData.apartments.filter((a) => {
    if (q && !(`${a.name} ${a.address}`.toLowerCase().includes(q))) return false;
    if ($("fStatus").selectedIndex === 1 && (a.status)) return false; // "— none —"
    if (stat && a.status !== stat) return false;
    return true;
  });
  rows.sort((x, y) => {
    let vx = x[sortKey], vy = y[sortKey];
    if (typeof vx === "string" || typeof vy === "string") { vx = (vx || "").toString().toLowerCase(); vy = (vy || "").toString().toLowerCase(); }
    if (vx == null) vx = Infinity; if (vy == null) vy = Infinity;
    return (vx < vy ? -1 : vx > vy ? 1 : 0) * sortDir;
  });
  return rows;
}

function render() {
  if (!lastData) return;
  const rows = currentRows();
  $("filters").hidden = false;
  $("tbl").hidden = false;
  const n = lastData.apartments.length;
  $("count").textContent = `${rows.length} of ${n} shown · ${lastData.reachableStations.length} reachable stations`;
  setStatus(n === 0
    ? "No residences found within those limits. Try raising max commute or walk time."
    : "");
  const tb = $("rows");
  tb.innerHTML = "";
  for (const a of rows) tb.appendChild(rowEl(a));
}

function rowEl(a) {
  const tr = document.createElement("tr");
  tr.className = "apt" + (a.placeId === selectedId ? " sel" : "");
  tr.dataset.id = a.placeId;
  tr.onclick = (e) => { if (e.target.closest(".note,.status,.loadc,a")) return; selectApt(a.placeId, false); };

  const lines = (a.lines || []).map((l) => `<span>${escapeHtml(l)}</span>`).join("");

  tr.innerHTML = `
    <td>${escapeHtml(a.name || "Residence")}<br><span class="muted">${escapeHtml(a.address || "")}</span></td>
    <td class="num">${a.commuteMin}m</td>
    <td class="num">${a.walkMin}m</td>
    <td><span class="muted">${escapeHtml(a.station || "")}</span><div class="lines">${lines}</div></td>
    <td class="num">${ratingHtml(a)}</td>
    <td>${contactLinks(a)}</td>
    <td></td>`;

  const td = tr.lastElementChild;
  const sel = document.createElement("select");
  sel.className = "status status-" + (a.status || "");
  for (const [v, label] of [["", "—"], ["contacted", "contacted"], ["toured", "toured"], ["skip", "skip"]]) {
    const o = document.createElement("option"); o.value = v; o.textContent = label;
    if ((a.status || "") === v) o.selected = true; sel.appendChild(o);
  }
  const note = document.createElement("textarea");
  note.className = "note"; note.placeholder = "notes…"; note.value = a.notes || "";
  const save = () => saveNotes(a, sel.value || null, note.value || null);
  sel.onchange = save; note.onblur = save;
  td.appendChild(sel); td.appendChild(note);
  return tr;
}

async function saveNotes(a, status, notes) {
  a.status = status; a.notes = notes;
  await fetch(`/api/notes/${encodeURIComponent(a.placeId)}`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ status, notes }),
  });
}

// --- helpers ------------------------------------------------------------
function setStatus(msg) { const s = $("status"); s.hidden = !msg; s.textContent = msg || ""; }
function escapeHtml(s) { return (s || "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }

boot();
