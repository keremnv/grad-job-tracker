-- Disposable PostgreSQL experiment. All records, dates and policy changes are synthetic.
BEGIN;
CREATE SCHEMA c6_probe;
SET LOCAL search_path = c6_probe, pg_catalog;

CREATE TABLE events (
  step int PRIMARY KEY,
  op text NOT NULL,
  claim text,
  subject text,
  value date,
  origin text,
  explanation text NOT NULL
);
-- Reassignments are an old link withdrawal + new link in one revision.
INSERT INTO events VALUES
(1,'publish','a','A','2027-01-25','feed','First candidate day'),
(2,'publish','b','A','2027-01-25','feed','Dependent mirror'),
(3,'withdraw','a',NULL,NULL,NULL,'Correct one extraction, other support remains'),
(4,'publish','c','A','2027-01-26','direct','New independent contrary claim'),
(5,'publish','c','B','2027-01-26','direct','Correct identity, move evidence to B'),
(6,'withdraw','b',NULL,NULL,NULL,'Remove last support on A'),
(7,'publish','d','A','2027-01-25','feed','Late evidence for the older day'),
(8,'policy',NULL,NULL,NULL,NULL,'Require two independent origins to corroborate'),
(9,'publish','e','A','2027-01-25','feed','Mirror still counts as one origin'),
(10,'publish','f','A','2027-01-25','direct','Independent corroboration'),
(11,'publish','g','A','2027-01-26','third','Conflict despite two supporting sources'),
(12,'withdraw','g',NULL,NULL,NULL,'Remove the objection');

-- Two tracked subjects plus 173 unchanged controls with support.
CREATE TABLE scopes AS SELECT unnest(ARRAY['A','B']) AS subject
UNION ALL SELECT 'control-'||i FROM generate_series(1,173) AS i;
CREATE TABLE ledger (LIKE events);
INSERT INTO ledger SELECT 0,'publish',subject,subject,'2027-02-01','feed','control'
FROM scopes WHERE subject LIKE 'control-%';
CREATE INDEX ON ledger (claim,step DESC);

-- Test functions compare interpretations by recording order, not advertised date.
CREATE FUNCTION resolve_at(cut int, requested text[] DEFAULT NULL)
RETURNS TABLE(subject text, state text, days date[], support text[], origins bigint, policy int)
LANGUAGE sql STABLE AS $$
WITH active AS (
 SELECT DISTINCT ON (e.claim) e.* FROM ledger e
 WHERE e.step<=cut AND e.claim IS NOT NULL ORDER BY e.claim, e.step DESC
), rules AS (
 SELECT 1+count(*)::int AS threshold FROM ledger WHERE step<=cut AND op='policy'
)
SELECT s.subject,
 CASE WHEN count(a.claim)=0 THEN 'unknown'
      WHEN count(DISTINCT a.value)>1 THEN 'disputed'
      WHEN count(DISTINCT a.origin)<r.threshold THEN 'uncorroborated'
      ELSE 'supported' END,
 array_agg(DISTINCT a.value ORDER BY a.value) FILTER (WHERE a.value IS NOT NULL),
 array_agg(a.claim||'@'||a.step ORDER BY a.claim) FILTER (WHERE a.claim IS NOT NULL),
 count(DISTINCT a.origin), r.threshold
FROM scopes s CROSS JOIN rules r LEFT JOIN active a ON a.subject=s.subject AND a.op='publish'
WHERE requested IS NULL OR s.subject=ANY(requested)
GROUP BY s.subject,r.threshold
$$;

CREATE MATERIALIZED VIEW full_refresh AS SELECT * FROM resolve_at(2147483647);
CREATE TABLE history AS SELECT 0 AS revision, * FROM full_refresh;
ALTER TABLE history ADD PRIMARY KEY (subject,revision);
CREATE TABLE snapshots AS SELECT * FROM history;
CREATE VIEW latest AS SELECT DISTINCT ON (subject) * FROM history ORDER BY subject,revision DESC;
CREATE TABLE checks(step int, affected int, revisions int, a_state text, b_state text);

DO $$
DECLARE e events%rowtype; keys text[]; old_scope text; changes int; expected text[];
BEGIN
 expected:=ARRAY['supported','supported','supported','disputed','supported','unknown',
 'supported','uncorroborated','uncorroborated','supported','disputed','supported'];
 FOR e IN SELECT * FROM events ORDER BY step LOOP
   SELECT subject INTO old_scope FROM ledger WHERE claim=e.claim ORDER BY step DESC LIMIT 1;
   INSERT INTO ledger SELECT e.*;
   IF e.op='policy' THEN SELECT array_agg(subject) INTO keys FROM scopes;
   ELSE SELECT array_agg(DISTINCT v) INTO keys FROM unnest(ARRAY[old_scope,e.subject]) v WHERE v IS NOT NULL;
   END IF;
   INSERT INTO history
   SELECT e.step,r.* FROM resolve_at(e.step,coalesce(keys,'{}'::text[])) r JOIN latest l USING(subject)
   WHERE (r.state,r.days,r.support,r.origins,r.policy) IS DISTINCT FROM
         (l.state,l.days,l.support,l.origins,l.policy);
   GET DIAGNOSTICS changes=ROW_COUNT;
   REFRESH MATERIALIZED VIEW full_refresh;
   INSERT INTO snapshots SELECT e.step,* FROM full_refresh;
   IF EXISTS(SELECT * FROM full_refresh EXCEPT SELECT subject,state,days,support,origins,policy FROM latest)
      OR (SELECT count(*) FROM latest)<>175 THEN RAISE EXCEPTION 'cache mismatch %',e.step; END IF;
   INSERT INTO checks SELECT e.step,cardinality(keys),changes,
     (SELECT state FROM latest WHERE subject='A'),(SELECT state FROM latest WHERE subject='B');
   IF (SELECT state FROM latest WHERE subject='A') IS DISTINCT FROM expected[e.step]
      OR (SELECT state FROM latest WHERE subject='B') IS DISTINCT FROM
         (CASE WHEN e.step<5 THEN 'unknown' WHEN e.step<8 THEN 'supported' ELSE 'uncorroborated' END)
      THEN RAISE EXCEPTION 'unexpected interpretation %',e.step; END IF;
 END LOOP;
END $$;

-- Verify past cutoffs again, with all later revisions and policy changes present.
DO $$
DECLARE n int;
BEGIN
 FOR n IN 0..12 LOOP
  IF EXISTS(SELECT * FROM resolve_at(n)
     EXCEPT SELECT subject,state,days,support,origins,policy FROM snapshots WHERE revision=n)
     OR EXISTS(SELECT * FROM resolve_at(n)
     EXCEPT SELECT DISTINCT ON (subject) subject,state,days,support,origins,policy
       FROM (SELECT DISTINCT ON(subject) * FROM history WHERE revision<=n ORDER BY subject,revision DESC) h)
     THEN RAISE EXCEPTION 'historical mismatch %',n; END IF;
 END LOOP;
END $$;
SELECT sum(affected) AS affected_scopes, sum(revisions) AS changes, count(*)*175 AS full_rows FROM checks;
ROLLBACK;
