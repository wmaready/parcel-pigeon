"""Update fuel surcharges and diesel prices. Free sources first; optional keys add more.

- OnTrac: read straight from ontrac.com (no key needed).
- USPS: fuel surcharge (jet-fuel scale for Priority, diesel scale for Ground Advantage / Parcel Select) from pe.usps.com/FuelSurcharge.
- DHL Express: weekly export/import fuel surcharges read from dhl.com's U.S. surcharges page (no key needed).
- UPS and FedEx: OilPriceAPI parcel fuel endpoints if OILPRICE_API_KEY is set (free tier available).
- Diesel: U.S. EIA weekly on-highway diesel if EIA_API_KEY is set (free key from eia.gov).
- Jet fuel and crude oil: EIA's weekly spot price table (U.S. Gulf Coast jet fuel, WTI, Brent; no key needed).
Writes data/fuel.json; keeps old values when a source fails.
"""
import datetime as dt, os, re, sys
from common import load, save, get

MONTHS = {m: i for i, m in enumerate(["January","February","March","April","May","June","July","August","September","October","November","December"], 1)}


def iso(month, day, year):
    return f"{int(year):04d}-{MONTHS[month]:02d}-{int(day):02d}"


def _ontrac_rows(url):
    text = re.sub(r"<[^>]+>", " ", get(url).text)
    return re.findall(r"([A-Z][a-z]+) (\d{1,2}), (\d{4}) to [A-Z][a-z]+ \d{1,2}, \d{4}\s*\|?\s*([\d.]+)%", text)


def ontrac(fuel):
    rows = _ontrac_rows("https://www.ontrac.com/surchargesandrates/")
    hist = fuel.setdefault("hist", {}).setdefault("OnTrac", {})
    for m, d, y, pct in rows:
        if m in MONTHS:
            hist[iso(m, d, y)] = float(pct)
    return len(rows)


def ontrac_west(fuel):
    """OnTrac's West Coast fuel surcharge: same weekly bands as its national rate, read off EIA West Coast (PADD 5) diesel.
    Stored as {Monday: [pct]}."""
    rows = _ontrac_rows("https://www.ontrac.com/west-coast-fuel-surcharge")
    if not rows:
        raise ValueError("OnTrac West Coast fuel table not found")
    out = fuel.setdefault("ontrac_west", {})
    for m, d, y, pct in rows:
        if m in MONTHS:
            out[iso(m, d, y)] = [float(pct)]
    return len(rows)


def dhl_ecom(fuel):
    """DHL eCommerce sets its fuel surcharge monthly, in dollars per pound (domestic from EIA diesel, international from Gulf Coast
    jet fuel, each two months behind). Stored as {first of the month: [domestic $/lb, international $/lb]}."""
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", get("https://www.dhl.com/us-en/home/ecommerce/business-help-center/surcharge-policies.html").text))
    rows = re.findall(r"([A-Z][a-z]+) 1\s*[-\u2013]\s*\d{1,2},? (\d{4})\D{0,40}?\$\s?(\d+\.\d{2})\D{0,40}?\$\s?(\d+\.\d{2})", text)
    out = fuel.setdefault("dhl_ecom", {})
    n = 0
    for m, y, dom, intl in rows:
        if m in MONTHS:
            out[iso(m, "1", y)] = [float(dom), float(intl)]; n += 1
    if not n:
        raise ValueError("DHL eCommerce fuel surcharge table not found")
    return n


# Amazon Shipping posts no weekly rate, only a table in its Service Guide: national EIA diesel from $2.90 = 14.50%, each further
# $0.12 adds 0.25% (the guide's own example: $5.10 = 19%). The rate for a week is worked out from the diesel price posted the
# Monday before (the same one-week lag UPS and FedEx use; Amazon does not state its lag).
AMZ_BASE, AMZ_PCT, AMZ_STEP = 2.90, 14.50, 0.12


def amazon_pct(price):
    if price < AMZ_BASE:
        return None
    return AMZ_PCT + 0.25 * int((price - AMZ_BASE) / AMZ_STEP + 1e-9)


def amazon(fuel):
    out = {}
    for d, p in fuel.get("diesel") or []:
        if p is None:
            continue
        v = amazon_pct(float(p))
        if v is not None:
            out[(dt.date.fromisoformat(d) + dt.timedelta(days=7)).isoformat()] = [v]
    fuel["amazon"] = out
    return len(out)


def usps(fuel):
    """USPS posts its fuel surcharge by week (Sunday to Saturday) on pe.usps.com: one rate for Priority Mail Express and Priority
    Mail (jet fuel scale) and one for Ground Advantage and Parcel Select (diesel scale). Stored as {start date: [air, ground]}.
    The flat 8% transportation-related surcharge that ran from Apr 26, 2026 is kept as the first period."""
    out = fuel.setdefault("usps", {})
    out.setdefault("2026-04-26", [8.0, 8.0])
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", get("https://pe.usps.com/FuelSurcharge").text))
    rows = re.findall(r"(\d{2})/(\d{2})/(\d{2})\s*[-\u2013]\s*\d{2}/\d{2}/\d{2}\s*\|?\s*([\d.]+)%\s*\|?\s*([\d.]+)%", text)
    if not rows:
        raise ValueError("USPS fuel surcharge table not found on pe.usps.com")
    for m, d, y, air, gnd in rows:
        out[f"20{y}-{m}-{d}"] = [float(air), float(gnd)]
    return len(rows)


def dhl_express(fuel):
    """DHL Express posts export and import fuel surcharges by week (Monday to Sunday) on its U.S. surcharges page."""
    rows = []
    for url in ("https://www.dhl.com/us-en/home/express/products-and-solutions/products-and-services-overview/surcharges/fuel-surcharge.html",
                "https://www.dhl.com/us-en/home/express/products-and-solutions/products-and-services-overview/surcharges.html"):
        try:
            html = get(url).text
        except Exception:
            continue
        text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
        rows = re.findall(r"([A-Z][a-z]+) (\d{1,2})\s*[-\u2013]\s*(?:[A-Z][a-z]+ )?\d{1,2},? (\d{4})\s*\|?\s*([\d.]+)%\s*\|?\s*([\d.]+)%", text)
        if rows:
            break                                         # the weekly table moved to its own page in Nov 2026
    if not rows:
        raise ValueError("DHL Express weekly fuel table not found on dhl.com")
    out = fuel.setdefault("dhl", {})
    for m, d, y, exp, imp in rows:
        if m in MONTHS:
            out[iso(m, d, y)] = [float(exp), float(imp)]
    return len(rows)


def _svc_key(name):
    """OilPriceAPI's service level -> the key this app stores it under (ground, air, intlExport, intlImport, intlGround)."""
    n = (name or "").lower().replace("-", "_").replace(" ", "_")
    if "international" in n or n.startswith("intl"):
        if "export" in n: return "intlExport"
        if "import" in n: return "intlImport"
        if "ground" in n: return "intlGround"
        return None
    if "ground" in n: return "ground"
    if "air" in n or "express" in n: return "air"
    return None


def oilprice(fuel, carrier, key, fill_only=False):
    """One call for every service level (ground, air, international export / import / ground), and each level's weekly
    history once a day. Weeks already posted for next Monday are kept as upcoming weeks, never shown as this week's rate.
    fill_only: the carrier's own page was read, so only weeks the page didn't carry are added; nothing the page gave is replaced."""
    put = (lambda d, k, v: d.setdefault(k, v)) if fill_only else (lambda d, k, v: d.__setitem__(k, v))
    base = f"https://api.oilpriceapi.com/v1/fuel-surcharge/parcel/{carrier.lower()}"
    hdr = {"Authorization": f"Token {key}"}
    import requests
    today = dt.date.today().isoformat()
    r = requests.get(base + "/latest", headers=hdr, timeout=20)
    r.raise_for_status()                      # a 401/403/500 is a failure, not an empty week
    latest = r.json().get("data", {})
    cur = fuel.setdefault("current", {}).setdefault(carrier, {})
    asof = fuel.setdefault("asof", {}).setdefault(carrier, {})
    h2 = fuel.setdefault("hist2", {}).setdefault(carrier, {})
    rows = latest.get("service_levels", latest if isinstance(latest, list) else []) if isinstance(latest, dict) else latest
    levels = {}                               # this app's key -> OilPriceAPI's own service_level name
    for row in rows or []:
        raw = row.get("service_level") or row.get("name") or ""
        val = row.get("surcharge_percent")
        wk = str(row.get("effective_date") or (latest.get("effective_date") if isinstance(latest, dict) else "") or "")[:10]
        svc = _svc_key(raw)
        if svc and raw:
            levels[svc] = raw
        if val is None or not svc:
            continue
        if wk:
            put(h2.setdefault(svc, {}), wk, float(val))      # every posted week is kept, including an upcoming one
        if fill_only:
            continue
        if wk and wk > today:
            continue                                         # not this week's rate yet
        if svc in asof and asof.get(svc) and wk and wk < asof[svc]:
            continue                                         # never step back to an older week
        cur[svc] = float(val)                  # each run replaces the value (it used to keep the first air value forever)
        if wk:
            asof[svc] = wk                     # the week this value is for; the app only labels a value with a week it knows
    day = fuel.setdefault("oilprice_day", {})
    if not fill_only and day.get(carrier) == today:
        return len(rows or [])                 # the weekly history is read once a day; the free plan has a daily request cap
    r = requests.get(base + "/history", params={"service_level": levels.get("ground", "ground"), "per_page": 100}, headers=hdr, timeout=20)
    r.raise_for_status()
    hist = r.json().get("data", {}).get("history", [])
    if not hist and not fill_only:
        raise RuntimeError("the service returned no weekly history")
    h = fuel.setdefault("hist", {}).setdefault(carrier, {})
    for w in hist:
        put(h, w["effective_date"][:10], float(w["surcharge_percent"]))
        put(h2.setdefault("ground", {}), w["effective_date"][:10], float(w["surcharge_percent"]))
    got = ["ground"]
    for svc, raw in levels.items():            # air and the international services: a miss on one never fails the rest
        if svc == "ground":
            continue
        try:
            rr = requests.get(base + "/history", params={"service_level": raw, "per_page": 100}, headers=hdr, timeout=20)
            rr.raise_for_status()
            for w in rr.json().get("data", {}).get("history", []):
                if w.get("surcharge_percent") is not None and w.get("effective_date"):
                    put(h2.setdefault(svc, {}), w["effective_date"][:10], float(w["surcharge_percent"]))
            got.append(svc)
        except Exception as e:
            print(f"::warning title={carrier} {svc} history::{str(e)[:160]}")
    if not fill_only:
        day[carrier] = today
    print(f"{carrier} fuel history{' (filling gaps)' if fill_only else ''}: {', '.join(got)}")
    return len(hist)


def eia(fuel, key):
    url = ("https://api.eia.gov/v2/petroleum/pri/gnd/data/?frequency=weekly&data[0]=value"
           "&facets[series][]=EMD_EPD2D_PTE_NUS_DPG&sort[0][column]=period&sort[0][direction]=desc&length=12&api_key=" + key)
    rows = get(url).json()["response"]["data"]
    old = {d: v for d, v in fuel.get("diesel", [])}
    old.update({r["period"]: float(r["value"]) for r in rows})
    fuel["diesel"] = sorted([[d, v] for d, v in old.items()])
    return len(rows)


def eia_diesel_page(fuel, html=None):
    """No-key: EIA's weekly retail price table (the last six Mondays), row "Diesel (On-Highway) - All Types". Taken only when
    the six dates are Mondays a week apart and every price is a plausible $/gal."""
    html = html if html is not None else get("https://www.eia.gov/dnav/pet/pet_pri_gnd_dcus_nus_w.htm").text
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " | ", html))
    label = "Diesel (On-Highway) - All Types"
    i = text.find(label)
    if i < 0:
        raise RuntimeError("diesel row not found on EIA's weekly table")
    dates = [f"20{y}-{m}-{d}" for m, d, y in re.findall(r"(\d{2})/(\d{2})/(\d{2})(?!\d)", text[:i])][-6:]
    vals = [float(v) for v in re.findall(r"\|\s*(\d+\.\d{3})\s*", text[i:i + 800])[:6]]
    ok = len(dates) == 6 and len(vals) == 6 and all(dt.date.fromisoformat(d).weekday() == 0 for d in dates) \
        and all((dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days == 7 for a, b in zip(dates, dates[1:])) \
        and all(1.0 < v < 12.0 for v in vals)
    if not ok:
        raise RuntimeError(f"EIA weekly table didn't check out: dates {dates}, prices {vals}")
    old = {d: v for d, v in fuel.get("diesel", [])}
    old.update(dict(zip(dates, vals)))
    fuel["diesel"] = sorted([[d, v] for d, v in old.items()])
    return len(vals)


def fred_diesel(fuel):
    """No-key fallback: FRED's copy of the EIA weekly U.S. on-highway diesel series."""
    text = get("https://fred.stlouisfed.org/data/GASDESW.txt").text
    rows = []
    for line in text.splitlines():
        p = line.split()
        if len(p) == 2 and p[0][:4].isdigit() and p[0] >= "2016-12-26":
            try: rows.append([p[0], float(p[1])])
            except ValueError: pass
    if rows:
        old = {d: v for d, v in fuel.get("diesel", [])}
        old.update({d: v for d, v in rows})
        fuel["diesel"] = sorted([[d, v] for d, v in old.items()])
    return len(rows)


# ---------------------------------------------------------------- world events on the fuel chart (data/fuel_events.json)
EV_SWING = 0.25          # an event must sit on a diesel swing of at least this many $/gal within EV_DAYS of its date
EV_DAYS = 28
EV_MOVE = 0.30           # a weekly diesel change this big (or a new all-time high) wants an event
EV_NEAR = 14             # ...unless one is already within this many days
EV_RECENT = 60           # only moves this recent are looked at (history was checked by hand)
OIL_WORDS = re.compile(r"\b(diesel|crude|oil|OPEC|refiner(y|ies)|Hormuz|pipeline|hurricane|sanction|tanker|barrel)\b", re.I)


def _d(s):
    return dt.date.fromisoformat(s)


def ev_swing(series, d, days=EV_DAYS):
    """The largest diesel price difference inside [d - days, d + days]."""
    w = [v for x, v in series if abs((_d(x) - _d(d)).days) <= days]
    return (max(w) - min(w)) if len(w) > 1 else 0.0


def fuel_events(fuel, news, events, review, today=None):
    """Keep the chart's world events honest and current. Returns (events, notes).
    1. Every event must sit on a real move: a diesel swing of EV_SWING within EV_DAYS. One that doesn't goes to review.
    2. A recent big move (weekly change of EV_MOVE or a new all-time high) with no event near it: the robot looks in the
       published news for an oil or fuel story from that week and adds it with that story's source, marked auto, for a
       person to confirm; with no such story, it asks in review. Never writes an event without a source."""
    today = today or dt.date.today().isoformat()
    series = sorted(v for v in (fuel.get("diesel") or []) if v and v[1] is not None)
    notes = []
    if len(series) < 10:
        return events, notes
    have = lambda kind, key: any(isinstance(r, dict) and r.get("key") == key for r in review)
    for e in events:
        if ev_swing(series, e["d"]) < EV_SWING and not e.get("checked_flat"):
            key = f"fuel-event-flat|{e['d']}|{e['title'][:40]}"
            if not have("x", key):
                review.append({"type": "fuel-event", "key": key, "event": e["title"], "d": e["d"],
                               "note": f"No diesel move of ${EV_SWING:.2f} within {EV_DAYS} days of this event. Check it still belongs on the chart."})
                notes.append(f"flat: {e['title']}")
    hi, moves = 0.0, []
    for i, (d, v) in enumerate(series):
        prev = series[i - 1][1] if i else None
        if (prev is not None and abs(v - prev) >= EV_MOVE) or (hi and v > hi):
            moves.append((d, v, (v - prev) if prev is not None else 0.0, hi and v > hi))
        hi = max(hi, v)
    cut = (_d(today) - dt.timedelta(days=EV_RECENT)).isoformat()
    used = {e.get("story") for e in events if e.get("story")}
    for d, v, ch, record in [m for m in moves if m[0] >= cut]:
        if any(abs((_d(e["d"]) - _d(d)).days) <= EV_NEAR for e in events):
            continue
        lo, up = (_d(d) - dt.timedelta(days=10)).isoformat(), (_d(d) + dt.timedelta(days=3)).isoformat()
        cand = [n for n in news if lo <= (n.get("date") or "") <= up and n.get("url") and n.get("id") not in used
                and OIL_WORDS.search(n.get("title") or "") and not n.get("unconfirmed")]
        cand.sort(key=lambda n: (-(int(n.get("lvl") or 1)), n.get("date") or ""))
        if cand:
            n = cand[0]
            why = re.split(r"(?<=[.!?])\s", (n.get("sum") or "").strip())[0]
            events.append({"d": n["date"], "title": n["title"], "why": why, "src": n.get("src") or "Source", "url": n["url"],
                           "dir": "up" if ch >= 0 else "down", "story": n["id"], "auto": True, "added": today})
            used.add(n["id"])
            review.append({"type": "fuel-event", "key": f"fuel-event-auto|{n['id']}", "event": n["title"], "d": n["date"],
                           "note": f"Added to the fuel chart for diesel's {'record ' if record else ''}move the week of {d} "
                                   f"(${v:.2f}, {'+' if ch >= 0 else '−'}${abs(ch):.2f}). Confirm it explains the move."})
            notes.append(f"added: {n['title']}")
        else:
            key = f"fuel-event-missing|{d}"
            if not have("x", key):
                review.append({"type": "fuel-event", "key": key, "d": d,
                               "note": f"Diesel {'set a record' if record else 'moved'} the week of {d} (${v:.2f}, {'+' if ch >= 0 else '−'}${abs(ch):.2f}) "
                                       "and no world event on the chart explains it. Add one with its source to data/fuel_events.json."})
                notes.append(f"missing: {d}")
    events.sort(key=lambda e: e["d"])
    return events, notes


SPOT_ROWS = {"jet": "Kerosene-Type Jet Fuel", "wti": "WTI", "brent": "Brent"}


def eia_spot(fuel):
    """EIA 'Spot Prices for Crude Oil and Petroleum Products', weekly (Friday) values for the last six weeks."""
    html = get("https://www.eia.gov/dnav/pet/pet_pri_spt_s1_w.htm").text
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " | ", html))
    dates = re.findall(r"(\d{2})/(\d{2})/(\d{2})", text.split("WTI")[0])[-6:]
    dates = [f"20{y}-{m}-{d}" for m, d, y in dates]
    spot = fuel.setdefault("spot", {})
    n = 0
    for key, label in SPOT_ROWS.items():
        i = text.find(label)
        if i < 0 or len(dates) != 6:
            continue
        vals = re.findall(r"\|\s*(\d+\.\d+)\s*", text[i:i + 600])[:6]
        if len(vals) != 6:
            continue
        old = {d: v for d, v in spot.get(key, [])}
        old.update({d: float(v) for d, v in zip(dates, vals)})
        spot[key] = sorted([[d, v] for d, v in old.items()])
        n += 1
    return n


FRED_SPOT = {"jet": "DJFUELUSGULF", "wti": "DCOILWTICO", "brent": "DCOILBRENTEU"}


def fred_spot(fuel, today=None):
    """Jet fuel (U.S. Gulf Coast), WTI and Brent from FRED's copy of EIA's daily spot prices, as weekly averages for weeks
    ending Friday, the same way EIA's weekly table reports them. EIA's own weekly page stopped updating after Oct 16, 2026
    while the daily series kept going. Only finished weeks (Monday to Friday, at least 3 trading days) are stored."""
    today = today or dt.date.today()
    start = (today - dt.timedelta(days=70)).isoformat()
    text = get("https://fred.stlouisfed.org/graph/fredgraph.csv?id=" + ",".join(FRED_SPOT.values()) + "&cosd=" + start).text
    lines = [l.split(",") for l in text.strip().splitlines()]
    head, rows = lines[0], lines[1:]
    n = 0
    for key, sid in FRED_SPOT.items():
        if sid not in head:
            continue
        col = head.index(sid)
        weeks = {}
        for r in rows:
            try:
                d, v = dt.date.fromisoformat(r[0]), float(r[col])
            except (ValueError, IndexError):
                continue                                  # holidays come through blank or "."
            fri = d + dt.timedelta(days=(4 - d.weekday()) % 7)
            weeks.setdefault(fri, []).append(v)
        done = {f: v for f, v in weeks.items() if f < today and len(v) >= 3}
        if not done:
            continue
        spot = fuel.setdefault("spot", {})
        old = {d: v for d, v in spot.get(key, [])}
        old.update({f.isoformat(): round(sum(v) / len(v), 3 if key == "jet" else 2) for f, v in done.items()})
        spot[key] = sorted([[d, v] for d, v in old.items()])
        n += 1
    if not n:
        raise ValueError("FRED spot prices: no finished weeks read")
    return n


def loud(msg):
    """A failure a person must see: a GitHub Actions error annotation (shown on the run page) plus the log line."""
    print(f"::error title=Fuel surcharges::{msg}", file=sys.stderr)


def carriers(fuel):
    """UPS and FedEx weekly fuel. A missing key or a failing service is logged loudly and recorded in fuel.json "health",
    never skipped quietly: without it the app keeps showing the last confirmed week (marked as such)."""
    key = os.environ.get("OILPRICE_API_KEY")
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    health = fuel.setdefault("health", {})
    for c in ("UPS", "FedEx"):
        pg = health.get(c) or {}
        if pg.get("via") == "page" and pg.get("ok") and pg.get("latest") and (dt.date.today() - dt.date.fromisoformat(pg["latest"])).days <= 9:
            today = dt.date.today().isoformat()
            if key and (fuel.get("oilprice_day") or {}).get(c + " fill") != today:
                try:                          # once a day, add any week the carrier's page didn't carry (it never replaces the page's figures)
                    oilprice(fuel, c, key, fill_only=True)
                    fuel.setdefault("oilprice_day", {})[c + " fill"] = today
                except Exception as e:
                    print(f"::warning title={c} fuel gap fill::{str(e)[:160]}")
            continue                          # read from the carrier's own page this week (fuelpages.py): no key needed
        if not key:
            loud(f"OILPRICE_API_KEY is not set, so {c} weekly fuel was NOT updated. Add the secret in GitHub (Settings > Secrets).")
            health[c] = {"ok": False, "why": "OILPRICE_API_KEY not set", "at": now, "last_ok": (health.get(c) or {}).get("last_ok")}
            continue
        try:
            n = oilprice(fuel, c, key)
            print(c, n)
            health[c] = {"ok": True, "at": now, "last_ok": now}
        except Exception as e:
            loud(f"{c} weekly fuel was NOT updated: the fuel-price service failed ({str(e)[:200]}).")
            health[c] = {"ok": False, "why": str(e)[:200], "at": now, "last_ok": (health.get(c) or {}).get("last_ok")}


def main():
    fuel = load("fuel.json", {})
    for name, fn in [("OnTrac", lambda: ontrac(fuel)), ("OnTrac West Coast", lambda: ontrac_west(fuel)), ("DHL Express", lambda: dhl_express(fuel)), ("DHL eCommerce", lambda: dhl_ecom(fuel)), ("USPS", lambda: usps(fuel)), ("Spot (jet, WTI, Brent)", lambda: fred_spot(fuel) or eia_spot(fuel))]:
        try: print(name, fn())
        except Exception as e:
            # a reader that gets nothing is loud on the run page, not a quiet zero in the log (DHL and spot sat stale for weeks)
            print(f"::warning title={name} fuel not updated::{str(e)[:200]}")
            if name.startswith("Spot"):
                try: print(name, "(EIA weekly page)", eia_spot(fuel))
                except Exception as e2: print(f"{name} EIA page failed: {e2}", file=sys.stderr)
    carriers(fuel)
    # diesel: EIA's API with a key, else EIA's own weekly table (no key), else FRED's copy; a miss is loud, never quiet
    got, why = 0, []
    for name, fn in [("EIA API", (lambda: eia(fuel, os.environ["EIA_API_KEY"])) if os.environ.get("EIA_API_KEY") else None),
                     ("EIA weekly table", lambda: eia_diesel_page(fuel)), ("FRED", lambda: fred_diesel(fuel))]:
        if fn is None or got:
            continue
        try:
            got = fn(); print(f"diesel ({name}):", got)
        except Exception as e:
            why.append(f"{name}: {str(e)[:120]}")
    now = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ")
    h = fuel.setdefault("health", {})
    if got:
        h["diesel"] = {"ok": True, "at": now, "last_ok": now, "latest": (fuel.get("diesel") or [[None]])[-1][0]}
    else:
        print("::warning title=Diesel not updated::" + "; ".join(why))
        h["diesel"] = {"ok": False, "why": "; ".join(why)[:300], "at": now, "last_ok": (h.get("diesel") or {}).get("last_ok")}
    try:
        print("Amazon (from EIA diesel):", amazon(fuel))
    except Exception as e:
        print(f"::warning title=Amazon fuel::{e}")
    # current ground = latest history week that has started
    today = dt.date.today().isoformat()
    for c, h in fuel.get("hist", {}).items():
        past = sorted(k for k in h if k <= today)
        if past:
            fuel.setdefault("current", {}).setdefault(c, {})["ground"] = h[past[-1]]
            fuel.setdefault("eff", {})[c] = past[-1]
    fuel["updated"] = dt.datetime.utcnow().isoformat(timespec="minutes") + "Z"
    save("fuel.json", fuel)
    try:
        fe, review = load("fuel_events.json", {}), load("review.json", [])
        n0 = len(review)
        events, notes = fuel_events(fuel, load("news.json", []), list(fe.get("events") or []), review)
        if notes:
            fe["events"] = events
            save("fuel_events.json", fe)
            print("fuel events:", "; ".join(notes))
        if len(review) != n0:
            save("review.json", review)
    except Exception as e:
        print(f"::warning title=fuel events::{e}")


if __name__ == "__main__":
    main()
