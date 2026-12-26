-- M6a: staged, evidence-backed employer registrations. Additive; no activation.
SET LOCAL search_path = jobwatch, pg_catalog;

ALTER TYPE ontology_discovery_kind ADD VALUE 'employer_website';
ALTER TABLE discovery_outcomes ADD COLUMN employer bigint REFERENCES employers(id);
-- Use text comparison: enum value added in the same migration transaction.
ALTER TABLE discovery_outcomes ADD CHECK (kind::text <> 'employer_website' OR employer IS NOT NULL);
CREATE INDEX discovery_outcomes_employer ON discovery_outcomes(employer) WHERE employer IS NOT NULL;

-- Operational inbox, not another canonical Employer entity. A source projection
-- and its exact locator remain available even when no identity is established.
CREATE TABLE employer_registrations (
  registration_id text PRIMARY KEY CHECK (registration_id ~ '^[0-9a-f]{64}$'),
  source_kind text NOT NULL CHECK (source_kind IN ('stapply_postings','ats_companies',
      'gender_pay_gap','govuk_orgs','posting','manual','agent')),
  resource text NOT NULL REFERENCES resources(resource_id),
  snapshot_sha256 text NOT NULL CHECK (snapshot_sha256 ~ '^[0-9a-f]{64}$'),
  row_locator text NOT NULL CHECK (btrim(row_locator)<>''),
  projection text NOT NULL UNIQUE REFERENCES document_versions(document_version_id),
  produced_by text NOT NULL REFERENCES transformation_executions(execution_id),
  name_locator text NOT NULL REFERENCES evidence_locators(evidence_locator_id),
  name text NOT NULL CHECK (btrim(name)<>''),
  name_key text NOT NULL CHECK (btrim(name_key)<>''),
  website_hint text,
  website_locator text REFERENCES evidence_locators(evidence_locator_id),
  identifier_namespace text,
  identifier_value text,
  identifier_locator text REFERENCES evidence_locators(evidence_locator_id),
  posting_url text,
  board_url text,
  provider_hint text,
  board_hint text,
  uk_posting boolean NOT NULL,
  early_career_title boolean NOT NULL,
  observed_at timestamptz NOT NULL,
  recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  submitted_by text NOT NULL CHECK (btrim(submitted_by)<>''),
  submitted_login text NOT NULL DEFAULT current_user,
  CHECK ((website_hint IS NULL)=(website_locator IS NULL)),
  CHECK (num_nonnulls(identifier_namespace, identifier_value, identifier_locator) IN (0,3)),
  CHECK (NOT early_career_title OR uk_posting),
  CHECK (recorded_at>=observed_at)
);
-- Cross-document support must not accidentally bind another candidate's evidence.
CREATE FUNCTION jobwatch.m6_registration_support_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM jobwatch.document_versions d
    JOIN jobwatch.evidence_locators l ON l.document=d.document_version_id
    WHERE d.document_version_id=NEW.projection AND l.evidence_locator_id=NEW.name_locator
      AND d.produced_by=NEW.produced_by AND d.payload IS NOT NULL
      AND d.origin_capture IS NULL AND d.content_digest=d.payload
      AND d.representation='employer_registration_projection'
  ) OR (NEW.website_locator IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM jobwatch.evidence_locators l WHERE l.evidence_locator_id=NEW.website_locator AND l.document=NEW.projection
  )) OR (NEW.identifier_locator IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM jobwatch.evidence_locators l WHERE l.evidence_locator_id=NEW.identifier_locator AND l.document=NEW.projection
  )) THEN
    RAISE EXCEPTION 'registration support must refer to its retained projection' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION jobwatch.m6_registration_support_guard() FROM PUBLIC;
CREATE TRIGGER m6_registration_support_guard BEFORE INSERT ON employer_registrations
FOR EACH ROW EXECUTE FUNCTION jobwatch.m6_registration_support_guard();

CREATE INDEX employer_registrations_name ON employer_registrations(name_key);
CREATE INDEX employer_registrations_priority ON employer_registrations(early_career_title DESC,uk_posting DESC,recorded_at,registration_id);

-- Explicit operator review, revision by appending, never overwrite evidence.
-- The most recent review is the operational link, not an automatic merge.
CREATE TABLE employer_registration_reviews (
  review_id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  registration text NOT NULL REFERENCES employer_registrations(registration_id),
  employer bigint REFERENCES employers(id),
  status ontology_resolution NOT NULL CHECK (status IN ('accepted','rejected','disputed')),
  reason text NOT NULL CHECK (btrim(reason)<>''),
  reviewed_by text NOT NULL CHECK (btrim(reviewed_by)<>''),
  reviewed_login text NOT NULL DEFAULT current_user,
  recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  CHECK ((status='accepted')=(employer IS NOT NULL))
);
CREATE INDEX employer_registration_reviews_latest ON employer_registration_reviews(registration,review_id DESC);

-- Typed assertion; identifier namespace does not imply a globally unique
-- recruiting employer. Multiple source-supported/contradictory claims survive.
CREATE TABLE employer_identifier_claims (
  employer_identifier_claim_id text PRIMARY KEY,
  assertion text NOT NULL UNIQUE REFERENCES assertions(assertion_id),
  namespace text NOT NULL CHECK (btrim(namespace)<>''),
  value text NOT NULL CHECK (btrim(value)<>''),
  status ontology_resolution NOT NULL,
  registration_review bigint NOT NULL REFERENCES employer_registration_reviews(review_id),
  UNIQUE(registration_review)
);
CREATE INDEX employer_identifier_claims_lookup ON employer_identifier_claims(namespace,value);
-- Physical guard: only the exact identifier of an accepted registration may
-- be attached to its reviewed employer. No other assertion subject permitted.
CREATE FUNCTION jobwatch.m6_identifier_subject_guard() RETURNS trigger
LANGUAGE plpgsql SET search_path=pg_catalog AS $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM jobwatch.employer_registration_reviews r
    JOIN jobwatch.employer_registrations c ON c.registration_id=r.registration
    JOIN jobwatch.assertions a ON a.assertion_id=NEW.assertion AND a.about_employer=r.employer
    WHERE r.review_id=NEW.registration_review AND r.status='accepted'
      AND c.identifier_namespace=NEW.namespace AND c.identifier_value=NEW.value
      AND NEW.status='candidate'
  ) THEN
    RAISE EXCEPTION 'identifier claim must match reviewed registration and employer' USING ERRCODE='23514';
  END IF;
  RETURN NEW;
END $$;
REVOKE ALL ON FUNCTION jobwatch.m6_identifier_subject_guard() FROM PUBLIC;
CREATE TRIGGER m6_identifier_subject_guard BEFORE INSERT ON employer_identifier_claims
FOR EACH ROW EXECUTE FUNCTION jobwatch.m6_identifier_subject_guard();

REVOKE ALL ON employer_registrations, employer_registration_reviews, employer_identifier_claims FROM PUBLIC,jobwatch_collector,jobwatch_owner;
GRANT SELECT,INSERT ON employer_registrations,employer_identifier_claims TO jobwatch_collector;
GRANT SELECT ON employer_registration_reviews TO jobwatch_collector;
GRANT SELECT ON employer_registrations,employer_identifier_claims TO jobwatch_owner;
GRANT SELECT,INSERT ON employer_registration_reviews TO jobwatch_owner;
GRANT USAGE ON SEQUENCE employer_registration_reviews_review_id_seq TO jobwatch_owner;
DO $$
DECLARE role_name text;
BEGIN
  FOREACH role_name IN ARRAY ARRAY['jobwatch_chat_readonly','jobwatch_embedding_writer',
    'jobwatch_agent_readonly','jobwatch_agent_owner','jobwatch_calendar_reader','jobwatch_agent_evidence']
  LOOP
    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname=role_name) THEN
      EXECUTE format('REVOKE ALL ON jobwatch.employer_registrations,jobwatch.employer_registration_reviews,jobwatch.employer_identifier_claims FROM %I',role_name);
    END IF;
  END LOOP;
END $$;
-- No live agent grants, no writes to sources or discovered_boards, no scheduler.
COMMENT ON TABLE employer_registrations IS 'Immutable candidate registration inbox; not resolved identity, verified website or monitored source.';
COMMENT ON TABLE employer_registration_reviews IS 'Append-only operator resolution history. Latest review by review_id wins operationally; never deletes an employer.';
COMMENT ON TABLE employer_identifier_claims IS 'Source-reported identifier on a reviewed employer, candidate status; not proof of legal or recruiting identity.';
