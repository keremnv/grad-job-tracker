# Graduate Job Watch

Graduate Job Watch collects job adverts from employers' own job boards, keeps the evidence behind each one, and lets ChatGPT or plain SQL search them. It is a private, self-hosted system for one person's graduate job search. There is no public web app, and it never submits applications.

**Built with:** Python, PostgreSQL 17, three MCP services for ChatGPT, AWS (EC2, S3), Terraform and systemd.

**Live on 1 January 2027:** application 1.2.0 with ontology release 0.1.0.

| | |
|---|---|
| Boards collected every day (1 January 2027) | 87: Ashby 40, Greenhouse 23, SuccessFactors 11, Workable 7, Lever 4, SmartRecruiters 1, Workday 1 |
| Adverts currently listed on them | About 3,800, before the first collection of the 22 newest boards |
| Boards known to discovery | 14,704, of which 9,727 have been checked at least once |

## How it works

```mermaid
flowchart LR
    LIST["Public list of boards<br/>Greenhouse · Ashby · Lever"] -->|weekly| DIR["Discovery directory"]
    DIR -->|"three checks a day"| PROBE["UK graduate roles?<br/>Employer's own site links to it?"]
    PROBE -->|"passes, and there is room"| MON["Monitored boards"]
    HAND["Boards added by the owner"] --> MON
    MON -->|"daily"| COL["Collector<br/>validate · screen · publish"]
    COL --> PG[("PostgreSQL<br/>adverts · versions · evidence")]
    PG <-->|private tunnel| CHAT["ChatGPT"]
    PG --> CAL["Private calendar feeds"]
    PG --> BK["S3 backups, twice a day"]
```

1. **Discover.** Many employers run their careers page on a job-board service such as Greenhouse, Ashby or Lever. Each employer has its own board there with a public feed. A public list of those boards is refreshed weekly, and a small batch is checked three times a day for UK graduate roles. Matching adverts are kept as candidates, separate from the main records.
2. **Monitor.** A board can join the daily collection automatically only if the employer's own website links to it, its feed passes a live check, and the board limit has room. The limit is 150 boards or 12,000 listed adverts, and at most three boards join a day.
3. **Collect.** Every monitored board is read once a day. An advert, its evidence and the board's health are saved together or not at all.
4. **Keep history.** Changed adverts get a new version and the old one stays. Adverts that screening excludes stay searchable.
5. **Ask.** ChatGPT or SQL reads the records. The agent does the reasoning; the system supplies evidence it can check.

These are employers' own boards, not general job sites. A few of those employers train or place people with client companies.

## What it can and cannot tell you

- An advert that disappears is marked `not_seen`. That does not prove the job closed.
- An advert in a feed does not prove the application form is open.
- Screening is a rule-based filter, not a judgement about whether a job suits someone.
- The boards cover a small part of the graduate market.
- A pilot reads right-to-work statements from one Greenhouse board, with their exact words. Agents cannot see those readings yet.

## Access and safety

The three ChatGPT services use separate database roles:

| Service | Can do |
|---|---|
| Research | Read only |
| Evidence | Submit public observations, stored as claims and not as facts |
| Owner Actions | Record bookmarks, triage and follow-ups from fixed recipes, after confirmation in ChatGPT |

Nothing is exposed as a public API. The owner is emailed when a backup or health check fails, when a board fails three days in a row, or when at least half the boards fail at once. [Agent authority](docs/AGENT_OWNER_TOOLS.md) · [Infrastructure](infra/aws/README.md) · [Backup policy](docs/AWS_BACKUP_POLICY.md)

## Try it

The [synthetic demonstration](docs/PORTFOLIO_DEMO.md) runs research, a simulated owner action and a calendar event in a disposable database, with no real data.

## Quickstart

Python **3.11+**. The source is public; there is no installable package. For daily reports, searches and application tracking, follow the
short [user guide](docs/USER_GUIDE.md). It uses authenticated SSM and restricted
owner SQL; there is no public database or web application.
For local development, these commands make no employer requests:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[postgres]'
.venv/bin/jobwatch-pg-ops --help
.venv/bin/python -m unittest discover -s tests -v

# Requires Docker; creates only its own disposable database:
PYTHON=.venv/bin/python bash scripts/test_postgres.sh
```

The old `jobwatch.cli` file-backed path is retained for frozen import/rehearsal
compatibility; it is not the production read/write interface.

The harness creates and removes its own verified disposable PostgreSQL 17/pgvector
container; it accepts no production database URL. Optional MCP and real-model tests
need their documented dependencies/cache and otherwise skip. Nothing installs a
hosted database, migrates production or starts collection automatically.

GitHub Actions runs the offline tests on Python 3.12 and validates the data files. The PostgreSQL tests are run separately before each release.

## Status

What is live and what is waiting: [project record](docs/PROJECT_RECORD.md). What comes next: [roadmap](docs/ROADMAP.md). What was deployed and when: [deployment register](docs/ontology/releases/DEPLOYMENTS.md) and [changelog](CHANGELOG.md). Design trade-offs and the October launch evidence: [earlier README detail](docs/archive/README_DETAIL_20261231.md).

## Documentation

| Guide | Read it for |
|---|---|
| [Project record](docs/PROJECT_RECORD.md) | Start here: what is live, what is ready and what needs the owner |
| [Decisions](docs/DECISIONS.md) | What was chosen, why, and what testing changed |
| [Roadmap](docs/ROADMAP.md) | Next releases, open faults and designs not yet built |
| [All documents](docs/README.md) | Index of guides, records and the archive |
| [User guide](docs/USER_GUIDE.md) | Connect, report, research, shortlist and track applications |
| [V1 release report](docs/archive/V1_RELEASE_REPORT.md) | Actual unattended operation, release scope and limitations |
| [Production handover](docs/AWS_PRODUCTION_HANDOVER.md) | Authority, SQL access, schedules and recovery |
| [Development and local PostgreSQL](docs/POSTGRESQL_DEVELOPMENT.md) | Installation, roles, migrations and disposable testing |
| [Collection and material history](docs/POSTGRESQL_COLLECTION.md) | Publication transactions, absence contracts and evidence comparison |
| [Operational research](docs/POSTGRESQL_OPERATIONS.md) | SQL views, search, reports, health and source activation |
| [Retrieval](docs/POSTGRESQL_RETRIEVAL.md) | Model/profile provenance, indexing, exact cosine and hybrid SQL |
| [Owner SQL workflows](docs/POSTGRESQL_OWNER_WORKFLOWS.md) | Authorised writes, audit, concurrency guards and read-back |
| [Integration release](docs/archive/INTEGRATION_RELEASE.md) | Deployed identifiers, closeout health and owner-side checks |
| [Agent connectivity](docs/AGENT_CONNECTIVITY.md) | Five-tool contract and online qualification history |
| [Optional agent owner tools](docs/AGENT_OWNER_TOOLS.md) | Existing SQL recipes over a separate confirmed-write connection ([approved scope](docs/AGENT_CALENDAR_APPROVAL.md)) |
| [Proton calendar path](docs/PROTON_CALENDAR.md) | Minimal feeds, stable identities, privacy and subscription limits |
| [AWS-only backup policy](docs/AWS_BACKUP_POLICY.md) | Twice-daily schedule, retention, missing-run alerts, costs and restore procedure |
| [AWS infrastructure](infra/aws/README.md) | Terraform protections, SSM, deployment and backup/restore procedures |
