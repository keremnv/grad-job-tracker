"""Synthetic RSS shape and coverage tests; no live traffic or DB."""
import importlib.util
import sys
from pathlib import Path
import unittest

PROBE = Path(__file__).resolve().parents[1] / "docs/ontology/m6/teamtailor_rss_probe.py"
HAS_DEP = importlib.util.find_spec("defusedxml") is not None
if HAS_DEP:
    spec = importlib.util.spec_from_file_location("teamtailor_rss_probe", PROBE)
    probe = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = probe
    spec.loader.exec_module(probe)

HOST = "jobs.example.org"


def item(guid="1", title="Example role", link="https://jobs.example.org/jobs/1-example"):
    return (f"<item><guid>{guid}</guid><title>{title}</title><link>{link}</link>"
            '<description><![CDATA[<p>Example advertisement</p>]]></description>'
            '<pubDate>Fri, 25 Dec 2026 00:00:00 GMT</pubDate>'
            '<ext:location>Example</ext:location></item>')


def page(*items):
    return ('<rss version="2.0" xmlns:ext="urn:example"><channel>' + "".join(items) + "</channel></rss>").encode()


@unittest.skipUnless(HAS_DEP, "install the provider-evaluation extra")
class RSSProbeTests(unittest.TestCase):
    def a(self, *bodies, per_page=2):
        return probe.audit([probe.SavedPage(n*per_page, body) for n, body in enumerate(bodies)],
                           HOST, per_page=per_page)

    def test_normal_pages_and_tag_inventory(self):
        r = self.a(page(item("1"), item("2", link=f"https://{HOST}/jobs/2-example")), page(item("3")))
        self.assertEqual(r["unique_candidate_tokens"], 3)
        self.assertEqual(r["pages"][0]["field_tags"]["{urn:example}location"], 2)
        self.assertTrue(r["terminal_short_page_observed"])
        self.assertFalse(r["absence_safe"])

    def test_empty_is_not_absence(self):
        r = self.a(page())
        self.assertTrue(r["terminal_short_page_observed"])
        self.assertFalse(r["absence_safe"])

    def test_full_page_no_terminal(self):
        self.assertFalse(self.a(page(item("1"), item("2")))["terminal_short_page_observed"])

    def test_duplicate_across_offsets(self):
        r = self.a(page(item("1"), item("2")), page(item("2")))
        self.assertEqual(r["duplicate_candidate_occurrences"], 1)
        self.assertFalse(r["absence_safe"])

    def test_noncontiguous_offsets(self):
        r = probe.audit([probe.SavedPage(2, page(item()))], HOST, per_page=2)
        self.assertFalse(r["contiguous_offsets"])
        self.assertFalse(r["terminal_short_page_observed"])

    def test_short_page_then_empty_at_actual_offset(self):
        saved = [probe.SavedPage(0, page(item())), probe.SavedPage(1, page())]
        report = probe.audit(saved, HOST, per_page=100)
        self.assertTrue(report["contiguous_offsets"])
        self.assertTrue(report["terminal_short_page_observed"])
        self.assertFalse(report["absence_safe"])

    def test_reject_extra_page_after_short(self):
        self.assertFalse(self.a(page(item()), page(item("2")))["terminal_short_page_observed"])

    def test_reject_dtd_and_entity(self):
        malicious = b'<!DOCTYPE rss [<!ENTITY secret SYSTEM "file:///etc/passwd">]><rss version="2.0"><channel><item>&secret;</item></channel></rss>'
        self.assertEqual(self.a(malicious)["pages"][0]["issues"], {"unsafe_or_invalid_xml": 1})

    def test_reject_html_and_malformed(self):
        for data in (b"<html>Blocked</html>", b"<rss>"):
            with self.subTest(data=data):
                self.assertEqual(self.a(data)["pages"][0]["status"], "invalid")

    def test_reject_over_limit(self):
        self.assertEqual(self.a(b"x"*(probe.MAX_BYTES+1))["pages"][0]["issues"], {"byte_limit": 1})
        self.assertEqual(self.a(page(item("1"), item("2"), item("3")))["pages"][0]["issues"], {"item_limit": 1})

    def test_missing_field_does_not_create_identity(self):
        r = self.a(page(item("", "", f"https://{HOST}/jobs/1-example")))
        self.assertEqual(r["candidate_occurrences"], 0)
        self.assertIn("missing_or_ambiguous_guid", r["pages"][0]["issues"])

    def test_unapproved_advert_hosts_and_schemes(self):
        for url in ("https://unapproved.example.net/jobs/1-example", "http://jobs.example.org/jobs/1-example",
                    "https://jobs.example.org.evil.net/jobs/1-example", "https://x@jobs.example.org/jobs/1-example",
                    "https://jobs.example.org/jobs/1-example?token=x", "https://jobs.example.org/applications/1",
                    "https://jobs.example.org/jobs/1-%2fother"):
            with self.subTest(url=url):
                r = self.a(page(item(link=url)))
                self.assertEqual(r["candidate_occurrences"], 0)
                self.assertIn("unapproved_or_unrecognised_advert_url", r["pages"][0]["issues"])
