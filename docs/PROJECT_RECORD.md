# Project record

1 January 2027 · Start here. Read [decisions](DECISIONS.md) for why, the [roadmap](ROADMAP.md) for what comes next and [names](NAMES.md) when a label is unclear.

Graduate Job Watch collects public job adverts and keeps the evidence behind them, so that AI agents and people can ask about graduate roles and check the answers. The system finds, preserves and structures information. The agent using it does the reasoning.

## Live now

Application 1.2.0 with ontology release 0.1.0, commit `8960d65`, database version 0025. Deployed 1 January 2027.

- Daily collection from 87 monitored boards. Eight were added on 31 December and 22 on 1 January, eleven of them on SuccessFactors. Up to three more can join each day, to a limit of 150 boards or 12,000 listed adverts.
- Lloyds is collected from its Graduate board only. The owner decided on 1 January to keep the other three paused for good.
- Original parsed records, version history, screening with reasons, search, application tracking, calendar, and agent access.
- Backups twice a day.
- Recorded reasons for failed collections. An email on a board's third failed day in a row, or at once when at least half the boards fail.
- Right-to-work reading for one Greenhouse board, with the exact wording. Switched on 30 December. First readings on 31 December: four adverts, all correct against their stored wording.

## Installed but off

Each needs separate approval: agent access to the readings, the missing-run alarm, sponsorship, evening collection, dependency tracking, employer discovery and wider evidence views.

Gates: [acceptance checklist](ontology/releases/v0.1/ACCEPTANCE.md). Deployed versions: [register](ontology/releases/DEPLOYMENTS.md).

## Waiting on the owner

1. The first readings are checked. Decide on agent access to them, the new alarm, sponsorship and evening collection.
2. Check the expiry date of the current agent-connection key.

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
