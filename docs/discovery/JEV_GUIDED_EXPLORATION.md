# D1 experiment draft · Does Jev improve the data a crawler learns from?

20 December 2026 · Design for discussion. No run or deployment authorised by this document.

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
| R | Uniform exploration among eligible frontier links |
| H | Fixed recruitment rules over anchor, URL and nearby context |
| E | Frozen embedding similarity to a shared recruitment objective |
| J | Jev target and hub scores with a fixed queue rule |
| J+R | Same as J with one in five choices reserved for uniform exploration |

Use deterministic tie breaks and seeded sampling. Record the available candidate set, selected edge, reason, selection probability conditional on the observed frontier, seed, model revision, time and cost. No model-generated URLs. Separate policy diagnostics from learner inputs. Cache decisions by complete input and revision. Report uncached inference costs. If an arm is unavailable, leave it unmeasured. Never substitute mock scores for measured Jev results.

## Independent learning

For each collection arm train the same local model separately, initially logistic regression on word and character TF-IDF plus link depth and DOM position. Fit preprocessing only on training data. Remove employer identifiers, exact host names and listing IDs. Reserve LightGBM, nearest-neighbour retrieval and structural bandits for a second round.

Use only evidence recovered by the arm. A direct positive means the successfully fetched destination exposed a verified in-scope listing. A reviewed page without a direct target can be a direct negative and still be a useful hub. A separate experimental hub label credits a verified discovery within two further observed hops. Incomplete branches are unknown for that label. Unvisited, truncated, failed and unresolved cases never become negative by default. Collapse repeated discoveries within each employer and report direct and hub variants separately.

Never train on Jev scores, explanations, rankings, selection flags or imputed labels. Verify that the learner runs from observed public evidence with the policy logs and API credentials removed. Record class balance and effective training rows. If an arm yields one class, report that failure and use a predeclared fallback for operational comparisons. Also compare equal labelled-row budgets to distinguish data volume from composition.

## Locked evaluation

Split by employer group before training. Keep duplicate sites, subsidiaries and shared board identities together. Report a separate unseen-template slice when feasible. Freeze hyperparameters, objective, baseline choice and budgets on development data. All learned policies see identical held-out roots and budgets, with no Jev calls or stored Jev features. Run live Jev scoring as a separate reference arm only.

Primary outcome is the paired difference in mean unique verified in-scope opportunities found per held-out employer at 10 requests, comparing the J+R-trained policy with the strongest non-Jev-trained policy selected on development data. Report paired employer bootstrap intervals. Evaluate other prefixes, employers with any discovery, verified boards, time to first discovery, bytes, inference cost, failed fetches and unknown-edge rates. Report recall only for a separately reviewed reference set. Track duplicates using verified requisition IDs or reviewed equivalence groups independent of the ongoing blocking experiment.

If Jev wins during collection only, assess its value as an occasional discovery aid. If its learned policy wins on held-out employers, compare incremental acquisition cost with saved future inference. If confidence intervals cover practically important gains and losses, record uncertainty. Do not infer total web coverage from a bounded graph.

## Repository agent handoff

Work in an isolated experiment directory and branch. Respect AGENTS.md. Start with the offline fixture, graph reader, budget ledger and leakage tests. Demonstrate deterministic replay, an external ATS transition, a delayed discovery, duplicate suppression, a genuinely negative page and an unknown failed fetch. Test that changing hidden labels cannot change earlier decisions. Then run the development pilot with permitted inputs and configured budgets. Keep private snapshots, credentials and paid API outputs outside Git. Report the manifest, commands, machine-readable results, costs and outstanding blockers. Keep simulated controls and real measurements separate. Leave production, other experiment branches and the incoming results untouched. Stop after the pilot for review before a full paid comparison.
