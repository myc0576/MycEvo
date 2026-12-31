"""Offline publication checks for the bilingual Arsenal preview."""
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt
import pytest
import yaml

from scripts.validate_arsenal_skills import PRIVATE, SKILLS


ROOT = Path(__file__).resolve().parents[1]
PAGE = "docs/showcase/index.html"
CSS = "docs/showcase/styles.css"
NOTES = "docs/release/RELEASE_NOTES_v0.2.0-arsenal-mvp.md"
MANIFEST = "docs/release/public-file-manifest.yaml"
READMES = ("README.md", "README.zh-CN.md")
# The damaged GBK round trip decoded as valid UTF-8, with no replacement characters.
CORRUPTION = re.compile(
    r"[\ufffd\ufeff\u0080-\u009f\ue000-\uf8ff]|\u00ef\u00bb\u00bf|"
    r"[\u00c2\u00c3][\u00a0-\u00bf]|\u00e2\u20ac|[\u951b\u9286\u9225\u9428]|"
    r"\u6d93[\u20ac\u5d85\u8f70]|\u93cb\u8235|\u7481\u7a3f|\u9359\u621d|"
    r"\u8930\u64b3|\u93b9\u66e1|\u9365\u7db8|\u7eef\u8364|\u5bee\u20ac|\u6d5c\u65bf"
)


def public_text(relative):
    body = (ROOT / relative).read_text(encoding="utf-8")
    assert not CORRUPTION.search(body), relative
    assert not PRIVATE.search(body), relative
    assert not re.search(r"sc[\s_-]*nmt|gpu_evo|BaiduSyncdisk", body, re.I), relative
    return body


def local_links(name):
    # Rich supplies markdown-it-py. Parse images and reference-style links too.
    for block in MarkdownIt().parse(public_text(name)):
        for token in block.children or []:
            if token.type in ("image", "link_open"):
                url = urlsplit(token.attrGet("src" if token.type == "image" else "href"))
                if not url.scheme and not url.netloc:
                    yield unquote(url.path) or name


@pytest.mark.parametrize("name", READMES)
def test_readme_links_and_controls(name):
    body = public_text(name)
    if name.endswith("zh-CN.md"):
        assert "能源动力与机械工程" in body and "证据" in body
    links = set(local_links(name))
    assert {PAGE, NOTES, "LICENSE", "THIRD_PARTY_NOTICES.md", *READMES} <= links | {name}
    for target in links:
        path = (ROOT / target).resolve()
        assert path.is_relative_to(ROOT) and path.is_file(), target
    for skill, (_, _, error) in SKILLS.items():
        target = f"skills/{skill}/SKILL.md"
        assert target in links
        assert any(target in line and error in line for line in body.splitlines())


class Showcase(HTMLParser):
    """Enforce the static page's explicit closing tags and local resource policy."""

    def __init__(self):
        super().__init__()
        self.stack = []
        self.tags = []
        self.ids = set()
        self.anchors = set()
        self.cards = {}
        self.filters = set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        assert len(a) == len(attrs) and tag not in {"iframe", "object", "embed", "base", "form"}
        assert not any(k.startswith("on") or k in ("src", "srcset", "xlink:href", "http-equiv")
                       for k in a)
        if "id" in a:
            assert a["id"] not in self.ids
            self.ids.add(a["id"])
        if tag == "link":
            assert a == {"rel": "stylesheet", "href": "styles.css"}
        elif tag == "a":
            assert a["href"].startswith("#")
            self.anchors.add(a["href"][1:])
        else:
            assert "href" not in a
        if tag == "article":
            self.cards[a["id"]] = a["data-domain"]
        if "data-filter" in a:
            self.filters.add(a["data-filter"])
        self.tags.append("svg-title" if tag == "title" and "svg" in self.stack else tag)
        if tag not in {"meta", "link", "input", "br"}:
            self.stack.append(tag)

    def handle_endtag(self, tag):
        assert self.stack and self.stack.pop() == tag, self.getpos()


def test_static_showcase():
    page = public_text(PAGE)
    assert page.lower().startswith("<!doctype html>")
    assert "<!-- METRICS_SYNC_BLOCK -->" in page
    assert not re.search(r"https?:|//\w|@import|url\(\s*[^#]|fetch\s*\(|XMLHttpRequest|"
                         r"sendBeacon|WebSocket|analytics|gtag\s*\(", page + public_text(CSS), re.I)
    parser = Showcase()
    parser.feed(page)
    parser.close()
    assert not parser.stack and parser.tags[:2] == ["html", "head"]
    for tag in ("html", "head", "body", "title", "h1", "main", "link", "script"):
        assert parser.tags.count(tag) == 1
    assert parser.anchors <= parser.ids
    assert {"skills", "quickstart", "scope", "metrics", "architecture"} <= parser.ids
    assert {"engines", "cantera"} <= parser.ids
    assert re.findall(r"<dd>(\d+)</dd>", page) == ["06", "14", "22", "17", "05"]
    assert "mycevo arsenal run combustion.cantera_equilibrium_verify" in page
    assert 'lang="en"' in page and 'lang="zh-CN"' in page and "科研武器库" in page
    assert re.search(r'<svg[^>]*>.*?Unified Arsenal Service &amp; Schema Gate.*?</svg>',
                     page.split('id="architecture"')[1], re.S)
    assert "SQLite CAS Evidence" in page and "OwnerMastery" in page
    assert len(parser.cards) == len(SKILLS) == 14
    assert parser.filters == {"all", *parser.cards.values()} and len(parser.filters) == 7
    for skill, (_, domain, error) in SKILLS.items():
        assert parser.cards[skill] == domain
        card = page.split(f'id="{skill}"')[1].split("</article>")[0]
        assert f"python -IS skills/{skill}/scripts/check.py --demo good --json" in card
        assert error in card and "BYO" in card and 'class="equation"' in card
        assert "Control" in card and "正控" in card and "反例" in card


def test_release_notes_and_optional_engines():
    body = public_text(NOTES)
    assert "Source-Available Technical Preview" in body and "中文摘要" in body
    assert PAGE in body and "Windows" in body
    notices = public_text("THIRD_PARTY_NOTICES.md")
    direct, optional = notices.split("## Optional Isolated BYO Scientific Engines (Not Bundled)")
    for package in ("PyYAML", "FastMCP", "Typer", "Rich", "jsonschema", "packaging"):
        assert f"| {package} |" in direct
    profiles = ROOT / "src/mycevo/arsenal/specs/environments"
    for path in profiles.glob("*.json"):
        if json.loads(path.read_text(encoding="utf-8"))["profile"] == "byo":
            assert f"| `{path.stem}` |" in optional
    page = public_text(PAGE)
    readmes = [public_text(name) for name in READMES]
    for version in ("DeepInverse 0.5.0", "Mitsuba 3.9.1", "CoolProp 8.2.0",
                    "Cantera 3.2.0", "Jacobian 0.23.0 / MCP 2.2.0"):
        assert all(version in text for text in (body, page, optional, *readmes))
    cards = re.findall(r'<div class="engine">\s*<h3>[^<]+</h3>\s*<code>([^<]+)</code>', page)
    specs = (ROOT / "src/mycevo/arsenal/adapters/specs").glob("*.json")
    assert sorted(cards) == sorted(path.stem for path in specs)
    assert len(cards) == 5 and all(tool in text for tool in cards for text in readmes)


def test_public_export_includes_showcase_and_link_targets(tmp_path):
    manifest = yaml.safe_load((ROOT / MANIFEST).read_text(encoding="utf-8"))
    required = {PAGE, CSS, NOTES}
    assert required <= set(manifest["allow"]["exact"])
    destination = tmp_path / "public"
    reports = []
    for args in (["audit"], ["stage", "--destination", str(destination)]):
        proc = subprocess.run([sys.executable, "scripts/public_release.py", *args],
                              cwd=ROOT, capture_output=True, encoding="utf-8", timeout=60)
        assert proc.returncode == 0, (proc.stderr, proc.stdout[:600])
        report = json.loads(proc.stdout)
        assert report["ok"] is True and report["blocked"] == [] and report["missing_exact"] == []
        reports.append(report["selected"])
    assert report["staged"] is True and reports[0] == reports[1]
    adapters = Path("src/mycevo/arsenal/adapters")
    required.add((adapters / "_workers/measure.py").as_posix())
    required.update(path.relative_to(ROOT).as_posix() for path in (ROOT / adapters / "specs").glob("*.json"))
    for name in READMES:
        required.update(local_links(name))
    for path in required:
        assert (destination / path).read_bytes() == (ROOT / path).read_bytes()
