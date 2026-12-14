"""One-off check of how ups.com answers the GitHub runner for the fuel surcharge page (run by .github/workflows/upsdiag.yml).
Prints what each way of loading the page returns, and any data file the page loads that holds the weekly history."""
import json, re, sys

import requests

from fetch import BROWSER

URL = "https://www.ups.com/us/en/support/shipping-support/shipping-costs-rates/fuel-surcharges"
DATE = re.compile(r"\d{2}/\d{2}/20\d{2}")


def show(label, body, ctype=""):
    t = body if isinstance(body, str) else body.decode("utf-8", "replace")
    dates = sorted(set(DATE.findall(t)))[-4:]
    print(f"[{label}] type={ctype!r} len={len(t)} has 'Effective Start Date'={'Effective Start Date' in t} "
          f"has 'SurchargeHistory'={'SurchargeHistory' in t} latest dates={dates}")
    print("   start:", re.sub(r"\s+", " ", t[:240]))


print("== 1. plain request with browser headers")
try:
    r = requests.get(URL, headers=BROWSER, timeout=30, allow_redirects=True)
    print("   status", r.status_code, "final", r.url, "disposition", r.headers.get("content-disposition"))
    show("requests", r.text, r.headers.get("content-type"))
except Exception as e:
    print("   failed:", e)

for u in ("https://www.ups.com/assets/resources/fuel-surcharge/us.json",):
    try:
        r = requests.get(u, headers=BROWSER, timeout=30)
        print("== json candidate", u, r.status_code)
        show("json", r.text, r.headers.get("content-type"))
    except Exception as e:
        print("   failed:", e)

import os, urllib.parse
tpl = os.environ.get("PP_FETCH_PROXY", "")
if "{url}" in tpl:
    print("== 0. through the unblocking service (PP_FETCH_PROXY)")
    try:
        r = requests.get(tpl.replace("{url}", urllib.parse.quote(URL, safe="")), timeout=120)
        print("   status", r.status_code)
        show("proxy", r.text, r.headers.get("content-type"))
        import filings, fuelpages
        w = fuelpages.ups_weeks(filings.to_text(r.text))
        print("   READ OK:", len(w), "weeks; newest", max(w), w[max(w)])
    except Exception as e:
        print("   proxy read failed:", e)
else:
    print("== 0. PP_FETCH_PROXY is not set")

from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch(args=["--disable-blink-features=AutomationControlled"])

    print("== 2. browser, plain goto (what the watcher does), recording responses")
    ctx = b.new_context(user_agent=BROWSER["User-Agent"], locale="en-US", accept_downloads=True)
    pg = ctx.new_page()
    seen = []
    pg.on("response", lambda r: seen.append((r.url, r.status, r.headers.get("content-type", ""), r.headers.get("content-disposition", ""))))
    dl = []
    pg.on("download", lambda d: dl.append(d))
    try:
        pg.goto(URL, wait_until="networkidle", timeout=45000)
        show("goto", pg.content(), "rendered")
    except Exception as e:
        print("   goto failed:", str(e).splitlines()[0])
    for u, s, t, d in seen[:6]:
        print("   resp", s, t[:40], d[:60], u[:140])
    for d in dl:
        try:
            path = d.path()
            data = open(path, "rb").read()
            print("   download suggested name:", d.suggested_filename)
            show("downloaded file", data, "download")
        except Exception as e:
            print("   download read failed:", e)
    ctx.close()

    print("== 3. browser, main page forced to render as HTML, all data responses checked")
    ctx = b.new_context(user_agent=BROWSER["User-Agent"], locale="en-US", viewport={"width": 1366, "height": 900})
    pg = ctx.new_page()
    pg.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

    def as_html(route):
        try:
            resp = route.fetch()
            h = dict(resp.headers)
            h.pop("content-disposition", None)
            h["content-type"] = "text/html; charset=utf-8"
            route.fulfill(response=resp, headers=h)
        except Exception as e:
            print("   route failed:", e); route.continue_()

    pg.route(lambda u: u.split("?")[0].rstrip("/") == URL, as_html)
    hits = []

    def look(r):
        try:
            t = r.headers.get("content-type", "")
            if "json" in t or r.url.endswith(".json") or "javascript" not in t and "html" not in t and "css" not in t and "image" not in t and "font" not in t:
                body = r.text()
                if DATE.search(body) or "Surcharge" in body:
                    hits.append((r.url, t, body))
        except Exception:
            pass
    pg.on("response", look)
    try:
        pg.goto(URL, wait_until="networkidle", timeout=60000)
        pg.wait_for_timeout(3000)
        html = pg.content()
        show("forced html", html, "rendered")
        txt = pg.inner_text("body")
        i = txt.find("Effective Start Date")
        print("   table text:", re.sub(r"\s+", " ", txt[i:i + 500]) if i >= 0 else "(no table heading in the text)")
    except Exception as e:
        print("   forced goto failed:", str(e).splitlines()[0])
    for u, t, body in hits[:8]:
        print("   DATA", t[:30], u[:160])
        show("data", body, t)
    b.close()
