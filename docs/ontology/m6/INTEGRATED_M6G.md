# M6g integrated development and qualification

26 December 2026. Development branch `feat/m6g-integrated`. The reference code is
`2a7197dbdd44860c8f640aefa0930a96dd3ab96a`. The ledger ends at 0023.
The owner requested development integration, the stricter identity rule, a retained crawler,
SuccessFactors next, a screened-advert pilot and no further Jev calls. This record grants no production,
public push, mainline merge, provider, agent-access or activation authority.

**Later qualification.** See [M6g qualification](QUALIFICATION_M6G.md) for the development
head with 0024 packaged, four condition views and a separate grant. The original v23 trial
and its combined proposal below remain historical. The earlier analysis proposal was split
into [0024](../../../src/jobwatch/postgres/migrations/0024_condition_claims_v06.sql) and
[experimental education views](../../../sql/postgresql/proposals/education_research.sql).

## Recovery and ancestry

All four original worktrees were clean at inspection. They share `8b40136`.
The directory `m6g-integration-identity` held acquisition, so branch refs determined the inputs.
The new worktree incorporates all four tips, in this order.

| Record | Input | Integration |
| --- | --- | --- |
| [Identity and recovery](workstreams/integration-identity.md) | 9bd5dd8 | base in m6g-identity-recovery |
| [Acquisition](workstreams/acquisition-coverage.md) | b57f32a | 91ac9c6, both board helpers retained and imported |
| [Entity resolution](workstreams/er-evaluation.md) | a52a8a2 | b4d039e |
| [Semantic retrieval](workstreams/semantic-retrieval.md) | 5a88d9c | 0acaf7c, including the final view optimisation |

Later commits add offline provider checks, optional indexed candidates, education review and a
separate analysis migration trial. Six private semantic input digests matched. Replayed 408 saved
sites and 3,085 ER queries. Private inputs, review packets, host lists and individual decisions
belong outside Git. No additional model inference.

## Exact development sequence for review

The [historical merge plan](workstreams/integration-identity/MERGE_PLAN.md) still explains the
ancestry requirement. Replace its recommendation to accept the failing check with the following sequence.
The local main ref was 79b13ae and the local origin/main ref was efe7c01. The difference was README
only. The latter matches release a38b15e in src, sql and infra. Verify the actual remote heads,
base, protection and CI afresh before any authorised action.

| Order | Head | Migration ceiling |
| --- | --- | --- |
| #8 | 95edbb0 | 17 |
| #9 | 639543b | 18 |
| #10 | 8495bd0 | 19 |
| #11 | a47b951 | 20 |
| #12 | 81eb7a6 plus 7056c4a | 22 |
| #13 | 9e4ccfa | 23 |
| #14 | 3668dc3 | 23 |
| #15 | 8b40136 | 23 |
| Integrated follow-up | feat/m6g-integrated, pin the reviewed final SHA | 23 |

1. After separate approval, protect main, verify the [migration manifest](migration_audit_m6g.json)
   and check each original head. Bring `fix/m6g-stack-12` (7056c4a63031671069b7411c5d8d6c052571865f)
   into #12 by fast-forward. It carries only the SmartRecruiters part of e1bf6ed because the crawler
   test first appears in #13. The base suite passed 447 tests with 62 skips under Python 3.12
   using `PYTHONPATH=src python -S -m unittest discover -s tests`. Re-run standard CI and the
   optional analysis tests. The original #12 evidence remains historical.
2. Use merge commits. After each approved merge fetch and compare the resulting tree with the
   expected head. Retarget the next draft to main and check the full diff and CI. Stop on drift.
   For #13 use `git merge-tree --write-tree 7056c4a 9e4ccfa` as the local proof of compatibility.
   Its tree 6db81f8cb87f6b9258410f6fb502a281ade2b235 equals the original #13. Keep the
   original #13 ancestry and verify that its effective diff excludes the already-applied fix.
3. Run full PG qualification on the pinned chain and the final integrated head. Review the four
   workstream deltas in the integrated follow-up, including the two conflict resolutions. Merge that
   head once after #15 if authorised. Preserve audit references and the independent branches.
   Recheck tree, tests, dependency scope and privacy on the final merge commit.
4. These are development increments. #8–#12 omit 40–48 empty tables in their own backup inventory
   and refuse a backup once those tables hold rows. #13 covers them. Release only the final
   approved, rehearsed pair of application and agent artifacts from the same SHA.

## Upgrade and rollback

Use the [operator runbook](workstreams/integration-identity/PRODUCTION_UPGRADE_RUNBOOK.md)
with the following additions. The November 29 deployment record supersedes the November 25
v14 snapshot for planning. Confirm version, ledger hashes, releases, roles, storage, timers,
health and backup receipts before proceeding. A different starting state requires a fresh plan.

- Rehearse a recent exact-version backup and the final pre-window backup on separate disposable
  targets. Pin the checksums, manifests, release artifacts, rollback links and the prior agent runtime.
  The rehearsal uses a short, private absolute path such as a new directory under /tmp because Unix
  socket paths have a length limit. Record duration and the space needed for a second database.
- Disable all triggers and listeners, drain existing jobs, block operator writes and check queued
  systemd jobs and sessions. Repeat immediately before installation and migration. Inspect
  ActiveState and SubState for each writer and timer, including backup, calendar and corroborator.
  Require idle services, no pending starts and disabled timers. The installer checks only
  collect/backup with is-active, which misses activating oneshots. The migration guard has a
  wider check. Keep the installer change separate from this review because its user-data dependency
  may trigger instance replacement. A single operator must hold the window through both installs.
- Take and verify the old backup before switching. Upgrade 15→23 in one transaction, with the
  five-second lock bound. Reconcile existing rows and privileges. Check the ledger after a lost
  acknowledgement. Old backup tooling refuses the upgraded schema and the old agent's schema
  overview exceeds its response limit. Install the matching agent runtime before reopening access.
  Verify a new backup, restore separately, check actual read contracts, owner audit, calendar and
  health, then resume only the recorded units. Check the next scheduled receipt and alerts.
- Before migration restore the previous release pointers if needed. After commit prefer repair
  forward. A temporary old application requires the new backup tool and compatible agent runtime.
  For data loss, keep the failed database, restore beside it, reconcile later changes and obtain
  explicit owner approval before swapping. Never restart archived Git collection.

## Identity and authority

The [November design](../../archive/M2_IDENTITY_VERIFICATION_DESIGN.md) §3.2 A proposes a trusted
owner careers URL as an anchor. §5 explicitly asks if that should qualify for automatic activation.
An exact owner-recorded board and an outbound link discovered on a watchlist page are different
evidence. The [November audit](../../archive/DISCOVERY_COVERAGE_AUDIT_20261129.md) §10 prioritises
verification. [M6e](DECISIONS_M6E.md) records the stricter rule. This integration follows the
owner's current direction and supersedes the proposed single-direction shortcut. A redirect alone
is also a lead. A named website and its own subdomain may corroborate each other, with siblings
sent for review. This heuristic lacks live subdomain validation.

A registration review accepts an employer association. Identity evidence identifies a board.
Endpoint validation measures availability. Monitoring requires a further authorised action and
the applicable gates. Discovery-only evidence cannot start monitoring. A separately documented
owner mapping is an explicit action. Activation and resumption recheck disputes and scope under
locks. Late disputes generate attention without silently pausing collection. The SQL cookbook
limits its activation recipe to owner mappings. The November branch is superseded by this port.

**Defer identity history from the first release.** It gives valuable append-only attempts,
review decisions, cooldowns and retry timing. Its four tables, triggers and decisions also change
operational behaviour. An owner confirmation can supply effective identity and a later verified
attempt can settle a question. Require explicit resolution of owner-opened disputes, separate
monitoring authority and a test that a confirmation cannot cause unattended activation. Link
attempts to capture receipts and test stale and cross-board decisions before adoption. Until
then single-check behaviour limits retry coverage. Reserve 0024 for analysis if approved.
Identity history would follow as 0025 with all four tables added to the backup inventory.
Neither proposal belongs to the packaged chain yet.

## Acquisition

Keep the current crawler. On 408 saved sites the stock Scrapy arm gained one board through
a truncated body. The policy arm matched 169 known boards and used 74 MB median peak
versus 29 MB for the existing crawler. The integrated replay with stored plans found 175/280
versus 172/280 at 8b40136, with 3,885 requests in each arm. The 224 unsaved requests limit
counterfactual inference. Script literal discovery was developed on these cases. An unambiguous
literal can still be unrelated to the active script. Keep these findings as candidates and freeze a
future independent sample before tuning. The replay identified 17 sites with another job system
and no supported board, plus 51 outside careers links. Review external domains individually.

Teamtailor accepted 9,843 retained advert URLs under the exact host and path rules, giving
9,688 distinct host/number pairs. The 155 repetitions need investigation before treating those
keys as stable. Synthetic RSS checks cover strict XML, limits, invalid addresses, offset
repetition and changed records. The private seven-host plan fixes the budget, stop conditions
and required evidence. Missing listings remain unsafe for absence. [Teamtailor RSS guide](https://support.teamtailor.com/en/articles/11171756-rss-feed-how-to-guide)

SuccessFactors had 10 prospective new early-career technology employers versus one for
Teamtailor in the prior independent list. These are title-based lower bounds, with sparse
coverage. The retained UK URL slice has 13,043 rows. The offline parser recognises 9,572
/job/ paths and 605 explicit company/jobId routes. It abstains on 2,866 others.
A path is a hint only. Own-domain routes require independent provider evidence. The bounded
page reader reuses the structured JobPosting parser, checks host, tenant, identifier and any
declared URL, retains the original digest and grants no absence authority. No authentic feed
or page contract has been verified. SAP's syndicated XML uses configurable templates and
requisition API access is permissioned. Prefer a documented, public tenant-specific feed if one
is identified. Otherwise qualify a sitemap and JobPosting path on approved captures. Do not
guess endpoints or acquire tenant credentials. [SAP feeds](https://help.sap.com/docs/successfactors-recruiting/setting-up-and-maintaining-sap-successfactors-recruiting/command-center-feed-management) [SAP permissions](https://help.sap.com/docs/successfactors-recruiting/recruiting-posting-setup-configuration-guide/setup-permission-roles)

## Evidence and agent research

Keep Ossie, document-local CAS, versioned mappings, Hamilton execution records and PostgreSQL
history. Availability describes an employer provision. Modality describes an applicant constraint.
The [0024 candidate](../../../sql/postgresql/proposals/condition_claims_v06.sql) enforces exactly
one value with sponsorship-specific polarity. Incompatible historical rows must fail migration
rather than be reinterpreted. The proposal adds seven views and no tables. Existing collector
writes are narrowly extended. The [optional agent grants](../../../sql/postgresql/proposals/condition_research_access.sql)
require separate approval. The [queries](../../../sql/postgresql/proposals/condition_queries.sql)
pin a version, expose review counts and exact support, and bound historical answers by both
evidence and execution time. Select a reviewed mapping digest when versions coexist. Latest
execution is a convenience, not an endorsement. Distinct qualifier strings cannot prove
disjoint scope. Keep the full statement visible and flag unresolved readings.

The current screened worklist is 262 listed versions (priority or review) out of 320 current
kept versions, with 58 not_seen. Recompute the list at execution and pin the IDs. Screening
never supplies an ontology assertion. Retain older evidence and allow explicit expansion.
The study's 11,070 versions and 15,263 exact spans establish feasibility, not production scale
or human accuracy. The reported database growth was 350→570 MB. Measure the selected
worklist and dump before a wider backfill.

The original round-one F1 was .82. Replaying the **revised** rules on those used cases gives
53/53 correct. Round two has 36 correct, one false claim and four misses (F1 .935).
The nine round-two employers were already seen. The independent reader is still outstanding.
No identical normalised full text crossed the original employer split, but repeated clauses can
still leak. The original qualifier score was 24/38. The next test needs a fresh employer and
time split, grouped templates, full text and silence controls, separate quote, scope, modality,
conflict and abstention scores, and fixed retrieval budgets without knowing answer counts.

Education uses a separate opt-in Hamilton branch and existing QualificationClaim fields.
It preserves exact statement, cue, target and adjacent context and abstains on ambiguous
pathways. On 262 listed versions it emitted one claim and flagged 130 versions for review.
All 589 checked spans matched. This is a review aid, not a qualified extractor. Prioritise
alternatives, enrolment and expected grades using the blind sample. Do not infer a degree from
a subject, convert predicted marks into achieved grades or equate a conditional pathway with
a universal requirement.

New competency questions include which refusals appeared since a prior observation, whether
an offer and refusal apply to overlapping groups, what a reader could have known before a
mapping correction, and which qualification routes remain unresolved. Test evidence retrieval
and answer completeness separately on current and historical versions. Review individual
ontology concepts only after these integrated tests.

## Resolution and domain model

Keep semantic matching in shadow mode. The optional word route supports bounded M4
candidate generation with exact routes, explicit ties and a separate revision. The batch
experiment builds one index for all queries. The persistent path still bounds the population at
5,000 and rebuilds per invocation. A larger service needs reusable snapshot identity, invalidation,
memory and manifest checks first.

The word-only replay found 1,255/1,391 held-out counterparts at 5 and 1,362/1,391 at 20.
There were 469 ties across the 20 boundary. The 139,936-document index took about two seconds
to build and 0.58 ms per query including ranking in the optimised batch replay. The original
98% was on the broader set. Neither proves production recall. The tracker sample had no
cross-provider positives. The independent proxy depends on shared requisitions and recruiter
grouping, with scarce place evidence.

| Fixed cosine and lead | Correct | Wrong | Abstained | Wrong after removing targets |
| --- | ---: | ---: | ---: | ---: |
| .80 and .05 | 660 | 8 | 727 | 181 |
| .95 and .10 | 196 | 2 | 1,197 | 51 |

These are exploratory stress cases over all 1,395 held-out queries, removing known targets
from the top 20 without refitting. A high score cannot establish that a counterpart exists.
The earlier rival-aware logistic method reached 916 correct and 15 wrong, with 269 false
links after removal among 1,391 positive queries. Reassess on new groups with real negatives
and calibrated abstention. No new Jev expenditure. Its earlier tuned gain over MiniLM was
4.8 points with an interval spanning zero.

The model already separates Employer, Source, Listing, ListingVersion, RecruitmentOpportunity
and RecruitmentProgramme, with supported IdentityClaim and ProgrammeMembershipClaim.
Employer identifiers are namespaced evidence. There is no explicit corporate group, brand,
legal entity, intake or vacancy relation. Preserve existing employer IDs as recruiting identities.
Propose typed, evidence-backed, time-scoped links for brand use, legal operator, group
membership and rename. A programme can span intakes. An intake can contain several
vacancies. A vacancy can have multiple postings, routes or places. Require evidence of a
common opening before linking cities. Keep a separate programme relationship where supported.
Test these distinctions with blinded judgements before adding tables or remapping records.

## Owner review and continuation

One private offline page contains 30 ER cases, 40 priority condition cases across 19 employers,
40 exploratory education cases across 28 held-out employers and 124 further condition cases.
It shows full projected adverts, no predictions or earlier labels. Selection by broad terms and
silent controls enriches rare cases. The ER packet is deliberately difficult. Neither sample estimates
population accuracy. Preserve unknown, partial and unreviewed answers separately. Compare
each typed relation and exact evidence independently, retain disagreements, and reserve fresh
employers for the next test. Never commit the sheet, key or exports.

Next work in order is independent adjudication, stronger education review, a fresh employer
and template split, then provider qualification under a separately approved scope. Prepare
a new identity history trial and only then consider production evidence processing. The first
release remains v23, with the production recovery gate independent of the research agenda.

## Qualification receipt

Reference code 2a7197d, Python 3.12.14, local PostgreSQL 17.11 with pgvector 0.8.7.
The disposable test harness used the existing local image, skipping its Docker build.
The rehearsal used a separate psycopg 3.2.13 release environment for scheduler checks.
No production data, model smoke tests or host installers were run.

- Offline 565 passed. Base-only 565 run with 100 optional skips.
- PostgreSQL 302 run, 300 passed and two cached-model cases skipped.
- Populated v15 rehearsal, 471 rows across 19 tables. Interrupted upgrades retained v15.
  Staged upgrade, backup and independent restore passed. The upgraded backup had 880 rows
  in 68 tables. The return to v15 preserved the failed v23 database.
- Each alternative 0024 was independently applied and restored. The ledger refused a second
  definition for that number. No new online role access came from either migration alone.
  With the optional grants in the disposable trial, both read roles queried the new views
  through the read tool and the overview remained under 98,000 bytes of 131,072.
  This tests the interface, not language-model answers.
- For reproduction use the full analysis, acquisition, chat, provider and crawler extras plus
  resolution-index. Run the offline suite, the PostgreSQL harness and
  [the rehearsal](workstreams/integration-identity/rehearse_upgrade.py) with a new private
  work path. The [semantic study](workstreams/semantic/integrated_study.py) and
  [word replay](er/index_replay.py) take the existing private corpus and ER v1 directories
  respectively. The analysis experiment runs on the restored v23 copy, independent of the
  identity trial. The production-sized backup path remains an owner gate.
