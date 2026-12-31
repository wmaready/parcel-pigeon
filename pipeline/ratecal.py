"""The rate clock as a calendar feed (data/rates.ics) that Outlook, Teams, Google Calendar and Apple Calendar subscribe to.

It holds every price change on the rate clock that is in effect now or still to come: one all-day event on the date it
takes effect (spanning the days when carriers stagger it), and one on the date it was announced when a source states it.
Each links back to its story in the app. The entries are the same ones the app shows: the built-in clock (data/seed.json),
dates from live stories (data/news.json) and the auditor's additions (data/audit.json).
Usage: python ratecal.py [--today YYYY-MM-DD]"""
import datetime as dt, re, sys
import common
from common import load, clock_worthy

SITE = "https://wmaready.github.io/parcel-pigeon/"
FEED = "rates.ics"
COST = ("up", "down")            # the feed is for price changes; earnings calls and contract dates stay in the app


def _words(s):
    return set(re.findall(r"[a-z0-9.$%]+", str(s).lower()))


def _sim(a, b):
    A, B = _words(a), _words(b)
    return len(A & B) / max(1, min(len(A), len(B)))


# Service names that make two otherwise similar labels different changes ("UPS Ground fuel" is not "UPS Air fuel")
SERVICES = ("ground", "air", "international", "intl", "saver", "express", "economy", "overnight", "2day", "priority",
            "freight", "residential", "commercial", "domestic", "home", "surepost", "sbr", "simple", "retail", "daily")


def _svc(s):
    return _words(s) & set(SERVICES)


def same_label(a, b):
    """An equivalent rate clock label: mostly the same words and the same services named. Mirrors sameLabel() in index.html."""
    return _sim(a, b) >= .5 and _svc(a) == _svc(b)


def same_day(x, d):
    """A story date joins a clock entry only on the entry's own date (or inside its stated span, when carriers stagger it)."""
    return x["d"] <= d <= (x.get("end") or x["d"])


def _urls(s):
    return {u for u in [s.get("url"), *[x.get("url") for x in s.get("srcs") or [] if isinstance(x, dict)]] if u}


def _gap(a, b):
    try:
        return abs((dt.date.fromisoformat(str(a)[:10]) - dt.date.fromisoformat(str(b)[:10])).days)
    except ValueError:
        return None


def same_story(a, b):
    """Two copies of one story: the same id, or a shared link AND a similar title AND dates within a week. A link alone is
    never a story's identity: carriers post different news on one hub page (UPS's rate page carried both the Sep 7 guide
    revision and the Dec 21, 2026 increase). Mirrors sameStory() in index.html."""
    if a.get("id") and a.get("id") == b.get("id"):
        return True
    g = _gap(a.get("date"), b.get("date"))
    return bool(b.get("url") in _urls(a) and _sim(a.get("title"), b.get("title")) >= .5 and g is not None and g <= 7)


def _cars(c):
    return {x.strip().lower() for x in re.split(r"\s*(?:·|,|/)\s*", str(c or "")) if x.strip()}


# A story's own companies, read the way the app reads them (index.html: mentions, storyCos, ownSet, cleanStory): a date
# line that only names other companies ("FedEx demand fees begin" in a GOFO story) is left off, as the app leaves it off.
LOGO_CAR = {"ups": "ups", "fedex": "fedex", "fdx": "fedex", "usps": "usps", "amazon": "amzship", "amazon shipping": "amzship",
            "amzn": "amazon", "ontrac": "ontrac", "dhl": "dhlexpress", "dhl express": "dhlexpress", "dhl ecommerce": "dhlecom",
            "dhl group": "dhl", "fdxf": "fdxfreight", "fedex freight": "fdxfreight", "dash": "doordash", "pbi": "pitneybowes"}
BIG_TAGS = {"UPS", "FedEx", "USPS", "Amazon", "OnTrac", "DHL"}


def _names(p):
    return [str(n) for n in [p.get("n"), *(p.get("al") or [])] if n]


class Companies:
    def __init__(self, seed):
        P = [p for p in seed.get("players") or [] if isinstance(p, dict) and p.get("id")]
        known = {n.lower() for p in P for n in _names(p)}
        for p in (load("players.json", {}) or {}).get("players") or []:
            if isinstance(p, dict) and p.get("id") and not p.get("pending") and not any(n.lower() in known for n in _names(p)):
                P.append(p)
        self.P = {p["id"]: p for p in P}
        self.pre = [(p["id"], re.compile(r"(^|[^A-Za-z0-9])(" + "|".join(map(re.escape, _names(p))) + r")(?![A-Za-z0-9])"))
                    for p in P if _names(p)]
        self.byname = {n.lower(): p["id"] for p in P for n in _names(p)}

    def mentions(self, t):
        return [i for i, rx in self.pre if rx.search(str(t or ""))]

    def logo_id(self, x):
        k = str(x or "").lower().strip()
        return LOGO_CAR.get(k) or (k if k in self.P else self.byname.get(k))

    def _kin(self, ids):
        roots = set(ids) | {self.P[i]["parent"] for i in ids if self.P.get(i, {}).get("parent")}
        return roots | {q for q, p in self.P.items() if p.get("parent") in roots}

    def own(self, story):
        hd = self.mentions(story.get("title"))
        fam = self._kin(hd) if hd else None
        tags = [c for c in story.get("c") or [] if c not in ("Industry", "Regional")]
        ids = {i for c, i in ((c, self.logo_id(c)) for c in tags) if i and (not fam or c not in BIG_TAGS or i in fam)} | set(hd)
        out = set(ids)
        for i in ids:
            if self.P.get(i, {}).get("parent"):
                out.add(self.P[i]["parent"])
            out |= {q for q, p in self.P.items() if p.get("parent") == i}
        return out

    def clean_dates(self, story):
        own = self.own(story)
        if not own:
            return list(story.get("dates") or [])
        out = []
        for d in story.get("dates") or []:
            if not isinstance(d, dict) or not d.get("w"):
                out.append(d); continue
            keep = [c for c in re.split(r"\s*;\s*", str(d["w"])) if not (self.mentions(c) and not set(self.mentions(c)) & own)]
            if keep:
                out.append({**d, "w": "; ".join(keep)})
        return out


def entries():
    """The rate clock, assembled the way the app assembles it: built-in entries, then story dates (a story date
    on an entry's date, about the same company, with an equivalent label and the same direction, joins that entry instead of
    adding one; anything less adds its own entry, so distinct changes are never merged away)."""
    seed = load("seed.json", {}) or {}
    clock = [dict(x) for x in seed.get("clock") or [] if isinstance(x, dict) and x.get("d")]
    stories = {s["id"]: s for s in seed.get("news") or [] if isinstance(s, dict) and s.get("id")}
    dropped = {d if isinstance(d, str) else (d or {}).get("id") for d in load("drop.json", []) or []}
    live = [s for s in load("news.json", []) or [] if isinstance(s, dict) and s.get("id") and s["id"] not in dropped]
    stories.update({s["id"]: s for s in live})
    cos = Companies(seed)
    kept = [s for s in seed.get("news") or [] if isinstance(s, dict)]
    for s in live:
        if any(same_story(o, s) for o in kept):   # a story the app already carries: the app skips its second copy
            continue
        kept.append(s)
        for i, d in enumerate(cos.clean_dates(s)):
            if not isinstance(d, dict) or not re.match(r"^\d{4}-\d{2}-\d{2}$", str(d.get("d") or "")) or not clock_worthy(s, d):
                continue
            own = cos.own(s)
            def about_same(x):
                # mirrors the app: an entry takes the story only when it is about the same company (or neither names one);
                # a story tagged only Regional (GOFO's 5.2% increase) never joins FedEx's 5.9% line because the labels read alike
                xi = {cos.logo_id(c) for c in re.split(r"\s*[\u00b7,]\s*", str(x.get("c") or "")) if cos.logo_id(c)} | set(cos.mentions(x.get("w")))
                return bool(xi & own) if own else not xi
            near = next((x for x in clock if same_day(x, d["d"]) and about_same(x)
                         and same_label(x.get("w"), d.get("w")) and x.get("imp") == (d.get("imp") or "up")), None)
            if near:
                near.setdefault("news", [])
                if s["id"] not in near["news"]:
                    near["news"].append(s["id"])
            else:
                all_c = [c for c in s.get("c") or [] if c != "Industry"] or ["Industry"]
                fx = d.get("fx") if isinstance(d.get("fx"), dict) and d["fx"].get("t") else None
                m = set(cos.mentions(d.get("w"))) | ({cos.logo_id(fx.get("car"))} if fx and fx.get("car") else set())
                own_c = [c for c in all_c if cos.logo_id(c) and cos.logo_id(c) in m]   # only the carrier this change is about
                clock.append({"id": f"x{s['id']}{i}", "d": d["d"], "w": d.get("w") or s.get("title"), "imp": d.get("imp") or "up",
                              "c": " · ".join(own_c or all_c), "news": [s["id"]], **({"fx": fx} if fx else {}),
                              **({"fees": d["fees"]} if isinstance(d.get("fees"), list) and d["fees"] else {})})
    audit = load("audit.json", {}) or {}
    for x in audit.get("clock_add") or []:
        if isinstance(x, dict) and x.get("d") and x.get("id") and not any(y["id"] == x["id"] for y in clock):
            clock.append(dict(x))
    for l in audit.get("clock_link") or []:
        y = next((y for y in clock if y["id"] == l.get("clock")), None)
        if y and l.get("story") and l["story"] not in y.setdefault("news", []):
            y["news"].append(l["story"])
    for l in audit.get("clock_unlink") or []:
        y = next((y for y in clock if y["id"] == l.get("clock")), None)
        if y:
            y["news"] = [s for s in y.get("news") or [] if s not in (l.get("stories") or [])]
    clock = fold_riders(sorted(one_per_change(clock), key=lambda x: x["d"]))
    for x in clock:
        x["_stories"] = [stories[i] for i in x.get("news") or [] if i in stories]
    return clock


# ---------------------------------------------------------------- fees that ride with a general rate increase (mirrors foldRiders() in index.html)
_RIDER = re.compile(r"fee|surcharge|zip|minimum|rate card|charge|delivery.area|remote", re.I)
_KEEP = re.compile(r"billable weight", re.I)
_GRI = re.compile(r"general rate increase|\bGRI\b|rate increase.*\d+(\.\d+)?%|\d+(\.\d+)?%.*(rate|price) increase", re.I)


def _is_gri(x):
    return (x.get("fx") or {}).get("t") == "gri" or bool(_GRI.search(x.get("w") or ""))


def fold_riders(clock):
    """Delivery-area and remote fees, ZIP changes, minimum charges and the new rate card take effect with a carrier's general
    rate increase, so the clock lists the GRI once; their stories join it. The minimum billable weight stays its own change."""
    def cs(c):
        return {p for p in re.split(r"\s*[\u00b7,]\s*", str(c or "")) if p}
    gs = [x for x in clock if _is_gri(x)]
    for i in range(len(clock) - 1, -1, -1):
        x = clock[i]
        w = x.get("w") or ""
        if _KEEP.search(w) or not (_is_gri(x) or _RIDER.search(w)):
            continue
        xc = cs(x.get("c"))
        g = next((y for y in gs if y is not x and y["d"] == x["d"] and any(y is z for z in clock) and cs(y.get("c")) & xc
                  and ((y.get("fx") or {}).get("t") == "gri" or not _is_gri(x) or next(k for k, z in enumerate(clock) if z is y) < i)), None)
        if not g:
            continue
        g["news"] = list(dict.fromkeys((g.get("news") or []) + (x.get("news") or [])))
        del clock[i]
    return clock


# ---------------------------------------------------------------- one entry per change (mirrors clockSame() in index.html)
_STOP = {"the", "and", "for", "its", "with", "now", "new", "posts", "page", "files", "on", "list", "lists"}
_TERMS = [("min", r"\bminimum"), ("fuel", r"\bfuel"), ("zone", r"\bzone"), ("wt", r"\bweight|\blbs?\b"), ("hand", r"handling"),
          ("peak", r"\bpeak|holiday|demand"), ("ship", r"last day to ship")]


def _stem(t):
    return {re.sub(r"(?<=...)s$", "", w) for w in re.findall(r"[a-z0-9$%]+", str(t or "").lower()) if len(w) > 2 and w not in _STOP}


def _terms(t):
    t = str(t or "").lower()
    return ",".join(sorted(k for k, rx in _TERMS if re.search(rx, t)))


def clock_same(a, b):
    """Two rate clock lines for one change: same day and end, same direction, a company in common, and either mostly the
    same words or the same headline figure ("USPS 11% fuel surcharge" twice). Different figures of one kind (5.9% vs 7.9%)
    or a different subject with no shared figure ("rates rise 5.9%" vs "minimums rise to $12.70") stay apart."""
    if a.get("d") != b.get("d") or (a.get("end") or a.get("d")) != (b.get("end") or b.get("d")) or (a.get("imp") or "up") != (b.get("imp") or "up"):
        return False
    co = lambda x: {c.strip().lower() for c in str(x.get("c") or "").split("·") if c.strip() and c.strip().lower() not in ("industry", "regional")}
    ca, cb = co(a), co(b)
    if ca and cb and not ca & cb:
        return False
    sa, sb = common._service_set(a.get("w")), common._service_set(b.get("w"))     # the same service names the app uses
    if sa and sb and sa != sb:
        return False                                  # Ground vs Air: two changes (B10)
    A, B = _stem(a.get("w")), _stem(b.get("w"))
    sim = len(A & B) / max(1, min(len(A), len(B)))
    fa, fb = common._figures(a.get("w")), common._figures(b.get("w"))
    shared = bool(fa & fb)
    for kind in ("%", "$"):
        x = {v for v in fa if (v.endswith("%") if kind == "%" else v.startswith("$"))}
        y = {v for v in fb if (v.endswith("%") if kind == "%" else v.startswith("$"))}
        if x and y and not x & y:
            return False
    if not shared and sim < 0.7 and _terms(a.get("w")) != _terms(b.get("w")):
        return False
    return sim >= 0.5 or (shared and sim >= 0.2)


def one_per_change(clock):
    out = []
    for x in clock:
        t = next((y for y in out if clock_same(y, x)), None)
        if not t:
            out.append(x)
            continue
        t["news"] = list(dict.fromkeys((t.get("news") or []) + (x.get("news") or [])))
        for k in ("fees", "fx", "note"):
            if not t.get(k) and x.get(k):
                t[k] = x[k]
        if str(t.get("id", "")).startswith("x") and len(str(x.get("w") or "")) > len(str(t.get("w") or "")) and \
                not re.search(r"\bproposed\b", str(x.get("w")), re.I):
            t["w"] = x["w"]
    return out


def announced(x):
    """The announcement date a source states (the entry's own, or its stories'), only when it came before the change."""
    anns = sorted(a for a in [x.get("ann")] + [s.get("ann") for s in x["_stories"]] if a and re.match(r"^\d{4}-\d{2}-\d{2}$", str(a)))
    return anns[0] if anns and anns[0] < x["d"] else None


def esc(t):
    return str(t or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def fold(line):
    """RFC 5545: lines of at most 75 octets, continued on the next line after a single space."""
    out, cur = [], b""
    for ch in line:
        b = ch.encode("utf-8")
        if len(cur) + len(b) > (75 if not out else 74):
            out.append(cur.decode("utf-8")); cur = b""
        cur += b
    out.append(cur.decode("utf-8"))
    return "\r\n ".join(out)


def fee_line(f):
    """A clock line's sub-item as one line of text: [who, what, amount] (built-in), a string, or a {w, v} object (as the
    app's feeNorm reads them)."""
    if isinstance(f, dict):
        f = [f.get("c") or "", f.get("w") or f.get("what") or f.get("t") or f.get("label") or "",
             f.get("v") or f.get("amount") or f.get("after") or f.get("impact") or ""]
    elif not isinstance(f, list):
        f = ["", str(f or ""), ""]
    f = [str(x) for x in (list(f) + ["", "", ""])[:3]]
    head = " · ".join(x for x in f[:2] if x)
    return f"{head}: {f[2]}" if head and f[2] else (head or f[2])


def nice(d):
    x = dt.date.fromisoformat(d)
    return f"{x.strftime('%b')} {x.day}, {x.year}"


def build(today=None, stamp=None):
    today = today or dt.date.today().isoformat()
    stamp = stamp or dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    ev = []
    for x in entries():
        end = x.get("end") or x["d"]
        if x.get("imp") not in COST or x.get("verify") or end < today:
            continue
        link = SITE + (f"#s={x['_stories'][0]['id']}" if x["_stories"] else "")
        ann = announced(x)
        who = str(x.get("c") or "").strip()
        desc = [x.get("note") or "", f"Carriers: {who}" if who else "",
                (f"Takes effect between {nice(x['d'])} and {nice(x['end'])}, depending on the carrier." if x.get("end") else f"Takes effect {nice(x['d'])}."),
                f"Announced {nice(ann)}." if ann else "",
                *[fee_line(f) for f in x.get("fees") or [] if fee_line(f)],
                f"Story: {x['_stories'][0]['title']}" if x["_stories"] else "", f"On Parcel Pigeon: {link}"]
        nxt = (dt.date.fromisoformat(end) + dt.timedelta(days=1)).isoformat()
        summary = ("▲ " if x["imp"] == "up" else "▼ ") + str(x["w"])
        ev.append([f"UID:{x['id']}@parcel-pigeon", f"DTSTAMP:{stamp}", f"DTSTART;VALUE=DATE:{x['d'].replace('-', '')}",
                   f"DTEND;VALUE=DATE:{nxt.replace('-', '')}", f"SUMMARY:{esc(summary)}",
                   "DESCRIPTION:" + esc("\n".join(t for t in desc if t)), f"URL:{link}", "TRANSP:TRANSPARENT",
                   f"CATEGORIES:{esc('Rate change')}"])
        if ann:
            nxa = (dt.date.fromisoformat(ann) + dt.timedelta(days=1)).isoformat()
            ev.append([f"UID:{x['id']}-ann@parcel-pigeon", f"DTSTAMP:{stamp}", f"DTSTART;VALUE=DATE:{ann.replace('-', '')}",
                       f"DTEND;VALUE=DATE:{nxa.replace('-', '')}", f"SUMMARY:{esc('Announced: ' + x['w'])}",
                       "DESCRIPTION:" + esc(f"Takes effect {nice(x['d'])}.\nOn Parcel Pigeon: {link}"),
                       f"URL:{link}", "TRANSP:TRANSPARENT", f"CATEGORIES:{esc('Announcement')}"])
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Parcel Pigeon//Rate clock//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             "X-WR-CALNAME:Parcel Pigeon rate clock", f"X-WR-CALDESC:{esc('Parcel price changes in effect now and coming up, from the Parcel Pigeon rate clock.')}",
             "X-WR-TIMEZONE:America/New_York", "REFRESH-INTERVAL;VALUE=DURATION:PT6H", "X-PUBLISHED-TTL:PT6H"]
    for e in ev:
        lines += ["BEGIN:VEVENT", *e, "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "".join(fold(l) + "\r\n" for l in lines), len(ev)


def main():
    today = sys.argv[sys.argv.index("--today") + 1] if "--today" in sys.argv else None
    text, n = build(today)
    path = common.DATA / FEED   # read at run time, so tests write to their own copy of data/
    old = path.read_bytes().decode("utf-8") if path.exists() else ""
    same = lambda t: re.sub(r"DTSTAMP:\d{8}T\d{6}Z", "", t)
    if same(old) == same(text):
        print(f"calendar: {n} events, unchanged"); return     # no new commit just for a fresh timestamp
    path.write_bytes(text.encode("utf-8"))
    print(f"calendar: {n} events written to data/{FEED}")


if __name__ == "__main__":
    main()
