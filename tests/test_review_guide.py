"""Offline contract and Chromium tests. Optionally set EVIDENCE_DIR to save real renders."""
from pathlib import Path
import json
import os
import xml.etree.ElementTree as ET
import pytest

CHROMIUM_BIN = os.getenv("CHROMIUM")
if not CHROMIUM_BIN:
    pytest.skip("CHROMIUM env var not set; skipping Playwright guide browser test", allow_module_level=True)
sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright

site = Path(__file__).resolve().parents[1]
guide = site / "apps/simple-privacy-hider/guide.html"
url = "https://privacy.rippaxlabs.com/apps/simple-privacy-hider/guide.html"
assert (site / "llms.txt").read_text(encoding="utf-8").count(url) == 1
assert [n.text for n in ET.parse(site / "sitemap.xml").findall(".//{*}loc")].count(url) == 1
assert 'id="simple-privacy-hider"' in (site / "support.html").read_text(encoding="utf-8")
assert 'href="./apps/simple-privacy-hider/guide.html"' in (site / "index.html").read_text(encoding="utf-8")
assert 'href="./guide.html"' in (guide.parent / "index.html").read_text(encoding="utf-8")
with sync_playwright() as driver:
    browser = driver.chromium.launch(executable_path=os.getenv("CHROMIUM"), headless=True)
    print("Browser", browser.version)
    for width in (320, 390, 768, 1280):
        for scripts in (False, True):
            page = browser.new_page(viewport={"width": width, "height": 860}, java_script_enabled=scripts)
            page.set_default_timeout(3500)
            page.route("https://**/*", lambda route: route.abort())
            page.route("http://**/*", lambda route: route.abort())
            requests, errors = [], []
            page.on("request", lambda r: requests.append(r.url))
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(guide.as_uri())
            assert page.locator("h1").count() == 1
            assert page.locator("h2").count() == 3
            assert page.locator("script:not([type='application/ld+json']),form,iframe").count() == 0
            data = json.loads(page.locator("script").text_content())
            assert data["@type"] == "TechArticle" and data["headline"] == page.title()
            assert data["url"] == page.locator("link[rel=canonical]").get_attribute("href") == url
            assert page.evaluate("getComputedStyle(document.body).backgroundColor") == "rgb(9, 20, 37)"
            assert page.evaluate("document.body.scrollWidth <= innerWidth")
            page.keyboard.press("Tab")
            assert page.locator(".skip:focus").is_visible()
            page.keyboard.press("Enter")
            assert page.url.endswith("#main")
            page.locator(".jump").click()
            assert page.url.endswith("#review")
            for idx, title in enumerate(("iPhone", "Android")):
                row = page.locator("details").nth(idx)
                control = row.locator("summary")
                assert control.inner_text() == title and not row.locator("p").is_visible()
                control.focus()
                page.keyboard.press("Enter")
                assert row.locator("p").is_visible() and "Settings" in row.inner_text()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert page.evaluate("document.querySelectorAll('[id]').length === new Set([...document.querySelectorAll('[id]')].map(e=>e.id)).size")
            if not scripts and width in (390, 1280) and os.getenv("EVIDENCE_DIR"):
                out = Path(os.environ["EVIDENCE_DIR"])
                out.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(out / f"guide-{width}.png"), full_page=True)
            assert not errors and not [u for u in requests if not u.startswith("file:")]
            assert len(requests) == 2, requests
            page.locator('footer a[href="./index.html"]').click()
            assert page.url == (guide.parent / "index.html").as_uri()
            page.close()
            print("PASS", width, "JS", scripts, "2 local requests; disclosure and policy path OK")
    browser.close()
