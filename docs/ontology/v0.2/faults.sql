-- Faults permitted by local constraints, intended to be blocked at publication.
DELETE FROM "Assertion_support" WHERE "Assertion_assertion_id"='qual';
DELETE FROM "TimingClaim" WHERE assertion='deadline';
INSERT INTO "RoleClaim" VALUES ('other-role','announce','graduate_role',NULL);
UPDATE "FetchAttempt" SET resource='other' WHERE fetch_attempt_id='f2';
UPDATE "LinkOccurrence" SET locator='eboard' WHERE link_occurrence_id='link';
UPDATE "CoverageAssessment" SET absence_safe=false WHERE coverage_assessment_id='a4';
INSERT INTO "CoverageAssessment_evidence_captures" VALUES ('a1','c4');
DELETE FROM "DiscoveryOutcome_support" WHERE "DiscoveryOutcome_discovery_outcome_id"='found-board';
