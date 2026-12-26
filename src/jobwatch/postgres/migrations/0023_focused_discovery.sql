-- M6c: write only the existing acquisition ontology's decision and discovery
-- evidence. No new logical entities, source activation or agent privileges.
SET LOCAL search_path=jobwatch,pg_catalog;
GRANT INSERT ON acquisition_decisions,link_occurrences,discovery_outcomes,
 discovery_outcome_support TO jobwatch_collector;
-- The handoff is a derived employer-registration projection, rather than a
-- fabricated dataset row or owner/agent submission.
ALTER TABLE employer_registrations DROP CONSTRAINT employer_registrations_source_kind_check;
ALTER TABLE employer_registrations ADD CONSTRAINT employer_registrations_source_kind_check
 CHECK (source_kind IN ('stapply_postings','ats_companies','gender_pay_gap','govuk_orgs',
                        'posting','manual','agent','focused_crawl'));
