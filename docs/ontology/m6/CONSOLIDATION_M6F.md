# Reviewed consolidation sequence

26 December 2026. **Review plan; no merge or deployment.** Based on actual GitHub comparison results on this date. Main at `efe7c016467d77ca17a0fcace24e5858956f473a`; M6e at `9e4ccfa23880a5460489e4ddde26f325eeb53c26`.

The qualification heads form a linear ancestor chain. Each comparison below returned ahead with zero behind commits; keep the exact qualified heads, rather than merge older feature branches and reintroduce qualification defects.

| Increment | Head | Schema boundary | Review focus |
| --- | --- | --- | --- |
| 1 — M1 + M2 | `95edbb006e36050ddab5a3e578359e1a23e37536` | 0016–0017 | [Draft PR #8](https://github.com/keremnv/grad-job-tracker/pull/8). Foundation, legacy ID crosswalk, immutable captures, coverage, permissions, preservation. M1 base `cf9e9be` is one commit ahead of main; M2 adds four more. |
| 2 — M3 | `639543ba2c65c51211b879f3ac7e13688f793d42` | 0018 | CAS mapping and actual dependencies; persisted artifacts, revision and recovery. |
| 3 — M4 | `8495bd0217869bca3a24cc2cdc577fe7e6b9074a` | 0019 | Shadow resolution, no automatic identity merge. |
| 4 — M5 | `a47b95117b002f2176a2e88b0c74635d7d5e1998` | 0020 | Historical read projections, retained replay; no production backfill/grants. |
| 5 — M6a/b | `81eb7a6bae0903015a44a0a2c627527126d1b367` | 0021–0022 | Registration, exact address routing, review and activation boundaries. Intermediate M6a head `52e01be`. |
| 6 — M6c/d/e | `9e4ccfa23880a5460489e4ddde26f325eeb53c26` | 0023 | Qualified M6c head `348a88e`; M6d/e unified discovery, backup fingerprints, safe capture, no source activation. |
| 7 — M6f and follow-up | this branch | no schema change in this probe | Review framework comparison, decision checkpoint, subsequent engineering changes separately. |

For each increment, before authorising a merge:
- Check current main/head/ancestor and changes since last review, including migrations and disabled scheduler/production workflows.
- Execute offline and actual disposable PostgreSQL 17/pgvector suite and appropriate staged migration rehearsals. Record current results, not merely historical qualification. Reconcile existing record digests, grants and IDs; validate generated schema/custom corrections and permission/no-side-effect cases.
- Preserve the original qualified ancestry (merge commit or fast-forward as permitted/reviewed). Squash/rebase would require an explicit restacking plan and a fresh review of the effective diff.
- Recheck tests and permissions when integrating the next increment; draft PRs are not authorised merges.

The November identity branch `c522d8a` is **not** on this chain. Port its review/tier/retry requirements against the integrated M6e boundary (see [reconciliation](IDENTITY_RECONCILIATION.md)) instead of wholesale merging. Migration 0024 or later if a migration remains needed. Preserve late-dispute and authorisation gates, all review history, and one ownership projection. The existing evidence-decisions branch needs semantic comparison/decision cross-references, not blind cherry-picks.

Real production-sized recovery with real owner records on an independently authorised disposable target remains a production blocker. No migration, backfill, source activation, or production connection is implied by main integration. No such recovery has been performed in M6f.

Next independent implementation proposals: Teamtailor provider qualification; unified source identity; evidence-backed sponsorship/condition extraction and agent research benchmark; independently scoped M4 resolution evaluation as provider coverage expands. Do not gate these experiments on production rollout. Reassess ontology materialisation only after end-to-end evaluation.

## First draft review checks (26 December)

GitHub reports PR #8 is draft, unmerged and cleanly mergeable at the pinned main/M2 heads. Its [Tests](https://github.com/keremnv/grad-job-tracker/actions/runs/51939641377) and [Synthetic portfolio demo](https://github.com/keremnv/grad-job-tracker/actions/runs/51939641378) pull-request workflows both succeeded. This is current CI evidence, not a full independent PG17 migration/recovery qualification: the portfolio workflow runs `scripts/test_postgres.sh --demo`. PR #8 contains 102 changed files, so review design artifacts, migration 0016/0017, runtime changes and test/permission changes as separate review groups within the first increment. Await owner review before merging.
