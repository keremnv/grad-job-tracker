# M6g — offline readiness and continuation

26 December 2026 · repository-only work; no production access, source activation, deployment, merges, or live employer/ATS requests. This is a qualification snapshot, not owner release approval.

## Consolidation

The owner agreed the incremental-consolidation direction, retention of the ontology and investigation of Scrapy. Approval of any individual merge and production actions remains outstanding. The review stack is prepared:

| PR | Base | Pinned head | Scope |
| --- | --- | --- | --- |
| [#8](https://github.com/keremnv/grad-job-tracker/pull/8) | main | 95edbb0 | M1–M2 |
| [#9](https://github.com/keremnv/grad-job-tracker/pull/9) | qualify/m2-pg17 | 639543b | M3 |
| [#10](https://github.com/keremnv/grad-job-tracker/pull/10) | qualify/m3-pg17 | 8495bd0 | M4 |
| [#11](https://github.com/keremnv/grad-job-tracker/pull/11) | qualify/m4-pg17 | a47b951 | M5 |
| [#12](https://github.com/keremnv/grad-job-tracker/pull/12) | qualify/m5-pg17 | 81eb7a6 | M6a–b |
| [#13](https://github.com/keremnv/grad-job-tracker/pull/13) | qualify/m6b-pg17 | 9e4ccfa | M6c–e |
| [#14](https://github.com/keremnv/grad-job-tracker/pull/14) | feat/m6e-unified-discovery | 3668dc3 | M6f |

These are stacked review diffs, not seven independent PRs into main. After each authorised merge, check exact head/base ancestry and retarget the next draft to main, rerun checks and confirm that only the intended increment is introduced. Use ancestry-preserving merge strategy (or a deliberate restack), not blind squashes or rebases. Leave historical references intact. Each layer must independently uphold its required contracts.

## New offline evidence

- Exact Git tree audit: all 15 original migrations at main efe7c016 remain blob-identical across each milestone; migrations 0016–0023 are added sequentially and unchanged in subsequent stages. No tree result truncated. [Manifest](migration_audit_m6g.json) records exact paths and Git blob IDs. This proves source-level migration continuity, not compatibility with existing data or restoration of production owner records. The actual test matrix is separate.
- Full-chain CI isolated branch `qualify/m6f-full-chain`, commit `179688111fb016bef7f5af371a8a8a7faa48d96a`, [run 51949743602](https://github.com/keremnv/grad-job-tracker/actions/runs/51949743602) exercises each checkpoint offline and on disposable PostgreSQL using the repository's harness; Python 3.12, PG17.11 + pgvector 0.8.7. The snapshot at recording time:
  - m4: success
  - m6e: in_progress
  - m5: in_progress
  - m2: success
  - m6b: in_progress
  - m3: success
  - m6f: queued
  The linked run is authoritative for subsequent completion. No production credentials. No model evaluation. Prior M6f reports remain separate.
- Teamtailor's official public RSS documentation suggests a structured interface, with bounded pagination rather than scraping arbitrary branded career pages. [Offline probe and results](TEAMTAILOR_RSS_PROBE.md): 11 synthetic contract tests passed. Not a qualified provider, not deployed, not a live coverage estimate.
- [Synthetic semantic competency cases](SEMANTIC_COMPETENCY_M6G.md) and a representation audit flag the difference between requirement modality and sponsorship availability/polarity. Original scope and evidence model retained; no unilateral schema refinement.

## Decisions and status

| Statement | Status and rationale |
| --- | --- |
| Preserve original explicit ontology and layered mappings; postpone relation-by-relation retention/pruning assessment until integrated evaluations | Owner direction. The presence of an unfilled table is not proof the concept is useless. |
| Review all development milestones as incremental stacked PRs | Prepared, not approved for merging. Actual Git migration continuity checked. |
| Scrapy is acceptable for bounded site exploration if it reduces meaningful maintenance without compromising evidence, budgets and correctness | Owner direction; M6f experimental path only, existing runtime kept. |
| Investigate Teamtailor public RSS first as a candidate based on observed provider gap; assess actual incremental coverage versus alternatives | Proposed; documented endpoint and parser probe built; not proven in real captures. |
| Preserve sponsorship distinctions and evaluate value of structured domain extraction, beyond already-collected deadlines | Proposed, using original competency questions and exploratory M6e counts; no schema mutation. |
| Use four bounded workstreams to resolve integration, acquisition, semantic retrieval and ER evaluation | Prepared; [agent prompts](AGENT_HANDOFF_M6G.md). Distinct branches and explicit evidence/reporting boundaries. |
| Real populated database restoration on host, production deployment, new live requests, approval bypass | Pending separate owner decisions. No actions authorised by this document. |

## Next

Pass [AGENT_HANDOFF_M6G.md](AGENT_HANDOFF_M6G.md) shared instructions plus one workstream to each agent. They can run offline independently on this branch head, with private saved corpora kept local. Consolidate results, revise decisions with evidence, then review individual ontology relations. Ownership of the production restore gate and safe deployment remains with the owner.
