"""Share links: one small page per story at data/s/<id>.html.

When a story link is pasted into Teams, Outlook, Slack or a text, the app sees that page's preview tags (headline, date, a
one-line summary and the Parcel Pigeon card image) and shows a proper preview card; a person who opens the link goes
straight to that story in the app. Pages are only rewritten when their text changes, and old pages are kept so a link
someone already sent never breaks.
Usage:  python sharepages.py
"""
import datetime as dt, html, re

from common import DATA, load

SITE = "https://wmaready.github.io/parcel-pigeon/"
OUT = DATA / "s"
# pages are made for stories from this date on, plus a few earlier ones by id; the app (SHARE_FROM / SHARE_IDS in index.html)
# uses the same rule to pick which stories share a page link
SHARE_FROM = "2026-12-07"
SHARE_IDS = {"w50cdb890fc1d"}


def wanted(s):
    return str(s.get("date") or "") >= SHARE_FROM or s.get("id") in SHARE_IDS


def _plain(t):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(t or "")))).strip()


def _first(text, limit=200):
    t = _plain(text)
    m = re.search(r"^(.{40,}?[.!?])(\s|$)", t)
    t = m.group(1) if m and len(m.group(1)) <= limit else t
    return t if len(t) <= limit else t[:limit - 1].rsplit(" ", 1)[0] + "…"


def _who(s):
    return ", ".join(c for c in (s.get("c") or []) if c not in ("Industry", "Regional")) or "Parcel news"


def page(s):
    sid, title = s["id"], _plain(s.get("title"))
    d = dt.date.fromisoformat(s["date"]) if re.match(r"\d{4}-\d{2}-\d{2}$", str(s.get("date") or "")) else None
    when = f"{d.strftime('%b')} {d.day}, {d.year}" if d else ""
    desc = " · ".join(x for x in (_who(s), when) if x) + (" — " + _first(s.get("sum") or s.get("body")) if (s.get("sum") or s.get("body")) else "")
    app = f"{SITE}#s={sid}"
    e = lambda x: html.escape(x, quote=True)
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>{e(title)} | Parcel Pigeon</title>
<meta name="description" content="{e(desc)}">
<meta property="og:site_name" content="Parcel Pigeon">
<meta property="og:type" content="article">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:url" content="{SITE}data/s/{sid}.html">
<meta property="og:image" content="{SITE}og.png">
<meta property="og:image:width" content="1200"><meta property="og:image:height" content="630">
{f'<meta property="article:published_time" content="{d.isoformat()}">' if d else ''}
<meta name="twitter:card" content="summary_large_image">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="refresh" content="0;url={e(app)}">
<link rel="canonical" href="{e(app)}">
<script>location.replace({app!r})</script>
<style>body{{font:16px/1.5 system-ui,sans-serif;background:#07090C;color:#e8edf2;margin:0;padding:48px 24px;text-align:center}}a{{color:#5ec2db}}</style>
</head><body><p>{e(title)}</p><p><a href="{e(app)}">Open this story on Parcel Pigeon</a></p></body></html>
"""


def stories():
    seed = load("seed.json", {}) or {}
    out = {s["id"]: s for s in seed.get("news") or [] if isinstance(s, dict) and s.get("id")}
    out.update({s["id"]: s for s in load("news.json", []) or [] if isinstance(s, dict) and s.get("id")})
    return [s for s in out.values() if s.get("title")]


def build():
    OUT.mkdir(parents=True, exist_ok=True)
    n = 0
    for s in stories():
        if not wanted(s) or not re.match(r"^[A-Za-z0-9_-]{1,40}$", str(s["id"])):
            continue
        p, t = OUT / f"{s['id']}.html", page(s)
        if not p.exists() or p.read_text() != t:
            p.write_text(t); n += 1
    print(f"share pages: {n} written")
    return n


if __name__ == "__main__":
    build()
