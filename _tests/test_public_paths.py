"""Check customer-facing paths offline with python3 -m unittest discover -s _tests."""

from html.parser import HTMLParser
from pathlib import Path
import unittest
from urllib.parse import urljoin, urlsplit

ROOT = Path(__file__).resolve().parents[1]


class Page(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.urls = []
        self.links = {}
        self.href = None
        self.source = (ROOT / path).read_text(encoding="utf-8")
        self.feed(self.source)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a":
            self.href = attrs.get("href")
        for key in ("href", "src"):
            if key in attrs:
                self.urls.append(attrs[key])
        if "srcset" in attrs:
            self.urls.extend(item.split()[0] for item in attrs["srcset"].split(","))

    def handle_data(self, data):
        if self.href and data.strip():
            self.links[data.strip()] = self.href

    def handle_endtag(self, tag):
        if tag == "a":
            self.href = None


class PublicPaths(unittest.TestCase):
    def check_paths(self, page, request_path):
        missing = []
        for ref in page.urls:
            url = urlsplit(urljoin("https://shipwiz.test/" + request_path, ref))
            if url.hostname != "shipwiz.test":
                continue
            target = ROOT / url.path.lstrip("/")
            if target.is_dir():
                target /= "index.html"
            if not target.is_file():
                missing.append(url.path)
        self.assertEqual(missing, [])

    def test_error_pages_at_nested_urls(self):
        for name in ("401.html", "404.html"):
            with self.subTest(page=name):
                self.check_paths(Page(name), "missing/nested/shipment")

    def test_error_page_navigation(self):
        self.assertIn('id="why-shipwiz"', Page("index.html").source)
        for name in ("401.html", "404.html"):
            with self.subTest(page=name):
                page = Page(name)
                self.assertEqual(page.links["Why ShipWiz"], "/#why-shipwiz")
                if name == "404.html":
                    self.assertEqual(page.links["← Back Home"], "/")
                self.assertRegex(page.source, r"<title>[^<]*ShipWiz[^<]*</title>")
                self.assertIn("Get ShipWiz", page.links)

    def test_archived_policy_assets(self):
        for path in ("policies/2025-06-02/terms-and-conditions.html",
                     "policies/2026-11-30/return-policy.html",
                     "policies/2026-07-12/privacy-policy.html"):
            with self.subTest(page=path):
                self.check_paths(Page(path), path)

    def test_return_policy_includes_support_deadline_and_carrier_review(self):
        page = Page("return-policy.html")
        self.check_paths(page, "return-policy")
        self.assertEqual(page.links["previous return policy"], "/policies/2026-11-30/return-policy.html")
        self.assertIn("mailto:support@shipwiz.app", page.urls)
        for text in (page.source, (ROOT / "return-policy.html.md").read_text(encoding="utf-8")):
            for phrase in ("within seven days of purchase", "unused and unscanned", "Contact support",
                           "does not guarantee approval", "USPS", "UPS and FedEx",
                           "full postage credit", "original payment method", "72 hours"):
                self.assertIn(phrase, text)
