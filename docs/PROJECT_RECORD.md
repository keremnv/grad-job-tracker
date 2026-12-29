# Project record

29 December 2026 · Start here. Read [decisions](DECISIONS.md) for why, the [roadmap](ROADMAP.md) for what comes next and [names](NAMES.md) when a label is unclear.

Graduate Job Watch collects public job adverts and keeps the evidence behind them, so that AI agents and people can ask about graduate roles and check the answers. The system finds, preserves and structures information. The agent using it does the reasoning.

## Live now

Application 1.0.0, commit `a38b15e`, database version 0015.

- Daily collection from 57 monitored boards. Three Lloyds boards have been paused since 28 December because they failed repeatedly.
- Original parsed records, version history, screening with reasons, search, application tracking, calendar, and agent access.
- Backups twice a day.

## Ready but not live

Application 1.1.0 with ontology release 0.1.0, database version 0024. Main at `83566aa` is the proposed release source. Documentation changes after it do not affect the release.

- Right-to-work statements from one Greenhouse board, each with its exact wording. Sponsorship follows separately.
- Also merged: captured web responses, dependency tracking, employer discovery and wider evidence views. Each stays off until it is approved.

Gates: [acceptance checklist](ontology/releases/v0.1/ACCEPTANCE.md). Deployed versions: [register](ontology/releases/DEPLOYMENTS.md).

## Waiting on the owner

1. Nothing for the deployment: approved on 29 December for 30 December 2026, 07:00–08:30 UTC, with right-to-work reading on one board. Agent access to those readings, the new alarm, sponsorship and evening collection still need separate approval.
2. Agree the order of improvements after 1.1.0.

## Rules that have held

1. Every stored conclusion points to the exact wording and version behind it.
2. A new reading of an old advert must not look like a change by the employer.
3. Silence is not an answer. A missing advert is not closed.
4. Unclear and conflicting statements stay visible.
5. Similar is not the same. A score can suggest a match, never establish one.
6. Merging, deploying and granting access are separate decisions, each made by the owner.

## Working rules

- One main piece of work and one coordinating agent at a time.
- An experiment starts with a question, a limit and a stopping point.
- Faults in the live system come before new design.
- After a planning chat, record its decisions the same day. Raw chats stay out of this repository.
- Every update to the owner starts with what is live, what changed and what is needed from them.

Keep this to one page. Update it when something ships, breaks or needs the owner.
