"""The weekly parcel brief: one page, written to data/weekly-brief.pdf (https://wmaready.github.io/parcel-pigeon/data/weekly-brief.pdf).

For executives who will open a file before they open an app: the next dated cost changes (the same rate clock the app and the
calendar feed show), this week's fuel surcharges, and the three headlines from the morning brief. Rebuilt on every run from the
data files, with fixed PDF metadata so the file only changes when its content does.
Usage:  python weeklybrief.py            (writes the PDF)
"""
import datetime as dt, html, re
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

import ratecal
from common import DATA, load

SITE = "https://wmaready.github.io/parcel-pigeon/"
INK, MUTED, RULE, ACCENT = colors.HexColor("#14202b"), colors.HexColor("#5b6773"), colors.HexColor("#d5dbe0"), colors.HexColor("#0b6e8a")


def nice(d, year=False):
    x = dt.date.fromisoformat(d)
    return f"{x.strftime('%a, %b')} {x.day}" + (f", {x.year}" if year else "")


def monday(today):
    t = dt.date.fromisoformat(today)
    return t - dt.timedelta(days=t.weekday())


def coming(today, limit=8):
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


def fuel_rows(today):
    fuel = load("fuel.json", {}) or {}
    rows = []
    for car, svc, label in (("UPS", "ground", "UPS Ground"), ("UPS", "air", "UPS Air"), ("FedEx", "ground", "FedEx Ground"),
                            ("FedEx", "air", "FedEx Express"), ("OnTrac", "ground", "OnTrac Ground")):
        cur = (fuel.get("current") or {}).get(car, {}).get(svc)
        if cur is None:
            continue
        s = _series(fuel, car, svc)
        wk = sorted(d for d in s if d <= today)
        prev = s[wk[-2]] if len(wk) >= 2 and abs(s[wk[-1]] - cur) < 1e-9 else None
        d = ((cur - prev) if prev is not None else None)
        chg = "" if d is None else ("no change" if abs(d) < 1e-9 else f"{'up' if d > 0 else 'down'} {abs(d):g} {'pt' if abs(d) == 1 else 'pts'}")
        eff = (fuel.get("eff") or {}).get(car)
        rows.append((label, f"{cur:g}%", chg, f"week of {nice(eff)}" if eff else ""))
    return rows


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


def build(today=None, path=None):
    today = today or dt.datetime.now(dt.timezone.utc).date().isoformat()
    path = path or str(DATA / "weekly-brief.pdf")
    st = lambda **k: ParagraphStyle("s", fontName=k.pop("font", "Helvetica"), alignment=TA_LEFT, **k)
    kick, title = st(fontSize=9, textColor=MUTED, leading=12), st(font="Helvetica-Bold", fontSize=22, textColor=INK, leading=26)
    h2 = st(font="Helvetica-Bold", fontSize=11, textColor=ACCENT, leading=14, spaceBefore=14, spaceAfter=4)
    body, small = st(fontSize=10, textColor=INK, leading=14), st(fontSize=8.5, textColor=MUTED, leading=11)
    head = st(font="Helvetica-Bold", fontSize=10, textColor=INK, leading=14)
    P = lambda t, s=body: Paragraph(escape(t), s)

    doc = SimpleDocTemplate(path, pagesize=letter, leftMargin=0.8 * inch, rightMargin=0.8 * inch, topMargin=0.7 * inch,
                            bottomMargin=0.7 * inch, title=f"Parcel Pigeon weekly brief, week of {monday(today).isoformat()}",
                            author="Parcel Pigeon", invariant=1)
    s = [P(f"PARCEL PIGEON  |  WEEK OF {nice(monday(today).isoformat()).upper()}", kick), Spacer(1, 4), P("Weekly parcel brief", title),
         Spacer(1, 4), HRFlowable(width="100%", thickness=0.6, color=RULE)]

    s.append(Paragraph("Coming up", h2))
    c = coming(today)
    if c:
        t = Table([[P(nice(d, True), head), P(w, body), P(who, small)] for d, who, w in c], colWidths=[1.35 * inch, 3.9 * inch, 1.65 * inch])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
                               ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        s.append(t)
    else:
        s.append(P("No dated cost changes on the rate clock right now."))

    s.append(Paragraph("Fuel surcharges", h2))
    fr = fuel_rows(today)
    if fr:
        t = Table([[P(a, head), P(b, head), P(c_, body), P(d, small)] for a, b, c_, d in fr], colWidths=[1.6 * inch, 0.9 * inch, 1.5 * inch, 2.9 * inch])
        t.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, RULE),
                               ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        s.append(t)
        s.append(Spacer(1, 3))
        s.append(P("Latest posted rate for each carrier, with the change from the week before. A carrier that has not posted the new week still shows its last posted week.", small))

    hl = headlines()
    if hl:
        s.append(Paragraph("Top stories", h2))
        for h, first in hl:
            s += [Paragraph(f"<b>{escape(h)}.</b> {escape(first)}" if h else escape(first), body), Spacer(1, 5)]

    s += [Spacer(1, 10), HRFlowable(width="100%", thickness=0.6, color=RULE), Spacer(1, 4),
          Paragraph(f'Live version, sources and every story: <link href="{SITE}" color="#0b6e8a">{SITE}</link>. Updated {nice(today, True)}.', small)]
    doc.build(s)
    return path


if __name__ == "__main__":
    print(build())
