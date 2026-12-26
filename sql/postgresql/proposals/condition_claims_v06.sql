-- PROPOSAL, NOT A MIGRATION. Ossie v0.6 condition claims and their read views.
-- Take a migration number only at integration. Needs 0016-0020. Run as the migration role, in one transaction.
-- condition_claims has never had a writer, so no stored row changes meaning.
SET LOCAL search_path = jobwatch, pg_catalog;

CREATE TYPE ontology_availability AS ENUM ('offered', 'conditional', 'unavailable');
ALTER TABLE condition_claims
  ALTER modality DROP NOT NULL,
  ADD availability ontology_availability,
  ADD condition_text text,
  ADD CONSTRAINT condition_claims_one_value CHECK (num_nonnulls(modality, availability) = 1),
  ADD CONSTRAINT condition_claims_sponsorship_is_provided CHECK ((kind = 'sponsorship') = (availability IS NOT NULL)),
  ADD CONSTRAINT condition_claims_condition_not_blank CHECK (condition_text <> '');
GRANT INSERT ON condition_claims TO jobwatch_collector;
CREATE INDEX assertions_produced_by ON assertions (produced_by);

-- One row per interpretation of a listing version. Earlier interpretations stay; interpretation_rank 1 is the newest.
-- For "as known on date T", filter executed_at <= T and rank again.
CREATE VIEW research_condition_analysis AS
SELECT ar.listing_version AS version_id, v.posting_key, v.provider, v.company, v.title, v.origin, v.evidence_time, v.evidence_time_basis,
       ar.artifact_id, t.revision AS transformation_revision, ar.input_manifest->'condition_mapping'->>'digest' AS mapping_digest,
       e.executed_at, ar.output AS output_digest,
       row_number() OVER (PARTITION BY ar.listing_version ORDER BY e.executed_at DESC, ar.artifact_id) AS interpretation_rank
FROM analysis_artifacts ar
JOIN transformation_executions e ON e.execution_id = ar.execution
JOIN transformations t ON t.transformation_id = e.operation AND t.definition_key = 'conditions'
JOIN research_version_history v ON v.version_id = ar.listing_version
WHERE ar.comparison_version IS NULL;

-- Claims are system interpretations of the advert's words. They are about one listing version, never the employer.
CREATE VIEW research_condition_claims AS
SELECT a.assertion_id, r.version_id, r.posting_key, r.provider, r.company, r.title, r.origin, r.evidence_time, r.evidence_time_basis,
       p.current_version_id IS NOT DISTINCT FROM r.version_id AS is_current_version, p.status AS posting_status,
       r.artifact_id, r.transformation_revision, r.mapping_digest, r.executed_at, r.interpretation_rank,
       c.kind::text AS kind, coalesce(c.availability::text, c.modality::text) AS value,
       CASE WHEN c.availability IS NULL THEN 'applicant_requirement' ELSE 'employer_provision' END AS value_type,
       c.condition_text, a.scope_text, c.wording, a.basis, a.recorded_at
FROM condition_claims c
JOIN assertions a ON a.assertion_id = c.assertion
JOIN research_condition_analysis r ON r.artifact_id = a.produced_by AND r.version_id = a.about
JOIN postings p ON p.posting_key = r.posting_key
WHERE a.basis = 'system_interpretation';

CREATE VIEW research_condition_support AS
SELECT a.assertion_id, a.about AS version_id, loc.exact_quote, loc.start_offset, loc.end_offset, loc.offset_unit, loc.block_ordinal,
       src.field_path, src.document AS retained_document, doc.content_digest AS retained_digest,
       loc.document AS projected_document, pdoc.content_digest AS projected_digest
FROM condition_claims c
JOIN assertions a ON a.assertion_id = c.assertion
JOIN assertion_support s ON s.assertion_id = a.assertion_id
JOIN evidence_locators loc ON loc.evidence_locator_id = s.support_evidence_locator_id
JOIN evidence_locators src ON src.evidence_locator_id = loc.source_locator
JOIN document_versions doc ON doc.document_version_id = src.document AND doc.retained_posting_version_id = a.about
JOIN document_versions pdoc ON pdoc.document_version_id = loc.document;

-- What one version says about each kind, including the three ways of having no answer.
CREATE VIEW research_condition_state AS
WITH newest AS (SELECT * FROM research_condition_analysis WHERE interpretation_rank = 1),
said AS (
  SELECT a.produced_by AS artifact_id, c.kind::text AS kind, array_agg(DISTINCT coalesce(c.availability::text, c.modality::text)) AS stated_values,
         count(*) AS statements, count(DISTINCT concat_ws('|', a.scope_text, c.condition_text)) AS settings,
         bool_and(a.scope_text IS NOT NULL OR c.condition_text IS NOT NULL) AS every_statement_limited
  FROM condition_claims c JOIN assertions a ON a.assertion_id = c.assertion GROUP BY 1, 2),
open_mentions AS (
  SELECT n.artifact_id, m->>'kind' AS kind, count(*) AS mentions
  FROM newest n JOIN payloads p ON p.sha256 = n.output_digest
  CROSS JOIN LATERAL jsonb_array_elements(convert_from(p.stored_bytes, 'UTF8')::jsonb->'unresolved') m GROUP BY 1, 2)
SELECT v.version_id, v.posting_key, v.provider, v.company, v.title, v.origin, v.evidence_time,
       p.current_version_id IS NOT DISTINCT FROM v.version_id AS is_current_version, p.status AS posting_status, k.kind,
       CASE WHEN n.artifact_id IS NULL THEN 'not_analysed'
            WHEN cardinality(s.stated_values) = 1 THEN 'stated'
            WHEN s.every_statement_limited AND s.settings = s.statements THEN 'differs_by_scope_or_condition'
            WHEN s.stated_values IS NOT NULL THEN 'conflicting'
            WHEN o.mentions IS NOT NULL THEN 'mentioned_without_answer'
            WHEN NOT v.has_retained_description THEN 'no_text_to_read'
            ELSE 'no_statement_found' END AS state,
       s.stated_values, coalesce(s.statements, 0) AS statements, coalesce(o.mentions, 0) AS open_mentions, n.executed_at, n.transformation_revision
FROM research_version_history v
JOIN postings p ON p.posting_key = v.posting_key
CROSS JOIN (VALUES ('sponsorship'), ('work_authorisation'), ('citizenship'), ('clearance')) k(kind)
LEFT JOIN newest n ON n.version_id = v.version_id
LEFT JOIN said s ON s.artifact_id = n.artifact_id AND s.kind = k.kind
LEFT JOIN open_mentions o ON o.artifact_id = n.artifact_id AND o.kind = k.kind;

COMMENT ON VIEW research_condition_state IS 'no_statement_found means the advert was read and no statement was recognised. It is never a refusal.';
REVOKE ALL ON research_condition_analysis, research_condition_claims, research_condition_support, research_condition_state FROM PUBLIC;
GRANT SELECT ON research_condition_analysis, research_condition_claims, research_condition_support, research_condition_state
  TO jobwatch_owner, jobwatch_collector;
-- Agent roles get access only through a separate reviewed grant, as with 0020.
