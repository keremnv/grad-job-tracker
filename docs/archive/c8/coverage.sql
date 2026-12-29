-- Each statement is an independent read-only diagnostic.
SELECT provider, status, count(*), count(*) FILTER (WHERE stale) AS stale_count
FROM jobwatch.source_health GROUP BY 1,2;

SELECT provider, probe_status, count(*) AS boards,
 count(*) FILTER (WHERE source_id IS NULL) AS unlinked,
 count(*) FILTER (WHERE source_id IS NULL AND priority_vacancies>0) AS with_priority
FROM jobwatch.discovered_boards GROUP BY 1,2;

select b.provider,b.board,c.verdict,count(*) as records,count(c.linked_posting_key) as linked_count,max(c.last_discovered_at)::date as last_seen
FROM jobwatch.discovered_boards b join jobwatch.discovery_candidates c using(provider,board)
WHERE b.source_id is null and b.probe_status='active_uk_relevant' and c.title~*'\m(graduate|intern|internship|placement|apprentice|apprenticeship)s?\M'
GROUP BY 1,2,3 order by 1,2,3;
