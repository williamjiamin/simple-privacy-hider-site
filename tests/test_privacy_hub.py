from __future__ import annotations

import json
import re
import shutil
import subprocess
import urllib.parse
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_PATH = REPO_ROOT / "data" / "apps-manifest.json"
ANDROID_PARITY_ROOT = REPO_ROOT.parent

CANONICAL_ORIGIN = "https://privacy.rippaxlabs.com"
CANONICAL_PAGES = {
    "index.html": f"{CANONICAL_ORIGIN}/",
    "privacy.html": f"{CANONICAL_ORIGIN}/privacy.html",
    "support.html": f"{CANONICAL_ORIGIN}/support.html",
    "terms.html": f"{CANONICAL_ORIGIN}/terms.html",
    "apps/simple-vibrator-ai/index.html": f"{CANONICAL_ORIGIN}/apps/simple-vibrator-ai/",
    "apps/simple-visual-noise/index.html": f"{CANONICAL_ORIGIN}/apps/simple-visual-noise/",
    "apps/simple-privacy-hider/index.html": f"{CANONICAL_ORIGIN}/apps/simple-privacy-hider/",
    "apps/simple-video-editor/index.html": f"{CANONICAL_ORIGIN}/apps/simple-video-editor/",
    "apps/simple-pattern/index.html": f"{CANONICAL_ORIGIN}/apps/simple-pattern/",
    "apps/simple-math/index.html": f"{CANONICAL_ORIGIN}/apps/simple-math/",
}
ALL_HTML_PAGES = {
    **CANONICAL_PAGES,
    "404.html": f"{CANONICAL_ORIGIN}/404.html",
}

SIBLING_APP_DIRS = [
    "Simple-Vibrator-AI-Android",
    "SimpleVisualNoise-android",
    "SimplePrivacyHider-android",
    "SimpleVideoEditor-android",
    "SimplePattern-android",
    "SimpleMath-android",
]
HAS_LOCAL_ANDROID_REPOS = all((ANDROID_PARITY_ROOT / name).is_dir() for name in SIBLING_APP_DIRS)


class PageInspector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.html_lang: str | None = None
        self.h1_count = 0
        self.ids: list[str] = []
        self.title_parts: list[str] = []
        self._in_title = False
        self._in_jsonld = False
        self._jsonld_buf: list[str] = []
        self.jsonld_blocks: list[str] = []
        self.metas: list[dict[str, str]] = []
        self.links: list[dict[str, str]] = []
        self.hrefs: list[str] = []
        self.srcs: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = {k.lower(): (v or "") for k, v in attrs}
        t = tag.lower()
        if t == "html":
            self.html_lang = attr_map.get("lang")
        if t == "h1":
            self.h1_count += 1
        if "id" in attr_map and attr_map["id"]:
            self.ids.append(attr_map["id"])
        if t == "title":
            self._in_title = True
        if t == "meta":
            self.metas.append(attr_map)
        if t == "link":
            self.links.append(attr_map)
            if attr_map.get("href"):
                self.hrefs.append(attr_map["href"])
        if t == "a" and attr_map.get("href"):
            self.hrefs.append(attr_map["href"])
        if t == "script":
            if attr_map.get("src"):
                self.srcs.append(attr_map["src"])
            if attr_map.get("type", "").lower() == "application/ld+json":
                self._in_jsonld = True
                self._jsonld_buf = []
        if t in {"img", "source"} and attr_map.get("src"):
            self.srcs.append(attr_map["src"])

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self._in_title = False
        if t == "script" and self._in_jsonld:
            self._in_jsonld = False
            self.jsonld_blocks.append("".join(self._jsonld_buf).strip())
            self._jsonld_buf = []

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_parts.append(data)
        if self._in_jsonld:
            self._jsonld_buf.append(data)


def parse_html(rel_path: str) -> tuple[PageInspector, str]:
    text = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
    parser = PageInspector()
    parser.feed(text)
    parser.close()
    return parser, text


def hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def relative_luminance(rgb: tuple[int, int, int]) -> float:
    def channel(c: int) -> float:
        s = c / 255.0
        return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = rgb
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast_ratio(c1: str, c2: str) -> float:
    l1 = relative_luminance(hex_to_rgb(c1))
    l2 = relative_luminance(hex_to_rgb(c2))
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)


@pytest.mark.parametrize("rel_path,expected_canonical", list(ALL_HTML_PAGES.items()))
def test_html_metadata_links_and_compliance(rel_path: str, expected_canonical: str) -> None:
    parser, raw = parse_html(rel_path)

    assert parser.html_lang == "en", f"{rel_path} must declare lang='en'"
    assert parser.h1_count == 1, f"{rel_path} must have exactly one <h1>, found {parser.h1_count}"
    assert len(parser.ids) == len(set(parser.ids)), f"{rel_path} contains duplicate id attributes: {parser.ids}"

    title = "".join(parser.title_parts).strip()
    assert title, f"{rel_path} must have non-empty <title>"

    meta_names = {m.get("name", "").lower(): m.get("content", "") for m in parser.metas if m.get("name")}
    meta_props = {m.get("property", "").lower(): m.get("content", "") for m in parser.metas if m.get("property")}

    assert meta_names.get("description", "").strip(), f"{rel_path} missing meta description"
    canonicals = [l.get("href", "") for l in parser.links if "canonical" in l.get("rel", "").lower().split()]
    assert canonicals == [expected_canonical], f"{rel_path} canonical mismatch: {canonicals}"

    assert meta_props.get("og:url") == expected_canonical, f"{rel_path} og:url mismatch"
    assert meta_props.get("og:title"), f"{rel_path} missing og:title"
    assert meta_props.get("og:description"), f"{rel_path} missing og:description"
    assert meta_props.get("og:type") == "website", f"{rel_path} missing og:type=website"

    if rel_path == "404.html":
        assert "noindex" in meta_names.get("robots", "").lower()
        for ref in parser.hrefs + parser.srcs:
            assert not ref.startswith("./"), f"404.html must not use document-relative './' path: {ref}"
            if not ref.startswith(("http://", "https://", "mailto:", "#")):
                assert ref.startswith("/"), f"404.html local reference must be root-relative '/': {ref}"

    assert "https://rippaxlabs.com/" in parser.hrefs, f"{rel_path} missing hub link https://rippaxlabs.com/"
    assert "https://rippaxlabs.com/products/" in parser.hrefs, f"{rel_path} missing hub products link"

    lowered = raw.lower()
    for forbidden in ("lipai wang", "lipai-wang", "williamjiaminus@gmail.com", "todo", "fixme", "tbd"):
        assert forbidden not in lowered, f"{rel_path} contains forbidden string '{forbidden}'"

    # Every local relative href/src must resolve to an existing file in REPO_ROOT.
    page_dir = (REPO_ROOT / rel_path).parent
    for ref in parser.hrefs + parser.srcs:
        if ref.startswith(("http://", "https://", "mailto:", "#")):
            continue
        path_only = urllib.parse.urlsplit(ref).path
        if not path_only:
            continue
        target = (REPO_ROOT / path_only.lstrip("/")) if path_only.startswith("/") else (page_dir / path_only)
        target = target.resolve()
        assert str(target).startswith(str(REPO_ROOT.resolve())), f"{rel_path} escapes repo root: {ref}"
        if target.is_dir():
            assert (target / "index.html").is_file(), f"{rel_path} directory link missing index.html: {ref}"
        else:
            assert target.is_file(), f"{rel_path} broken local reference: {ref} -> {target}"


@pytest.mark.parametrize("rel_path,expected_canonical", list(ALL_HTML_PAGES.items()))
def test_json_ld_schema_validity(rel_path: str, expected_canonical: str) -> None:
    parser, _ = parse_html(rel_path)
    assert len(parser.jsonld_blocks) == 1, f"{rel_path} must contain exactly one JSON-LD block"

    data = json.loads(parser.jsonld_blocks[0])
    assert data.get("@context") == "https://schema.org"
    graph = data.get("@graph")
    assert isinstance(graph, list) and len(graph) >= 3

    by_type = {node.get("@type"): node for node in graph if isinstance(node, dict)}
    org = by_type.get("Organization")
    assert org is not None, f"{rel_path} missing Organization JSON-LD node"
    assert org.get("@id") == "https://rippaxlabs.com/#organization"
    assert org.get("name") == "RippaX Labs, LLC"
    assert org.get("url") == "https://rippaxlabs.com/"

    website = by_type.get("WebSite")
    assert website is not None and website.get("url") == f"{CANONICAL_ORIGIN}/"

    webpage = by_type.get("WebPage")
    assert webpage is not None and webpage.get("url") == expected_canonical

    if rel_path.startswith("apps/"):
        app_node = by_type.get("SoftwareApplication")
        assert app_node is not None, f"{rel_path} missing SoftwareApplication JSON-LD node"
        assert app_node.get("url") == expected_canonical
        assert app_node.get("identifier", "").startswith("com.williamjiamin.")

    serialized = json.dumps(data)
    assert "http://" not in serialized, f"{rel_path} JSON-LD must use HTTPS URLs only"


def test_app_specific_truth_and_safety_rules() -> None:
    vibrator_html = (REPO_ROOT / "apps/simple-vibrator-ai/index.html").read_text(encoding="utf-8").lower()
    assert "adults" in vibrator_html and "18+" in vibrator_html
    assert "under 13" not in vibrator_html and "<13" not in vibrator_html

    pattern_html = (REPO_ROOT / "apps/simple-pattern/index.html").read_text(encoding="utf-8").lower()
    assert "com.williamjiamin.simplepattern" in pattern_html
    assert "com.williamjiamin.simplevibratorai" in pattern_html
    assert "zero firebase" in pattern_html
    assert "we may use firebase" not in pattern_html

    math_html = (REPO_ROOT / "apps/simple-math/index.html").read_text(encoding="utf-8")
    assert "Ages 6–8" in math_html or "Ages 6-8" in math_html
    assert "ParentGateChallenge" in math_html
    assert "blockNetworkLoads=true" in math_html
    assert "Erase on-device learning data" in math_html


def test_seo_geo_and_edge_files_parity() -> None:
    robots = (REPO_ROOT / "robots.txt").read_text(encoding="utf-8")
    assert f"Host: {CANONICAL_ORIGIN}" in robots
    assert f"Sitemap: {CANONICAL_ORIGIN}/sitemap.xml" in robots
    for bot in ("GPTBot", "ClaudeBot", "PerplexityBot", "Google-Extended"):
        assert bot in robots

    sitemap_xml = (REPO_ROOT / "sitemap.xml").read_text(encoding="utf-8")
    root = ET.fromstring(sitemap_xml)
    ns = {"sm": "http://www.sitemaps.org/schemas/sitemap/0.9"}
    locs = {el.text.strip() for el in root.findall("sm:url/sm:loc", ns) if el.text}
    expected_locs = set(CANONICAL_PAGES.values()) | {
        f"{CANONICAL_ORIGIN}/apps/simple-privacy-hider/guide.html"
    }
    assert locs == expected_locs
    assert f"{CANONICAL_ORIGIN}/404.html" not in locs

    llms = (REPO_ROOT / "llms.txt").read_text(encoding="utf-8")
    for url in CANONICAL_PAGES.values():
        assert url in llms, f"llms.txt missing canonical URL: {url}"
    assert f"{CANONICAL_ORIGIN}/data/apps-manifest.json" in llms
    assert "https://rippaxlabs.com/" in llms
    assert "https://rippaxlabs.com/products/" in llms
    assert "privacy@rippaxlabs.com" in llms
    assert "support@rippaxlabs.com" in llms

    headers = (REPO_ROOT / "_headers").read_text(encoding="utf-8")
    assert "X-Content-Type-Options: nosniff" in headers
    assert "X-Frame-Options: DENY" in headers


def test_manifest_json_to_html_permission_parity() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    apps = manifest["apps"]
    assert len(apps) == 6
    assert manifest["organization"]["name"] == "RippaX Labs, LLC"
    assert manifest["organization"]["privacyEmail"] == "privacy@rippaxlabs.com"

    for app in apps:
        policy_file = REPO_ROOT / app["policyPath"].strip("/") / "index.html"
        assert policy_file.is_file(), f"Missing policy page for {app['slug']}"
        html_text = policy_file.read_text(encoding="utf-8")
        assert app["applicationId"] in html_text
        all_perms = app["permissions"] + app["wearPermissions"] + app["mergedPermissions"]
        for perm in all_perms:
            assert perm["name"] in html_text, f"{app['slug']} HTML missing permission {perm['name']}"


def test_styles_wcag_aa_contrast_and_explorer_js_syntax() -> None:
    css = (REPO_ROOT / "assets" / "styles.css").read_text(encoding="utf-8")
    vars_found = dict(re.findall(r"--([a-z0-9-]+):\s*(#[0-9a-fA-F]{6})\s*;", css))

    pairs = [
        ("ink", "bg"),
        ("ink-soft", "bg"),
        ("muted", "bg"),
        ("accent", "bg"),
        ("ink", "panel"),
        ("ink-soft", "panel"),
        ("muted", "panel"),
        ("accent", "panel"),
        ("accent-ink", "accent"),
        ("badge-safe-ink", "badge-safe-bg"),
        ("badge-ad-ink", "badge-ad-bg"),
        ("badge-adult-ink", "badge-adult-bg"),
        ("badge-kids-ink", "badge-kids-bg"),
    ]
    for fg, bg in pairs:
        ratio = contrast_ratio(vars_found[fg], vars_found[bg])
        assert ratio >= 4.5, f"WCAG AA failure for --{fg} on --{bg}: {ratio:.2f}"

    node_bin = shutil.which("node")
    assert node_bin is not None, "node is required to check assets/explorer.js"
    res = subprocess.run([node_bin, "--check", str(REPO_ROOT / "assets" / "explorer.js")], capture_output=True, text=True)
    assert res.returncode == 0, f"node --check failed: {res.stderr}"


def test_404_root_relative_and_csp_no_inline_styles() -> None:
    html_404 = (REPO_ROOT / "404.html").read_text(encoding="utf-8")
    assert "./" not in html_404, "404.html must not contain './' relative paths (breaks nested 404 URLs)"
    assert 'href="/assets/styles.css"' in html_404

    headers = (REPO_ROOT / "_headers").read_text(encoding="utf-8")
    assert "style-src 'self'" in headers

    explorer_js = (REPO_ROOT / "assets" / "explorer.js").read_text(encoding="utf-8")
    assert "style=" not in explorer_js.lower(), "assets/explorer.js must not emit inline style= attributes under strict CSP"

    for rel_path in ALL_HTML_PAGES:
        raw = (REPO_ROOT / rel_path).read_text(encoding="utf-8")
        assert not re.search(r'\sstyle\s*=\s*["\']', raw, re.IGNORECASE), f"{rel_path} contains inline style= attribute"

    css = (REPO_ROOT / "assets" / "styles.css").read_text(encoding="utf-8")
    assert ".card .hero-actions" in css


def test_explorer_js_search_and_filter_accuracy() -> None:
    node_bin = shutil.which("node")
    assert node_bin is not None, "node is required to run assets/explorer.js behavior tests"

    probe_script = r"""
const fs = require("fs");
const vm = require("vm");
const manifest = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const code = fs.readFileSync(process.argv[3], "utf8");

function makeEl(id) {
  return {
    id,
    value: "",
    textContent: "",
    _innerHTML: "",
    hidden: false,
    dataset: {},
    attrs: {},
    listeners: {},
    setAttribute(k, v) { this.attrs[k] = v; },
    addEventListener(ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); },
    querySelectorAll(sel) {
      if (id === "privacy-explorer" && sel === "[data-filter]") return chips;
      return [];
    },
    get innerHTML() { return this._innerHTML; },
    set innerHTML(v) { this._innerHTML = v; }
  };
}

const chips = ["all", "no-ads", "admob", "kids", "adults", "camera-mic", "bluetooth-nearby", "zero-internet"].map((f) => {
  const b = makeEl("chip-" + f);
  b.dataset.filter = f;
  return b;
});

const els = {
  "privacy-explorer": makeEl("privacy-explorer"),
  "explorer-results": makeEl("explorer-results"),
  "explorer-status": makeEl("explorer-status"),
  "explorer-search": makeEl("explorer-search"),
  "explorer-reset": makeEl("explorer-reset"),
  "explorer-compare": makeEl("explorer-compare")
};

const sandbox = {
  URLSearchParams,
  window: { location: { search: "", pathname: "/", hash: "" }, history: { replaceState() {} } },
  document: { getElementById(id) { return els[id] || null; } },
  fetch: () => Promise.resolve({ ok: true, json: () => Promise.resolve(manifest) }),
  Array, String, Boolean, Promise, RegExp
};

vm.runInNewContext(code, sandbox);

setTimeout(() => {
  function runSearch(q) {
    chips.find((c) => c.dataset.filter === "all").listeners.click[0]();
    els["explorer-search"].value = q;
    els["explorer-search"].listeners.input[0]();
    return [...els["explorer-results"].innerHTML.matchAll(/data-app-slug="([^"]+)"/g)].map((m) => m[1]);
  }
  function runFilter(f) {
    els["explorer-search"].value = "";
    els["explorer-search"].listeners.input[0]();
    chips.find((c) => c.dataset.filter === f).listeners.click[0]();
    return [...els["explorer-results"].innerHTML.matchAll(/data-app-slug="([^"]+)"/g)].map((m) => m[1]);
  }

  const out = {
    queries: {
      AD_ID: runSearch("AD_ID"),
      BILLING: runSearch("BILLING"),
      RECORD_AUDIO: runSearch("RECORD_AUDIO"),
      READ_CALENDAR: runSearch("READ_CALENDAR"),
      Gemini: runSearch("Gemini"),
      "Simple Pattern": runSearch("Simple Pattern"),
      Media3: runSearch("Media3"),
      AdaptiveProfile: runSearch("AdaptiveProfile"),
      "127.0.0.1": runSearch("127.0.0.1"),
      "com.whatsapp": runSearch("com.whatsapp"),
      Firebase: runSearch("Firebase"),
      Crashlytics: runSearch("Crashlytics"),
      QUERY_ALL_PACKAGES: runSearch("QUERY_ALL_PACKAGES"),
      "com.williamjiamin.simplemath": runSearch("com.williamjiamin.simplemath"),
      "com.williamjiamin.simplevibratorai": runSearch("com.williamjiamin.simplevibratorai"),
      "Wear OS": runSearch("Wear OS"),
      Kids: runSearch("Kids"),
      AdMob: runSearch("AdMob"),
      "Play Billing": runSearch("Play Billing"),
      relay: runSearch("relay"),
      biometric: runSearch("biometric"),
      "sleep-tracking": runSearch("sleep-tracking"),
      "data is collected": runSearch("data is collected"),
      photos: runSearch("photos"),
      videos: runSearch("videos"),
      audio: runSearch("audio"),
      "physical-activity": runSearch("physical-activity"),
      "precise-location": runSearch("precise-location"),
      simplevibratorai: runSearch("simplevibratorai"),
      "uploading audio": runSearch("uploading audio"),
      "transmitting raw audio": runSearch("transmitting raw audio"),
      "AD_ID billing": runSearch("AD_ID billing"),
      "AdMob 18+": runSearch("AdMob 18+"),
      "Wear OS AD_ID": runSearch("Wear OS AD_ID"),
      "6\u20138": runSearch("6\u20138"),
      ads: runSearch("ads"),
      "no ads": runSearch("no ads"),
      tracking: runSearch("tracking"),
      xss: runSearch("<script>alert(1)</script>")
    },
    filters: {
      all: runFilter("all"),
      "no-ads": runFilter("no-ads"),
      admob: runFilter("admob"),
      kids: runFilter("kids"),
      adults: runFilter("adults"),
      "camera-mic": runFilter("camera-mic"),
      "bluetooth-nearby": runFilter("bluetooth-nearby"),
      "zero-internet": runFilter("zero-internet")
    },
    renderedHasInlineStyle: /style=/i.test(els["explorer-results"].innerHTML),
    xssRawScriptInjected: /<script/i.test(els["explorer-results"].innerHTML)
  };
  process.stdout.write(JSON.stringify(out));
}, 20);
"""
    res = subprocess.run(
        [node_bin, "-", str(MANIFEST_PATH), str(REPO_ROOT / "assets" / "explorer.js")],
        input=probe_script,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"explorer.js probe failed: {res.stderr}"
    data = json.loads(res.stdout)

    assert data["queries"]["AD_ID"] == ["simple-vibrator-ai", "simple-visual-noise", "simple-pattern"]
    assert data["queries"]["BILLING"] == [
        "simple-vibrator-ai",
        "simple-visual-noise",
        "simple-privacy-hider",
        "simple-pattern",
        "simple-math",
    ]
    assert data["queries"]["RECORD_AUDIO"] == ["simple-vibrator-ai", "simple-video-editor", "simple-pattern"]
    assert data["queries"]["READ_CALENDAR"] == ["simple-privacy-hider"]
    assert data["queries"]["Gemini"] == ["simple-video-editor"]
    assert data["queries"]["Simple Pattern"] == ["simple-vibrator-ai", "simple-pattern"]
    assert data["queries"]["Media3"] == ["simple-visual-noise", "simple-video-editor", "simple-math"]
    assert data["queries"]["AdaptiveProfile"] == ["simple-vibrator-ai"]
    assert data["queries"]["127.0.0.1"] == ["simple-video-editor"]
    assert data["queries"]["com.whatsapp"] == ["simple-privacy-hider"]
    assert data["queries"]["Firebase"] == []
    assert data["queries"]["Crashlytics"] == []
    assert data["queries"]["QUERY_ALL_PACKAGES"] == []
    assert data["queries"]["com.williamjiamin.simplemath"] == ["simple-math"]
    assert data["queries"]["com.williamjiamin.simplevibratorai"] == ["simple-vibrator-ai"]
    assert data["queries"]["Wear OS"] == ["simple-vibrator-ai"]
    assert data["queries"]["Kids"] == ["simple-math"]
    assert data["queries"]["AdMob"] == ["simple-vibrator-ai", "simple-visual-noise", "simple-pattern"]
    assert len(data["queries"]["Play Billing"]) == 5
    assert "simple-video-editor" not in data["queries"]["Play Billing"]
    assert data["queries"]["relay"] == ["simple-vibrator-ai"]
    assert data["queries"]["biometric"] == ["simple-vibrator-ai", "simple-pattern"]
    assert data["queries"]["sleep-tracking"] == []
    assert data["queries"]["data is collected"] == []
    assert data["queries"]["photos"] == ["simple-video-editor"]
    assert "simple-privacy-hider" not in data["queries"]["photos"]
    assert data["queries"]["videos"] == ["simple-video-editor"]
    assert "simple-privacy-hider" not in data["queries"]["videos"]
    assert "simple-privacy-hider" not in data["queries"]["audio"]
    assert data["queries"]["audio"] == [
        "simple-vibrator-ai",
        "simple-visual-noise",
        "simple-video-editor",
        "simple-pattern",
        "simple-math",
    ]
    assert data["queries"]["physical-activity"] == []
    assert data["queries"]["precise-location"] == []
    assert data["queries"]["simplevibratorai"] == ["simple-vibrator-ai"]
    assert data["queries"]["uploading audio"] == []
    assert data["queries"]["transmitting raw audio"] == []
    assert data["queries"]["AD_ID billing"] == ["simple-vibrator-ai", "simple-visual-noise", "simple-pattern"]
    assert data["queries"]["AdMob 18+"] == ["simple-vibrator-ai", "simple-pattern"]
    assert data["queries"]["Wear OS AD_ID"] == ["simple-vibrator-ai"]
    assert data["queries"]["6\u20138"] == ["simple-math"]
    assert data["queries"]["ads"] == ["simple-vibrator-ai", "simple-visual-noise", "simple-pattern"]
    assert data["queries"]["no ads"] == []
    assert data["queries"]["tracking"] == []
    assert data["queries"]["xss"] == []

    assert len(data["filters"]["all"]) == 6
    assert data["filters"]["no-ads"] == ["simple-privacy-hider", "simple-video-editor", "simple-math"]
    assert data["filters"]["admob"] == ["simple-vibrator-ai", "simple-visual-noise", "simple-pattern"]
    assert data["filters"]["kids"] == ["simple-math"]
    assert data["filters"]["adults"] == ["simple-vibrator-ai", "simple-pattern"]
    assert data["filters"]["camera-mic"] == ["simple-vibrator-ai", "simple-video-editor", "simple-pattern"]
    assert data["filters"]["bluetooth-nearby"] == ["simple-vibrator-ai", "simple-privacy-hider"]
    assert data["filters"]["zero-internet"] == ["simple-privacy-hider", "simple-math"]

    assert data["renderedHasInlineStyle"] is False
    assert data["xssRawScriptInjected"] is False


@pytest.mark.skipif(
    not HAS_LOCAL_ANDROID_REPOS,
    reason="Sibling Android app repos under AndroidAppsParity are not present in this environment (CI).",
)
def test_live_android_manifests_and_gradle_parity() -> None:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    by_repo = {app["repoName"]: app for app in manifest["apps"]}

    android_ns = "{http://schemas.android.com/apk/res/android}"

    for repo_name in SIBLING_APP_DIRS:
        app_data = by_repo[repo_name]
        repo_dir = ANDROID_PARITY_ROOT / repo_name
        app_manifest_xml = repo_dir / "app" / "src" / "main" / "AndroidManifest.xml"
        gradle_text = (repo_dir / "app" / "build.gradle.kts").read_text(encoding="utf-8")

        root = ET.parse(app_manifest_xml).getroot()
        actual_perms = {
            el.attrib[f"{android_ns}name"]
            for el in root.findall("uses-permission")
            if f"{android_ns}name" in el.attrib
        }
        expected_perms = {p["name"] for p in app_data["permissions"]}
        assert actual_perms == expected_perms, f"{repo_name} manifest permissions mismatch: {actual_perms ^ expected_perms}"

        application_el = root.find("application")
        assert application_el is not None
        allow_backup = application_el.attrib.get(f"{android_ns}allowBackup") == "true"
        assert allow_backup == app_data["backup"]["allowBackup"], f"{repo_name} allowBackup mismatch"

        if app_data["backup"]["usesCleartextTraffic"] is not None:
            cleartext = application_el.attrib.get(f"{android_ns}usesCleartextTraffic") == "true"
            assert cleartext == app_data["backup"]["usesCleartextTraffic"]

        meta_map = {
            m.attrib.get(f"{android_ns}name"): m.attrib.get(f"{android_ns}value")
            for m in application_el.findall("meta-data")
        }
        assert meta_map.get("com.google.android.gms.ads.APPLICATION_ID") == app_data["ads"]["adMobAppId"]

        assert f'applicationId = "{app_data["applicationId"]}"' in gradle_text
        assert f'versionName = "{app_data["versionName"]}"' in gradle_text
        assert f"versionCode = {app_data['versionCode']}" in gradle_text
        assert f"minSdk = {app_data['minSdk']}" in gradle_text
        assert f"targetSdk = {app_data['targetSdk']}" in gradle_text
        assert "firebase" not in gradle_text.lower()
        assert "crashlytics" not in gradle_text.lower()

        if repo_name == "SimplePrivacyHider-android":
            queries_pkgs = [
                el.attrib[f"{android_ns}name"]
                for el in root.findall("queries/package")
                if f"{android_ns}name" in el.attrib
            ]
            assert queries_pkgs == app_data["queries"]["packages"]
            assert len(queries_pkgs) == 28

        if repo_name == "SimpleMath-android":
            tts_actions = [
                el.attrib[f"{android_ns}name"]
                for el in root.findall("queries/intent/action")
                if f"{android_ns}name" in el.attrib
            ]
            assert tts_actions == app_data["queries"]["intentActions"]

        if repo_name == "Simple-Vibrator-AI-Android":
            wear_manifest = repo_dir / "wear" / "src" / "main" / "AndroidManifest.xml"
            wear_root = ET.parse(wear_manifest).getroot()
            actual_wear_perms = {
                el.attrib[f"{android_ns}name"]
                for el in wear_root.findall("uses-permission")
                if f"{android_ns}name" in el.attrib
            }
            expected_wear_perms = {p["name"] for p in app_data["wearPermissions"]}
            assert actual_wear_perms == expected_wear_perms
            wear_app = wear_root.find("application")
            assert wear_app is not None
            assert (wear_app.attrib.get(f"{android_ns}allowBackup") == "true") == app_data["backup"]["wearAllowBackup"]

            wear_gradle = (repo_dir / "wear" / "build.gradle.kts").read_text(encoding="utf-8")
            assert f'namespace = "{app_data["wearNamespace"]}"' in wear_gradle
            assert f'versionName = "{app_data["wearVersionName"]}"' in wear_gradle
            assert f"versionCode = {app_data['wearVersionCode']}" in wear_gradle
            assert f"minSdk = {app_data['wearMinSdk']}" in wear_gradle
            assert f"targetSdk = {app_data['wearTargetSdk']}" in wear_gradle
