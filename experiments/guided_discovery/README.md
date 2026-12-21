# Guided discovery · Pilot harness

[Research design](../../docs/discovery/JEV_GUIDED_EXPLORATION.md) · Isolated development experiment. No production integration.

## Reuse decision

Use [jevcrawl](https://github.com/RayenMlayeh/jevcrawl) 0.2.0 (Apache-2.0) as a dependency. Its HTML parser, URL normalisation, target and hub questions, API client, cache, estimated spend checks and link priority are reused. The Jev service itself is separate. Hold parent relevance at 0.5 for a link-only comparison. This is a component experiment, not a benchmark of stock jevcrawl.

Use one small offline loop for every policy. It exposes only the visited prefix, permits explicitly approved external ATS hosts and stops at a common budget. Live answer-based stopping would change the comparison. Scrapy is a candidate for future capture. It is unnecessary for replaying frozen responses. This harness imports saved HTML and never fetches employer sites. No ProdCrawl or SB-CLASSIFIER code is bundled. The former is noncommercial and product-specific. The latter provides a useful future structural baseline, with different resource targets and reward accounting.

## Offline reproduction

Use Python 3.12 in an isolated environment with jevcrawl==0.2.0 and scikit-learn. For embeddings add torch and transformers. The recorded run used scikit-learn 1.10.0, torch 2.8.0+cpu, transformers 4.57.3 and frozen sentence-transformers/all-MiniLM-L6-v2 with model.safetensors SHA-256 53aa51172d142c89d9012cce15ae4d6cc0ca6895895114379cacb4fab128d9db. From this folder run

```sh
python -m unittest
python replay.py --out /tmp/gjw-controls
OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 python replay.py --mini "$MINILM_DIR" --out /tmp/gjw-embedding-controls
```

Use fresh output directories. Tests use a fake transport for the Jev API only. No synthetic Jev ranking metrics are reported. See [synthetic.json](synthetic.json) for generated-graph results. Each of 12 synthetic groups has a shuffled menu and shares one topology. These check execution and duplicate handling only. The direct learner can learn to follow identical vacancies and miss the route to additional listings. The combined model scores by the maximum of direct and hub scores. Treat single-class fallback counts separately.

## Import and run from private captures

Use a private working directory outside the checkout. Supply a JSON array of independent site objects. Minimal example schema with placeholder digest

```json
[{"group":"employer-family","root":"https://company.example/","hosts":["company.example","ats.example"],"known":[],"records":[
 {"url":"https://company.example/","file":"home.html","sha256":"replace-with-sha256","state":"ok","requests":1,"bytes":1250,"targets":[]}
]}]
```

Use one root per employer group in the pilot. Record exact permitted hosts and check the approved ATS tenant boundaries before import. Files are UTF-8 snapshots relative to the manifest. Keep the original capture, timestamps, approval evidence and independent annotation sheet privately. Each record may give a final URL after redirects. Count all network requests and bytes for that response. Classify reviewed complete responses as ok. Use partial, unresolved or failed for uncertain evidence. A failed record needs no file. Assign stable shared verified opportunity IDs across duplicates. Use known for IDs discovered before the experiment. No reference labels go to Jev.

```sh
python snapshots.py "$PRIVATE/manifest.json" > "$PRIVATE/graph.json"
python replay.py --graph "$PRIVATE/graph.json" --mini "$MINILM_DIR" --out "$PRIVATE/baselines"
```

Only after checking the graph is safe to share with the model provider and an API limit is approved, set TYPESAFE_API_KEY outside Git. Use a supported model revision and current input USD per million tokens. Set a provider-side limit too. The local estimate is not a binding billing cap.

```sh
python replay.py --graph "$PRIVATE/graph.json" --mini "$MINILM_DIR" --out "$PRIVATE/pilot" \
  --model "$JEV_REVISION" --price "$USD_PER_MILLION" --jev-usd "$APPROVED_ESTIMATE_LIMIT"
```

Jev receives URLs, page titles, anchors, nearby text and the shared goal. The same cache is reused across policies within this invocation. Stops on invalid responses. Report actual spend separately from uncached per-arm estimates. Keep the cache and private.jsonl out of Git.

## Repository agent prompt

Work from experiments/d1-guided-discovery on a new branch. Read AGENTS.md and the linked protocol. Leave production, existing collectors, C5 and all incoming benchmark results untouched. Run the offline tests first. Prepare a policy-independent development set of 12 distinct employer groups across at least three site patterns using approved captures or bounded permitted collection. Keep raw evidence out of Git. Validate scope, request counts, bytes, duplicate IDs, public-only model inputs, redaction of employer identifiers in learner text, and blinded labels. Inspect parser coverage including ATS handoffs, JavaScript shells and pagination. Use only observed and reviewed labels. Run baseline and embedding comparisons. Run the Jev arms only with explicitly configured credentials and an approved spend limit. Report missing arms without substituting scores. Compare J+R and E+R using paired per-employer yields, averaging seeds inside groups. Report J versus E, J+R versus J and whole-run exploration separately. Include capture costs, uncaptured branches, heuristic fallback counts, useful depth, observed labels, repeated opportunities and a matched-row sensitivity check. Return aggregate outputs and reproducible commands. Stop after the pilot for review.

## Pilot B tools (deeper capture without truncating any policy)

`replay.py` options added for pilot B, all defaulting to the pilot A behaviour (the synthetic controls still reproduce `synthetic.json` exactly):
`--missing stop|skip` (stop ends a run at an uncaptured page as before; skip charges one request, reveals nothing, labels the row unknown and continues), `--arms`, `--budgets`, `--seeds`, and `--jev-cache` (copy an existing decision cache in; the source is not modified). Every run log now carries its misses and the class balance of its training rows (`direct_pos/neg/unknown`, `hub_pos/neg/unknown`), and the summary sums them. Jev requests are logged one per line in `jev_calls.jsonl` with the revision that answered, token counts and the provider-reported cost; the log holds no page text, URLs or answers.

`closure.py` drives the capture so that no policy is cut short by the capture boundary. Each round rebuilds the graph (`annotate.py`, `build_manifest.py`, `snapshots.py`), replays every arm and both successors under both missing-page rules, collects with `misses.py` every page any of them selected that the graph lacks, and fetches those with `capture_more.py`. Rounds repeat until nothing new is selected or the per-employer request cap binds. Misses are fetched smallest budget and earliest step first, so a binding cap treats policies alike. `capture_more.py` keeps the capture rules of `capture.py` (robots.txt, GET and HTTPS only, manual redirects, employer and approved-tenant scope) at one request per 2 s per host, counts every request it sends (robots.txt included) against a per-employer cap that includes earlier captures, and may add reviewed employer-owned careers hosts linked from the employer's site. Links that capture never queues (login, save-job and similar actions, and asset files) are recorded as failed without a request, as robots-blocked pages already were. The capture adds no ranking of its own, but which pages exist now depends on what the policies selected: any page a policy visits is real, and pages no policy chose stay uncaptured.

```sh
TYPESAFE_API_KEY=... JEVCRAWL_BASE_URL=https://openrouter.ai/api python closure.py --captures "$PRIVATE" \
  --sets main="$PRIVATE/employers12.json",plus="$PRIVATE/employers13.json" --mini "$MINILM_DIR" --scope "$PRIVATE/scope.json" \
  --max-total 400 --jev-cache "$PRIVATE/jev-cache.sqlite" --model "$JEV_REVISION" --price "$USD_PER_MILLION" \
  --spend-key "$KEY_FILE" --spend-start "$USAGE_BEFORE" --spend-stop 0.8
```

The spend stop sums the provider-reported cost of this experiment's own Jev calls (every `jev_calls.jsonl` under
the captures folder); the key's shared usage counter is printed alongside but does not stop the run, because other
projects may use the same key. `--arms` restricts the replayed arms (for example `J,J+R,J-run` to close the graph
for a second Jev cache) and `--tag` keeps that closure's round folders apart. The request ledger counts the first
capture's page requests plus one robots.txt per host, and every later batch's exact transport count; an earlier
version counted robots.txt once per host over all batches and so undercounted by one request per host per batch.

`replay.py` also reports, for each held-out employer, the average precision with which its successor ranks that
employer's labelled link set (`rank_ap_direct`, `rank_ap_useful`): every link target reached breadth-first from the
root over the captured graph, once, with its first occurrence's features; uncaptured targets stay unlabelled. It is
defined only for employers whose link set holds both classes.

`compare_caches.py A.sqlite B.sqlite ...` compares Jev decision caches answer by answer on the questions they share
(identical, within 0.01 and 0.05, mean and maximum difference, Spearman), so Jev's own answer noise can be
separated from its effect on a crawl. It prints aggregates only.

`blind_sheet.py make` writes a private second-annotation sheet: a random sample of candidate opportunities (posting-like URLs, early-career link text, JSON-LD postings), shuffled across employers, one line of evidence each, with no rule verdicts, and a hidden key. `blind_sheet.py score` compares the second annotator's labels with the rule labels and reports counts, precision, recall and kappa only.
`--exclude <earlier key.json>` draws a fresh holdout disjoint from an earlier sample. Label rules v3 (`annotate.py`)
mask the employer's own name before location tests, take the early-career and technical evidence only from the
posting's title or URL slug, read a posting page's location from its declared JSON-LD location or the text just
after its title (where a multi-city list including a UK place counts), and accept an explicit UK right-to-work or
UK security-vetting requirement.

## Boundaries

This is a pilot harness. Incoming edges remain in the frozen graph. First observed edges represent shared destinations. A missing page ends the run as uncaptured. Requests bundled into one response are indivisible and an over-budget bundle stops the run before charging it. Review these stops before interpreting any results. The importer handles HTML only. Other response types need a reviewed graph adapter. Direct learner features include anchor, context, depth and position. Text can contain identifying terms and must be reviewed before a real split. No claim about live discovery quality, unseen-template transfer or statistical significance follows from the controls. Full study work still includes independent splits, fuller cost and provenance logs, confidence intervals, equal-row analysis and empirical budget selection.
