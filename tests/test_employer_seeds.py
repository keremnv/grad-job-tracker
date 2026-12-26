import hashlib
import json
import unittest
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from jobwatch.discovery.employer_seeds import (
    candidate_from_row,
    dataset_candidates,
    host,
    name_key,
    public_url,
    submission,
)

AT = datetime(2026, 12, 1, tzinfo=timezone.utc)
SOURCE = "https://example.org/public-data"
COMMON = dict(source_uri=SOURCE, snapshot_sha256="a" * 64, row_locator="record:1", observed_at=AT)


class SeedTests(unittest.TestCase):
    def test_postings_are_positive_hints_only(self):
        row = {"company": "Example plc", "company_website": "https://example.org",
               "ats_type": "workday", "country_iso": "GB",
               "url": "https://example.org/jobs/7", "title": "Graduate Software Engineer",
               "description": "private or unlicensed text", "is_stale": "false"}
        c = candidate_from_row("stapply_postings", row, **COMMON)
        self.assertTrue(c.uk_posting and c.early_career_title)
        self.assertEqual(c.website_hint, "https://example.org")
        self.assertEqual(c.provider_hint, "workday")
        self.assertIsNone(c.board_hint)
        self.assertNotIn("description", c.source_record)
        for change in ({"country_iso": "US"}, {"country_iso": ""}, {"is_stale": True}, {"is_stale": "true"}):
            self.assertIsNone(candidate_from_row("stapply_postings", {**row, **change}, **COMMON))
        for title in ("Senior Engineer", "Graduate Recruitment Manager", "Internal Auditor"):
            self.assertFalse(candidate_from_row("stapply_postings", {**row, "title": title}, **COMMON).early_career_title)

    def test_external_identifier_namespaces_and_website_noninference(self):
        c = candidate_from_row("gender_pay_gap", {"EmployerName": "Example LTD",
            "CompanyNumber": "00123456", "CompanyLinkToGPGInfo": "https://example.org/report.pdf",
            "EmployerId": "7"}, **COMMON)
        self.assertEqual(c.identifier_value, "00123456")
        self.assertEqual(c.identifier_namespace, "uk.companies_house")
        self.assertIsNone(c.website_hint)
        self.assertIsNone(candidate_from_row("gender_pay_gap", {"EmployerName": "X",
            "CompanyNumber": "0"}, **COMMON).identifier_value)
        gov = candidate_from_row("govuk_orgs", {"title": "Example agency",
            "web_url": "https://www.gov.uk/government/organisations/example",
            "content_id": "00000000-0000-4000-8000-000000000001",
            "details": {"govuk_status": "closed"}}, **COMMON)
        self.assertEqual(gov.identifier_namespace, "gov.uk.organisation_content")
        self.assertIsNone(gov.website_hint)
        self.assertEqual(gov.source_record["details.govuk_status"], "closed")
        # The organisations API (the documented snapshot) nests the same ID in details.
        api = candidate_from_row("govuk_orgs", {"title": "Example agency", "details": {
            "slug": "example", "content_id": "00000000-0000-4000-8000-000000000001"}}, **COMMON)
        self.assertEqual((api.identifier_value, api.identifier_field),
                         (gov.identifier_value, "details.content_id"))
        self.assertEqual(api.source_record[api.identifier_field], api.identifier_value)

    def test_board_inventory_and_submission(self):
        c = candidate_from_row("ats_companies", {"name": "Example", "ats": "oracle",
            "slug": "example-uk", "url": "https://example.org/jobs"}, **COMMON)
        self.assertEqual((c.provider_hint,c.board_hint,c.board_url), ("oracle","example-uk","https://example.org/jobs"))
        self.assertFalse(c.uk_posting)
        a = submission("agent", {"name": "Example", "website": "https://example.org", "evidence_quote": "Example",
                                  "private_notes": "not retained"}, source_uri=SOURCE, observed_at=AT)
        self.assertEqual(a.kind, "agent")
        self.assertNotIn("private_notes", a.source_record)
        self.assertFalse(a.uk_posting)
        self.assertEqual(host(a.website_hint), "example.org")

    def test_file_digest_bounded_batch_and_resume(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "input.csv"
            p.write_text("company,country_iso,title\nIgnore,US,Grad\nExample,GB,Grad\nOther,GB,Engineer\n",
                         encoding="utf-8")
            kw = dict(source_uri=SOURCE, observed_at=AT, limit=1)
            a = dataset_candidates(p, "stapply_postings", **kw)
            b = dataset_candidates(p, "stapply_postings", **kw, start_after=2, expected_sha256=a[0].snapshot_sha256)
            self.assertEqual(a[0].row_locator, "record:2")
            self.assertEqual(b[0].row_locator, "record:3")
            self.assertEqual(a[0].snapshot_sha256, hashlib.sha256(p.read_bytes()).hexdigest())
            self.assertEqual(a[0].registration_id, dataset_candidates(p, "stapply_postings", **kw)[0].registration_id)
            self.assertNotEqual(a[0].registration_id,b[0].registration_id)
            self.assertEqual(dataset_candidates(p,"stapply_postings",**kw,start_after=3,expected_sha256=a[0].snapshot_sha256), [])
            with self.assertRaises(ValueError):
                dataset_candidates(p,"stapply_postings",**kw,start_after=2)
            with self.assertRaises(ValueError):
                dataset_candidates(p,"stapply_postings",**kw,start_after=2,expected_sha256="b"*64)
            with self.assertRaises(ValueError):
                dataset_candidates(p,"gender_pay_gap",**kw)

    def test_govuk_json_and_unknown_ids(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "gov.json"
            p.write_text(json.dumps({"results":[{"title":"X","details":{"slug":"x"}}]}))
            c, = dataset_candidates(p,"govuk_orgs",source_uri=SOURCE,observed_at=AT)
            self.assertIsNone(c.identifier_value)
            self.assertIsNone(c.website_hint)

    def test_no_name_only_identity_normalisation_or_unsafe_url(self):
        self.assertNotEqual(name_key("Example"), name_key("Example Ltd"))
        for value in ("file:///tmp/file","https://user:pass@example.org","https://example.org:8080",
                      "https://example.org/#secret","https://example.org/a b"):
            self.assertIsNone(public_url(value))
        self.assertEqual(host("https://www.example.org/"),"example.org")
        with self.assertRaises(ValueError):
            submission("agent",{"name":"Example"},source_uri=SOURCE,observed_at=AT.replace(tzinfo=None))
