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

## Boundaries

This is a pilot harness. Incoming edges remain in the frozen graph. First observed edges represent shared destinations. A missing page ends the run as uncaptured. Requests bundled into one response are indivisible and an over-budget bundle stops the run before charging it. Review these stops before interpreting any results. The importer handles HTML only. Other response types need a reviewed graph adapter. Direct learner features include anchor, context, depth and position. Text can contain identifying terms and must be reviewed before a real split. No claim about live discovery quality, unseen-template transfer or statistical significance follows from the controls. Full study work still includes independent splits, fuller cost and provenance logs, confidence intervals, equal-row analysis and empirical budget selection.
