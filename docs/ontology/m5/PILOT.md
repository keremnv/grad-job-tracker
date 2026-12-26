# M5 retrospective extraction feasibility — 22 December 2026

Read-only, no HTTP collection, model calls, production writes or deployment.
The aggregate inventory on 22 December comprised 11,070 versions with
nonempty retained description_text:

| Provider | Collector | Native Git import | Legacy index |
|---|---:|---:|---:|
| Ashby | 2,520 | 9 | 118 |
| Greenhouse | 6,407 | 26 | 343 |
| Lever | 857 | 22 | 495 |
| Workable | 82 | 0 | 0 |
| Workday | 191 | 0 | 0 |

A deterministic read-only feasibility sample selected four versions per
nonempty provider/origin cell (11 cells, 44 versions, raw evidence <=16 KB,
ordered by md5(version UUID + fixed seed)). The actual Hamilton/Cassis graph,
including qualification and timing mapping, ran to completion on all 44;
no failed source or node. No published or review claims. 23 unresolved date
mentions. This is a provider/format smoke test, not a representative
recruitment distribution or estimate of recall.

A second deliberately enriched sample used current-version titles matching
graduate/early career/intern/placement and descriptions with degree-class or
date/deadline wording, raw evidence <=16 KB. Four grade-enriched and eight
timing-enriched versions were returned (one requested second grade batch did
not return results and is omitted, not substituted). All 12 executed without
source/node failures. No published or review claims, four unresolved grade
mentions and twelve unresolved timing mentions.

Qualitative review of the selected source passages, before running the
second graph, identified language missed by narrow M3 label binding: minimum
degree classifications expressed in prose, decimal grade notation, month
ranges or alternative start dates, explicit rolling/no-deadline statements,
and specific closing dates with early-close qualifications. These are real
gaps: **the present extraction contract is a working integration slice, not
a useful complete recruitment extractor**. Do not interpret zero published
claims as no eligibility/deadline evidence.

Next: build independent held-out reference labels, including such cases,
descriptive negatives and ambiguities; choose improvements to annotation and
mapping against the reference set. Keep exact source wording and qualifiers.
Do not tune on this tiny diagnostic sample and present its later score as
an independent result. No formal precision/recall measured: no independently
reviewed complete gold labels. The private evidence and per-version results
are excluded from Git. Real retrieval quality and full-corpus DB replay
remain pending.
