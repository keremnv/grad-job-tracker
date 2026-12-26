-- Optional after 0024 and separate owner approval. Execute as the view owner.
BEGIN;
GRANT SELECT ON jobwatch.research_condition_analysis, jobwatch.research_condition_claims,
  jobwatch.research_condition_support, jobwatch.research_condition_state,
  jobwatch.research_education_analysis, jobwatch.research_education_claims,
  jobwatch.research_education_support
  TO jobwatch_chat_readonly, jobwatch_agent_readonly;
COMMIT;
