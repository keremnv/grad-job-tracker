# D1 pilot B · deeper capture, independent-sample label check, Jev replicates

21 December 2026. Same rules as pilot A: aggregates only; no raw pages, URLs, page text, credentials or call logs in
Git. Employers keep pilot A's ids E01–E12 (order of `pilot_employers.json`); E13 is the one supplementary employer
with positives found in pilot A's screening, used only in the `plus` sensitivity set. Result files are in `pilot_b/`.

## Bottom line

- **Deeper capture fixed most of pilot A's insufficiency, but not all of it.** The main set (the same 12 employers) now
  has 25 verified UK early-career software/data/AI openings at 4 employers (pilot A: 11 at 2). With the closure
  capture, almost no run meets an uncaptured page at 10 requests (2 of 36 E+R runs; 0 for every other arm), so the
  `stop` and `skip` rules give identical results and pilot A's "uncaptured" confound is gone.
- **Primary comparison (J+R − E+R, 10 requests, paired by employer): Jev-guided exploration collected more, at every
  informative employer, under all three independent Jev caches.** Mean difference +0.69 / +0.61 / +0.67 openings per
  employer (caches A, B, C); 4/0, 3/0 and 4/0 employers won/lost. With 4 informative employers the smallest attainable
  exact sign-flip p is 0.125, which A and C reach; B is 0.25. Adding the supplementary employer (13 employers, 5
  informative) gives 5/0, 4/0 and 5/0, p = 0.0625 / 0.125 / 0.0625. With 10 seeds instead of 3: +0.50, 4/0.
  **Consistent direction, not significant: an exact two-sided p < 0.05 needs at least 6 informative employers that all agree
  (5 of 5 gives 0.0625), and this pilot has 4 (5 with the supplement).**
- **Jev versus the plain keyword rule H is not robust.** J − H at 10 requests: +0.25 / +0.25 / 0.00 (C loses at one
  employer). At 20 requests J leads H at 3 of 4 employers (+0.58, p = 0.25, cache A).
- **Training-data quality (H2): one employer of evidence.** Successors trained on Jev-collected data find 9 of the 10
  openings at E09; successors trained on H or E data find 0 and on E+R 3.3. That is the whole of the difference
  (J+R − E+R successor +0.47, 1/0). The R successor's 10 at E09 is the keyword fallback (R's other-employer data has no
  positives), not learning. Ranking AP on held-out link sets shows no consistent winner (J+R − E+R +0.03, 2/2).
- **Jev is noisy on identical input.** Across caches, only 62% of shared questions got the identical answer (84% within
  0.01, 96.5% within 0.05; Spearman 0.97; worst 0.51). The same held in pilot A's two caches (65%). Because 75% of
  answers (pilot A cache) lie in 0.00–0.05, this noise reorders links, so fresh Jev runs follow different paths:
  closing the graph for caches B and C took 56 and 26 more pages at employers under the cap (pages chosen by the
  Jev arms or by successors trained on their data).

## What changed from pilot A

| Item | Pilot A | Pilot B |
| --- | --- | --- |
| Capture | BFS 150 pages, depth ≤ 4, 1 request/s/host | Pilot A pages plus **closure capture**: every page any arm or successor selected that the graph lacked was fetched, round after round, until nothing new was selected or the employer reached its cap. Includes the selections of three independent Jev caches (A, B, C). 1 request per 2 s per host, robots.txt honoured, GET/HTTPS only |
| Requests | 1,876 (12 employers) | 1,801 more (13 employers; ledger in `capture_summary.json`) |
| Cap | – | 400 requests per employer including pilot A. **Exceeded by 1, 1 and 2 requests** at E07, E01 and E10 (robots.txt re-fetches the ledger missed; fixed, see Limitations) |
| Missing pages | run stops at an uncaptured page | `stop` (as pilot A) and `skip` (charge one request, reveal nothing, continue) both reported |
| Labels | rules v1/v2, every positive checked by hand | rules v3, checked against two blind samples (below) and every positive checked by hand |
| Jev | one cache, plus one rerun | three caches (A, B, C) on the same frozen graph; per-call model and provider-reported cost logged |
| Metrics added | – | class balance per run, per-call Jev log (metadata only), misses per run, uncaptured stops, exact sign-flip test over employers, successor ranking AP on each held-out employer's labelled link set |

## Labels

The pilot A rules missed postings for three reasons found by inspecting captures before any pilot B arm result was
read: Cambridge Consultants embeds Greenhouse postings as `?gh_jid=` pages (not recognised as postings), Lloyds posts
graduate roles on a separate talent domain, and both CC and Lloyds sit deeper than 150 pages. Rules v2 fixed
recognition; rules v3 fixed the location and family tests after a blind check:

1. **Blind sample 1** (240 items, stratified: 200 with early-career wording, 40 without; seed 2112). Each item shows
   only the page's own evidence, no rule verdict; labels were recorded before the key was read.
   Rules v2 against it: precision 0.615, recall 0.571, κ 0.568. Causes: the employer's own name ("Cambridge …")
   satisfied the UK test; "London/New York" failed it; banner text made electronics/RF roles look technical;
   UK right-to-work and UK security-vetting requirements were ignored as location evidence.
2. **Rules v3** mask employer names before location tests, take the family only from the posting's title or URL slug,
   read the location from the declared JSON-LD location or the text just after the title, and accept explicit UK
   right-to-work/vetting requirements.
3. **Holdout** (140 fresh items, seed 777, disjoint from sample 1), labelled blind before scoring: v3 as first written
   scored precision 0.857, recall 1.000, κ 0.919 (one false positive: a Hong Kong internship whose location window
   reached the employer's "London, New York" boilerplate). Two fixes followed (shorter window; "New York" no longer
   matches the UK town York, found while reviewing all positives). Final v3 agrees with both samples exactly, but
   both samples informed the rules, so the honest out-of-sample figure is the holdout's 0.857 / 1.000 / 0.919.
4. **Every positive was checked by hand**: 29 unique openings, all UK early-career software, data or AI roles
   (E02 7, E08 1, E09 10, E11 7, E13 4). Labels were frozen (file hashes recorded privately) before any pilot B arm
   result was examined; pages captured later were labelled by the same frozen rules.

Caveat: the second annotator is the same LLM agent that wrote the rules, so the two are not independent; a human
annotation of the two sheets (kept privately) would be the real check.

## Results (main set, `stop`, cache A; `pilot_b/analysis_main-stop-A.json`)

Mean unique verified openings found per employer, 12 employers (4 informative: E02 7, E08 1, E09 10, E11 7).

| arm | @5 | @10 | @20 | employers with any @10 | successor (combined) @10 | successor fallbacks @10 | rank AP @10 (4 employers) |
|---|---|---|---|---|---|---|---|
| R | 0.500 | 0.778 | 0.889 | 1 | 0.833 | 3/36 | 0.083 |
| H | 0.917 | 1.333 | 1.500 | 3 | 0.000 | 0/12 | 0.114 |
| E | 0.000 | 0.917 | 1.667 | 2 | 0.000 | 0/12 | 0.072 |
| E+R | 0.139 | 0.556 | 1.222 | 2 | 0.278 | 1/36 | 0.084 |
| J | 0.833 | 1.583 | 2.083 | 4 | 0.750 | 0/12 | 0.130 |
| J+R | 0.694 | 1.250 | 2.028 | 4 | 0.750 | 0/36 | 0.110 |
| J-run | 0.833 | 1.583 | 2.083 | 4 | 0.750 | 0/36 | 0.130 |

Per employer at 10 requests (cache A; stochastic arms averaged over seeds 41–43):

| employer (openings) | R | H | E | E+R | J | J+R | J-run |
|---|---|---|---|---|---|---|---|
| E02 (7) | 0 | 2 | 1 | 1 | 4 | 2.67 | 4 |
| E08 (1) | 0 | 0 | 0 | 0 | 1 | 1 | 1 |
| E09 (10) | 9.33 | 10 | 10 | 5.67 | 10 | 10 | 10 |
| E11 (7) | 0 | 4 | 0 | 0 | 4 | 1.33 | 4 |

Paired by employer at 10 requests (bootstrap 95% CI over 12 employers; exact sign-flip p over employers that differ):

| comparison | cache A | cache B | cache C |
| --- | --- | --- | --- |
| J+R − E+R collected (primary) | +0.694, 4/0, p 0.125, CI [+0.11, +1.50] | +0.611, 3/0, p 0.25 | +0.667, 4/0, p 0.125 |
| J+R − E+R successor (H2) | +0.472, 1/0 | +0.472, 1/0 | +0.472, 1/0 |
| J − E collected | +0.667, 3/0, p 0.25 | +0.667, 3/0 | +0.417, 3/0 |
| J+R − E+R collected @20 | +0.806, 4/0, p 0.125 | +0.778, 4/0 | +0.778, 4/0 |
| J − H collected | +0.250, 2/0, p 0.5 | +0.250, 2/0 | 0.000, 2/1 |
| J+R − J collected (cost of 20% exploration) | −0.333, 0/2 | −0.417, 0/2 | −0.111, 0/2 |
| J-run − J collected | 0.000 | 0.000 | 0.000 |

Sensitivity (files in `pilot_b/`):

| variant | primary J+R − E+R @10 |
| --- | --- |
| `skip` instead of `stop` (main, A) | identical to `stop` (+0.694, 4/0) |
| plus set, 13 employers, 5 informative (A / B / C) | +0.667 5/0 p 0.0625 · +0.590 4/0 p 0.125 · +0.641 5/0 p 0.0625 |
| seeds 41–50 for R, E+R, J+R (main, `stop`, A) | +0.500, 4/0, p 0.125, CI [+0.10, +0.97]; seeds 44–50 were not closure-captured, so 10/120 J+R and 10/120 E+R runs end uncaptured |

Reading: Jev guidance plus exploration beat embedding guidance plus exploration wherever there was anything to find,
in every replicate; Jev without exploration (J) did better still, and the gap to the keyword heuristic H is small and
unstable. E (MiniLM) improves with budget (0 → 0.92 → 1.67), so its pilot A failure was partly the capture boundary.

## Costs

| item | amount |
| --- | --- |
| Jev requests, pilot B | 742, all answered by `typesafe/jev-1.16-20261216`; 2.93 M input tokens; provider-reported **$0.062** |
| Jev, pilot A (for reference) | about $0.03 |
| Capture requests, pilot B | 1,801 (exact transport count, robots.txt included), 13 employers |
| Other paid services | none |

## Limitations

1. **Still underpowered.** 4 informative employers (5 with the supplement); E09 alone holds 10 of 25 openings and
   is saturated by most arms. No comparison is significant, and none can be with 4 employers.
2. **Labels.** The second annotator is the same LLM agent that wrote the rules; both blind samples informed the final
   rules (honest estimate: holdout precision 0.857, recall 1.0, κ 0.92 for v3 as first written). Recall over pages
   outside the sampled candidate pool is unmeasured. 56 Cambridge Consultants and 105 Arm references stay ambiguous
   (no location stated, or only non-UK locations), never positive.
3. **The graph now depends on the policies.** Closure captures what any arm, successor or Jev cache selected, so the
   page set is not policy-neutral: pages no policy chose stay uncaptured, and every arm was given the union. Ranking AP
   is computed only over captured link targets.
4. **Request caps bound three employers** (E01, E07, E10). All three have no positives, so the bound affects only
   their training rows and successor misses. **The approved 400-request cap was exceeded** at those three by 1, 1
   and 2 requests: the ledger counted robots.txt once per host over all batches while each batch re-fetched it. The
   ledger now uses each batch's exact transport count; no further requests were sent to those employers after the
   fix, and every other employer is at or below 391. The graph's `requests` field (charged by replay, including
   robots-blocked pages that sent nothing) is not the network count.
5. **Jev noise.** Single-cache Jev figures vary by up to 0.25 openings per employer at 10 requests (J: 1.58, 1.58,
   1.33). The primary comparison's direction held in all three caches; its size varied 0.59–0.69.
6. **Successors are weak.** Only E09 discriminates successors; elsewhere every successor finds 0 at 10 requests. The
   R successor's apparent strength is the keyword fallback. H2 remains open.
7. **Season and selection** as pilot A: one December capture, employers from the repo's verified list, 41 of the 44
   curated employers screened; the curated pool is exhausted. Board feeds (Greenhouse, Ashby, SmartRecruiters) added
   no in-scope positives where robots permitted a probe, so no adapter was added to the graph.
8. **Models and data shared.** Jev received public employer page URLs, titles, anchors and nearby text. No private or
   personal data was sent.

## Reproducibility

Graph digests: main `f439ca9198681ad1c1dbab1cef00ea0584af916b38f94aae460ff9d36bbfd474` (12 employers, 3,552 pages),
plus `914dfe11b9d4580b9d65080c801478f704f55cd9ac11458feedbb7e6c703fb19` (13 employers, 3,626 pages). Offline tests: 18
pass. Synthetic controls reproduce `synthetic.json` exactly (digest and all 12 rows). Environment as pilot A.

```sh
# rounds of closure with cache A (all arms), then the same for fresh caches B and C (Jev arms only)
python closure.py --captures $PRIVATE --sets main=$PRIVATE/employers12.json,plus=$PRIVATE/employers13.json \
    --mini $MINILM_DIR --scope $PRIVATE/scope.json --max-total 400 --jev-cache $PRIVATE/jev-cache-A.sqlite \
    --model typesafe/jev-1.16-20261216 --price 0.021 --spend-stop 0.8
python closure.py ... --jev-cache $PRIVATE/jev-cache-B.sqlite --arms J,J+R,J-run --tag b --rounds 2 --start 1
python closure.py ... --jev-cache $PRIVATE/jev-cache-C.sqlite --arms J,J+R,J-run --tag c --rounds 2 --start 1
python closure.py ... --jev-cache $PRIVATE/jev-cache-A.sqlite --tag a --rounds 2 --start 1   # nothing left to capture
# final runs on the frozen graph, for set in main plus, missing in stop skip, cache in A B C
python replay.py --graph $PRIVATE/graph_$set.json --mini $MINILM_DIR --out $OUT/$set-$missing-$cache --missing $missing \
    --arms R,H,E,E+R,J,J+R,J-run --model typesafe/jev-1.16-20261216 --price 0.021 --jev-usd 0.3 \
    --jev-cache $PRIVATE/jev-cache-$cache.sqlite        # B and C: --arms J,J+R,J-run, merged with A's other arms
python analyze.py --run $OUT/$set-$missing-$cache --graph $PRIVATE/graph_$set.json --out .../analysis.json
python compare_caches.py jev-cache-A.sqlite jev-cache-B.sqlite jev-cache-C.sqlite
python blind_sheet.py make --captures $PRIVATE --employers employers13.json --out $SHEET1                    # seed 2112
python blind_sheet.py make ... --out $SHEET2 --exclude $SHEET1/key.json --early 120 --negatives 20 --seed 777
python blind_sheet.py score --captures $PRIVATE --employers employers13.json --out $SHEET --report agreement.json
```

Raw captures, traces, decision caches, call logs, the two annotation sheets and keys, the label change log and the
frozen-label hashes stay private on the machine that ran this. `pilot_b/` holds aggregates only: per-run analyses
and summaries (`{set}-{missing}-{cache}`, B and C merged with cache A's non-Jev arms), graph validation,
`capture_summary.json`, `label_agreement.json`, `cache_agreement.json` (A, B, C) and `cache_agreement_pilot_a.json`.

## Next steps

1. **More informative employers is the only route to a significance claim.** At least 6 that all agree are needed
   for an exact p < 0.05; a January–February capture, when more UK graduate schemes are open, or a wider pool beyond
   the 44 curated employers.
2. **A human pass over the two blind sheets** (380 items) to give an annotator independent of the rule author.
3. **Report Jev as a distribution**: at least three caches per comparison, since single-cache yields move by up to 0.25.
4. **A better H2 test**: more employers where successors can discriminate, or a ranking metric over a larger,
   policy-independent labelled link set.

---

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
