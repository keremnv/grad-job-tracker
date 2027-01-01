import unittest

from jobwatch.postgres.collection import fetch_records, replay_native
from jobwatch.successfactors import MAX_FEED_BYTES, address, country_of, inspect_page


class SuccessFactorsTests(unittest.TestCase):
    url = "https://careers.example/job/Graduate/21/"
    body = b'<script type="application/ld+json">{"@type":"JobPosting","title":"Developer","description":"<p>Apply</p>"}</script>'

    def test_page_is_positive_evidence_only(self):
        scope = ("careers.example", None)
        result = inspect_page(self.url, self.body, scope=scope)
        self.assertEqual(result["route"], (*scope, "21"))
        self.assertFalse(result["absence_safe"])
        self.assertIsNone(inspect_page(self.url, b"<html>Blocked</html>", scope=scope))
        for body in (self.body.replace(b'"title"', b'"name"'), self.body * 20000,
                     self.body.replace(b'"title"', b'"url":"https://other.example/job/Graduate/21/","title"')):
            with self.assertRaises(ValueError):
                inspect_page(self.url, body, scope=scope)

    def test_tenant_scope(self):
        url = "https://careers.successfactors.eu/career?company=demo&jobId=42"
        self.assertEqual(address(url), ("careers.successfactors.eu", "demo", "42"))
        with self.assertRaises(ValueError):
            inspect_page(url, self.body, scope=("careers.successfactors.eu", "other"))
        for bad in (url + "&jobId=42", url.replace("demo", ""), url.replace(".eu", ".eu.example"),
                    self.url.replace("Graduate", "a%2fb"), self.url + "#anything", self.url.replace("https", "http")):
            with self.assertRaises(ValueError):
                address(bad)


ENTRY = {"provider": "successfactors", "board": "careers.example.com", "region": "global", "company": "Example"}


def item(number=21, *, title="Graduate Developer (Leeds, GB, LS1 1AA)", location="Leeds, GB, LS1 1AA", link=None, extra=""):
    link = link or f"https://careers.example.com/job/Leeds-Graduate-Developer/{number}/"
    return (f"<item><title>{title}</title><description><![CDATA[&lt;p&gt;Python &amp;amp; SQL&lt;/p&gt;]]></description>"
            f"<link>{link}</link><guid isPermaLink='false'>{number}</guid><g:id>{number}</g:id>"
            f"<g:expiration_date>2027-01-31</g:expiration_date><g:location>{location}</g:location>{extra}</item>")


def feed(*items):
    return ('<?xml version="1.0" encoding="UTF-8" ?><rss version="2.0" xmlns:g="http://base.google.com/ns/1.0">'
            "<channel><title>Jobs</title><ttl>720</ttl>" + "".join(items) + "</channel></rss>")


class FeedTests(unittest.TestCase):
    def read(self, text, entry=ENTRY):
        asked = []

        def get(url, *, accept, max_bytes):
            asked.append((url, max_bytes))
            return text
        return fetch_records(entry, get_text=get), asked

    def test_one_request_gives_complete_positive_only_postings(self):
        (rows, _, stats, requests, absence_safe), asked = self.read(feed(item(), item(22)))
        self.assertEqual(asked, [("https://careers.example.com/sitemal.xml", MAX_FEED_BYTES)])
        self.assertEqual((len(rows), requests, absence_safe), (2, 1, False))
        self.assertFalse(stats["coverage"]["absence"]["absence_safe"])
        job = rows[0]
        self.assertEqual((job.key, job.title, job.country), ("successfactors:careers.example.com:21", "Graduate Developer", "United Kingdom"))
        self.assertEqual(job.description, "<p>Python &amp; SQL</p>")
        self.assertEqual(replay_native(ENTRY, job.raw), job)

    def test_automatic_expiry_date_is_never_evidence(self):
        (rows, *_), _ = self.read(feed(item()))
        self.assertEqual(rows[0].source_dates, {})
        self.assertNotIn("2027-01-31", str(rows[0].raw))

    def test_an_empty_feed_is_an_empty_board(self):
        self.assertEqual(self.read(feed())[0][0], [])

    def test_a_site_section_before_job_is_accepted(self):
        link = "https://careers.example.com/Group/job/Leeds-R&amp;D-Graduate/21/"
        self.assertEqual(self.read(feed(item(link=link)))[0][0][0].external_id, "21")

    def test_untrusted_or_damaged_feeds_fail_whole(self):
        base = "https://careers.example.com/job/x/21/"
        bad = ["<html>Blocked</html>", feed(item())[:-20], "<!DOCTYPE rss>" + feed(item()), feed(item(), item()),
               feed(item(extra="<g:id>21</g:id>")), feed(item(location=" ")), feed(item(link=base.replace("21", "22")))]
        bad += [feed(item(link=link)) for link in (base.replace("careers.", "other."), base + "?a=1", base.replace("https", "http"),
                                                   base.replace("/x/", "/a%2fb/"), "https://careers.example.com/apply/21/")]
        for text in bad:
            with self.subTest(text[:60]), self.assertRaises(ValueError):
                self.read(text)

    def test_board_must_be_an_employer_host(self):
        for board in ("example", "Careers.example.com", "127.0.0.1", "careers.example.com/x", "career5.successfactors.eu"):
            with self.subTest(board), self.assertRaises(ValueError):
                self.read(feed(), {**ENTRY, "board": board})

    def test_country_is_blank_when_ambiguous(self):
        for place, country in {"Gatwick, GB": "United Kingdom", "Farnborough, England, United Kingdom": "United Kingdom",
                               "Adelaide, SA, AU, 5000": "AU", "Canton, OH, 44706": "", "Wilmington, DE": "", "GB": "United Kingdom",
                               "Leeds": "", "": ""}.items():
            self.assertEqual(country_of(place), country, place)


if __name__ == "__main__":
    unittest.main()
