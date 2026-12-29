# D1 experiment draft · Does Jev improve the data a crawler learns from?

20 December 2026 · E1 research and pilot protocol. No run or deployment authorised by this document.

## Claim and scope

Given the same employers and acquisition budget, does Jev-guided exploration produce observations that train a better independent link ranker than conventional exploration? Evaluate with Jev disabled on unseen employer groups. Separately measure whether Jev helps during collection.

Start at a verified employer homepage. Discover UK early-career technical listings and the sources that expose them. Preserve intermediate pages, including empty careers hubs. Do not let a ranking decision activate a source. Keep the existing board scheduler and production collections unchanged. The board-level simulation in experiments/discovery_scheduling_eval.py cannot answer this link-level question.

## Pilot before the full comparison

1. Select 12 development employers spanning at least three website or ATS patterns. Include a verified cross-domain handoff, a portal reached only through an intermediate page, duplicate routes, an empty board and a failed fetch. Synthetic controls may supplement missing cases. Keep the pilot outside the final test.
2. Build one policy-independent frozen graph from permitted public snapshots or bounded captures. Use the same rendering, sitemap access, canonicalisation, redirects and approved host transitions for every arm. Record edges beyond capture limits as unknown. Keep funded capture and simulated policy costs separate.
3. Replay from the root. Only visited pages reveal outgoing edges. Never pass a hidden page, graph-wide relevance, future observation or reference label to a policy. Count redirects, retries, pagination and ATS calls. A board endpoint returning many roles incurs its actual request and byte costs. Cap requests and bytes identically per employer. Test 5, 10 and 20 request prefixes with 10 provisional as primary. Freeze byte caps from pilot measurements before evaluation.
4. Check for sufficient positive outcomes, action diversity, truncation, duplicates, blocked sites and agreement on disputed labels. If most sites expose one obvious careers link or no reachable listings, revise the task before scaling. Use pilot variance and a predeclared useful effect size to size the employer-level comparison.

## Collection policies

| Arm | Selection |
| --- | --- |
| R | Uniform among currently eligible frontier links, not uniform over pages |
| H | Fixed recruitment rules over anchor, URL and nearby context |
| E | Frozen embedding similarity to a shared recruitment objective |
| J | Jev target and hub scores with a fixed queue rule |
| J+R | J with an independent 20% chance of uniform exploration at each decision |
| E+R | Same mixture as J+R, using E as the greedy policy |
| J-run | Pilot diagnostic. Draw a whole R crawl with probability 0.2, otherwise a whole J crawl |

Use deterministic tie breaks and seeded sampling. Record the available candidate set, selected edge, reason, selection probability conditional on the observed frontier, seed, model revision, time and cost. No model-generated URLs. Separate policy diagnostics from learner inputs. Cache decisions by complete input and revision. Report uncached inference costs. If an arm is unavailable, leave it unmeasured. Never substitute mock scores for measured Jev results.

## E1 · Observations and rewards

### Separate the questions

- H1 measures verified unique opportunities found by the collecting policies themselves. This is budgeted active search. Report paired J versus E and J+R versus E+R.
- H2 measures the quality of the datasets those policies acquire. Train the same independent learner separately on each dataset and score its own trajectories on new employer groups with Jev disconnected. Fixed Jev selection is guided collection. There is no iterative active learning or imitation in this first pass.
- H2 is primary. Freeze the target rubric before collection. Define UK location, early-career status and technical family from explicit listing evidence, with examples and exclusions. Record ambiguous cases for separate adjudication. No personal suitability decisions. Use the same blinded reference labels across arms. The scorer may access these labels, the learner sees only labels justified by its observed evidence.

### Record four related objects

| Object | Required fields |
| --- | --- |
| Decision | Run, employer group, step, policy revision, seed, remaining requests and bytes, observed frontier snapshot, selected edge, tie break and conditional probability |
| Candidate edge | Source snapshot, DOM locator, anchor, nearby text, destination key, eligibility, exclusion reason, depth and decision-time features |
| Fetch observation | Request and redirect chain, response or failure, snapshot digest, scope, time, bytes, pagination and completeness |
| Outcome | Evidence locators, adjudication revision, confirmed opportunity keys, unknown reasons, first discovery step, supporting route and label visibility time |

Deduplicate scheduled requests by canonical destination within a run. Retain every observed incoming edge. Choose a representative edge by first observation then stable DOM order before scoring. Compute probabilities over eligible destinations. Never multiply training rows or rewards merely because a navigation link recurs. Separate diagnostic model traces from inputs to the learner. Allow-list fields in the training export.

### Reward and supervision are separate

At each step credit the number of newly verified opportunity keys relative to the common initial known set and keys already found in this run. A listing must be supported by evidence visible to the arm. Reference identities may collapse duplicates for scoring without exposing hidden URLs as features. Retain an account of all supporting pages. Track verified new sources separately so a useful empty board is visible. Use one frozen employer/site snapshot per paired trial.

| Observation | Direct label | Hub label within two further hops | New opportunity reward |
| --- | --- | --- | --- |
| First verified listing X with no outgoing links | 1 | 0 | 1 |
| Another complete page for X with no outgoing links | 1 | 0 | 0 |
| Complete careers page with no listings, observed path to X | 0 | 1 | 0 on the careers page |
| Complete empty page with an unvisited eligible child | 0 | unknown | 0 |
| Failed fetch, or truncated without a confirmed target | unknown | unknown | 0 realised, uncertainty retained |
| Entire eligible neighbourhood checked, no evidence of a target | 0 | 0 | 0 |

Direct means evidence on the fetched destination itself. A verified positive survives partial coverage, but incomplete absence cannot support a negative. A hub positive requires a witnessed path of one or two more edges to a supported target, even when that target was discovered elsewhere. A hub negative requires complete observation of that eligible horizon. Keep a separate first-discovery route for delayed credit. Never add hub credit to unique yield. Derive labels from the arm's prefix at the training cutoff, never from the remainder of a capture or a larger budget.

### Exploration and missing evidence

With n eligible destinations and a deterministic greedy winner, a step mixture gives the winner probability 0.8 + 0.2/n and every other destination 0.2/n. Record the marginal probability of the chosen destination including both ways to select the winner. For J-run, record the run-level draw separately from the conditional per-step policy. Use multiple paired seeds and average within employer before computing uncertainty.

Example check. With two moves remaining, a frontier of three distractors and a fourth-ranked hub leads through that hub to a last-ranked child. After selecting the hub the three distractors remain, so four choices are again available. J misses the child. J+R reaches it with probability 0.05 squared, or 0.25%. R reaches it with probability 6.25%. J-run reaches it with probability 1.25%. These are exact toy probabilities, not estimates of actual crawl performance. J-run can be simulated by drawing whole runs from cached R and J trajectories before training. Test whether it improves path coverage at comparable cost.

Random frontier selection does not sample pages uniformly. A page behind an unseen parent has no chance of selection at that step. Hard filters may exclude entire routes. Track distinct structural paths, depth, positive and negative counts, censoring reasons, duplicate fraction and employer concentration. Audit known missed paths against the capture. Do not infer a page inclusion probability from a single action probability. Prefer direct held-out replay to inverse propensity weighting in this pilot.

## Independent learning

For each collection arm train the same local model separately, initially logistic regression on word and character TF-IDF plus link depth and DOM position. Fit preprocessing only on training data. Remove employer identifiers, exact host names and listing IDs. Reserve LightGBM, nearest-neighbour retrieval and structural bandits for a second round.

Use only evidence recovered by the arm. A direct positive means the successfully fetched destination exposed a verified in-scope listing. A reviewed page without a direct target can be a direct negative and still be a useful hub. A separate experimental hub label credits a verified discovery within two further observed hops. Incomplete branches without a witnessed positive are unknown for that label. Unvisited, truncated, failed and unresolved cases never become negative by default. Collapse repeated discoveries within each employer and report direct and hub variants separately.

Never train on Jev scores, explanations, rankings, selection flags or imputed labels. Verify that the learner runs from observed public evidence with the policy logs and API credentials removed. Record class balance and effective training rows. If an arm yields one class, report that failure and use the same H rule as fallback for operational comparisons, and distinguish these runs from trained models. Also compare equal labelled-row budgets to distinguish data volume from composition.

For the 12-employer pilot use leave-one-employer-group-out predictions as a feasibility check only. The pilot never enters final test data. Rank by the direct model score, breaking ties in stable first-seen order. For the secondary hub variant use the maximum of the direct and hub scores as a ranking heuristic, without interpreting it as a calibrated probability. If hub supervision is single-class, revert to direct only and report the fallback. Pair training seed and budget across policies. Keep the root as common context outside the link training rows and charge it to each run.

## Locked evaluation

Split by employer group before training. Keep duplicate sites, subsidiaries and shared board identities together. Report a separate unseen-template slice when feasible. Freeze hyperparameters, objective, baseline choice and budgets on development data. All learned policies see identical held-out roots and budgets, with no Jev calls or stored Jev features. Run live Jev scoring as a separate reference arm only.

Primary outcome is the paired difference in mean unique verified in-scope opportunities found per held-out employer at 10 requests, comparing J+R-trained against E+R-trained to hold exploration fixed. Separately compare the best Jev and non-Jev arms selected only on development data. Report J versus E and J+R versus J to isolate semantic guidance and exploration. Report paired employer bootstrap intervals. Evaluate other prefixes, employers with any discovery, verified boards, time to first discovery, bytes, inference cost, failed fetches and unknown-edge rates. Report recall only for a separately reviewed reference set. Track duplicates using verified requisition IDs or reviewed equivalence groups independent of the ongoing blocking experiment.

If Jev wins during collection only, assess its value as an occasional discovery aid. If its learned policy wins on held-out employers, compare incremental acquisition cost with saved future inference. If confidence intervals cover practically important gains and losses, record uncertainty. Do not infer total web coverage from a bounded graph.

## Pilot checks and research basis

Run the primary test first with direct labels. Treat hub learning as a separate arm and report how often hub labels are actually observable. Include controls for duplicate positives with zero new yield, unknown truncated outcomes, a path discovered after the cutoff, and the probability calculation above. Confirm that replay of a learned policy can reach a different frontier from the collector. Log the fraction of decisions with only one eligible choice. If observed coverage is too low for a meaningful comparison, report why before expanding the experiment.

- [Jiang et al., Efficient Nonmyopic Active Search](https://proceedings.mlr.press/v70/jiang17d.html) motivates the distinction between finding positives and training a learner.
- [Lowell et al., Practical Obstacles to Deploying Active Learning](https://arxiv.org/abs/1807.04801) motivates explicit successor evaluation.
- [Lakkaraju et al., The Selective Labels Problem](https://pubmed.ncbi.nlm.nih.gov/29780658/) motivates retaining unknown outcomes.
- [Sachdeva et al., Off-policy Bandits with Deficient Support](https://arxiv.org/abs/2006.09438) motivates support diagnostics.
- [Farquhar et al., On Statistical Bias in Active Learning](https://arxiv.org/abs/2101.11665) motivates measuring the effect of biased collection before trying to correct it.
- [Ross et al., sequential prediction](https://proceedings.mlr.press/v15/ross11a.html) motivates evaluating a crawler on the states it actually visits.
- [Gauquier et al., multi-hop implementation](https://github.com/AntoineGauquier/efficient_crawler_for_scalable_web_data_acquisition/blob/main/code/local_crawlers/crawlers/auer/auer.py) supplies a comparison for deferred credit.

## Repository agent handoff

Work in an isolated experiment directory and branch. Respect AGENTS.md. Start with the offline fixture, graph reader, budget ledger and leakage tests. Demonstrate deterministic replay, an external ATS transition, a delayed discovery, duplicate suppression, a genuinely negative page and an unknown failed fetch. Test that changing hidden labels cannot change earlier decisions. Then run the development pilot with permitted inputs and configured budgets. Keep private snapshots, credentials and paid API outputs outside Git. Report the manifest, commands, machine-readable results, costs and outstanding blockers. Keep simulated controls and real measurements separate. Leave production, other experiment branches and the incoming results untouched. Stop after the pilot for review before a full paid comparison.
