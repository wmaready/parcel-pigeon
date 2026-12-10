"""PARKED (Dec 2026): not run by the workflow and not linked from the app; kept to bring back later.

Email the weekly brief once a week, through OneSignal (the same account as the phone alerts).

Readers sign up in the app (Docs & alerts > Alerts > Weekly brief by email); OneSignal keeps the addresses privately as email
subscriptions. OneSignal's email API has no attachment field, so the email carries a button to the week's PDF
(data/weekly-brief.pdf) instead. Goes out on the first run at or after 7 a.m. U.S. Eastern each Monday, once per week.
Settings: ONESIGNAL_APP_ID and ONESIGNAL_API_KEY (already set for alerts); BRIEF_FROM_NAME / BRIEF_FROM_ADDRESS optional
(OneSignal's email sender setup must be done once in its dashboard). Parked until the repository variable BRIEF_EMAIL is set to on.
Usage:  python emailbrief.py [--force]
"""
import datetime as dt, html, os, sys
from zoneinfo import ZoneInfo

import requests

from common import load, save

SITE = "https://wmaready.github.io/parcel-pigeon/"


def week_key(t):
    y, w, _ = t.isocalendar()
    return f"{y}-W{w:02d}"


def due(t):
    """True from Monday 7 a.m. Eastern until the week's brief has been sent."""
    return (t.weekday() > 0 or t.hour >= 7) and load("due.json", {}).get("brief-mail") != week_key(t)


def body(mon):
    pdf = f"{SITE}data/weekly-brief.pdf?w={mon.isoformat()}"
    wk = html.escape(f"{mon.strftime('%b')} {mon.day}")
    return f"""<div style="font-family:Arial,Helvetica,sans-serif;max-width:560px;margin:0 auto;color:#3A3A3A">
<div style="background:#12263A;padding:22px 26px;border-bottom:4px solid #0B7A8F">
<div style="font-size:11px;letter-spacing:2px;color:#8FD3E0;font-weight:bold">PARCEL PIGEON</div>
<div style="font-size:24px;font-weight:900;color:#ffffff;margin-top:6px">Weekly Parcel Brief &middot; {wk}</div></div>
<div style="padding:22px 26px;font-size:15px;line-height:1.55">
<p style="margin:0 0 18px">This week's one-page brief: what changes next, where fuel stands, and the top stories.</p>
<p style="margin:0 0 22px"><a href="{pdf}" style="display:inline-block;background:#0B7A8F;color:#ffffff;text-decoration:none;font-weight:bold;padding:12px 20px;border-radius:4px">Open this week's brief (PDF)</a></p>
<p style="margin:0;font-size:13px;color:#7A8794">Live version and every story: <a href="{SITE}" style="color:#0B7A8F">{SITE}</a></p></div>
<div style="padding:14px 26px;font-size:12px;color:#7A8794;border-top:1px solid #DDE3E8">You signed up for the weekly brief in Parcel Pigeon. <a href="[unsubscribe_url]" style="color:#7A8794">Unsubscribe</a></div></div>"""


def send(now=None, force=False):
    now = now or dt.datetime.now(ZoneInfo("America/New_York"))
    if os.environ.get("BRIEF_EMAIL", "").strip().lower() != "on":
        print("weekly brief email is parked (set the repository variable BRIEF_EMAIL to on to send it)")
        return False
    app, key = os.environ.get("ONESIGNAL_APP_ID", "").strip(), os.environ.get("ONESIGNAL_API_KEY", "").strip()
    if not app or not key:
        print("::warning title=Weekly brief email not sent::the OneSignal keys aren't set")
        return False
    if not force and not due(now):
        print("weekly brief already emailed this week (or it is not Monday 7 a.m. yet)")
        return False
    mon = (now - dt.timedelta(days=now.weekday())).date()
    msg = {"app_id": app, "target_channel": "email", "included_segments": ["Total Subscriptions"],
           "email_subject": f"Parcel Pigeon weekly brief: week of {mon.strftime('%b')} {mon.day}",
           "email_preheader": "What changes next, where fuel stands, and the top stories",
           "email_body": body(mon), "idempotency_key": f"brief-{week_key(now)}"}
    if os.environ.get("BRIEF_FROM_NAME"):
        msg["email_from_name"] = os.environ["BRIEF_FROM_NAME"]
    if os.environ.get("BRIEF_FROM_ADDRESS"):
        msg["email_from_address"] = os.environ["BRIEF_FROM_ADDRESS"]
    r = requests.post("https://api.onesignal.com/notifications?c=email", json=msg, timeout=30,
                      headers={"Authorization": f"Key {key}", "Content-Type": "application/json"})
    out = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    if r.status_code >= 300 or out.get("errors") and not out.get("id"):
        errs = out.get("errors") or r.text[:200]
        if "All included players are not subscribed" in str(errs) or "not subscribed" in str(errs):
            print("weekly brief: nobody has signed up by email yet")
        else:
            raise RuntimeError(f"OneSignal refused the brief email ({r.status_code}): {errs}")
    else:
        print(f"weekly brief emailed (OneSignal id {out.get('id')})")
    st = load("due.json", {})
    st["brief-mail"] = week_key(now)
    save("due.json", st)
    return True


if __name__ == "__main__":
    send(force="--force" in sys.argv)
