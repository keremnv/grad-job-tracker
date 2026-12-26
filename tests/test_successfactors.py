import unittest

from jobwatch.successfactors import address, inspect_page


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
