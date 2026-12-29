# Ontology programme — implementation status and continuation

**Closed on 28 December 2026.** For current status read the [project record](../PROJECT_RECORD.md) and [roadmap](../ROADMAP.md).

**27 December 2026 — Ontology v0.1 preparation.** The [versioned roadmap](../ontology/releases/README.md)
supersedes the milestone ordering below. [Acceptance](../ontology/releases/v0.1/ACCEPTANCE.md) distinguishes
the locally implemented slice, proposed gates and pending approvals. [Deployment records](../ontology/releases/DEPLOYMENTS.md)
give the last verified dates. Main through PR #17 is `6fb7a7e`. The follow-up branch prepares
one monitored Greenhouse source for receipt-backed claims and a retained Workday source for
sponsorship readings, with reviewed research access proposed for both.
The [Teamtailor experiment](../ontology/releases/v0.1/TEAMTAILOR.md) is complete. Hold activation.
First qualify useful evidence and recovery. Keep education and ER experimental.

24 December 2026. This is the navigation and sequencing record for the development
programme, not a release or deployment authorisation. The detailed reports are
the evidence; their dated results are not overwritten. Production remains on the
existing maintained system, not this development chain. The production database
is authoritative ([operating contract](../../AGENTS.md)).

**26 December — M6g update:** See [offline readiness](../ontology/m6/OFFLINE_READINESS_M6G.md) for the seven prepared stacked PRs, exact migration audit, qualification CI, and offline experiments. [Agent workstreams](../ontology/m6/AGENT_HANDOFF_M6G.md) are ready; none of these changes are production or merge approval.

**26 December — integrated M6g.** [Current record and release sequence](../ontology/m6/INTEGRATED_M6G.md).
All four workstreams are incorporated into the local development branch. This update supersedes
the handoff as the next-work list and the earlier recommendation to accept a failing #12.
The integrated ledger ends at 0023. Synthetic recovery passed, including separate trials of the
two proposed migrations. A real backup rehearsal, reviewed merges and an approved upgrade
window remain outstanding. The v0.1 pilot accepted a provisional AI review for two kinds. Expansion still starts with independent human review and the screened worklist.
The earlier milestones below retain their historical status.

**26 December — qualification update.** [Reviewed sequence and 0024 evidence](../ontology/m6/QUALIFICATION_M6G.md)
supersede the v23 ceiling above. The packaged migration adds four condition views. Read grants
are separate, with education held for owner review. The production-sized public rehearsal
passed. An authorised full owner-data rehearsal, hosted CI, reviewed merges and production
approval are outstanding.

**26 December — hosted review.** See [release review](../ontology/m6/RELEASE_REVIEW.md) for the
repaired #12, the verified development heads, first Teamtailor observation and the exact
remaining backup scope. The owner authorised development pushes and the bounded
experiment. Mainline approval, deployment and agent grants remain separate.

**26 December — consolidated mainline.** [M6g mainline receipt](../ontology/m6/MAINLINE_M6G.md)
supersedes the earlier draft and v23 plans. The approved development sequence merged
through #16 at `6dee7c4`. Main contains migrations 0001–0024. The owner-authorised
offline rehearsal of the complete 22 December backup passed. Production remains a
separate decision. The status of the Teamtailor trial and the remaining steps appear
in the current receipt.

## Stable design and scope

Graduate Job Watch is evidence infrastructure for agents. Its goal is broader,
more reliable acquisition and inspectable source-grounded context, not a
persistent personal suitability engine or autonomous application agent.

```mermaid
flowchart TD
  A[Static employer datasets and observed employer leads] --> R[Evidence-backed registration]
  R --> B[Exact ATS addresses]
  R --> W[Reviewed employer website]
  W --> J[Bounded Jev-guided site exploration]
  J --> R
  J --> N[Native page candidate]
  B --> V[Independent identity and endpoint verification]
  V --> M[Bounded existing monitoring]
  M --> E[Source evidence and coverage]
  E --> D[Document projection and Cassis / UIMA]
  E --> K[Direct structured mappings]
  D --> H[Hamilton and versioned semantic mappings]
  H --> K
  K --> P[PostgreSQL claims, dependencies and history]
  P --> Q[SQL, FTS, BM25, optional vector / hybrid retrieval]
  Q --> X[Agent research]
```

- Population discovery is predominantly static, periodically refreshed input:
  datasets, existing ATS/posting observations, manual and explicit agent
  submissions. Do not build a web-scale employer finder. Employer-first
  discovery can identify organisations before a vacancy appears; vacancy-first
  discovery can bypass navigation when an exact ATS address is known.
- Separate registration, resolved employer, verified recruitment source,
  authorised monitoring, and observed posting. Every route uses the common
  registration/evidence contract; agent submissions are untrusted evidence,
  not verification, approval or a deployed writable MCP tool.
- Ossie is the domain definition and reviewed generation spine; its v0.2
  architecture ([review model](../ontology/v0.2/README.md)) and v0.5 runtime declarations
  (`src/jobwatch/analysis/graduate-job-watch.ossie.yaml`) have different roles.
  Keep UIMA/Cassis document-local and separately defined with formal versioned
  mappings, Hamilton's declared computational graph distinct from actually
  recorded execution/evidence dependencies, and PostgreSQL the persistent
  store. Reassess unified models and additional infrastructure only on evidence.
- Keep original evidence and source identities, scope, honest observation and
  interpretation times, and explicit uncertainties. Unknown or absent from a
  partial feed is not closed, and a missing extracted claim is not a negative.
- Classical candidate generation; Jev is the preferred semantic matcher in
  shadow comparisons, not an automatic canonical merge authority. Separately,
  JevCrawl-inspired target/hub ranking navigates known, scoped employer sites.
  No learner, distillation, learned scheduler, web-scale crawling or new agent
  runtime in the first implementation.
- HTTPX is the primary bounded acquisition approach. Playwright is a possible
  later isolated fallback, not implemented in M6c. Preserve existing systemd
  and deterministic scheduling; ordinary monitoring need not invoke Jev.
  Provider-specific completeness contracts govern absence; never turn expanded
  candidates into unbounded monitoring.

## Development chain and evidence as of the morning review

| Stage | Exact reference | State and evidence |
| --- | --- | --- |
| Mainline | [`efe7c01`](https://github.com/keremnv/grad-job-tracker/commit/efe7c016467d77ca17a0fcace24e5858956f473a) | Separate from the additive ontology programme; not a statement of actual deployed host version. |
| M1–M2 | [`95edbb0`](https://github.com/keremnv/grad-job-tracker/commit/95edbb006e36050ddab5a3e578359e1a23e37536) | Foundation and first bounded Greenhouse capture qualified on PG17; [M1](../ontology/m1/README.md), [M2 qualification](../ontology/m2/qualification-pg17.md). |
| M3 | [`639543b`](https://github.com/keremnv/grad-job-tracker/commit/639543ba2c65c51211b879f3ac7e13688f793d42) | Persistent analysis and actual dependencies qualified; [report](../ontology/m3/qualification-pg17.md). |
| M4 | [`8495bd0`](https://github.com/keremnv/grad-job-tracker/commit/8495bd0217869bca3a24cc2cdc577fe7e6b9074a) | Shadow resolution infrastructure qualified; [report](../ontology/m4/qualification-pg17.md), [held-out Jev/rules experiment](../ontology/m4/er/RESULTS.md). |
| M5 | [`a47b951`](https://github.com/keremnv/grad-job-tracker/commit/a47b95117b002f2176a2e88b0c74635d7d5e1998) | Retained replay qualified, extraction usefulness **not** qualified; [report](../ontology/m5/qualification-pg17.md). |
| M6a | [`52e01be`](https://github.com/keremnv/grad-job-tracker/commit/52e01be52981a93849fb3ed9c0575c7a1714f737) | Static employer registration qualified, 10,274 registrations on disposable snapshot; [report](../ontology/m6/qualification-pg17.md). |
| M6b | [`81eb7a6`](https://github.com/keremnv/grad-job-tracker/commit/81eb7a6bae0903015a44a0a2c627527126d1b367) | Exact source routing and positive-only providers qualified after four fixes: 446 offline, 261 PG passes, two model skips. [Report](../ontology/m6/qualification-m6b-pg17.md). Live endpoint compatibility not qualified. |
| Backup candidate | [`d16f863`](https://github.com/keremnv/grad-job-tracker/commit/d16f863bd4360a9ce0d20dfc11013f9316cba622) | Ontology-aware fingerprint implemented. Real synthetic dump/restore tests subsequently passed on M6c CI, but overall qualification failed and production-sized recovery remains open. [Contract](../ontology/m6/BACKUP_RECOVERY.md). |
| M6c | [`e1bf6ed`](https://github.com/keremnv/grad-job-tracker/commit/e1bf6ed60a3e46620e61e5d326480a523f935abf) | Focused discovery implemented, not qualified. [Implementation](../ontology/m6/M6C.md). |
| Qualification harness | [`64fc42d`](https://github.com/keremnv/grad-job-tracker/commit/64fc42d30d4faa666df1fd74d174884282a653d0) on `qualify/m6c-ci` | Child of M6c, only adds disposable CI workflow. [Run and outstanding errors](../ontology/m6/qualification-m6c-pg17.md). Continue from this branch instead of restarting from main or M6b. |
| Corrected qualification | [`320de41`](https://github.com/keremnv/grad-job-tracker/commit/320de418c4d213ecb86daf11b73d64ca8f30dba7) | Both CI runs passed; all 460 optional-dependency offline tests, 263 of 265 PG tests passed with two opt-in real-model skips. All three first-run failures fixed and retested. Separate 23-migration SQL rehearsal, live acquisition and production recovery still open. |
| M6c local rehearsals | `qualify/m6c-pg17` | Standalone SQL, fingerprint and independent populated recovery rehearsals passed on PG17; three crawler defects fixed, including robots.txt handling. [Report](../ontology/m6/qualification-m6c-pg17.md). [Live pilot](../ontology/m6/pilot-m6c-results.md) run on 22 employers: 4 of 11 known boards found, evidence clean, $0.013; not ready to deploy. |
| M6d discovery yield | `feat/m6d-discovery-yield` | Embedded and hidden boards, careers links in long navigation, score floor, own job lists, ownership match. 63 of 100 known boards found on unseen employers; Jev no better than keywords, which are now the default. Guessing a board's address and requiring a link back confirmed 147 of 173 more (127 before two fixes). [Decisions and results](../ontology/m6/DECISIONS_M6D.md). Not deployed. |
| M6e unified discovery | `feat/m6e-unified-discovery` | Crawl, board checks and guessing in one run with stored two-way evidence; offline [independent evaluation](../ontology/m6/INDEPENDENT_EVALUATION.md); [assessment](../ontology/m6/ASSESSMENT_M6E.md) of the whole programme. **Start with the [handover](../ontology/m6/HANDOVER.md).** Live evaluation run on 179 new employers: no wrong match, 18 of 19 Ashby and Lever boards found, but only 3% of large employers have a board we handle. Not deployed. |
| Identity verification | [`c522d8a`](https://github.com/keremnv/grad-job-tracker/commit/c522d8a178a969864f0565eb95d74f6cdff26dca) on `feat/m2-identity-verification` | Published unchanged, unmerged. Needs migration 0024 and a combined gate. [Requirements](../ontology/m6/IDENTITY_RECONCILIATION.md). |

The M6 employer-population research and aggregate feasibility are published in
[research/employer-population-sources at 66a2139](https://github.com/keremnv/grad-job-tracker/tree/66a21390bbacd845e156e7dbfa58b13705920a1d/docs/employer_sources).
It is a research branch, not an implementation dependency. M6b's measured
offline routing supersedes earlier name-based readiness estimates. Its 3,652
distinct boards and 342 of 880 priority names are **candidate addresses**, not
verified employers, authorised sources or successful collections. The 880 names
were approximately 780 employers after a single manual deduplication pass.
The registered initial sample is neither exhaustive nor the full employer market.

## Historical M6g continuation · 26 December 2026

1. Close the bounded Teamtailor check with the second observation. Review any
   identifier change, incomplete response or scope concern before provider routing.
   SuccessFactors remains the next provider for offline qualification.
2. Review the independent condition and education cases. Evaluate conditional
   scope and alternatives before widening extraction. Keep ER in shadow and
   pursue the existing roadmap with new independent labels before further model use.
3. Review a release of the qualified mainline and the lock-test correction. Verify
   a fresh owner-approved backup and the coordinated application and agent-runtime
   window before a separate production decision. Keep the four condition-view
   grants and any source activation separately gated.

### Historical engineering sequence

**26 December 2026 — current direction:** [M6f decision checkpoint](../ontology/m6/DECISIONS_M6F.md) and [reviewed consolidation sequence](../ontology/m6/CONSOLIDATION_M6F.md) take precedence over the earlier proposed order. [Draft PR #8](https://github.com/keremnv/grad-job-tracker/pull/8) opens review of M1–M2; no merger or deployment. [Scrapy compatibility probe](../ontology/m6/SCRAPY_FRAMEWORK_PROBE.md) is opt-in, not a runtime replacement. Preserve the ontology and knowledge-integration objectives, revisit materialisation after evaluation, and continue independent coverage/identity/extraction work. Production recovery remains mandatory. The older steps below are preserved as historical engineering context.

**25 December 2026:** the [M6e assessment](../ontology/m6/ASSESSMENT_M6E.md) proposes a different order: reviewed merges to `main`, a Teamtailor adapter, identity tiers, an experiment on employers' own pages, then recovery and rollout, with step 5 below paused.
The owner has not decided. The steps below are kept as written, except where marked.

1. **Finish the disposable qualification baseline. Done on `qualify/m6c-pg17`.** All three prior CI failures
   are corrected and all regression suites passed at `320de41`; the focused
   test checks exact Unicode source spans and both document-derivation and
   actual execution-input joins. The standalone 23-migration / 15-constraint
   SQL rehearsal and binary fingerprint rehearsal on PG17 have since passed ([report](../ontology/m6/qualification-m6c-pg17.md)).
   Keep the CI-only workflow on its isolated branch. No production or paid/live requests.
2. **Complete recovery qualification.** The backup candidate must verify
   historical manifests and populated ontology data with synthetic owner
   record shapes, independent restore, and resource/duration measurement on
   an authorised disposable production-sized copy. Confirm scheduled backup
   compatibility before any production import. Retain the production hold.
3. **Reconcile employer/source identity.** The
   `feat/m2-identity-verification` commit is published at `c522d8a`, unmerged.
   Follow its reconciliation requirements, use migration 0024 or later,
   combine the activation and website verification gates (including late
   disputes), and extend the reviewed backup inventory. Do not recreate it
   from conversation or merge wholesale. Group reviews and refresh duplicate
   registrations rather than manually review thousands of rows.
4. **Qualify acquisition and scale, not simply broaden it.** Route posting
   addresses before ambiguous inventories (EU scope); preserve unresolved
   Workable short URLs and absent website hints. On a separately approved,
   bounded employer sample, compare Workday sitemap versus supplement and test
   actual lower-case sites, stale leads and SmartRecruiters live API variants.
   Validate pinned-host TLS/DNS and robots behaviours before live crawling.
   Replay the D1 pilot where exact frozen inputs exist; measure incremental
   verified source yield, requests/bytes, failures, cost and comparisons
   against keyword/Jev baselines; no inferred completeness. Native JobPosting
   candidate detection is not a native vacancy publisher. Only after these
   steps, decide operational crawl scheduling and additional provider work
   (Oracle, SuccessFactors) from incremental coverage. Respect activation caps
   and existing scheduled queue effects.
5. **Return to the knowledge-integration quality work.** M5 processed 11,070
   retained versions without losing source history, but emitted only 112
   timing claims across two employers and zero qualification claims.
   Independently label representative corpus evidence and ambiguous/negative
   controls; extend annotation and mappings against those labels (date ranges,
   explicit rolling/early-close conditions, required versus preferred grades,
   alternatives), keep evidence traceability and selective recomputation.
   Profile/correct repeat ontology parsing with the same revision change;
   decide intermediate-artifact retention using measured storage and replay
   needs before a full backfill (346→691 MB database; 61.9→164.6 MB dump).
   Compare SQL/FTS/BM25 and optional vector/RRF on a frozen judged research
   question set. M4's Jev result is promising (83–84% versus 59% weighted
   comparator on 125 held-out pairs; one reviewer, multi-city ambiguity),
   not authority for automatic cross-source merges. Resolve the opportunity
   identity policy, check labels independently and measure candidate recall
   before broader adoption. No need to revisit the stack absent a failing
   requirement.
6. **Only then prepare a separately reviewed rollout plan.** Preserve owner
   records/privacy, existing collection and backup schedules, calendar and
   agent authority, and fresh recovery evidence. Explicitly review source
   activation and resource budget; no implicit deployment by a passing test.
   The M6a/b rehearsals restored public tables only, not actual private owner
   rows. A passing synthetic owner-data test is not real production recovery.

Steps 3–5 may be developed independently on safe branches after step 1, but
none removes the recovery/activation and rollout gates. Detailed M6 status:
[registration](../ontology/m6/README.md), [routing](../ontology/m6/M6B.md), [focused discovery](../ontology/m6/M6C.md).
The long-form [decision register](ARCHITECTURE_DECISIONS.md) and
[architectural principles](../ARCHITECTURE_PRINCIPLES.md) remain the source of
rationale and authority boundaries.
