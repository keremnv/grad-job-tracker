# Reconciling `feat/m2-identity-verification` with migration 0021

23 December 2026. The branch is one commit (`c522d8a`) on `79b13ae`, before the ontology work. It was not changed or merged.

**The two designs can coexist, but the branch cannot be merged as it stands.** They answer different questions:

- **The branch:** does this ATS board belong to the employer whose official site links to it?
- **M6a:** which employer does this dataset row describe?

## Update after M6c (24 December 2026)

**The branch is now published, unchanged, at [`c522d8a`](https://github.com/keremnv/grad-job-tracker/commit/c522d8a178a969864f0565eb95d74f6cdff26dca). It is still unmerged.**
Migration 0023 is taken by focused discovery, so the branch's 0016 must become **0024 or later**.

I merged it into M6c in a throwaway worktree, renumbered it to 0024, added its four tables to `schema_contract.py` at 24, and kept M6c's side of the
activation conflicts.

| Check | Result |
| --- | --- |
| Text conflicts | Four files: `database_backup.py`, `auto_activation.py`, `importer.py`, `test_schema.py`. For the first and third keep M6c's side |
| 0024 on a populated 0023 database | Applied. Existing rows unchanged, four new tables, backup fingerprint works. `discovered_boards` was empty, so its backfill is untested |
| PostgreSQL suite | 278 run: 274 passed, 2 skipped, **2 failed** |
| Offline suite | 460 passed; the branch's `test_identity_verification.py` could not be imported |

The failures all come from keeping M6c's activation code: an open identity review no longer gives its own reason, and staging created a second employer
instead of reusing the one with the same domain. They show what the combined gate must do.

**Requirements against 0023**, besides those below:

1. Renumber to 0024 and list the four tables in `schema_contract.ADDITIONS[24]`. Nothing else in backup or import needs its own list now.
2. Build one employer check: M6b's review rules first, then the branch's domain match. `discovered_boards.employer_id` must not bypass a disputed review.
3. Let `identity_gate_reasons` report open, rejected and exhausted identity reviews, and keep `review_block` before activation.
4. Set `identity_tier` wherever `verify_routed_board` writes a result. The gate infers it for verified boards only.
5. Crawler candidates (`focused_crawl`) must keep needing an accepted registration review before routing. An identity result must not replace it.
6. Use one fetcher. The branch's verifier has no robots.txt handling or pinned public-address check; M6c has both.
7. Accept Workday and SmartRecruiters board links, which the branch records as unsupported.
8. Add a test covering both features: crawl, registration, review, routing, identity check, staging, a late dispute, and refusal to activate.

## Historical update for M6b (24 December 2026)

M6b (`8645b20`, qualified in [qualification-m6b-pg17.md](qualification-m6b-pg17.md)) uses migration 0022 and changes the same activation code. The branch is
still unpushed, unchanged and unmerged. A test merge in Git, without running the result, now conflicts in three files: `auto_activation.py`, `importer.py`
and `test_schema.py`. The first is new, and is a design conflict rather than a list to combine. The rest of this document describes the M6a trial.

| Requirement below | After M6b |
| --- | --- |
| 1. Renumber the migration | **Open.** Now 0023 or later |
| 2. Gate the branch's tables | **Open.** Gate at its new number, not 22 |
| 3. Employers without a careers URL | **Settled in M6b.** Name-only links are gone; an accepted review also needs a matching website. The branch must adopt this |
| 4. One authority for board to employer | **Open.** Registration links and reviews are now a further input |
| 5. Separate review histories | **Open.** An accepted registration review alone still cannot activate a board; keep it so |
| 6. Backup coverage | **Open.** 0022 adds one more table |

New work when merging:

- **Combine two employer checks into one.** M6b has `resolve_board_employer`; the branch has `stage_employer`. Keep M6b's review rules and its re-check before
  activation (`review_block`), and add the branch's identity tiers and owner decisions. `stage_employer` accepts `discovered_boards.employer_id` first,
  which would bypass a disputed registration review.
- **Combine two website verifiers.** M6b tightened the existing one: exact board address and region, no cross-host redirects. The branch adds a separate crawler
  with retries. Its Workday and SmartRecruiters handling predates M6b: it records Workday links as unsupported.
- **Choose one website comparison.** M6b compares exact hosts and the branch compares registrable domains, so the same board could pass one and fail the other.
- **Compare Workday sites without regard to spelling.** Datasets lower-case them.
- **Add a test covering both features:** registration, routing, verification, review, staging, a late dispute, and refusal to activate.

## Trial merge

In a throwaway worktree I merged the branch into the corrected M6a code, resolved the conflicts and renamed its migration to 0022.

| Check | Result |
| --- | --- |
| Text conflicts | Two, both lists to combine: `importer.py` (tables) and `test_schema.py` (views) |
| 0022 on the populated M6a rehearsal database | Applied; every existing row unchanged; four new tables |
| Offline suite | 469 of 469 |
| `scripts/test_postgres.sh` | 270 run: 268 passed, 2 skipped, after the version gate below |

This shows the schemas fit together. It does not show that the combined behaviour is right: no test covers both features at once.

## Required before merging

1. **Renumber the migration to 0022, or the next free number.** Both branches define 0016 and the migrator rejects duplicates. The restored production
   backup had 15 migrations, so the branch's 0016 had not been applied there. Rebuild any development database that has it. Update the "0016"
   wording in the migration, access SQL, code and tests.
2. **Expect the branch's four tables only from its new migration number.** It lists them unconditionally in `importer.check_migrations`. With the lists simply
   combined, the staged upgrade test (`test_v15_upgrade_and_physical_contract`) failed. Gating them at 22, as M6a does at 21, fixed it.
3. **Fix activation for employers created through M6a.** `create_reviewed_employer` leaves `careers_url` empty by design. In the trial, for such an employer:
   - the branch's `stage_employer` deferred with `employer_slug_collision`, and `resolve_employer` returned `employer_slug_unverifiable`. The board could not be activated without an owner step;
   - the current `stage_auto_candidates` does the opposite: it reuses any employer with the same slug, which is **a link by name alone** (from reading the code, not run).

   Keep the branch's rule and let it also use an accepted M6a review plus verified first-party evidence.
4. **Choose one authority for "this board belongs to this employer".** There would be three places: `discovered_boards.employer_id` (mutable), `discovery_outcomes.employer`
   (0021) and `sources.employer_id`. Recommended: `discovery_outcomes` holds the evidence-backed history, `discovered_boards.employer_id` is a derived
   copy, and `sources.employer_id` is set only at activation.
5. **Keep the two review histories separate, and name them clearly.** `identity_reviews` and its decisions concern boards; `employer_registration_reviews` concerns
   dataset rows. An accepted registration must never satisfy the activation gate, and a confirmed board must not accept a registration.
6. **Extend backup coverage together.** The branch adds its four tables to the backup fingerprint; the 0016 to 0021 tables are still missing. Fix this with
   blocker 1 in the [qualification](qualification-pg17.md).

## Should be aligned

- **Website comparison:** M6a compares exact hosts without `www.`; the branch compares registrable domains. Use the branch's function in both.
- **Protection of history:** the branch blocks updates and deletes with triggers, even for the schema owner, and audits owner decisions. M6a relies on grants
  and has neither on its review table. Add both.
- **Evidence:** the branch stores redirects and page findings as JSON in `identity_attempts`. Link new attempts to the M2 capture tables before treating them as ontology evidence.
- **Workday:** `discovered_boards` rejects it in both designs. That remains M6b work.

## Suggested order

1. Fix the backup check and its table list.
2. Rebase the branch onto qualified M6a as 0022, with the two list conflicts combined.
3. Replace slug reuse in activation, and add a test that takes one employer from registration through board verification to staging.
4. Add the derived link from `discovery_outcomes` to `discovered_boards`.
5. Qualify again on PostgreSQL 17 before any deployment.
