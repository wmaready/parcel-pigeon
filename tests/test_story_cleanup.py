"""One id is one story; one event is one story with every source; drone news is background unless it concerns parcel carriers."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import common as C            # noqa: E402
import news                   # noqa: E402


def story(i, title, date="2026-12-22", c=("UPS",), src="UPS: guide", **kw):
    return {"id": i, "date": date, "c": list(c), "cat": kw.pop("cat", "Guide changes"), "title": title, "sum": kw.pop("sum", ""), "lvl": 2,
            "srcs": [{"src": src, "url": f"https://example.com/{i}"}], **kw}


def run_dedupe(monkeypatch, live):
    monkeypatch.setattr(C, "save", lambda *a, **k: None)
    monkeypatch.setattr(C, "load", lambda name, default=None: default)
    return C.dedupe_live(live)


def test_one_change_in_three_guides_is_one_story(monkeypatch):
    a = story("wc1", "UPS raises Additional Handling minimum billable weight from 40 to 50 pounds", "2026-12-23")
    b = story("wd2", "UPS raises Additional Handling minimum billable weight from 40 to 50 lb in Retail Guide", "2026-12-22")
    c = story("we3", "UPS raises Additional Handling minimum billable weight from 40 to 50 lbs", "2026-12-22")
    out = run_dedupe(monkeypatch, [a, b, c])
    assert len(out) == 1 and len(out[0]["srcs"]) == 3


def test_same_companies_same_day_is_one_story(monkeypatch):
    a = story("a1", "UPS orders 20 Boeing 777 freighters, with options for 8 more", "2026-12-17", cat="Network & operations", src="Bloomberg")
    b = story("a2", "UPS orders twenty large Boeing twin-engine freighters", "2026-12-17", cat="Network & operations", src="Kalkine")
    out = run_dedupe(monkeypatch, [a, b])
    assert len(out) == 1 and {x["src"] for x in out[0]["srcs"]} == {"Bloomberg", "Kalkine"}


def test_two_developments_stay_two_stories(monkeypatch):
    a = story("a1", "UPS asks court to order UniUni to release 170,000 parcels", "2026-12-18", c=("Regional",), src="Reuters")
    b = story("a2", "UPS wins court order for access to 170,000 stranded UniUni parcels", "2026-12-29", c=("Regional",), src="Reuters")
    assert len(run_dedupe(monkeypatch, [a, b])) == 2


def test_a_new_city_is_not_a_repeat(monkeypatch):
    a = story("a1", "Amazon Prime Air starts drone delivery in Tallahassee, Florida", "2026-12-14", c=("Amazon",), cat="Drones & robots")
    b = story("a2", "Amazon Prime Air starts drone delivery in parts of Leawood, Kansas", "2026-12-14", c=("Amazon",), cat="Drones & robots")
    assert len(run_dedupe(monkeypatch, [a, b])) == 2


def test_one_id_is_one_story(monkeypatch):
    old = story("w1", "FedEx One Rate prices rise, effective Jan. 18, 2027", "2026-12-18", act="2027-01-18", added="2026-12-18T10:00:00Z")
    new = story("w1", "FedEx One Rate retail rates fall", "2026-12-18", added="2026-12-18T15:00:00Z")
    new["srcs"] = [{"src": "FedEx: Retail Rates", "url": "https://example.com/new"}]
    out = run_dedupe(monkeypatch, [old, new])
    assert len(out) == 1 and out[0]["title"] == "FedEx One Rate retail rates fall" and len(out[0]["srcs"]) == 2


def test_drone_launches_are_background_but_carrier_and_rule_news_is_not():
    s = lambda t, c=("Industry",): {"cat": "Drones & robots", "title": t, "sum": "", "c": list(c)}
    assert news.drone_noise(s("Wing and Walmart start drone delivery in Tampa Bay"), {})
    assert news.drone_noise(s("Amazon Prime Air starts drone delivery in Leawood, Kansas", ("Amazon",)), {})
    assert not news.drone_noise(s("UPS tests drone delivery for pharmacy parcels", ("UPS",)), {})
    assert not news.drone_noise(s("FAA Part 108 final rule published"), {})
    assert not news.drone_noise({"cat": "Pricing & GRI", "title": "USPS raises prices", "sum": "", "c": ["USPS"]}, {})


def test_the_live_news_has_no_repeated_ids():
    import json
    ids = [x["id"] for x in json.loads((Path(__file__).resolve().parent.parent / "data" / "news.json").read_text())]
    assert len(ids) == len(set(ids))


def test_an_older_archive_copy_never_counts_as_a_change():
    import watch
    from types import SimpleNamespace as P
    assert watch.stale_archive(P(via="archive", when="2026-12-16"), {"copy": "2026-12-18"})       # older capture: skip
    assert not watch.stale_archive(P(via="archive", when="2026-12-19"), {"copy": "2026-12-18"})   # newer capture: a real read
    assert not watch.stale_archive(P(via="plain", when=None), {"copy": "2026-12-18"})             # the live page always counts
    assert not watch.stale_archive(P(via="archive", when="2026-12-16"), {})                         # nothing saved yet
