BEGIN;
SET LOCAL TIME ZONE 'UTC';
CREATE TABLE payload(id text PRIMARY KEY REFERENCES "DocumentVersion", body text NOT NULL);
CREATE TABLE envelope(id text PRIMARY KEY REFERENCES "ListingVersion", result jsonb NOT NULL);

-- INSERT FIXTURE

CREATE VIEW faults AS
-- C4 FINDINGS;

CREATE VIEW bad_quotes AS
SELECT l.evidence_locator_id FROM "EvidenceLocator" l JOIN payload p ON p.id=l.document
WHERE l.exact_quote IS DISTINCT FROM substr(p.body,l.start_offset+1,l.end_offset-l.start_offset)
   OR l.offset_unit IS DISTINCT FROM 'unicode_codepoint' OR l.end_offset>length(p.body);

CREATE FUNCTION at_cut(n int) RETURNS timestamptz LANGUAGE sql IMMUTABLE AS $$
 SELECT timestamptz '2026-12-01 00:00+00'+n*interval '1 hour'
$$;

-- Last known listing content and latest collection outcome have different lifetimes.
CREATE FUNCTION current_at(n int) RETURNS TABLE(v text, visibility text, route text, city text,
    title text, unresolved jsonb) LANGUAGE sql STABLE AS $$
 WITH seen AS (
  SELECT DISTINCT ON (listing) listing,seen_version FROM "Observation"
  WHERE recorded_at<=at_cut(n) AND outcome='seen' ORDER BY listing,recorded_at DESC
 ), checks AS (
  SELECT DISTINCT ON (listing) listing,outcome FROM "Observation" WHERE recorded_at<=at_cut(n)
  ORDER BY listing,recorded_at DESC
 )
 SELECT seen_version, outcome::text, i.opportunity, p.body::jsonb->>'city', l.title,
   e.result->'qualification'->'unresolved'
 FROM seen JOIN checks USING(listing)
 JOIN "ListingVersion" l ON l.listing_version_id=seen_version
 JOIN payload p ON p.id=seen_version||'-raw'
 JOIN envelope e ON e.id=seen_version
 JOIN "Assertion" a ON a.about=seen_version AND a.recorded_at<=at_cut(n)
 JOIN "IdentityClaim" i ON i.assertion=a.assertion_id AND i.status='accepted'
$$;

CREATE FUNCTION resolve(n int, only_route text DEFAULT NULL)
RETURNS TABLE(route text, days date[], reasons text[], versions text[], visibility text[])
LANGUAGE sql STABLE AS $$
 WITH active AS (
 SELECT a.about, a.assertion_id,t.earliest FROM "Assertion" a
 JOIN "TimingClaim" t ON a.assertion_id=t.assertion AND t.kind='closes'
 WHERE a.recorded_at<=at_cut(n) AND a.scope_text='graduate' AND NOT EXISTS (
 SELECT FROM "Assertion_supersedes" s JOIN "Assertion" newer
 ON newer.assertion_id=s."Assertion_assertion_id"
 WHERE s.supersedes_assertion_id=a.assertion_id AND newer.recorded_at<=at_cut(n)))
 SELECT c.route,array_agg(DISTINCT earliest ORDER BY earliest) FILTER(WHERE earliest IS NOT NULL),
 array_agg(assertion_id ORDER BY assertion_id) FILTER(WHERE assertion_id IS NOT NULL),
 array_agg(v ORDER BY v), array_agg(c.visibility ORDER BY v)
 FROM current_at(n) c LEFT JOIN active ON c.v=active.about
 WHERE only_route IS NULL OR c.route=only_route GROUP BY c.route
$$;

CREATE TABLE history AS SELECT 0 AS revision, * FROM resolve(0);
ALTER TABLE history ADD PRIMARY KEY(revision,route);

DO $$
DECLARE n int; target text; got date[]; expected date[];
BEGIN
 IF EXISTS(TABLE faults) OR EXISTS(TABLE bad_quotes) THEN RAISE EXCEPTION 'publication failed'; END IF;
 IF EXISTS(SELECT FROM payload p JOIN "DocumentVersion" d ON d.document_version_id=p.id
    WHERE encode(sha256(convert_to(p.body,'UTF8')),'hex')<>d.content_digest)
 THEN RAISE EXCEPTION 'digest mismatch'; END IF;
 IF (SELECT count(*) FROM current_at(2) WHERE city='Manchester' AND title LIKE 'Graduate%')<>2
 OR EXISTS(SELECT FROM current_at(2) WHERE city='Leeds')
 OR (SELECT count(DISTINCT route) FROM current_at(2))<>2
 OR (SELECT jsonb_array_length(unresolved) FROM current_at(2) WHERE v='B1') IS DISTINCT FROM 2
 THEN RAISE EXCEPTION 'search, identity or uncertainty failure'; END IF;
 IF NOT EXISTS(SELECT FROM "EvidenceLocator" WHERE evidence_locator_id='B1-timing0-heading'
  AND exact_quote='Placement only') THEN RAISE EXCEPTION 'missing scope evidence'; END IF;
 FOR n IN 1..9 LOOP
  -- Impact from changed observations AND new assertions, including corrections.
  FOR target IN
    SELECT DISTINCT c.route FROM current_at(n) c JOIN "ListingVersion" l ON c.v=l.listing_version_id
    WHERE EXISTS(SELECT FROM "Observation" o WHERE o.listing=l.listing AND o.recorded_at=at_cut(n))
       OR EXISTS(SELECT FROM "Assertion" a WHERE a.about=c.v AND a.recorded_at=at_cut(n))
  LOOP
   INSERT INTO history SELECT n,r.* FROM resolve(n,target) r
   WHERE NOT EXISTS(SELECT FROM (SELECT * FROM history WHERE route=target ORDER BY revision DESC LIMIT 1) h
     WHERE (h.days,h.reasons,h.versions,h.visibility) IS NOT DISTINCT FROM
           (r.days,r.reasons,r.versions,r.visibility));
  END LOOP;
  IF EXISTS(SELECT * FROM resolve(n) EXCEPT
    SELECT route,days,reasons,versions,visibility FROM
     (SELECT DISTINCT ON(route) * FROM history WHERE revision<=n ORDER BY route,revision DESC) u)
  OR (SELECT count(DISTINCT route) FROM history WHERE revision<=n)<>(SELECT count(*) FROM resolve(n))
  THEN RAISE EXCEPTION 'replay diverged at %',n; END IF;
  SELECT days INTO got FROM resolve(n,'M27');
  expected:=CASE WHEN n=1 OR n=5 THEN ARRAY[date '2027-01-25']
                 WHEN n BETWEEN 2 AND 4 THEN ARRAY[date '2027-01-25',date '2027-01-26']
                 ELSE ARRAY[date '2027-01-27'] END;
  IF got IS DISTINCT FROM expected THEN RAISE EXCEPTION 'unexpected days at %',n; END IF;
 END LOOP;
 IF EXISTS(SELECT FROM history WHERE revision=3)
 OR (SELECT visibility FROM current_at(4) WHERE v='B1') IS DISTINCT FROM 'inadequate_coverage'
 OR (SELECT visibility FROM current_at(8) WHERE v='A2') IS DISTINCT FROM 'absent_in_scope'
 OR (SELECT visibility FROM current_at(9) WHERE v='A2') IS DISTINCT FROM 'seen'
 OR (SELECT cardinality(reasons) FROM resolve(7,'M27'))<>2
 THEN RAISE EXCEPTION 'coverage or revision failure'; END IF;
 IF (SELECT count(*) FROM "Assertion" WHERE basis='human_correction')<>1
 OR EXISTS(SELECT FROM "TimingClaim" WHERE precision_label='month' AND (earliest IS NOT NULL OR latest IS NOT NULL OR instant IS NOT NULL))
 OR NOT EXISTS(SELECT FROM "QualificationClaim" WHERE classification_code='UK_2_2' AND modality='preferred')
 OR EXISTS(SELECT FROM "QualificationClaim" WHERE modality='required')
 THEN RAISE EXCEPTION 'correction or field fidelity failure'; END IF;
END $$;

-- Two simulated collectors looking at unchanged A2 over the next 30 windows.
INSERT INTO "Observation" (observation_id,listing,window_ref,run_ref,outcome,seen_version,observed_at,recorded_at)
SELECT mode||g, 'A', g::text, mode, CASE WHEN success THEN 'seen' ELSE 'inadequate_coverage' END::"Visibility",
 CASE WHEN success THEN 'A2' END, at_cut(g+9),at_cut(g+9)
FROM (SELECT mode,g,mode='complete' OR g IN (1,30) AS success FROM
 unnest(ARRAY['complete','sparse']) mode CROSS JOIN generate_series(1,30) g) q;

CREATE VIEW coverage AS
SELECT run_ref, min(recorded_at) FILTER(WHERE outcome='seen') first_seen,
 max(recorded_at) FILTER(WHERE outcome='seen') last_seen, count(*) FILTER(WHERE outcome='seen') sightings,
 count(*) FILTER(WHERE outcome='inadequate_coverage') failures
 FROM "Observation" WHERE run_ref IS NOT NULL GROUP BY run_ref;
DO $$
BEGIN
 IF NOT EXISTS(SELECT FROM coverage a,coverage b WHERE a.run_ref='complete' AND b.run_ref='sparse'
 AND a.first_seen=b.first_seen AND a.last_seen=b.last_seen
 AND a.sightings=30 AND a.failures=0 AND b.sightings=2 AND b.failures=28)
 THEN RAISE EXCEPTION 'collapsed collection history'; END IF;
END $$;

COPY (SELECT revision,route,days,reasons,versions,visibility FROM history ORDER BY revision,route) TO 'REPORT_PATH';
ROLLBACK;
