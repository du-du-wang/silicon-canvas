"""Check the seams between the plugin, the two installers and the homepage."""
import json
from html.parser import HTMLParser
from pathlib import Path
import re
import tempfile
import tomllib
import unittest
from urllib.parse import urlsplit

from scripts.build_mcp import copy_documentation
from scripts.build_web import copy_site
from silicon_canvas import __version__

ROOT = Path(__file__).resolve().parents[1]


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


class Homepage(HTMLParser):
    def __init__(self):
        super().__init__()
        self.assets = set()
        self.gallery = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        for key in ("src", "href"):
            url = attrs.get(key, "")
            if url.startswith("./") and url != "./":
                path = urlsplit(url).path.removeprefix("./")
                self.assets.add(path)
                if tag == "a" and attrs.get("aria-controls") == "artworkViewer":
                    self.gallery.append(path)


class DistributionTests(unittest.TestCase):
    def test_portable_documentation_resolves_images_and_outer_links(self):
        with tempfile.TemporaryDirectory() as directory:
            portable = Path(directory)
            copy_documentation(portable)
            for path in portable.rglob("*.md"):
                text = path.read_text(encoding="utf-8")
                for url in re.findall(r"\]\(([^)]+)\)", text):
                    target = urlsplit(url)
                    if not target.scheme and target.path:
                        self.assertTrue((path.parent / target.path).is_file(), (path.name, url))
                for image in re.findall(r"!\[[^\]]*\]\(([^)]+)\)", text):
                    self.assertNotIn("/blob/", image)

    def test_plugin_and_web_use_the_package_version(self):
        marketplace = read_json(ROOT / ".agents/plugins/marketplace.json")
        entry = next(p for p in marketplace["plugins"] if p["name"] == "silicon-canvas")
        plugin = ROOT / entry["source"]["path"]
        manifest = read_json(plugin / ".codex-plugin/plugin.json")
        versions = {
            tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"],
            read_json(ROOT / "web/package.json")["version"],
            manifest["version"],
            read_json(plugin / "backend.json")["version"],
        }
        self.assertEqual(versions, {__version__})
        server = read_json(plugin / manifest["mcpServers"])["mcpServers"]["silicon_canvas"]
        self.assertTrue((plugin / server["args"][0]).is_file())
        self.assertTrue((plugin / manifest["skills"] / "silicon-canvas/SKILL.md").is_file())

    def test_published_gallery_matches_the_catalog(self):
        with tempfile.TemporaryDirectory() as directory:
            site = Path(directory)
            copy_site(ROOT / "web", site)
            page = Homepage()
            page.feed((site / "index.html").read_text(encoding="utf-8"))
            rows = read_json(site / "assets/showcase.json")["rows"]
            self.assertEqual([entry["source"] for row in rows for entry in row], page.gallery)
            self.assertEqual(len(page.gallery), len(set(page.gallery)))
            self.assertFalse([p for p in page.assets if not (site / p).is_file()])
            assets = {p.relative_to(site).as_posix() for p in (site / "assets").rglob("*") if p.is_file()}
            self.assertEqual(assets, {p for p in page.assets if p.startswith("assets/")} | {"assets/showcase.json"})
            self.assertFalse((site / "tests").exists())
