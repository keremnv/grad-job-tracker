-- Second, separately approved step after grant.sql and the sponsorship gate. Execute as the view owner.
-- Undo by replacing the view with work authorisation alone. No privilege changes in either direction.
BEGIN;
DO $$
BEGIN
  IF (SELECT array_agg(kind) FROM jobwatch.research_pilot_kinds) IS DISTINCT FROM ARRAY['work_authorisation'] THEN
    RAISE EXCEPTION 'Expected the work authorisation pilot';
  END IF;
END $$;
CREATE OR REPLACE VIEW jobwatch.research_pilot_kinds AS
SELECT unnest(ARRAY['work_authorisation', 'sponsorship']) AS kind;
COMMIT;
