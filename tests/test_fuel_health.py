"""B8: UPS and FedEx weekly fuel never fail quietly. A missing OILPRICE_API_KEY or a failing service is logged as a GitHub
error annotation and recorded in data/fuel.json "health"; the free sources still run and the file is still saved."""
import json


def _no_page_reads(data_dir):
    """The live data may say FedEx was just read from its own page, which skips the key path these tests exercise."""
    f = json.loads((data_dir / "fuel.json").read_text())
    f.pop("health", None)
    (data_dir / "fuel.json").write_text(json.dumps(f))


def _offline(monkeypatch, fuel):
    for f in ("ontrac", "dhl_express", "usps", "eia_spot", "fred_diesel"):
        monkeypatch.setattr(fuel, f, lambda *a, **k: (_ for _ in ()).throw(RuntimeError("offline")))


def test_missing_key_is_logged_loudly(data_dir, monkeypatch, capsys):
    import fuel
    _no_page_reads(data_dir)
    _offline(monkeypatch, fuel)
    monkeypatch.delenv("OILPRICE_API_KEY", raising=False)
    monkeypatch.delenv("EIA_API_KEY", raising=False)
    fuel.main()
    err = capsys.readouterr().err
    assert err.count("::error title=Fuel surcharges::OILPRICE_API_KEY is not set") == 2
    saved = json.loads((data_dir / "fuel.json").read_text())
    assert saved["health"]["UPS"]["ok"] is False and saved["health"]["FedEx"]["why"] == "OILPRICE_API_KEY not set"


def test_failing_service_is_logged_and_recorded(data_dir, monkeypatch, capsys):
    import fuel
    _no_page_reads(data_dir)
    _offline(monkeypatch, fuel)
    monkeypatch.setenv("OILPRICE_API_KEY", "x")
    monkeypatch.delenv("EIA_API_KEY", raising=False)
    calls = []

    def oil(f, c, key):
        calls.append(c)
        if c == "UPS":
            raise RuntimeError("401 Unauthorized")
        return 3
    monkeypatch.setattr(fuel, "oilprice", oil)
    fuel.main()
    err = capsys.readouterr().err
    assert calls == ["UPS", "FedEx"]
    assert "::error title=Fuel surcharges::UPS weekly fuel was NOT updated" in err and "401 Unauthorized" in err
    h = json.loads((data_dir / "fuel.json").read_text())["health"]
    assert h["UPS"]["ok"] is False and h["FedEx"]["ok"] is True and h["FedEx"]["last_ok"]


def test_empty_history_counts_as_a_failure(monkeypatch):
    import fuel, requests

    class R:
        def __init__(self, data): self.data = data
        def raise_for_status(self): pass
        def json(self): return {"data": self.data}
    seq = iter([R({"service_levels": []}), R({"history": []})])
    monkeypatch.setattr(requests, "get", lambda *a, **k: next(seq))
    try:
        fuel.oilprice({}, "UPS", "x")
    except RuntimeError as e:
        assert "no weekly history" in str(e)
    else:
        raise AssertionError("an empty answer must not pass as an update")


def test_every_service_level_is_kept_and_an_upcoming_week_is_not_this_weeks_rate(monkeypatch):
    """UPS international comes from the service-level list; a week posted for next Monday is stored, not shown as current."""
    import datetime as dt, fuel, requests
    today = dt.date.today()
    mon = today - dt.timedelta(days=today.weekday())
    nxt = mon + dt.timedelta(days=7)

    class R:
        def __init__(self, data): self.data = data
        def raise_for_status(self): pass
        def json(self): return {"data": self.data}
    latest = {"service_levels": [
        {"service_level": "ground", "surcharge_percent": 29.0, "effective_date": mon.isoformat()},
        {"service_level": "air", "surcharge_percent": 30.25, "effective_date": mon.isoformat()},
        {"service_level": "international_air_export", "surcharge_percent": 38.5, "effective_date": mon.isoformat()},
        {"service_level": "international_air_import", "surcharge_percent": 42.0, "effective_date": nxt.isoformat()}]}
    asked = []

    def get(url, params=None, **k):
        asked.append((url.rsplit("/", 1)[-1], (params or {}).get("service_level")))
        if url.endswith("/latest"): return R(latest)
        lvl = params["service_level"]
        return R({"history": [{"service_level": lvl, "surcharge_percent": 20.0 + len(asked), "effective_date": mon.isoformat()}]})
    monkeypatch.setattr(requests, "get", get)
    f = {}
    fuel.oilprice(f, "UPS", "x")
    assert f["hist2"]["UPS"]["intlExport"][mon.isoformat()] is not None
    assert f["hist2"]["UPS"]["intlImport"][nxt.isoformat()] == 42.0          # posted ahead: kept as an upcoming week
    assert "intlImport" not in f["current"]["UPS"]                            # ...and not this week's rate
    assert f["current"]["UPS"]["ground"] == 29.0 and f["current"]["UPS"]["intlExport"] == 38.5
    assert ("history", "international_air_export") in asked and ("history", "international_air_import") in asked
    n = len(asked)
    fuel.oilprice(f, "UPS", "x")                                              # same day: one call, history is not read again
    assert len(asked) == n + 1


def test_gap_fill_adds_missing_weeks_and_never_replaces_the_pages_figures(monkeypatch):
    import datetime as dt, fuel, requests
    today = dt.date.today()
    mon = today - dt.timedelta(days=today.weekday())
    old = mon - dt.timedelta(days=7)

    class R:
        def __init__(self, data): self.data = data
        def raise_for_status(self): pass
        def json(self): return {"data": self.data}

    def get(url, params=None, **k):
        if url.endswith("/latest"):
            return R({"service_levels": [{"service_level": "air", "surcharge_percent": 99.0, "effective_date": mon.isoformat()}]})
        return R({"history": [{"surcharge_percent": 99.0, "effective_date": mon.isoformat()},
                              {"surcharge_percent": 31.0, "effective_date": old.isoformat()}]})
    monkeypatch.setattr(requests, "get", get)
    f = {"hist2": {"FedEx": {"air": {mon.isoformat(): 30.0}}}, "current": {"FedEx": {"air": 30.0}}}
    fuel.oilprice(f, "FedEx", "x", fill_only=True)
    air = f["hist2"]["FedEx"]["air"]
    assert air[mon.isoformat()] == 30.0 and air[old.isoformat()] == 31.0      # the page's week kept; the missing week added
    assert f["current"]["FedEx"]["air"] == 30.0
