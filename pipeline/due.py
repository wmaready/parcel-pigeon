"""Once-a-day jobs: run on the first run at or after a given hour each day, and again on later runs until one succeeds.

Runs can wait a long time in GitHub's queue behind the hourly watch, so "only on the 04 UTC run" missed whole days: the
04:17 run started at 05:27 and the company research and full audit were skipped. This remembers the day each job last
finished. Hours are UTC, or U.S. Eastern with --et (so the morning brief stays at 8 a.m. through daylight saving changes).
Usage:  if python due.py brief 8 --et; then python brief.py && python due.py --done brief --et; fi
        python due.py slot 4 --every 7      (weekly: at most once every 7 days)
"""
import datetime as dt, sys
from zoneinfo import ZoneInfo
from common import load, save


def now(et=False):
    return dt.datetime.now(ZoneInfo("America/New_York") if et else dt.timezone.utc)


def due(name, hour, t=None, every=1):
    """True if the job hasn't finished in the last `every` days (today, by default) and it's at or past the hour."""
    t = t or now()
    last = load("due.json", {}).get(name)
    if t.hour < hour:
        return False
    if not last:
        return True
    try:
        return (t.date() - dt.date.fromisoformat(last)).days >= every
    except ValueError:
        return True


def done(name, t=None):
    t = t or now()
    st = load("due.json", {})
    st[name] = t.date().isoformat()
    save("due.json", st)


if __name__ == "__main__":
    et = "--et" in sys.argv
    every = int(sys.argv[sys.argv.index("--every") + 1]) if "--every" in sys.argv else 1
    args = [a for i, a in enumerate(sys.argv[1:], 1) if a != "--et" and a != "--every" and sys.argv[i - 1] != "--every"]
    if args[0] == "--done":
        done(args[1], now(et)); sys.exit(0)
    sys.exit(0 if due(args[0], int(args[1]), now(et), every) else 1)
