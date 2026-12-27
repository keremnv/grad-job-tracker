# Teamtailor qualification and activation proposal

**Decision proposed — hold activation.** The reader reproduced the observed feeds, but the current screen found no priority or review postings in the first pass. Keep the provider outside collection and discovery routing. Prioritise SuccessFactors for the next offline provider evaluation.

## Evidence

The original one-shot timer missed its window. The owner approved a later comparison within the original scope. On 26–27 December 2026 the two passes covered the same seven exact hosts. The gap between the last first-pass response and the first second-pass response was 27.96 hours. The second pass fetched fresh robots rules and one first page per host. No retry, redirect, broader crawl or activation was authorised.

| Measure | Result |
| --- | --- |
| Requests and response bytes | 30 + 14 = 44 of 56. 4,385,267 of 40,000,000 bytes. No stops. |
| First pass | Seven terminal empty pages, 501 unique host-scoped job numbers, 501 GUIDs. The large board yielded 393 jobs across four non-empty pages. |
| Evidence checks | Six of six sampled descriptions matched after markup and whitespace normalisation. The largest board used the feed budget and had no detail sample. |
| Second pass | 208 overlapping first-page numbers across seven hosts. All retained the same non-empty GUID. No renumbering detected. |
| Offline replay | All 501 postings reproduced. The six small boards reproduced 108 postings under the two-page pilot contract. The largest board falls outside that bound. |
| Usefulness | Applying the existing screener to the candidate reader's postings gave 501 exclusions. This is a screening outcome on one snapshot. It does not establish applicant suitability or provider-wide yield. |

The experiment supports short-term identity stability on the observed first pages. It cannot determine completeness, long-term identifier reuse, closure, or the quality of unsampled descriptions. No host-specific data is needed in Git.

## Proposed pilot after a separate decision

- Select **one** of the six small boards. The private proposal identifies the first candidate and the observed scope. Require explicit owner mapping, terms review, current endpoint validation, no identity dispute and a fresh sample containing at least one independently reviewed relevant vacancy. Reconsider if these checks fail.
- Before any activation, qualify a new provider contract and migration for source and discovery checks, exact-host registration, endpoint validation, publishing, native replay, recovery and agent key parsing. Keep automatic discovery and activation disabled for this provider. Do not claim HTTP capture or condition processing for Teamtailor under the Greenhouse contract.
- Propose **seven days**, once per day on that one board, with a fresh robots request, one RSS page and a terminal empty page. Maximum three requests and 4 MB per day, 21 requests and 28 MB overall. One request at a time with at least two seconds between requests and any longer applicable delay. Reserve budget before dispatch. No retries, redirects, external career domains or detail-page fetches.
- Use the [pilot reader](../../../../src/jobwatch/teamtailor.py) with the accepted baseline for that exact host. Reject missing or duplicate GUIDs, conflicting repeats, changed number-to-GUID mappings, renumbering, zero overlap, extra pages and incomplete bodies. Stop on refusal, challenge, rate limit, uncertain robots policy, unsafe address, invalid response or exhausted budget. A failed trial publishes nothing. Unseen listings retain their previous evidence.
- Report attempted requests, bytes, positive observations, first sightings, changes, duplicates, reviewable yield and any stops. Pause at the end. Continued monitoring requires a second owner decision. Retain historical evidence even if the pilot is stopped.
