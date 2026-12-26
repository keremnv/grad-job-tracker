"""Disposable PG17 qualification; never uses production connection settings."""
import json
from datetime import datetime, timezone

from support import DatabaseTest

from jobwatch.discovery.employer_seeds import candidate_from_row, submission
from jobwatch.postgres.employer_registration import (
    candidate_matches,
    create_reviewed_employer,
    latest_review,
    publish_identifier_claim,
    register_candidate,
    registrations_needing_review,
    review_registration,
)

AT = datetime(2026, 10, 23, tzinfo=timezone.utc)
ACTOR = "operator:synthetic-fixture"
URI = "https://example.org/public-data"


class RegistrationTests(DatabaseTest):
    def register(self, candidate):
        with self.target.connect("jobwatch_collector") as c:
            return register_candidate(c, candidate, actor=ACTOR)

    def paygap(self):
        return candidate_from_row("gender_pay_gap", {"EmployerName":"Test","CompanyNumber":"00123456"},
                                  source_uri=URI,snapshot_sha256="a"*64,row_locator="record:1",observed_at=AT)

    def test_registration_preserves_projection_and_replays_without_mutation(self):
        candidate = self.paygap()
        rid, inserted = self.register(candidate)
        self.assertTrue(inserted)
        self.assertEqual(self.register(candidate), (rid,False))
        with self.target.connect("jobwatch_collector") as conn:
            r = conn.execute("""SELECT r.*,p.stored_bytes,l.exact_quote,l.field_path,d.origin_capture
                FROM jobwatch.employer_registrations r JOIN jobwatch.document_versions d ON d.document_version_id=r.projection
                JOIN jobwatch.payloads p ON p.sha256=d.payload JOIN jobwatch.evidence_locators l ON l.evidence_locator_id=r.identifier_locator
                WHERE r.registration_id=%s""",(rid,)).fetchone()
            self.assertEqual(json.loads(bytes(r["stored_bytes"])),candidate.source_record)
            self.assertEqual((r["exact_quote"],r["field_path"]),("00123456","/CompanyNumber"))
            self.assertIsNone(r["origin_capture"])
            self.assertEqual(candidate_matches(conn,rid), [{"employer_id":self.employer,"reasons":["exact_normalised_name"]}])
            self.assertIsNone(publish_identifier_claim(conn,rid,actor=ACTOR))
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.employers"),1)
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.sources"),1)
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.discovered_boards"),0)
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.assertions"),0)

    def test_review_and_candidate_identifier_claim_replay(self):
        rid,_ = self.register(self.paygap())
        with self.target.connect("jobwatch_owner") as conn:
            review = review_registration(conn,rid,employer_id=self.employer,status="accepted",
                reason="Synthetic reviewed mapping",actor=ACTOR,expected_review_id=None)
            with self.assertRaises(ValueError):
                review_registration(conn,rid,employer_id=self.employer,status="accepted",
                    reason="Stale review",actor=ACTOR,expected_review_id=None)
        with self.target.connect("jobwatch_collector") as conn:
            aid = publish_identifier_claim(conn,rid,actor=ACTOR)
            self.assertEqual(publish_identifier_claim(conn,rid,actor=ACTOR),aid)
            r = conn.execute("""SELECT i.*,a.about_employer FROM jobwatch.employer_identifier_claims i
                JOIN jobwatch.assertions a ON a.assertion_id=i.assertion WHERE i.assertion=%s""",(aid,)).fetchone()
            self.assertEqual((r["about_employer"],r["namespace"],r["value"],r["status"]),
                             (self.employer,"uk.companies_house","00123456","candidate"))
            self.assertEqual(registrations_needing_review(conn),[])
        with self.target.connect("jobwatch_owner") as conn:
            review_registration(conn,rid,status="disputed",reason="Correction",actor=ACTOR,expected_review_id=review)
        with self.target.connect("jobwatch_collector") as conn:
            self.assertIsNone(publish_identifier_claim(conn,rid,actor=ACTOR))
            self.assertEqual(latest_review(conn,rid)["status"],"disputed")
            self.assertEqual(len(registrations_needing_review(conn)),1)
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.employer_identifier_claims"),1)
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.assertion_support"),1)

    def test_agent_candidate_never_activates_and_reviewed_creation(self):
        rid,_ = self.register(submission("agent",{"name":"Newco","website":"https://example.com"},
                                         source_uri=URI,observed_at=AT))
        with self.target.connect("jobwatch_owner") as conn:
            eid,review = create_reviewed_employer(conn,rid,slug="newco",name="Newco",
                reason="Synthetic operator review",actor=ACTOR,expected_review_id=None)
            self.assertEqual(latest_review(conn,rid)["employer"],eid)
            with self.assertRaises(ValueError):
                create_reviewed_employer(conn,rid,slug="newco2",name="Newco 2",
                    reason="stale",actor=ACTOR,expected_review_id=review)
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.employers"),2)
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.employers WHERE careers_url IS NOT NULL"),0)
        self.assertEqual(self.scalar("SELECT count(*) FROM jobwatch.sources"),1)

    def test_roles_cannot_mutate_evidence_or_review_as_collector(self):
        import psycopg
        rid,_ = self.register(self.paygap())
        self.rejected(psycopg.errors.InsufficientPrivilege,
                      "UPDATE jobwatch.employer_registrations SET name='Changed'",user="jobwatch_collector")
        self.rejected(psycopg.errors.InsufficientPrivilege,
                      "DELETE FROM jobwatch.employer_registrations",user="jobwatch_owner")
        self.rejected(psycopg.errors.InsufficientPrivilege,
                      """INSERT INTO jobwatch.employer_registration_reviews(registration,status,reason,reviewed_by)
                         VALUES (%s,'disputed','not allowed','collector')""",user="jobwatch_collector",params=(rid,))
