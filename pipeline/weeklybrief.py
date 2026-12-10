"""PARKED (Dec 2026): not run by the workflow and not linked from the app; kept to bring back later.

The weekly parcel brief: one page, written to data/weekly-brief.pdf (https://wmaready.github.io/parcel-pigeon/data/weekly-brief.pdf).

For executives who will open a file before they open an app: the next dated cost changes (the same rate clock the app and the
calendar feed show), this week's fuel surcharges, and the three headlines from the morning brief. Rebuilt on every run from the
data files, with fixed PDF metadata so the file only changes when its content does.
Usage:  python weeklybrief.py            (writes the PDF)
"""
import datetime as dt, html, re
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

import ratecal
from common import DATA, load

SITE = "https://wmaready.github.io/parcel-pigeon/"


def nice(d, year=False):
    x = dt.date.fromisoformat(d)
    return f"{x.strftime('%a, %b')} {x.day}" + (f", {x.year}" if year else "")


def monday(today):
    t = dt.date.fromisoformat(today)
    return t - dt.timedelta(days=t.weekday())


def coming(today, limit=6):
    out = []
    for x in ratecal.entries():
        end = x.get("end") or x["d"]
        if x.get("imp") in ratecal.COST and not x.get("verify") and end >= today and not re.match(r"last day|peak-week fees end", str(x["w"]), re.I):
            out.append((x["d"], str(x.get("c") or ""), str(x["w"])))
    return out[:limit]


def _series(fuel, car, svc):
    s = (fuel.get("hist2") or {}).get(car, {}).get(svc)
    if not isinstance(s, dict) and svc == "ground":
        s = (fuel.get("hist") or {}).get(car)
    return s if isinstance(s, dict) else {}


def _wk(d):
    x = dt.date.fromisoformat(d)
    return f"Week of {x.strftime('%b')} {x.day}"


def _tile(label, M, today, j=0, money=False, monthly=False):
    """A tile from {start date: value or [values]}: the newest period that has started, and its change from the one before."""
    get = lambda v: v[j] if isinstance(v, list) else v
    ks = sorted(k for k in M if k <= today and get(M[k]) is not None)
    if not ks:
        return None
    cur = get(M[ks[-1]]); prev = get(M[ks[-2]]) if len(ks) > 1 else None
    d = None if prev is None else cur - prev
    unit = "" if money else (" pt" if d is not None and abs(abs(d) - 1) < 1e-9 else " pts")
    chg = "" if d is None else ("no change" if abs(d) < 1e-9 else f"{'up' if d > 0 else 'down'} {'$' if money else ''}{abs(d):.2f}".rstrip("0").rstrip(".") + unit)
    x = dt.date.fromisoformat(ks[-1])
    return (label, f"${cur:.2f}/lb" if money else f"{cur:.2f}%", chg, x.strftime("%B") if monthly else _wk(ks[-1]))


def fuel_rows(today):
    """Ten tiles in two rows. Row one: UPS, FedEx, Amazon. Row two keeps each carrier's pair side by side: OnTrac National and
    West Coast, then DHL Express and DHL eCommerce."""
    fuel = load("fuel.json", {}) or {}
    s = lambda car, svc: _series(fuel, car, svc)
    tiles = [_tile("UPS Ground", s("UPS", "ground"), today), _tile("UPS Air", s("UPS", "air"), today),
             _tile("FedEx Ground", s("FedEx", "ground"), today), _tile("FedEx Express", s("FedEx", "air"), today),
             _tile("Amazon Shipping", fuel.get("amazon") or {}, today),
             _tile("OnTrac National", s("OnTrac", "ground"), today), _tile("OnTrac West Coast", fuel.get("ontrac_west") or {}, today),
             _tile("DHL Express export", fuel.get("dhl") or {}, today),
             _tile("DHL eCom domestic", fuel.get("dhl_ecom") or {}, today, 0, True, True),
             _tile("DHL eCom intl", fuel.get("dhl_ecom") or {}, today, 1, True, True)]
    return [t for t in tiles if t]


_ABBR = ("Jan", "Feb", "Mar", "Apr", "Jun", "Jul", "Aug", "Sep", "Sept", "Oct", "Nov", "Dec", "U.S", "Inc", "Co", "Corp", "No", "St", "vs")


def _first_sentence(text):
    for m in re.finditer(r"(?<=[.!?])\s+(?=[A-Z\"'])", text):
        before = text[:m.start()]
        if not before.endswith(tuple(a + "." for a in _ABBR)):
            return before
    return text


def headlines():
    out = []
    for t in (load("brief.json", {}) or {}).get("items", [])[:3]:
        m = re.match(r"\s*<b>(.*?)</b>\s*(.*)", t, re.S)
        head, body = (m.group(1), m.group(2)) if m else ("", t)
        body = html.unescape(re.sub(r"<[^>]+>", "", body)).strip()
        first = _first_sentence(body)
        out.append((html.unescape(re.sub(r"<[^>]+>", "", head)).strip().rstrip("."), first))
    return out


FONTS = Path(__file__).resolve().parent / "fonts"
NAVY, TEAL, TILE, TEXT = colors.HexColor("#12263A"), colors.HexColor("#0B7A8F"), colors.HexColor("#F1F4F7"), colors.HexColor("#3A3A3A")
UPC, DOWNC, GREY = colors.HexColor("#B4540A"), colors.HexColor("#1D7A4B"), colors.HexColor("#7A8794")
W, H, M = letter[0], letter[1], 46


def _fonts():
    """Arial-like body and a heavy display face, like the monthly newsletter (Liberation Sans and Archivo Black are bundled so the
    PDF looks the same on any machine, including the GitHub runner)."""
    pdfmetrics.registerFont(TTFont("PP-Sans", str(FONTS / "LiberationSans-Regular.ttf")))
    pdfmetrics.registerFont(TTFont("PP-Bold", str(FONTS / "LiberationSans-Bold.ttf")))
    pdfmetrics.registerFont(TTFont("PP-Black", str(FONTS / "ArchivoBlack-Regular.ttf")))


def build(today=None, path=None):
    _fonts()
    today = today or dt.datetime.now(dt.timezone.utc).date().isoformat()
    path = path or str(DATA / "weekly-brief.pdf")
    mon = monday(today)
    c = canvas.Canvas(path, pagesize=letter, invariant=1)
    c.setTitle(f"Parcel Pigeon weekly brief, week of {mon.isoformat()}")
    c.setAuthor("Parcel Pigeon")

    def text(x, y, t, font="PP-Sans", size=10, color=TEXT, align="l", track=0):
        c.setFillColor(color)
        c.setFont(font, size)
        if track:
            t = t.upper()
            w = pdfmetrics.stringWidth(t, font, size) + track * (len(t) - 1)
            x = x - w if align == "r" else x
            o = c.beginText(x, y)
            o.setFont(font, size); o.setCharSpace(track); o.textOut(t); o.setCharSpace(0); c.drawText(o)
        else:
            {"l": c.drawString, "r": c.drawRightString, "c": c.drawCentredString}[align](x, y, t)

    def para(x, y, t, width, font="PP-Sans", size=10, color=TEXT, lead=13, maxlines=3):
        lines = simpleSplit(t, font, size, width)[:maxlines]
        for i, ln in enumerate(lines):
            text(x, y - i * lead, ln, font, size, color)
        return y - len(lines) * lead

    # header band
    c.setFillColor(NAVY); c.rect(0, H - 118, W, 118, stroke=0, fill=1)
    c.setFillColor(TEAL); c.rect(0, H - 122, W, 4, stroke=0, fill=1)
    text(M, H - 40, "Parcel Pigeon", "PP-Bold", 9, colors.HexColor("#8FD3E0"), track=2.2)
    text(M, H - 80, "Weekly Parcel Brief", "PP-Black", 31, colors.white)
    text(W - M, H - 40, "Week of", "PP-Bold", 9, colors.HexColor("#8FD3E0"), "r", track=2.2)
    text(W - M, H - 80, f"{mon.strftime('%b').upper()} {mon.day}", "PP-Black", 31, colors.white, "r")
    text(M, H - 104, "What changes next, where fuel stands, and the stories that matter", "PP-Sans", 10, colors.HexColor("#C9D6E2"))

    y = H - 150

    def section(label):
        nonlocal y
        text(M, y, label, "PP-Black", 10, NAVY, track=1.4)
        c.setStrokeColor(TEAL); c.setLineWidth(1.4); c.line(M, y - 6, M + 34, y - 6)
        c.setStrokeColor(colors.HexColor("#DDE3E8")); c.setLineWidth(0.6); c.line(M + 38, y - 6, W - M, y - 6)
        y -= 24

    section("Coming up")
    rows = coming(today)
    if not rows:
        text(M, y, "No dated cost changes on the rate clock right now.", size=10); y -= 20
    for d, who, w in rows:
        x = dt.date.fromisoformat(d)
        c.setFillColor(TILE); c.roundRect(M, y - 22, 46, 32, 3, stroke=0, fill=1)
        text(M + 23, y + 1, x.strftime("%b").upper(), "PP-Bold", 7.5, TEAL, "c", track=1)
        text(M + 23, y - 17, str(x.day), "PP-Black", 15, NAVY, "c")
        end = para(M + 60, y, w, W - 2 * M - 60 - 120, "PP-Bold", 10.5, NAVY, 12.5, 2)
        text(M + 60, end, f"{x.strftime('%A, %B')} {x.day}, {x.year}", "PP-Sans", 8, GREY)
        cars = [p for p in who.split(" \u00b7 ") if p]
        text(W - M, y, ", ".join(cars[:2]) + (f" +{len(cars) - 2}" if len(cars) > 2 else ""), "PP-Sans", 8.5, GREY, "r")
        y = min(y - 36, end - 22)
    y -= 10

    section("Fuel surcharges")
    fr = fuel_rows(today)
    if fr:
        per, gap, th = 5, 7, 66
        tw = (W - 2 * M - gap * (per - 1)) / per
        for i, (label, val, chg, wk) in enumerate(fr):
            r, k = divmod(i, per)
            x, yy = M + k * (tw + gap), y - r * (th + gap)
            c.setFillColor(TILE); c.roundRect(x, yy - th + 10, tw, th, 3, stroke=0, fill=1)
            text(x + 8, yy - 3, label, "PP-Bold", 8, TEXT)
            text(x + 8, yy - 15, wk, "PP-Bold", 7.5, TEAL)
            text(x + 8, yy - 36, val, "PP-Black", 16 if "$" in val else 17, NAVY)
            up, down = chg.startswith("up"), chg.startswith("down")
            text(x + 8, yy - 49, ("\u25b2 " if up else "\u25bc " if down else "") + chg, "PP-Bold", 7.5, UPC if up else DOWNC if down else GREY)
        rows = (len(fr) + per - 1) // per
        y -= rows * (th + gap) + 6
        y = para(M, y, "Latest posted rate and the change from the period before. Amazon is worked out from EIA diesel with its Service Guide table; DHL eCommerce is dollars per pound, set monthly.", W - 2 * M, "PP-Sans", 7.5, GREY, 10, 2) - 12
    else:
        y -= 6

    hl = headlines()
    if hl:
        section("Top stories")
        for i, (h, first) in enumerate(hl, 1):
            c.setFillColor(NAVY); c.circle(M + 9, y - 3, 9, stroke=0, fill=1)
            text(M + 9, y - 6.2, str(i), "PP-Black", 10, colors.white, "c")
            e = para(M + 28, y, h, W - 2 * M - 28, "PP-Bold", 10.5, NAVY, 13, 2)
            e = para(M + 28, e - 0.5, first, W - 2 * M - 28, "PP-Sans", 9.5, TEXT, 12.5, 3)
            y = e - 13

    c.setFillColor(NAVY); c.rect(0, 0, W, 40, stroke=0, fill=1)
    text(M, 16, f"Live version, sources and every story: {SITE}", "PP-Sans", 8.5, colors.HexColor("#C9D6E2"))
    text(W - M, 16, f"Updated {nice(today, True)}", "PP-Sans", 8.5, colors.HexColor("#C9D6E2"), "r")
    c.linkURL(SITE, (M, 8, W - M - 150, 30), relative=0)
    c.showPage()
    c.save()
    return path


if __name__ == "__main__":
    print(build())
