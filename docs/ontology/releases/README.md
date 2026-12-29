# Ontology release roadmap

The [project roadmap](../../ROADMAP.md) sets the order of work. This page holds the evidence each release needs.

28 December 2026 · [Current implementation](../../archive/ONTOLOGY_IMPLEMENTATION_STATUS.md) · [v0.1 acceptance](v0.1/ACCEPTANCE.md) · [Deployment records](DEPLOYMENTS.md) · [Changelog](../../../CHANGELOG.md)

The first operational release should let a researcher ask what an advert says about sponsorship or employment conditions, see the words and their limits, and compare versions. Start with one already monitored Greenhouse source for HTTP receipts and one already monitored Workday source for retained sponsorship wording. Every other existing source keeps its established collection path. No new employer is needed to establish the operational contract.

## Version and status

**Graduate Job Watch v1.0.0** is the existing application release. Its tag points to `9d24af4`. Keep package versions monotonic. The reviewed development candidate uses **1.1.0** for the first compatible feature release. The recorded deployment remains 1.0.0. Record the exact Git SHA for every build.

**Ontology v0.1.0** names the first operational capability set. Use `ontology-v0.1.0` as a separate release tag when the acceptance checklist passes. The [Ossie model](../v0.2/README.md), its subsequent refinements, the PostgreSQL migration ledger and transformation revisions each have their own identifiers. The package uses Ossie v0.6 condition semantics and schema 0024. Do not renumber existing migrations or reinterpret old records to align these labels.

The owner agreed to prepare twice-daily collection subject to measured safety, accepted the two-board pilot direction and held Teamtailor activation. The limits and rollout criteria below remain proposals. Development integration ended at [M6g](../m6/MAINLINE_M6G.md). Mainline through PR #17, `6fb7a7e`, is the qualified development baseline. The [new slice](v0.1/ACCEPTANCE.md) is a local development candidate.

## Milestones and exit evidence

| Milestone | Capability | Evidence required before advancing |
| --- | --- | --- |
| v0.1.0 | One monitored Greenhouse source with acquisition receipts and incremental work authorisation readings. Sponsorship from one retained Workday source follows as a separately gated activation. Bounded, read-only research with version, evidence basis, scope and quote. | Pass the acceptance checklist, verify the coordinated release and record an actual end-to-end production observation. |
| v0.1.x | Reliability fixes, including failure reason codes and stopping after a tenant refuses. Citizenship and clearance, with optional sections and "if required" wording resolved in the codebook. The remaining 124 cases and a fresh sample with independent human review. Controlled expansion to further already monitored Greenhouse boards. | Replay changed and unchanged versions, verify budget headroom per board, validate drift and retain historical interpretations. Each expansion needs a reviewed scope. |
| v0.2.0 | Broader acquisition coverage. Qualify another provider end to end. Investigate SuccessFactors offline first. Review the three paused Workday career sites and their access terms. Teamtailor has a [separate bounded proposal](v0.1/TEAMTAILOR.md). | Demonstrate additional useful postings, correct page and member provenance, scope and identity checks, no unsafe absence, bounded requests and an independent sample. |
| v0.3.0 | Degree, qualification and grade evidence. Retain alternatives, comparators, predicted versus achieved grades and enrolment. | Independently label the 40 exploratory cases. Then freeze a fresh employer-disjoint evaluation, quantify missed cues and incorrect requirements, and prove exact support and historical consistency before any grant. |
| v0.4.0 | Entity-resolution research and domain modelling. Compare indexed lexical candidates with semantic shadow retrieval. | Measure candidate recall separately from calibrated precision, false matches and abstention on new independent labels. Distinguish employer, brand, legal organisation, group, programme, intake, vacancy and posting. No automatic canonical merge. |
| v0.5.0 | Evidence-backed agent research across providers and versions. | Evaluate bounded questions about source coverage, change, eligibility wording and conflicts. Compare retrieval and evidence completeness at fixed budgets against ordinary SQL and text search. Review unused concepts after integrated evaluation. |

Milestones are proposed review targets. Research may proceed in parallel. Education and ER remain experimental. Preserve the [existing research agenda](../m6/INTEGRATED_M6G.md) and defer further Jev expenditure. Retain the existing crawler, evidence-first identity checks and explicit human authority for one-way evidence.

## Release management

1. Start a short-lived branch from the verified remote main SHA in a dedicated worktree. Use `feat/`, `fix/`, `docs/` or `release/` with a narrow subject. Record the base, review scope and test commands. Inspect other worktrees before cleanup. Never discard a shared checkout's changes.
2. Keep private data, approval records, credentials, exports, database dumps and release archives outside Git. Review staged changes and all outgoing blobs before authorised pushes. Submit a small PR with the effective diff, dependency and migration changes, CI evidence, operational effects and recovery implications.
3. Require review and passing checks on the exact head. Recheck the base and prospective tree immediately before an authorised merge. Verify resulting parents and tree, rerun full qualification on main and close the branch when its worktree is clean and disposable. Stop on drift. Preserve the historical M1–M6g branches until their owners have reconciled them.
4. Review the package version and changelog with the candidate PR. Pin a full main SHA and record both artifact hashes, the dependency locks, migration checksums, grant and schedule proposals, test receipts and recovery evidence. Rebuild both artifacts after any source change. A release candidate can use `ontology-v0.1.0-rc.1` after approval. Never retarget a published tag.
5. Deployment is a separate owner decision. Record the actual application and agent SHA, package version, ontology capability version, migration ledger, enabled features, approved scope, schedule, grant set, verification time and rollback outcome in the deployment register. Store private receipts separately. A merge, tag or successful CI run cannot establish deployed state.
