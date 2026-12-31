# Earlier README detail

Moved out of the [main README](../../README.md) on 31 December 2026. It describes the October and November releases. For the current state read the [project record](../PROJECT_RECORD.md).

## Engineering decisions

The PostgreSQL path makes the following trade-offs explicit.

**Separate evidence from judgment.** Provider wording, collector observations,
screening, independent checks and owner actions are distinct. Excluded postings
remain researchable. `not_seen` does not prove closure, feed presence does not
verify an open form, and screening is not a personal fit judgment.

**Publish atomically.** Runs register before fetching, with database-issued ordering.
A source lock serialises publication; retries/replays cannot duplicate history or
overwrite newer results. Postings, evidence and health commit together. Network
requests hold no locks. Multi-page Lever scans publish positives without inferring
absence; malformed feeds cannot masquerade as empty boards.
[Transaction and absence contract](../POSTGRESQL_COLLECTION.md#exact-transaction-and-absence-contract).

**Keep evidence immutable.** Versions retain complete parsed provider records as
hashed, NUL-safe bytes and track normaliser revisions. This preserves parsed values,
not original HTTP bytes. Comparison rules distinguish HTML formatting noise from
material metadata changes; legacy imports label missing native evidence honestly.
History timestamps describe collector observations, not asserted employer edit times.

**Use ordinary SQL with scoped authority.** Agents construct joins and aggregates
through psql/psycopg. Collector, owner, migrator, embedding worker and chat-read
roles have separate grants. Owner audit records the claimed actor and actual
database login, and rolls back with the transaction. The Research MCP is read-only. The separate Owner Actions MCP executes narrowly scoped, audited write recipes after the client presents a confirmation; the server binds the intended values and checks current state, but cannot independently prove the user approved.

**Treat retrieval as derived data.** BM25 preserves distinctions such as `C++`,
`C#` and `C` that English FTS tokenisation collapses. Semantic retrieval uses pinned,
text-only **EmbeddingGemma 2**, float32 and native **768-dimensional** vectors.
Exact cosine and optional reciprocal-rank fusion join back to retained versions.
Model/input/source hashes identify derivations; missing coverage is visible.
Inference stays local: it is not qualified for the 2 GiB database host.
SQL/BM25/FTS need no model.
[Retrieval implementation and limits](../POSTGRESQL_RETRIEVAL.md).

**Make recovery testable.** A frozen-Git importer recovers historical evidence and
reconciles each dataset. Terraform protects persistent EBS, backups and versioned
S3 state with native locking. SSM replaces public SSH/PostgreSQL access.
Hash/version-verified PostgreSQL archives have been restored into fresh targets,
including off-host. The owner-selected V1 policy uses twice-daily dumps to existing
versioned S3, 30-day current/noncurrent retention and CloudWatch/SNS email alerts.
Frequency is not a maximum RPO; missed runs, project lockout and regional failure
can cause greater loss. No external backup worker/provider is required.
[Backup policy and activation status](../AWS_BACKUP_POLICY.md).

## A synthetic research-to-follow-up workflow

**Illustrative interface example, not yet a runnable seeded demo.** The snippets below assume a disposable database containing synthetic posting `greenhouse:test:1`, with no existing application for that key. The [development sandbox instructions](../POSTGRESQL_DEVELOPMENT.md) create a blank database but do **not** seed this example automatically. Read and owner/calendar behaviour is independently exercised by [PostgreSQL integration tests](../../tests/postgres/); use their verified, disposable test harness to reproduce the individual contracts. For the runnable seeded MCP walkthrough, see the [synthetic demonstration](../PORTFOLIO_DEMO.md).

**1. Research broadly and inspect freshness.** In a read-capable SQL session:

```sql
SELECT p.posting_key, p.title, p.verdict, p.status,
       p.last_seen_at, h.last_success_at, h.absence_safe
FROM jobwatch.research_postings p
JOIN jobwatch.source_health h ON h.source_id = p.source_id
ORDER BY p.last_seen_at DESC NULLS LAST, p.posting_key
LIMIT 5;
```

No verdict is filtered out. The optional lexical convenience is
`jobwatch-pg-ops search "Python" --method bm25`; vector/hybrid methods use the same
research path when the local model and derived rows are available.

**2. Inspect the retained source.** The existing read-tool request works through
the local JSON-lines harness or MCP, using the dedicated read identity:

```json
{"tool":"inspect_evidence","arguments":{"posting_key":"greenhouse:test:1","events_limit":5}}
```

The result includes provenance, normaliser identity, parsed evidence,
base64-encoded bytes with SHA-256, and material history. Source text is marked as
untrusted data.

**3. Record an authorised owner action.** Suppose the owner asks to bookmark this
synthetic role and review its requirements in one week. In a separate
`jobwatch_owner` SQL session, with psql `ON_ERROR_STOP` enabled:

```sql
BEGIN;
SET LOCAL jobwatch.actor = 'agent:synthetic-demo';
INSERT INTO jobwatch.applications
    (job_key, posting_key, company, role, url, stage, next_action, next_action_date)
SELECT 'manual:demo', posting_key, company, title, posting_url, 'bookmarked',
       'Review requirements', CURRENT_DATE + 7
FROM jobwatch.research_postings
WHERE posting_key = 'greenhouse:test:1';
COMMIT;

SELECT job_key, stage, next_action_date
FROM jobwatch.applications WHERE job_key = 'manual:demo';
```

The owner follow-up is not an employer deadline or application submission.
Audit attributes the change; collector evidence stays unchanged.
[SQL recipes](../../sql/postgresql/owner_workflows.sql) cover retries, stale guards,
explicit linking, rescheduling, clearing and rollback.

**4. Refresh the private calendar projection.** With the sandbox owner/read
connection configured:

```sh
jobwatch-pg-ops calendar snapshot \
  --output-dir .local-reports/calendar-demo --initialize
jobwatch-pg-ops calendar status --output-dir .local-reports/calendar-demo
```

Subsequent refreshes omit `--initialize`. `current/actions.ics` contains the dated
action, excluding notes, CV labels and free-form action text. Stable identities,
revision timestamps and atomic replacement prevent churn or partial publication.
Manual export remains available; hourly private HTTPS feeds are live for Proton.
Subscription refresh is asynchronous, not guaranteed deadline alerting.

## Evidence and validation

**Dated executions, not a claim that the GitHub CI runs the full matrix.** The release evidence below dates from the 27 October V1 launch; later coverage work is recorded in the [discovery audit](DISCOVERY_COVERAGE_AUDIT_20261129.md) and [Workday registration](../WORKDAY_LLOYDS_REGISTRATION.md).

| Evidence | What it establishes |
|---|---|
| **V1 release, 27 October:** 258 offline tests per Python 3.11/3.12/3.13, plus 147 PostgreSQL tests | Release-qualified collector, evidence, permissions, migration, retrieval, audit, calendar and recovery contracts. [V1 report](V1_RELEASE_REPORT.md). |
| **Agent/calendar integration qualification, 27 October:** 264 offline and 158 PostgreSQL tests on the documented environment | Later integration feature and disposable database qualification, including restricted write flows. [Qualification report](AGENT_CALENDAR_INTEGRATION_REPORT.md). |
| **Actual scheduled AWS operation, 27 October** | First unattended collection published nine feeds with 620 positive observations; the midnight backup was verified in S3. This demonstrates initial operation, not sustained uptime or scale. |
| **Independent-target restoration** | Actual S3 archives were restored into fresh, isolated PostgreSQL targets and reconciled for data, permissions and sequences. It is not a third-party audit or a fixed recovery-time guarantee. |
| **Private ChatGPT/Proton integration closeout, 27 October** | Research tools passed native production probes. ChatGPT approval/cancel behaviour was tested against a disposable synthetic database; the production Owner Actions service received only an invalid-recipe prepare probe, and no production owner write was performed at closeout. The owner confirmed calendar subscription and alert delivery. The live personal integrations are not a public demo. [Integration report](INTEGRATION_RELEASE.md). |

GitHub Actions currently runs the **base offline suite on Python 3.12** plus data validation; it does **not** reproduce the full PostgreSQL, model-enabled or multi-interpreter qualification. Some regression fixtures are reduced captured **public** ATS responses, supplemented with synthetic inputs; no applicant records should be used for demonstration. [Fixture provenance](../../tests/fixtures/README.md).

[Connectivity test results](AGENT_CONNECTIVITY_REPORT.md) ·
[Hosted qualification](AWS_HOSTED_QUALIFICATION_REPORT.md) ·
[Independent recovery and its limits](AWS_RECOVERY_READINESS_REPORT.md).

Provider regression fixtures include incident.io's formatting-only HTML changes
and a substantive Cambridge Consultants `Job Summary` update.

The real-model smoke test qualifies inference/retrieval, not matching accuracy.
Independent restores prove recoverability of the tested archives, not a fixed RTO.
Backups run at 00:00/12:00 UTC with fifteen-minute health checks and previously
delivered failure/stale/missing-heartbeat email tests. This AWS-only policy has
no strict twelve-hour maximum-loss guarantee or independent cloud custody.
Production embeddings are not active. ChatGPT real-data access and Proton feeds
are live; see the [integration release](INTEGRATION_RELEASE.md).

### Historical V1 milestones


| Area | Status at V1, 27 October 2026 (current scale is in the summary above) |
|---|---|
| **Authoritative store** | AWS PostgreSQL, imported from frozen `9bbcb01` with complete reconciliation and independent real-data S3 restoration. Git observation files remain archived provenance; the old workflow is disabled and retired. |
| **PostgreSQL development** | Migrations 0001–0004, collection/history, importer, retrieval and local MCP qualification. The Research MCP is read-only; Owner Actions has separately constrained writes. |
| **Database deployment baseline** | The 26 October V1 database installation was qualified as `e3807a0` with PostgreSQL 17.11 / pgvector 0.8.7 and tested restoration. The **later** ChatGPT/calendar integration release deployed code `41f640b` on 27 October with documented host-only adjustments. See the [integration release](INTEGRATION_RELEASE.md) for exact scope and remaining limitations. |
| **Production operation** | First unattended run: nine feeds, 620 positives; 636 retained postings including 579 exclusions as of 27 October. History and owner state preserved. Collection daily at 06:15 UTC + up to five minutes; backups at 00:00/12:00 UTC; health every fifteen minutes. |
| **Integrations** | Live 27 October: private Proton feeds (hourly, revocable) and two ChatGPT apps over private tunnels; every owner write needs ChatGPT approval. [Integration release](INTEGRATION_RELEASE.md). |
| **Optional follow-ons** | Production vector population/inference. Core SQL research and owner workflows do not depend on the integrations. |

The owner accepted the known unavailable historical evidence and the unpublished
26 October runner snapshot. Retained records are reconciled against the exact frozen
Git source. The [production handover](../AWS_PRODUCTION_HANDOVER.md) records the earlier operational baseline. The deployment register links to subsequent changes.

ANN/rerankers and sophisticated autonomous actions are deferred.
