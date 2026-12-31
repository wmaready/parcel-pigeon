"""The rate clock as a calendar feed (data/rates.ics): valid iCalendar, the same price changes the app shows, and the
"Add to calendar" button on the rate clock."""
import re
import pytest
from conftest import ROOT
from test_app import site, OVERFLOW  # noqa: F401  (the local web server fixture)
from test_polish import app


def _ics_check(text):
    """The parts of RFC 5545 calendar apps are strict about."""
    raw = text.encode("utf-8")
    assert b"\n" not in raw.replace(b"\r\n", b""), "every line ends in CRLF"
    assert all(len(l) <= 75 for l in raw.split(b"\r\n")), "lines are folded at 75 octets"
    lines = text.replace("\r\n ", "").split("\r\n")
    assert lines[0] == "BEGIN:VCALENDAR" and lines[-2] == "END:VCALENDAR" and lines[-1] == ""
    assert "VERSION:2.0" in lines and any(l.startswith("PRODID:") for l in lines)
    events, cur = [], None
    for l in lines:
        if l == "BEGIN:VEVENT":
            cur = {}
        elif l == "END:VEVENT":
            events.append(cur); cur = None
        elif cur is not None and ":" in l:
            k, v = l.split(":", 1)
            cur[k] = v
    uids = [e.get("UID") for e in events]
    assert all(uids) and len(set(uids)) == len(uids), "every event has its own UID"
    for e in events:
        assert re.match(r"^\d{8}T\d{6}Z$", e.get("DTSTAMP", "")), e
        assert re.match(r"^\d{8}$", e.get("DTSTART;VALUE=DATE", "")), e
        assert re.match(r"^\d{8}$", e.get("DTEND;VALUE=DATE", "")) and e["DTEND;VALUE=DATE"] > e["DTSTART;VALUE=DATE"], e
        assert e.get("SUMMARY") and e.get("URL", "").startswith("https://wmaready.github.io/parcel-pigeon/")
    return events


def test_calendar_feed_format_and_contents(data_dir):
    import common, ratecal
    news = common.load("news.json", [])
    news.insert(0, {"id": "zzcal1", "date": "2026-10-01", "c": ["FedEx"], "cat": "Pricing & GRI", "kind": "News", "lvl": 2, "imp": "up",
                    "title": "FedEx sets a test surcharge, with commas; and semicolons", "sum": "x", "plain": "x", "ann": "2026-10-01",
                    "url": "https://www.fedex.com/zz", "srcs": [{"src": "FedEx", "url": "https://www.fedex.com/zz"}],
                    "dates": [{"d": "2026-12-01", "w": "FedEx test surcharge, a very long description that has to be folded over more than one line", "imp": "up"},
                              {"d": "2026-09-01", "w": "FedEx test fee already past", "imp": "up"},
                              {"d": "2026-12-02", "w": "FedEx test webinar", "imp": "info"}]})
    common.save("news.json", news)
    text, n = ratecal.build(today="2026-10-23", stamp="20261023T120000Z")
    events = _ics_check(text)
    by = {e["UID"]: e for e in events}
    ev = by["xzzcal10@parcel-pigeon"]
    assert ev["DTSTART;VALUE=DATE"] == "20261201" and ev["URL"].endswith("#s=zzcal1")
    ann = by["xzzcal10-ann@parcel-pigeon"]                       # the announcement date the source states, as its own event
    assert ann["DTSTART;VALUE=DATE"] == "20261001" and ann["SUMMARY"].startswith("Announced: ")
    assert "Announced Oct 1\\, 2026." in text.replace("\r\n ", "")
    assert not any("already past" in e["SUMMARY"] or "webinar" in e["SUMMARY"] for e in events)    # past, and not a price change
    assert all(e["DTEND;VALUE=DATE"] > "20261023" for e in events if not e["UID"].endswith("-ann@parcel-pigeon"))
    # a run with nothing new leaves the file alone (no commit just for a new timestamp)
    ratecal.main()
    first = (data_dir / "rates.ics").read_bytes()
    ratecal.main()
    assert (data_dir / "rates.ics").read_bytes() == first


def test_story_date_naming_another_carrier_stays_off(data_dir):
    """As in the app: in a GOFO story, 'FedEx demand fees begin' is FedEx's news, not a GOFO date."""
    import common, ratecal
    common.save("news.json", [{"id": "zzgofo", "date": "2026-10-20", "c": ["Regional"], "cat": "Fuel", "kind": "News", "lvl": 2, "imp": "up",
                               "title": "GOFO adds a test surcharge", "sum": "x", "plain": "x", "url": "https://x.example/gofo",
                               "dates": [{"d": "2026-12-03", "w": "UPS begins a test fee", "imp": "up"},
                                         {"d": "2026-12-04", "w": "GOFO test surcharge takes effect; FedEx test fees begin", "imp": "up"}]}])
    text, _ = ratecal.build(today="2026-10-23")
    flat = text.replace("\r\n ", "")
    assert "UPS begins a test fee" not in flat and "FedEx test fees begin" not in flat
    assert "UID:xzzgofo0@parcel-pigeon" in flat and "SUMMARY:▲ GOFO test surcharge takes effect\r\n" in flat


def test_committed_feed_is_valid_and_deploy_keeps_it():
    import yaml
    _ics_check((ROOT / "data/rates.ics").read_bytes().decode("utf-8"))
    for f in ("update.yml", "watch.yml"):
        w = yaml.safe_load((ROOT / ".github/workflows" / f).read_text())
        runs = [s.get("run", "") for j in w["jobs"].values() for s in j["steps"]]
        assert any("python ratecal.py" in r for r in runs), f
        strip = [r for r in runs if r.startswith("rm ")]
        assert strip and not any(re.search(r"rates\.ics|fuel_events|\*\.ics|\sdata(\s|/?$)", r) for r in strip), strip


@pytest.mark.parametrize("width", [390, 1280])
def test_rate_clock_add_to_calendar(site, width):
    import ratecal
    with app(site, width) as pg:
        pg.click('nav.tabs [data-tab="clock"]')
        pg.wait_for_timeout(300)
        assert pg.get_attribute("#calWebcal", "href") == "webcal://wmaready.github.io/parcel-pigeon/data/rates.ics"
        assert pg.get_attribute("#calCopy", "data-cal") == "https://wmaready.github.io/parcel-pigeon/data/rates.ics"
        pg.click("#calSub > summary")
        txt = pg.inner_text("#calSub")
        assert "Subscribe from web" in txt and "From URL" in txt
        assert pg.evaluate(OVERFLOW) is None
        # the feed holds the same price changes the rate clock shows from today on
        today = pg.evaluate("() => TODAY")
        app_ids = pg.evaluate("() => DATES.filter(x => (x.imp === 'up' || x.imp === 'down') && !x.verify && (x.end || x.d) >= TODAY).map(x => x.id)")
    text, _ = ratecal.build(today=today)
    feed = [u.split("@")[0] for u in re.findall(r"^UID:(.*)$", text.replace("\r\n ", ""), re.M) if "-ann@" not in u]
    assert sorted(feed) == sorted(app_ids)


def test_story_sharing_a_built_in_link_still_reaches_the_calendar(data_dir):
    """B4: UPS's Dec 21, 2026 increase (w84705482dd2f) shares UPS's rate hub page with the Sep 7 built-in story 15. A shared
    link alone is not the same story; a copy with a similar title and date is."""
    import common, ratecal
    seed = common.load("seed.json", {})
    hub = "https://www.ups.com/us/en/support/shipping-support/shipping-costs-rates"
    seed["news"] = [{"id": "15", "date": "2026-09-07", "c": ["UPS"], "cat": "Documents", "title": "UPS revises its Rate and Service Guides",
                     "url": hub, "srcs": [{"src": "UPS", "url": hub}]}]
    seed["clock"] = []
    common.save("seed.json", seed)
    story = {"date": "2026-10-23", "c": ["UPS"], "cat": "Pricing & GRI", "kind": "News", "lvl": 3, "imp": "up", "sum": "x", "plain": "x",
             "url": hub, "srcs": [{"src": "UPS", "url": hub}]}
    common.save("news.json", [
        {**story, "id": "zzups1", "title": "UPS announces Dec 21, 2026 rate increase",
         "dates": [{"d": "2026-12-21", "w": "UPS 2027 rate increase takes effect", "imp": "up"}]},
        # a second copy of the same story (same link, near-identical title, same day) is skipped, as before
        {**story, "id": "zzups2", "title": "UPS announces Dec 21, 2026 rate increase for 2027",
         "dates": [{"d": "2026-12-22", "w": "UPS copy date that must not appear", "imp": "up"}]},
        # a revision of the built-in story itself (same link, same title, same week) stays the built-in story
        {**story, "id": "zzups3", "date": "2026-09-08", "title": "UPS revises its Rate and Service Guides",
         "dates": [{"d": "2026-12-23", "w": "UPS revision copy date that must not appear", "imp": "up"}]}])
    text, _ = ratecal.build(today="2026-10-25", stamp="20261025T120000Z")
    flat = text.replace("\r\n ", "")
    assert "UID:xzzups10@parcel-pigeon" in flat and "UPS 2027 rate increase takes effect" in flat
    assert "must not appear" not in flat
    assert ratecal.same_story({"id": "a", "url": hub, "title": "x y z", "date": "2026-10-01"}, {"id": "a"})


def test_clock_never_merges_different_services_dates_or_directions(data_dir):
    """B10: a story date joins a clock entry only on its date, with an equivalent label and the same direction."""
    import common, ratecal
    seed = common.load("seed.json", {})
    seed["news"] = []
    seed["clock"] = [{"id": "zzg", "d": "2026-11-02", "w": "UPS raises Ground fuel surcharge", "c": "UPS", "imp": "up"},
                     {"id": "zzp", "d": "2026-11-20", "end": "2026-11-22", "w": "UPS peak surcharges rise", "c": "UPS", "imp": "up"}]
    common.save("seed.json", seed)
    common.save("news.json", [{"id": "zzf", "date": "2026-10-20", "c": ["UPS"], "cat": "Fuel", "kind": "News", "lvl": 2, "imp": "up",
                               "title": "UPS fuel changes", "sum": "x", "plain": "x", "url": "https://x.example/f",
                               "dates": [{"d": "2026-11-02", "w": "UPS raises Air fuel surcharge", "imp": "up"},       # other service
                                         {"d": "2026-11-03", "w": "UPS raises Ground fuel surcharge", "imp": "up"},    # other day
                                         {"d": "2026-11-02", "w": "UPS lowers Ground fuel surcharge", "imp": "down"},  # other direction
                                         {"d": "2026-11-02", "w": "UPS raises Ground fuel surcharge again", "imp": "up"},  # same change
                                         {"d": "2026-11-21", "w": "UPS peak surcharges rise", "imp": "up"}]}])       # inside the span
    got = {x["id"]: x for x in ratecal.entries()}
    assert got["zzg"]["news"] == ["zzf"] and got["zzp"]["news"] == ["zzf"]
    assert {"xzzf0", "xzzf1", "xzzf2"} <= set(got) and "xzzf3" not in got and "xzzf4" not in got
    assert not ratecal.same_label("UPS raises Ground fuel surcharge Nov 2", "UPS raises Air fuel surcharge Nov 2")


def test_story_date_sub_items_reach_the_calendar(data_dir):
    """B5/B10: a collapsed clock line keeps its sub-items (fees) in the feed's description, whole."""
    import common, ratecal
    common.save("news.json", [{"id": "zzsub", "date": "2026-10-23", "c": ["UPS"], "cat": "Pricing & GRI", "kind": "News", "lvl": 3, "imp": "up",
                               "title": "UPS sets a test increase", "sum": "x", "plain": "x", "url": "https://x.example/sub",
                               "dates": [{"d": "2026-12-21", "w": "UPS test rate increase: 5.9% average", "imp": "up",
                                          "fees": ["Additional Handling minimum billable weight 40 to 50 lb", {"w": "Area Surcharge ZIP list", "v": "changes"}]}]}])
    text, _ = ratecal.build(today="2026-10-25", stamp="20261025T120000Z")
    flat = text.replace("\r\n ", "").replace("\\,", ",")
    assert "Additional Handling minimum billable weight 40 to 50 lb" in flat and "Area Surcharge ZIP list: changes" in flat
    assert ratecal.fee_line(["UPS", "Residential", "$0.50"]) == "UPS · Residential: $0.50"


def test_weekly_brief_pdf_lists_the_clock_and_fuel_and_is_one_page(tmp_path, data_dir):
    import common, weeklybrief
    from pypdf import PdfReader
    # the live news forgets old stories, so the brief's UPS line is pinned with its own story instead of whatever is still on the site
    news = common.load("news.json", [])
    news.insert(0, {"id": "zzbrief1", "date": "2026-10-23", "c": ["UPS"], "cat": "Pricing & GRI", "kind": "News", "lvl": 3, "imp": "up",
                    "title": "UPS announces 5.9% average rate increase effective Dec. 21, 2026", "sum": "x", "plain": "x",
                    "url": "https://example.com/ups", "srcs": [{"src": "UPS", "url": "https://example.com/ups"}],
                    "dates": [{"d": "2026-12-21", "w": "UPS 5.9% average rate increase takes effect", "imp": "up"}]})
    common.save("news.json", news)
    p = weeklybrief.build(today="2026-12-07", path=str(tmp_path / "b.pdf"))
    r = PdfReader(p)
    text = r.pages[0].extract_text()
    assert len(r.pages) == 1
    low = text.lower()
    assert "weekly parcel brief" in low and "coming up" in low and "fuel surcharges" in low
    assert "last day of" not in low
    # the same fold the app and the calendar feed use: one UPS rate increase on Dec 21, with the minimum weight kept apart
    assert low.count("ups rate increase") + low.count("ups 5.9% average rate increase") == 1


def test_weekly_brief_email_goes_to_signups_once_a_week_with_a_pdf_link(monkeypatch, data_dir):
    import datetime as dt, emailbrief
    from zoneinfo import ZoneInfo
    sent = []

    class R:
        status_code = 200
        headers = {"content-type": "application/json"}
        text = "{}"
        def json(self): return {"id": "n1"}

    monkeypatch.setattr(emailbrief.requests, "post", lambda url, **k: sent.append((url, k)) or R())
    monkeypatch.delenv("ONESIGNAL_API_KEY", raising=False)
    monkeypatch.delenv("BRIEF_EMAIL", raising=False)
    monday_8 = dt.datetime(2026, 12, 7, 8, 0, tzinfo=ZoneInfo("America/New_York"))
    monkeypatch.setenv("ONESIGNAL_APP_ID", "app"); monkeypatch.setenv("ONESIGNAL_API_KEY", "k")
    assert emailbrief.send(monday_8) is False and not sent                     # parked: nothing goes out
    monkeypatch.setenv("BRIEF_EMAIL", "on"); monkeypatch.delenv("ONESIGNAL_API_KEY")
    monday_8 = dt.datetime(2026, 12, 7, 8, 0, tzinfo=ZoneInfo("America/New_York"))
    assert emailbrief.send(monday_8) is False and not sent                     # no keys: nothing goes out
    monkeypatch.setenv("ONESIGNAL_APP_ID", "app"); monkeypatch.setenv("ONESIGNAL_API_KEY", "k")
    assert emailbrief.send(dt.datetime(2026, 12, 7, 6, 0, tzinfo=ZoneInfo("America/New_York"))) is False   # before 7 a.m. Monday
    assert emailbrief.send(monday_8) is True
    url, k = sent[0]
    m = k["json"]
    assert "c=email" in url and m["target_channel"] == "email" and "Dec 7" in m["email_subject"]
    assert "weekly-brief.pdf?w=2026-12-07" in m["email_body"] and "[unsubscribe_url]" in m["email_body"]
    assert emailbrief.send(monday_8 + dt.timedelta(hours=3)) is False         # already sent this week
    assert emailbrief.send(monday_8 + dt.timedelta(days=7)) is True           # next Monday goes out again


def test_share_page_has_preview_tags_and_opens_the_story(tmp_path, monkeypatch):
    import sharepages
    monkeypatch.setattr(sharepages, "OUT", tmp_path)
    s = {"id": "abc123", "title": "UPS sets 5.9% <b>increase</b>", "date": "2026-11-19", "c": ["UPS", "Industry"],
         "sum": "UPS says rates rise Dec. 21. More detail follows here."}
    h = sharepages.page(s)
    assert 'property="og:title" content="UPS sets 5.9% increase"' in h
    assert "UPS · Nov 19, 2026" in h and "og.png" in h
    assert "#s=abc123" in h and "http-equiv=\"refresh\"" in h


def test_share_pages_only_for_new_stories_and_the_test_story():
    import sharepages
    assert sharepages.wanted({"id": "x", "date": "2026-12-09"})
    assert sharepages.wanted({"id": "w50cdb890fc1d", "date": "2026-11-19"})
    assert not sharepages.wanted({"id": "y", "date": "2026-11-30"})
