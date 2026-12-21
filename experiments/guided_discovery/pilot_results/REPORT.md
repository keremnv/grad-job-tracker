# D1 real pilot A · findings, limitations, reproducibility

20–21 December 2026. Aggregates only. No raw pages, URLs, page text, credentials or paid-call logs are in Git.
Employers appear as E01–E12 in the order of `pilot_employers.json`.

## Bottom line

**The pilot cannot answer whether Jev-guided exploration yields better training data.** Only 2 of 12 employers
(E08, E09) expose any verified, reachable UK early-career technical opening in the frozen graph: 11 openings in
total, 10 of them on one employer. The design's own sufficiency check fails, so every comparison below rests on
those two employers and none supports a significance claim. Per the protocol this report stops here and recommends
revising the task before scaling (see Next steps).

## What was run

| Item | Value |
| --- | --- |
| Branch / base | `experiments/d1-real-pilot` from `experiments/d1-guided-discovery` @ `4b46801` |
| Offline tests | 12 pass (10 original plus redaction and tenant-scope tests added here) |
| Synthetic controls | reproduce `synthetic.json` exactly (same digest, all 12 result rows) |
| Employers | 12 chosen from the repo's 44 verified employers by a rule fixed before any positive was seen: drop sites that blocked the first fetch (3) or were under 70% usable HTML (1); keep every ATS-handoff site (5), the ATS-hosted site (1), then own-site employers by usable-HTML share, ties alphabetical (6) |
| Patterns | ATS handoff 5 (Greenhouse, Ashby, SuccessFactors, iCIMS), ATS-hosted 1 (Avature), own-site 6 |
| Capture | 22 candidates screened at 80 pages, then the 12 recaptured at 150 pages (BFS, depth ≤ 4) plus up to 60 pages of any approved ATS tenant. 1,756 pages, 1,876 requests, 449 MB. Robots.txt honoured, 1 request/s/host |
| Graph | SHA-256 `37653bfa5e75dc11a8dfb22e191fb4f7c598c814579a5296a1173b5567f43d00`, manifest `92a7f6ba…` |
| Arms | R, H, E, E+R, J, J+R, J-run at 5/10/20 requests; seeds 41–43 for stochastic arms, 41 otherwise; byte cap 32 MB |
| Jev | `~typesafe/jev-latest` resolved to `typesafe/jev-1.16-20261216` via OpenRouter `/api/v1/systemone`. Pinned to the dated id. Price $0.021 per million input tokens (list $0.042, 50% discount applied). Measured: $1.4e-5 for 685 tokens |
| Jev spend | First run $0.0115 actual (local estimate $0.0144); reproducibility rerun $0.0155 (estimate $0.0142). Total with probes about $0.03. 4,808 cached decisions in the first run |

## Findings (all arms measured; nothing simulated or substituted)

Mean unique verified opportunities found by the collecting policy per employer, 12 employers.

| arm | @5 | @10 | @20 | employers with any @10 | direct-model fallbacks @10 | runs ending "uncaptured" @10 | mean requests @10 |
|---|---|---|---|---|---|---|---|
| R | 0.500 | 0.778 | 0.778 | 1 | 3/36 | 22/36 | 6.9 |
| H | 0.833 | 0.833 | 0.833 | 1 | 1/12 | 7/12 | 6.5 |
| E | 0.000 | 0.000 | 0.000 | 0 | 12/12 | 10/12 | 5.9 |
| E+R | 0.111 | 0.111 | 0.111 | 1 | 25/36 | 24/36 | 6.5 |
| J | 0.833 | 0.917 | 0.917 | 2 | 0/12 | 6/12 | 7.6 |
| J+R | 0.667 | 0.889 | 0.889 | 2 | 1/36 | 21/36 | 7.4 |
| J-run | 0.833 | 0.917 | 0.917 | 2 | 0/36 | 18/36 | 7.5 |

Paired by employer, seeds averaged within employer, at 10 requests (bootstrap over 12 employers; every interval
touches zero because only two employers differ):

| comparison | mean difference | wins / losses |
| --- | --- | --- |
| J+R − E+R (primary) | +0.78 | 2 / 0 |
| J − E | +0.92 | 2 / 0 |
| J+R − J (cost of 20% exploration) | −0.03 | 0 / 1 |
| J-run − J | 0.00 | 0 / 0 |
| J-run − R | +0.14 | 2 / 0 |
| J − H (Jev vs plain keyword rules) | +0.08 | 1 / 0 |

Where it comes from:

- **E09 (10 openings, all on one listing page two links from the root):** H, J, J+R and J-run reach all 10; R 9.3; E+R 1.3; E 0.
- **E08 (1 opening, depth 2):** only the three Jev arms find it (J 1.0, J-run 1.0, J+R 0.67). R, H, E and E+R all end at an uncaptured page after about 2 requests.
- **The other 10 employers:** zero for every arm. They have no reachable opening, so they say nothing.

Reading, with the caveats in mind: at 10 and 20 requests the Jev arms found at least as much as every other arm
(at 5 requests J+R trailed H, 0.667 vs 0.833), and the embedding arm E did worst, never reaching the listing page within budget. But Jev was not clearly better than the plain
keyword heuristic H (+0.08, one employer), and J+R cost little against J.

**Training-data quality (H2), feasibility only.** Jev-collected data contained both classes (direct-model fallbacks at
10 requests: J 0/12, J-run 0/36, J+R 1/36), while E gave a single-class set in 12/12 and E+R in 25/36. Direct rows at
10 requests, positive/negative: J 9/65, J+R 23/189, J-run 27/192, H 5/60, R 6/192, E+R 4/182, E 0/56. Those arms with a
single class used the H rule as the fallback, so "successor" scores for E, E+R and most R/H runs are the keyword
heuristic, not trained models. The learned successors did **not** beat it: J 0.750, J+R 0.778, J-run 0.750 against
0.833 for the fallback. There is no evidence here that Jev-guided data trains a better ranker. Hub labels were observable
for about one row in five (J@10: 16 of 76 rows).

## Limitations

1. **Underpowered, as above.** 11 openings, 2 employers, 10 openings under one employer. Intervals over employers carry almost no information.
2. **Single annotator.** Labels are rule-based (UK location, early-career wording and a technical family, each from the posting's own title, URL slug or detail text), then checked by me by hand for every positive (two false positives removed). Negatives and unknowns were not audited, recall is unmeasured, and there is no independent annotation sheet as the protocol asks. Missing location counts as ambiguous, never positive.
3. **Selection and season.** Employers come from the repo's verified list by a capture-quality rule. Capture was one day in December, when many graduate schemes are closed. A screening of 19 further verified employers (plus 6 re-screens at a smaller cap) found one more employer with positives (2 openings), not used here.
4. **Most listings are behind JavaScript or robots.** The HTML importer marks JS shells unresolved. A reviewed adapter for public Greenhouse/Ashby/Workable/Lever board JSON was written and run (`adapt_boards.py`). It applied to one linked board (E01, 58 rows, no in-scope positives), so it is **not** part of the frozen graph. Arm's iCIMS board and JLR's SuccessFactors board were blocked by robots.txt and are failed pages. Robots-blocked pages are charged one request each although none was sent.
5. **Bounded capture.** Median share of link targets captured is 32%. Runs end when a policy selects an uncaptured page, which penalises arms that wander. This confound is large (see the "uncaptured" column) and favours arms that stay near the root.
6. **Jev is not deterministic across fresh invocations.** A rerun with a fresh cache against the identical graph and pinned model changed which pages were chosen (first four selections differ for 5 of 12 employers at J@10). Headline yields moved little: J and J-run identical, J+R@10 0.889 vs 0.861; row counts differed by up to 11. Single-run Jev figures should be read as ±0.03 on yield. The `jev-latest` alias moves, so reproduction needs the dated revision.
7. **Models and data shared.** Jev received public employer page URLs, titles, anchors and nearby text. No private or personal data was sent.
8. **Redaction covers only the learner and the H rule.** E (MiniLM) and Jev both score unredacted anchor and context text (README behaviour). E's poor result may reflect anchor-plus-context embedding on thin link text, not the idea of embedding guidance, and was not investigated further.
9. **No claim** about live discovery quality, transfer to unseen templates, or significance.

## Reproducibility

```sh
python3.12 -m venv venv && venv/bin/pip install jevcrawl==0.2.0 scikit-learn==1.10.0 torch==2.8.0 transformers==4.57.3 \
    --extra-index-url https://download.pytorch.org/whl/cpu          # numpy 2.5.5, httpx 0.29.0
# MiniLM: sentence-transformers/all-MiniLM-L6-v2, model.safetensors sha256 53aa51172d14...d9db (verified)
cd experiments/guided_discovery && python -m unittest
python capture.py --employers pilot_candidates.json --out $PRIVATE --max-pages 80 --max-depth 3 --ats-pages 0   # screening
python capture.py --employers pilot_employers.json  --out $PRIVATE --max-pages 150 --max-depth 4 --ats-pages 60
echo '{"drop":[...two reviewed false positives...]}' > $PRIVATE/overrides.json
python annotate.py --captures $PRIVATE --overrides $PRIVATE/overrides.json
python build_manifest.py --captures $PRIVATE --employers pilot_employers.json --out $PRIVATE/manifest.json
python snapshots.py $PRIVATE/manifest.json > $PRIVATE/graph.json && python validate_graph.py $PRIVATE/graph.json
TYPESAFE_API_KEY=<openrouter key> JEVCRAWL_BASE_URL=https://openrouter.ai/api OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 \
python replay.py --graph $PRIVATE/graph.json --mini $MINILM_DIR --out $OUT --model typesafe/jev-1.16-20261216 --price 0.021 --jev-usd 2.0
python analyze.py --run $OUT --graph $PRIVATE/graph.json --out $OUT/analysis.json
```

Re-running capture will not reproduce the same pages (live sites change). Reproduction of the analysis needs the private
graph; its digest is above. Raw captures (about 500 MB), `private.jsonl` traces, `decisions.sqlite` and the review sheet
stay on the machine that ran this, outside Git. The two reviewed false positives dropped were a project-management
apprenticeship and a languages-based customer-support internship, both at E08.

Harness changes (with tests): `signals.py` reads `JEVCRAWL_BASE_URL` (the code defaulted to `api.typesafe.ai`, which an
OpenRouter key cannot use); `replay.py` redacts employer terms in learner text; `snapshots.py` enforces approved
ATS tenant path prefixes. Results files: `pilot_a/analysis.json`, `analysis_rerun.json`, `summary*.json`,
`graph_validation.json`.

## Next steps (before any full paid comparison)

1. Widen the candidate pool to employers with active, HTML-readable early-career listings, or extend the adapter to cover board roots reached through links, then re-run the sufficiency check. The pool of 47 verified employers is too thin in December.
2. Add an independent annotator and audit negatives, so recall can be reported.
3. Capture deeper, or score uncaptured stops separately, so "uncaptured" does not dominate arm differences.
4. Log class balance and rows inside `replay.py` instead of deriving them afterwards.
5. Pin and record the Jev revision per request in the logs.
