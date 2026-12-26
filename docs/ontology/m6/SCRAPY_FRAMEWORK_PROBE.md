# Scoped site-crawler framework probe (M6f)

26 December 2026. **Offline compatibility spike, not an adopted production runtime.** M6e base `9e4ccfa`. Scrapy 2.20.0, Protego 0.7.0, Python 3.12.16. No live requests, supplied employer data, models or database. All host names and board identifiers are synthetic.

## What ran

Two real Scrapy engine arms use the stock scheduler, FIFO ties, one concurrent request per spider, existing keyword priorities and M6e's source-aware page parser. The only HTTP/HTTPS download handler uses in-memory fixtures; no socket handler is installed. The standard arm uses Scrapy's robots middleware; a final fixture guard rejects out-of-scope and over-budget dispatches. The guarded arm routes the actual simulated fetches through M6e's existing `Crawler.page` (immutable plan, exact scope, robots/refusal policy, redirects, budget and reservation before dispatch), rather than duplicate those policies in Scrapy. The priority quantisation is adequate for these keyword fixtures only. The baseline uses the current M6e crawler, recorder, fixture transport and fake clock.

| Result | Standard Scrapy | Guarded Scrapy |
| --- | ---: | ---: |
| Same exact fixture fetch trace as reference | 6/8 | 8/8 |
| Same candidate set as reference | 6/8 | 8/8 |
| Simulated fetch attempts with one reservation each | not recorded | 20/20 |

The eight cases: best-first selection, embedded ATS addresses, versioned-user-agent robots rules, robots HTTP 403 refusal, shared per-run request cap, same-host and out-of-scope redirects, and FIFO/duplicate links. In the two mismatches, standard Scrapy fetched a restricted careers page and continued after the synthetic 403 robots response. The stock link extractor found neither of the two embedded ATS addresses; the M6e parser found both. Thus do not replace source-aware extraction or the project's conservative robots policy with framework defaults.

Protego's raw matching agreed with the existing parser in 4,000 deterministic generated wildcard/longest-match tests. Named probes exposed differences: versioned crawler name, partial agent token, repeated delays (existing 7.5 seconds vs library 2), malformed request rate (existing refusal vs no parsed rate). Standardising on Protego would need a narrow compatibility policy with tests, not an unqualified substitution.

The guarded arm's site-only synthetic traces are promising, but it intentionally keeps the complex request boundary and a small duplicate experimental traversal adapter. It does not demonstrate less code or maintenance yet. No evidence of a benefit from swapping the full engine prematurely. Next, share the domain traversal callback with M6e (or keep existing engine if the resulting integration does not simplify it), make Scrapy the engine behind the exact acquisition ledger, and replay representative saved pages. Do not maintain two production crawlers.

## Reproduce

In a development checkout:

```sh
python -m pip install -e '.[acquisition,crawler-evaluation]'
PYTHONPATH=src python docs/ontology/m6/scrapy_framework_probe.py
PYTHONPATH=src python -m unittest discover -s tests -p 'test_scrapy_framework_probe.py'
```

[Full deterministic synthetic result](scrapy_framework_probe_results.json). Existing four targeted test files (focused discovery, robots, board guessing, acquisition HTTP) plus the optional real-engine fixture test passed **46/46** in this run; no full offline suite or PostgreSQL suite rerun in M6f. Standard installation does not import Scrapy; the optional test skips without the extra.

## Before runtime adoption

- Reuse rather than duplicate board checks, guessing order, quick/full modes, exact link occurrence IDs and scored frontier histories; demonstrate same engine results on saved private M6e captures.
- Establish exact global request/byte accounting, safe DNS/TLS pinning and refusal behavior, shared HostPacer across employers, outage semantics, delay, redirects, scopes and actual persisted capture/decision receipts with tests. No standard retries/proxies or auto-activation.
- Compare actual code removed/added, dependency footprint, runtime/memory and discovery outcomes. Check exact score ordering and ties rather than rely on integer quantisation of model scores.
- Full offline and PostgreSQL integration/replay and a separate owner-approved live budget only if justified. Keep production/monitoring unchanged.
