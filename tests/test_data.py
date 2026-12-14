"""The published data files the app reads must stay valid and consistent."""
import json
import re
from conftest import ROOT
from common import canon

DATA = ROOT / "data"


def test_every_json_file_parses():
    for p in DATA.glob("*.json"):
        json.loads(p.read_text())


def test_docs_have_no_duplicate_files():
    urls = [canon(d["u"]) for d in json.loads((DATA / "docs.json").read_text()) if d.get("u")]
    dup = {u for u in urls if urls.count(u) > 1}
    assert not dup, dup


def test_almanac_shape():
    alm = json.loads((DATA / "almanac.json").read_text())
    ids = [e["id"] for e in alm]
    assert len(ids) == len(set(ids))
    for e in alm:
        assert e["carrier"] and isinstance(e["year"], int) and e.get("kind") and e.get("headline"), e
        assert e.get("conf") in ("confirmed", "partial"), e


def test_patterns_figures_come_from_almanac():
    from themes import compact
    from common import numbers_supported
    src = compact(json.loads((DATA / "almanac.json").read_text()))
    fuel = (DATA / "fuel.json").read_text()   # the diesel price is stored to three places and quoted to two
    src += " " + fuel + " " + " ".join(f"{float(x):.2f}" for x in re.findall(r"\b\d+\.\d{3}\b", fuel))
    # the writer also sees recent price stories and storylines (themes.patterns), so their figures count as sourced too
    src += " " + " ".join(f"{s.get('title', '')}. {s.get('sum', '')}" for s in json.loads((DATA / "news.json").read_text()))
    src += " " + " ".join(f"{t.get('n', '')}: {t.get('s') or ''}" for t in json.loads((DATA / "threads.json").read_text()).values())
    for it in json.loads((DATA / "patterns.json").read_text()).get("items", []):
        assert not numbers_supported(it["t"] + " " + it["body"], src), it["t"]


def test_market_map_facts():
    mp = json.loads((DATA / "players.json").read_text())
    for pid, f in (mp.get("facts") or {}).items():
        assert f.get("vf"), pid
        if "geo" in f:
            lon, lat = f["geo"]
            assert -180 <= lon <= 180 and -90 <= lat <= 90, pid
    for m in mp.get("moves") or []:
        assert m.get("id") and m.get("k") and m.get("url"), m


def test_no_company_gets_a_parent_from_an_empty_name():
    """A non-Latin alias (メルカリ株式会社) normalizes to "" and once matched every missing parent: 28 companies were
    shown as owned by Mercari or Belposhta."""
    import players as P
    byname = P.Names()
    byname[P.norm("メルカリ株式会社")] = "mercari"
    byname[P.norm("UPS")] = "ups"
    assert byname.get(P.norm(None)) is None and "" not in byname and byname.get("ups") == "ups"
    import json
    from pathlib import Path
    pl = json.loads((Path(__file__).resolve().parent.parent / "data" / "players.json").read_text())
    assert not [p["id"] for p in pl["players"] if p.get("parent") in ("mercari", "belposhta")]


def test_logo_from_a_customer_logo_wall_is_rejected():
    """Delivery Solutions showed Sally Beauty's logo and Pitney Bowes units showed the Mastercard and WWE logos: the
    finder took a customer's logo from the company's own page."""
    from media import foreign_logo
    assert foreign_logo("https://deliverysolutions.co/hubfs/sally-logo.svg", "deliverysolutions.co", "deliverysolutions")
    assert foreign_logo("https://pitneybowes.com/content/dam/pitneybowes/us/en/shipping-and-mailing/client-logo/mastercard-logo.png/_jcr_content/renditions/mastercard-logo.400.webp", "pitneybowes.com", "pbecomfulfill")
    assert not foreign_logo("https://www.ups.com/assets/ups-logo-white.svg", "ups.com", "ups")
    assert not foreign_logo("https://www.ontrac.com/wp-content/uploads/2023/03/cropped-wordmark_black-red.png", "ontrac.com", "ontrac")
    assert not foreign_logo("https://dhl.com/apple-touch-icon.png", "dhl.com", "dhlexpress")
    assert not foreign_logo("https://www.odfl.com/x/fullcolorlogo-100x100.png", "odfl.com", "odfl")


def test_seed_export_runs_on_the_app(tmp_path):
    """pipeline/export_seed.js runs the app's built-in data section in Node (no window), every update run. Code added to
    that section that touches window or document breaks the export; this keeps it runnable."""
    import shutil, subprocess
    from pathlib import Path
    node = shutil.which("node")
    if not node:
        import pytest
        pytest.skip("node not installed")
    root = Path(__file__).resolve().parent.parent
    out = tmp_path / "seed.json"
    r = subprocess.run([node, str(root / "pipeline" / "export_seed.js"), str(root / "index.html"), str(out)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-800:]
    assert out.exists() and "stories" in r.stdout


def test_transimpact_carrier_updates_are_in_the_almanac():
    """Entries read from transimpact.com/carrier-updates: present once, sourced, in order, and the carrier page wins on dates."""
    alm = {e["id"]: e for e in json.loads((DATA / "almanac.json").read_text())}
    for i in ("fedex-2026-surcharge-2026-03-05", "ups-2026-surcharge-2026-05-31", "ups-2026-fuel-table-2026-06-01",
              "fedex-2026-fee-2026-07-20", "ups-2026-fuel-table-2026-11-02"):
        assert alm[i]["sources"] and alm[i]["details"], i
    assert alm["fedex-2026-fee-2026-07-20"]["conf"] == "confirmed"  # FedEx's page says July 20; TransImpact's list says July 30
    assert "$17.50" in alm["fedex-2026-fee-2026-07-20"]["headline"]
    assert alm["fedex-2026-gri-2026-01-05"]["announced"] == "2025-09-12"
    assert alm["fedex-2027-gri-2027-01-04"]["announced"] == "2026-09-18"
    assert alm["ups-2026-gri-2025-12-22"]["announced"] == "2025-10-31"
    # the Reddit-only claim about the EU is not stated as fact
    assert "EU" not in " ".join(alm["fedex-2026-fee-2026-08-03"]["details"])


def test_logo_finder_skips_customer_logo_walls():
    """Oct 26, 2026: BluJay showed Kellanova's logo, Symbotic C&S Wholesale Grocers' and Bringg a customer's: logos taken
    from a page's customer area or a customer/partner file path are never the page owner's."""
    from media import customer_image, NO_OWN_LOGO
    wall = '<h2>Our customers</h2><div><img class="logo" src="/c/cs-logo.svg"></div>'
    assert customer_image(wall, wall.index("<img"), "/c/cs-logo.svg")
    assert customer_image('<header><img class="logo" src="/Customer-logos/RF.svg"></header>', 8, "/Customer-logos/RF.svg")
    hdr = '<header class="top"><a href="/"><img class="logo" src="/wp-content/uploads/symbotic-logo.svg"></a></header>'
    assert not customer_image(hdr, hdr.index("<img"), "/wp-content/uploads/symbotic-logo.svg")
    assert "blujay" in NO_OWN_LOGO
    idx = json.loads((DATA / "logos.json").read_text())
    assert not any(idx.get(p, {}).get("f") for p in ("blujay",))
