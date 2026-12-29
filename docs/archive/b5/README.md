# B5 · Scheduling and revisit policy

21 December 2026 · Working direction for the first integrated slice

## Retain current scheduling infrastructure

The [operations contract](../../POSTGRESQL_OPERATIONS.md) and [orchestrator](https://github.com/keremnv/grad-job-tracker/blob/main/src/jobwatch/postgres/orchestrator.py) already provide a bounded monitored roster, committed registration before fetch, independent per-source publications, ordered runs and recovery checks. The [AWS handover](../../AWS_PRODUCTION_HANDOVER.md) documents the daily collector timer at 06:15 UTC; the [November rollout report](../ARCHITECTURAL_CONSOLIDATION_AND_ROLLOUT_REPORT.md) documents a separate daily directory-probe timer and the prioritised board selection implementation. These are repository descriptions and historical qualification, not a live inspection or authorization to alter timers.

Keep systemd as the process trigger and PostgreSQL as scheduling state. No new workflow engine, broker, feature store or learned scheduler.

| Work type | Initial policy proposal |
| --- | --- |
| Monitored ATS enumeration | Daily outside configured peak recruitment periods, twice daily during peak periods; preserve existing provider constraints and budgets. |
| Established employer/programme resource | Daily for active application/timing pages, twice daily during relevant peak periods; lower-frequency for stable hubs. Use conditional requests where appropriate. |
| Directory candidate discovery | Preserve the existing deterministic scheduler, including 60% reserved unprobed slots where available and 40% prioritised slots, as documented. |
| New employer exploration | One bounded Jev investigation when selected, prioritise useful verified resource/ATS handoffs. |
| Rediscovery | Bounded Jev-guided exploration of selected employer roots/hubs to discover new programme pages, boards or application routes; slower configurable cadence such as weekly or fortnightly and on material route change or failure. Ordinary known-resource checks use deterministic fetching without Jev. |
| Browser rendering | Only for a selected resource when simpler acquisition is inadequate. Schedule and count separately under the same resource caps. |

The cadence examples are initial engineering defaults to qualify, not universal guarantees; adjust from measured freshness and resource use. The owner prefers twice-daily known-source monitoring during peak recruitment periods. Keep peak windows configurable globally and per plan; dates and timer offsets remain to be set during implementation. Do not infer peak windows from absence or use a learned revisit policy. Do not start an independent crawler schedule that competes unboundedly with known-source monitoring. The ATS directory scheduler's explore/priority split is distinct from Jev's limited link-level random exploration.

## Minimal policy and operational contract

- Define revisioned AcquisitionPlans over a Source/Resource or employer investigation scope, with mode, cadence, allowed requests/bytes/time, optional retry rules and access constraints. Reuse existing scheduled source records and run identities where suitable. Store due time, last attempt, last usable observation/coverage and last failure separately. A failed or deferred check must not refresh evidence.
- Select due work deterministically, respecting access policy and global, per-host, per-employer and per-run limits. Reserve resources before dispatch. Prefer older overdue items within each work class, reserve a limited discovery allocation independently of monitoring, and record selection/deferral and actual cost. A selected item from a crawl frontier belongs to that investigation, not an automatically activated monitored source.
- Keep conditional requests and explicit bounded retry/backoff for transient errors. Respect Retry-After where supplied; access blocks/challenges are not retried to evade restrictions. Retain failure reason and observed time. A timeout or exhausted budget cannot imply absence.
- Start with existing single-worker/per-source publication design and a bounded selected roster. Use existing process concurrency guards, register before network and publish using current source/run ordering. Do not hold database row locks over requests. Introduce a durable worker lease/claim mechanism only when concurrent workers or restart requirements warrant it; test stale leases and duplicate execution then.
- Record scheduling decisions using the accepted acquisition module. A run records the applicable plan revision and decision reference. Keep the considered/selected scope or reproducible roster reference, deferral reason and reserved/actual budget where relevant. Avoid duplicating every unconsidered employer record.
- Measure freshness separately from coverage, unique verified opportunity/source discoveries per request, resource use and error rates, browser fallback rate, and overdue work by category. The historical scheduler simulations are useful, but do not demonstrate performance for employer website investigations. Calibrate intervals from real receipts after the first vertical slice.

No additional scheduling experiment is required now. Existing deterministic code and the previous replay/benchmark give a sufficient baseline. Preserve all production operations until an independently qualified integrated change is authorised.
