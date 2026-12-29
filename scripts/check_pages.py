"""Validate the static ADAM Controller landing page without network access."""
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

DOCS = Path(__file__).resolve().parents[1] / "docs"
CANONICAL = "https://fantuz.github.io/adamaudio-controller/"
PREFIX = "https://github.com/fantuz/adamaudio-controller/releases/latest/download/"
NAMESPACE = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


class LandingPage(HTMLParser):
    def __init__(self, text):
        super().__init__(convert_charrefs=True)
        self.links = []
        self.ids = []
        self.metadata = {}
        self.canonical = []
        self.tags = []
        self.feed(text)

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        self.tags.append(tag)
        if "id" in attributes:
            self.ids.append(attributes["id"])
        if tag == "a":
            self.links.append(attributes.get("href", ""))
        if tag == "link" and attributes.get("rel") == "canonical":
            self.canonical.append(attributes["href"])
        if tag == "meta":
            key = attributes.get("name") or attributes.get("property")
            if key:
                self.metadata[key] = attributes["content"]


class SiteChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (DOCS / "index.html").read_text(encoding="utf-8")
        cls.page = LandingPage(cls.html)

    def test_metadata(self):
        self.assertEqual(self.page.canonical, [CANONICAL])
        self.assertEqual(self.page.metadata["og:url"], CANONICAL)
        self.assertEqual(self.page.metadata["og:type"], "website")
        self.assertEqual(self.page.metadata["og:description"],
                         self.page.metadata["description"])
        self.assertTrue(self.page.metadata["description"])
        self.assertEqual(self.page.metadata["robots"], "index,follow")
        self.assertEqual(self.page.tags.count("h1"), 1)
        self.assertIn('lang="en"', self.html)

    def test_sitemap(self):
        sitemap = ET.parse(DOCS / "sitemap.xml").getroot()
        self.assertEqual(sitemap.tag, NAMESPACE + "urlset")
        self.assertEqual([node.text for node in sitemap.findall(
            f"{NAMESPACE}url/{NAMESPACE}loc")], [CANONICAL])
        self.assertIn(f"Sitemap: {CANONICAL}sitemap.xml",
                      (DOCS / "robots.txt").read_text(encoding="utf-8"))
        self.assertTrue((DOCS / ".nojekyll").is_file())

    def test_links_and_sections(self):
        self.assertEqual(len(self.page.ids), len(set(self.page.ids)))
        for link in self.page.links:
            if link.startswith("#"):
                self.assertIn(link[1:], self.page.ids)
            else:
                parsed = urlsplit(link)
                self.assertEqual(parsed.scheme, "https")
                self.assertIn(parsed.hostname, ("github.com", "fantuz.github.io"))
        for required in ("main", "nav", "footer", "table"):
            self.assertIn(required, self.page.tags)
        for prohibited in ("script", "iframe", "form"):
            self.assertNotIn(prohibited, self.page.tags)

    def test_stable_downloads(self):
        expected = {"SHA256SUMS", "release-manifest.json"}
        platforms = {
            "windows-x86_64": ("-setup.exe", ".zip"),
            "windows-arm64": ("-setup.exe", ".zip"),
            "macos-x86_64": (".zip",),
            "macos-arm64": (".zip",),
            "linux-x86_64": (".tar.gz",),
            "linux-arm64": (".tar.gz",),
        }
        for platform, endings in platforms.items():
            expected.add(f"adamctl-{platform}.zip")
            expected.update(f"ADAM-Controller-{platform}{ext}" for ext in endings)
        observed = [link[len(PREFIX):] for link in self.page.links
                    if link.startswith(PREFIX)]
        self.assertEqual(set(observed), expected)
        self.assertEqual(len(observed), len(expected))

    def test_independence_and_evidence(self):
        self.assertIn("not affiliated with, endorsed by or sponsored by", self.html)
        self.assertIn("were not run for that release", self.html)
        self.assertIn("rather than bypassing system protections", self.html)


if __name__ == "__main__":
    unittest.main()
