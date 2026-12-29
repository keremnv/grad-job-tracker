# M1 qualification on PostgreSQL 17

22 December 2026 · M1 base `cf9e9be5d3b5d66dc31def1fbc2b6ff634d41dfc` · comparison base `efe7c016467d77ca17a0fcace24e5858956f473a`

## Environment

Both integration runs used `scripts/test_postgres.sh` with its verified disposable Docker harness and synthetic fixtures. The harness pins PostgreSQL 17.11 and pgvector 0.8.7. The host used Python 3.13.12, psycopg 3.3.6, libpq 18.6 and MCP SDK 1.30.0. The parent comparison used a separate detached worktree and disposable database.

## Catalogue audit

`validate.py` passed the full migration chain from 0001 through 0016, including 0004 and 0014. The [JSON output](results-pg17.json) was identical on a repeat run. From the repository root:

```sh
docker run --pull never --rm --network none --user postgres \
  --mount "type=bind,src=$PWD,dst=/repo,readonly" --entrypoint python3 \
  jobwatch-postgres-vector:17.11-0.8.7 \
  /repo/docs/ontology/m1/validate.py --pg-bin /usr/lib/postgresql/17/bin
```

The audit checked 30 entities, 259 logical relationships, 20 enums and 40 new tables. The upgrade preserved rows and ACLs across 19 legacy tables and preserved 13 legacy view definitions. The new tables were empty after upgrade. The audit found zero runtime write or online read privilege leaks. The clean fixture produced zero findings, 12 invalid writes were rejected, six injected defects were detected, and six history cutoffs passed.

## Integration suite

| Checkout | Discovered | Passed | Failures | Errors | Skipped | Exit |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| M1 | 233 | 225 | 3 | 3 | 2 | 1 |
| M1 parent | 232 | 224 | 3 | 3 | 2 | 1 |

Every shared test had the same status on both commits. M1 added one passing test, `test_v15_upgrade_and_physical_contract`. It rehearsed the populated v15 upgrade via the real migrator, verified that a repeated application was a no-op, and checked legacy row, ACL and view preservation, ontology table inventory and privileges, fixture diagnostics, and the legacy reconciler's refusal once ontology records exist.

All six nonpassing cases are in `test_agent_integrations.AgentIntegrationTests` and reproduced at the same assertions on the parent:

| Test | Result |
| --- | --- |
| `test_correct_lead_deadline_provenance_audit_replay_and_calendar_revision` | `StopIteration` reading an empty calendar manifest |
| `test_deadline_cross_feature_link_correction_conflict_and_calendar_continuity` | `StopIteration` reading an empty calendar manifest |
| `test_posting_deadline_explicit_feed_correction_stable_calendar_and_history` | `StopIteration` reading an empty calendar manifest |
| `test_posting_deadline_copied_feed_observation_keeps_claim_identity` | Expected VEVENT absent from ICS |
| `test_posting_deadline_new_check_audit_receipt_and_retries` | Expected 12 November 2026 date absent from ICS |
| `test_posting_deadline_unrelated_sources_and_chain_supersession` | Expected 16 November 2026 date absent from ICS |

The fixtures expect fixed November 2026 deadlines to appear in a feed whose 30-day lookback is calculated from the live database clock. The deadlines at the failing assertions had aged out by 22 December 2026. The two skips were the opt-in real-model embedding and composed MCP inference tests.

## Disposition

M1 passes the PostgreSQL 17.11 and pgvector 0.8.7 upgrade and catalogue checks, with no observed regression against its parent. The full integration command remains red because of the six inherited calendar fixture failures. This qualification required no implementation corrections. It exercises disposable synthetic data and does not establish production rollout readiness or performance.
