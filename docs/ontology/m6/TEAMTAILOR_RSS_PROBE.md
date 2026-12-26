# Teamtailor RSS offline probe (M6g)

## Evidence and limits

Official documentation: [RSS feed: how-to guide](https://support.teamtailor.com/en/articles/11171756-rss-feed-how-to-guide). Teamtailor documents an RSS form of the public careers jobs URL, default 100 jobs with offset/per_page pagination, and job metadata including title and description. This is a better candidate to investigate than scraping arbitrary page layout or requiring a tenant API key. It is not a claim the endpoint covers every tenant, locale, all published jobs, or reliable closure detection. No employer/ATS site requests were made.

Independent M6e evidence showed a major unsupported provider gap among larger employers; provider prevalence is not incremental employer coverage. Assess overlap and relevant roles with retained data before deciding priority. RSS may permit positive observations while completeness and stable identifiers remain unqualified.

## Experiment

`teamtailor_rss_probe.py` is an offline saved-page inspector, not an integrated collector. Optional dependency `defusedxml==0.7.1`, separately pinned in the provider-evaluation extra. The RSS 2.0 / GUID / exact HTTPS host / numeric job-path assumptions are hypotheses, not a verified Teamtailor response schema. The tool inventories field tags and counts without returning text or individual tokens, records hashes and reports parse failures, caps page/byte/item counts, rejects DTDs/entities, cross-host or unsafe ad paths, detects duplicate IDs and discontinuous offsets, and identifies a short terminal slice without ever certifying absence. A candidate is provisional, not canonical identity. No website or DB access.

Reproduce:

```sh
python -m pip install -e '.[provider-evaluation]'
PYTHONPATH=src python -m unittest discover -s tests -p 'test_teamtailor_rss_probe.py' -v
# Optional: only use privately saved pages with known verified host and offsets.
python docs/ontology/m6/teamtailor_rss_probe.py --approved-host jobs.example.org --page 0 /private/saved-page.xml
```

Local Python 3.12, defusedxml 0.7.1, isolated dependency directory, 11/11 synthetic tests pass (0.020 s at rerun). Cases cover normal pagination, empty and full pages, duplicates, discontinuous offsets, a short nonterminal page, hostile XML, malformed/HTML responses, size/item limits, missing fields and invalid/foreign advert URLs. No authentic RSS capture was inspected. No live precision, recall, speed, endpoint coverage or absence semantics measured. Basic parsing and conservative contract checks only; actual integration requires provider-specific mapping tests and a verified host identity boundary. The CLI's raw output includes diagnostics (page hashes and namespace inventory); review and keep real-capture outputs private. Synthetic fixtures alone may be committed.

Next: Workstream B in [AGENT_HANDOFF_M6G.md](AGENT_HANDOFF_M6G.md). Validate archived RSS if available; otherwise prepare minimal live request for owner approval, and preserve positive-only observation until provider completeness is independently established.
