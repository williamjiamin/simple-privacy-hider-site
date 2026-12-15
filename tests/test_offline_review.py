"""Guide-only resource boundary. No real app, identity, or live service."""
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PAGE = ROOT / 'apps/simple-privacy-hider/guide.html'
STYLE = ROOT / 'assets/review-guide.css'


def test_local_review_contract():
    html = PAGE.read_text(encoding='utf-8')
    assert "connect-src 'none'" in html and "form-action 'none'" in html
    assert html.count('id="offline"') == html.count('href="#offline"') == 1
    details = html.split('<details id="offline">')[1].split('</details>')[0]
    for clue in ['cannot show', 'store lookup', 'unknown', 'not a connection log', 'Keep your results local']:
        assert clue in details
    for absent in ['href=', 'src=', '<form', '<script', 'mailto:']:
        assert absent not in details
    assert 'url(' not in STYLE.read_text(encoding='utf-8')


@pytest.mark.skipif(not os.getenv('CHROMIUM'), reason='provide an offline test browser')
def test_disclosure_uses_only_two_local_files():
    sync = pytest.importorskip('playwright.sync_api').sync_playwright
    with sync() as pw:
        browser = pw.chromium.launch(executable_path=os.environ['CHROMIUM'], headless=True)
        try:
            for width in [320, 390, 768, 1440]:
                for js in [False, True]:
                    page = browser.new_page(java_script_enabled=js, viewport={'width':width, 'height':860})
                    queries, violations = [], []
                    page.on('request', lambda r: queries.append(r.url))
                    page.on('console', lambda m: violations.append(1) if m.type == 'error' else None)
                    page.route('http://**/*', lambda r: r.abort())
                    page.route('https://**/*', lambda r: r.abort())
                    page.goto(PAGE.as_uri())
                    page.locator('a[href="#offline"]').click()
                    assert page.url.endswith('#offline')
                    target = page.locator('#offline')
                    summary = target.locator('summary')
                    summary.focus()
                    if not target.evaluate('(d) => d.open'):
                        page.keyboard.press('Enter')
                    assert target.locator('p').first.is_visible()
                    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                    assert summary.bounding_box()['height'] >= 44
                    page.keyboard.press('Space')
                    assert not target.locator('p').first.is_visible()
                    assert queries == [PAGE.as_uri(), STYLE.as_uri()] and not violations
                    page.close()
        finally:
            browser.close()
