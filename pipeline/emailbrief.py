"""Email the weekly brief PDF (data/weekly-brief.pdf) as an attachment, once a week.

Goes out on the first run at or after 7 a.m. U.S. Eastern each Monday, once per week. Uses Resend (https://resend.com).
Settings (repository secrets): RESEND_API_KEY, BRIEF_TO (comma-separated addresses), and optionally BRIEF_FROM
(default "Parcel Pigeon <onboarding@resend.dev>", which Resend only delivers to the account owner until a domain is verified).
With either of the first two missing it does nothing and says so. Usage:  python emailbrief.py [--force]
"""
import base64, datetime as dt, os, sys
from zoneinfo import ZoneInfo

import requests

from common import DATA, load, save

SITE = "https://wmaready.github.io/parcel-pigeon/"


def week_key(t):
    y, w, _ = t.isocalendar()
    return f"{y}-W{w:02d}"


def due(t):
    """True from Monday 7 a.m. Eastern until the week's brief has been sent."""
    return t.weekday() >= 0 and (t.weekday() > 0 or t.hour >= 7) and load("due.json", {}).get("brief-mail") != week_key(t)


def send(now=None, force=False):
    now = now or dt.datetime.now(ZoneInfo("America/New_York"))
    key, to = os.environ.get("RESEND_API_KEY", "").strip(), [a.strip() for a in os.environ.get("BRIEF_TO", "").split(",") if a.strip()]
    if not key or not to:
        print("::warning title=Weekly brief email not set up::add RESEND_API_KEY and BRIEF_TO as repository secrets to email the brief")
        return False
    if not force and not due(now):
        print("weekly brief already sent this week (or it is not Monday 7 a.m. yet)")
        return False
    pdf = DATA / "weekly-brief.pdf"
    if not pdf.exists():
        raise FileNotFoundError("data/weekly-brief.pdf has not been built")
    mon = (now - dt.timedelta(days=now.weekday())).date()
    r = requests.post("https://api.resend.com/emails", timeout=30, headers={"Authorization": f"Bearer {key}"}, json={
        "from": os.environ.get("BRIEF_FROM") or "Parcel Pigeon <onboarding@resend.dev>",
        "to": to,
        "subject": f"Parcel Pigeon weekly brief: week of {mon.strftime('%b')} {mon.day}",
        "text": f"This week's parcel brief is attached. The live version is at {SITE}",
        "attachments": [{"filename": f"Parcel-Pigeon-Weekly-Brief-{mon.isoformat()}.pdf", "content": base64.b64encode(pdf.read_bytes()).decode()}],
    })
    if r.status_code >= 300:
        raise RuntimeError(f"Resend refused the brief ({r.status_code}): {r.text[:200]}")
    st = load("due.json", {})
    st["brief-mail"] = week_key(now)
    save("due.json", st)
    print(f"weekly brief emailed to {len(to)} address(es)")
    return True


if __name__ == "__main__":
    send(force="--force" in sys.argv)
