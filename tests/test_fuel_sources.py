"""Fuel readers that went stale in Nov 2026: DHL's weekly table moved to its own page, and EIA's weekly spot page stopped
updating (jet fuel, WTI and Brent now come from FRED's copy of EIA's daily prices, averaged by week ending Friday)."""
import datetime as dt
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pipeline"))
import fuel as F  # noqa: E402


class R:
    def __init__(self, text):
        self.text = text


FRED_CSV = """observation_date,DJFUELUSGULF,DCOILWTICO,DCOILBRENTEU
2026-11-16,3.794,89.24,92.90
2026-11-17,3.763,89.53,92.94
2026-11-18,3.662,86.81,92.88
2026-11-19,3.697,86.78,95.17
2026-11-20,3.624,87.59,92.76
2026-11-23,3.397,81.42,91.20
2026-11-24,3.397,82.24,91.80
2026-11-25,3.404,84.02,96.11
2026-11-26,,,98.14
2026-11-27,3.424,83.44,99.91
2026-11-30,3.236,82.77,99.13
2026-12-01,3.338,86.72,98.28
"""


def test_fred_spot_stores_finished_weeks_as_friday_averages(monkeypatch):
    monkeypatch.setattr(F, "get", lambda url: R(FRED_CSV))
    fuel = {"spot": {"jet": [["2026-10-16", 4.5]]}}
    assert F.fred_spot(fuel, today=dt.date(2026, 12, 5)) == 3
    jet = dict(fuel["spot"]["jet"])
    assert jet["2026-10-16"] == 4.5                                      # older weeks stay
    assert jet["2026-11-20"] == round((3.794 + 3.763 + 3.662 + 3.697 + 3.624) / 5, 3)
    assert jet["2026-11-27"] == round((3.397 + 3.397 + 3.404 + 3.424) / 4, 3)   # the Thanksgiving blank is skipped
    assert "2026-12-04" not in jet                                       # only two days of that week came through
    assert dict(fuel["spot"]["brent"])["2026-11-27"] == round((91.20 + 91.80 + 96.11 + 98.14 + 99.91) / 5, 2)


def test_fred_spot_with_nothing_read_is_an_error(monkeypatch):
    monkeypatch.setattr(F, "get", lambda url: R("observation_date,OTHER\n"))
    with pytest.raises(ValueError):
        F.fred_spot({}, today=dt.date(2026, 12, 5))


DHL_PAGE = """<h2>Weekly Fuel Surcharge rates</h2><table><tr><th>Period</th><th>Export Surcharge</th><th>Import Surcharge</th></tr>
<tr><td>December 07-13 2026</td><td>34.75%</td><td>38.50%</td></tr>
<tr><td>November 30-December 06 2026</td><td>36.25%</td><td>40.00%</td></tr>
<tr><td>October 26-November 01 2026</td><td>37.25%</td><td>41.00%</td></tr></table>"""


def test_dhl_reads_the_new_fuel_surcharge_page(monkeypatch):
    seen = []
    def get(url):
        seen.append(url)
        return R(DHL_PAGE if url.endswith("/fuel-surcharge.html") else "<p>See the fuel surcharge page.</p>")
    monkeypatch.setattr(F, "get", get)
    fuel = {}
    assert F.dhl_express(fuel) == 3
    assert fuel["dhl"]["2026-12-07"] == [34.75, 38.5]
    assert fuel["dhl"]["2026-11-30"] == [36.25, 40.0]
    assert fuel["dhl"]["2026-10-26"] == [37.25, 41.0]
    assert seen[0].endswith("/surcharges/fuel-surcharge.html")


def test_dhl_with_no_table_anywhere_is_an_error(monkeypatch):
    monkeypatch.setattr(F, "get", lambda url: R("<p>nothing here</p>"))
    with pytest.raises(ValueError):
        F.dhl_express({})


USPS_PAGE = """<h2>Effective Fuel Surcharge</h2><table><tr><th>Effective Date Range</th><th>Priority Mail Express and Priority Mail (Jet Fuel)</th><th>USPS Ground Advantage and Parcel Select (Diesel)</th></tr>
<tr><td>01/24/27 - 01/30/27</td><td>11.50%</td><td>11.25%</td></tr>
<tr><td>01/17/27 - 01/23/27</td><td>11.00%</td><td>11.00%</td></tr></table>"""


def test_usps_reads_its_weekly_fuel_table_and_keeps_the_8_percent_start(monkeypatch):
    monkeypatch.setattr(F, "get", lambda url: R(USPS_PAGE))
    fuel = {}
    assert F.usps(fuel) == 2
    assert fuel["usps"]["2027-01-17"] == [11.0, 11.0]
    assert fuel["usps"]["2027-01-24"] == [11.5, 11.25]
    assert fuel["usps"]["2026-04-26"] == [8.0, 8.0]


def test_usps_with_no_table_is_an_error(monkeypatch):
    monkeypatch.setattr(F, "get", lambda url: R("<p>nothing here</p>"))
    with pytest.raises(ValueError):
        F.usps({})


def test_amazon_rate_follows_its_service_guide_table_with_a_week_lag():
    assert F.amazon_pct(2.90) == 14.50 and F.amazon_pct(3.01) == 14.50 and F.amazon_pct(3.02) == 14.75
    assert F.amazon_pct(4.69) == 18.00 and F.amazon_pct(5.10) == 19.00          # the guide's own example
    assert F.amazon_pct(2.50) is None
    fuel = {"diesel": [["2026-11-30", 5.474]]}
    F.amazon(fuel)
    assert fuel["amazon"] == {"2026-12-07": [19.75]}


def test_ontrac_west_and_dhl_ecommerce_tables_are_read(monkeypatch):
    pages = {"west": "<td>December 7, 2026 to December 13, 2026</td><td>27.25%</td><td>November 30, 2026 to December 6, 2026</td><td>28.00%</td>",
             "dhl": "<p>December 1-31, 2026</p><td>$0.32</td><td>$0.62</td><p>November 1-30, 2026</p><td>$0.32</td><td>$0.60</td>"}
    monkeypatch.setattr(F, "get", lambda url: R(pages["west" if "west-coast" in url else "dhl"]))
    fuel = {}
    assert F.ontrac_west(fuel) == 2 and fuel["ontrac_west"]["2026-12-07"] == [27.25]
    assert F.dhl_ecom(fuel) == 2 and fuel["dhl_ecom"]["2026-12-01"] == [0.32, 0.62] and fuel["dhl_ecom"]["2026-11-01"] == [0.32, 0.60]


# ---------------------------------------------------------------- M&A card stories stay in News (Dec 2026)
def test_stories_behind_ma_cards_never_age_out(data_dir, monkeypatch):
    import common
    import news as N
    monkeypatch.setattr(N, "KEEP_LIVE", 2)
    common.save("deals.json", [{"title": "A buys B", "story": "old1", "updates": [{"d": "2026-01-02", "story": "old2"}]}])
    live = [{"id": i, "date": d} for i, d in (("n1", "2026-12-05"), ("n2", "2026-12-04"), ("n3", "2026-12-03"),
                                                ("old1", "2026-01-01"), ("old2", "2026-01-02"), ("old3", "2026-01-03"))]
    assert [s["id"] for s in N.keep_window(live)] == ["n1", "n2", "old1", "old2"]


def test_restore_puts_stories_back_once(data_dir):
    import common
    import news as N
    common.save("restore.json", [{"id": "r1", "date": "2026-10-01", "title": "Back"}, {"id": "gone", "date": "2026-10-02", "title": "Dropped"}])
    common.save("drop.json", ["gone"])
    live = [{"id": "n1", "date": "2026-12-05"}]
    assert N.restore_pinned(live) == 1 and [s["id"] for s in live] == ["n1", "r1"]
    assert common.load("restore.json", None) == [] and N.restore_pinned(live) == 0


def test_saved_stories_never_carry_writer_notes(data_dir):
    import common
    common.save("news.json", [{"id": "x", "title": "USPS files to raise prices",
                               "sum": "USPS filed notice to raise prices. The portion of the release provided gives no percentage.",
                               "plain": "Prices go up. The excerpt gives no amounts."}])
    s = common.load("news.json", [])[0]
    assert s["sum"] == "USPS filed notice to raise prices." and s["plain"] == "Prices go up."


def test_built_in_ma_cards_keep_their_stories_too(data_dir, monkeypatch):
    import common
    import news as N
    monkeypatch.setattr(N, "KEEP_LIVE", 1)
    common.save("deals.json", [])
    common.save("seed.json", {"news": [], "deals": [{"title": "ReturnPro buys iF Returns", "story": "dl-x"}]})
    live = [{"id": "n1", "date": "2026-12-05"}, {"id": "dl-x", "date": "2026-07-08"}, {"id": "old", "date": "2026-07-01"}]
    assert [s["id"] for s in N.keep_window(live)] == ["n1", "dl-x"]
