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
                           "Your request date is the day we receive your email, even if we reply after the deadline.",
                           "Label refunds → Email support", "does not guarantee approval", "USPS", "UPS and FedEx",
                           "full postage credit", "original payment method", "72 hours"):
                self.assertIn(phrase, text)

    def test_privacy_disclosure_and_snapshot_agree(self):
        live = Page("privacy-policy.html")
        path = "policies/2026-12-27/privacy-policy.html"
        snapshot = Page(path)
        self.check_paths(live, "privacy-policy.html")
        self.check_paths(snapshot, path)
        self.assertIn("<strong>Policy version:</strong> 2026-12-27<", snapshot.source)
        self.assertIn("/policies/2026-11-30/privacy-policy.html", live.urls)
        def article(page):
            return page.source.split('<article class="policy-content">')[1].split('</article>')[0]
        self.assertEqual(article(live).replace('href="terms-and-conditions.html',
                                               'href="/terms-and-conditions.html'), article(snapshot))
        for text in (live.source, snapshot.source, (ROOT / "privacy-policy.html.md").read_text()):
            for term in ("Apple Maps", "App Clip", "sharing destination", "Slack and email",
                         "60 recent activity events", "does not accept any new Terms"):
                self.assertIn(term, text)

    def test_separate_dispute_and_surcharge_notices(self):
        live = Page("terms-and-conditions.html")
        active = Page("policies/2026-11-30/terms-and-conditions.html")
        payment = Page("policies/2026-12-01/terms-and-conditions.html")
        previous = Page("policies/2027-01-28/terms-and-conditions.html")
        path = "policies/2027-01-29/terms-and-conditions.html"
        future = Page(path)
        self.check_paths(live, "terms-and-conditions.html")
        self.check_paths(future, path)
        self.assertIn("<strong>Terms version:</strong> 2026-11-30<", live.source)
        self.assertEqual(live.source.split("<article")[1].split("</article>")[0],
                         active.source.split("<article")[1].split("</article>")[0])
        self.assertIn("<strong>Terms version:</strong> 2027-01-28<", previous.source)
        self.assertIn("direct notice at least 30 days", previous.source)
        self.assertIn("/policies/2026-12-01/terms-and-conditions.html#surcharges", live.urls)
        self.assertIn("January 3, 2027", live.source)
        self.assertIn("/" + path + "#agreement", live.urls)
        self.assertIn("/" + path + "#law", live.urls)
        self.assertIn("https://www.shipwiz.app/" + path, future.urls)
        self.assertNotIn("class action waiver", live.source.split('<article')[1].lower())
        self.assertNotIn("class action waiver", payment.source.lower())

        def surcharges(page):
            return page.source.split('<section id="surcharges">')[1].split("</section>")[0]

        self.assertEqual(surcharges(payment), surcharges(future))
        self.assertIn("/policies/2026-12-27/privacy-policy.html", future.urls)
        for text in (live.source, future.source, (ROOT / "terms-and-conditions.html.md").read_text()):
            self.assertNotIn("/policies/2027-01-28/", text)
            for term in ("No arbitration is required", "January 29, 2027", "30 calendar days",
                         "mailto:support@shipwiz.app?subject=Class%20action%20opt-out",
                         "30 full days", "signed in to that account", "app is in the foreground",
                         "new and existing accounts", "expressly accept",
                         "January 28 proposal", "earlier agreement", "send a letter"):
                self.assertIn(term, text)

    def test_notice_period_and_waiver_opt_out_are_independent(self):
        future = Page("policies/2027-01-29/terms-and-conditions.html")
        for term in ("<strong>Terms version:</strong> 2027-01-29<", 'id="law"', 'id="opt-out"',
                     'id="agreement"', 'id="contact"', "ShipWiz LLC, a New Mexico limited liability company",
                     "Arizona law governs", "signed in to that account", "We give this notice in the app", "first confirmed display", "switching devices",
                     "does not start the period", "does not count as acceptance", "earlier opt-outs",
                     "does not shorten that period", "after the opt-out period ends without an opt-out",
                     "postmark date", "service and prices", "guest use",
                     "individual capacity", "nonwaivable", "affirmative acknowledgment",
                     "earlier purchases", "small claims court", "jury trial", "public injunctive relief",
                     "does not undo your opt-out"):
            self.assertIn(term, future.source)
