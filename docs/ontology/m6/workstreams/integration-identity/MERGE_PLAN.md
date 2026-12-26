# Merging the stack #8–#15 and the M6g workstreams

A proposal. Nothing here has been merged, retargeted or pushed. Checked on 26 December 2026.

**Superseded sequence.** Use the [reviewed M6g sequence](../../QUALIFICATION_M6G.md)
with the #12 repair and integrated 0024. The historical proposal below explains the
ancestry and backup constraints.

## The stack

| Order | PR | Head | Base now | Migrations at the head | Added |
| --- | --- | --- | --- | --- | --- |
| 1 | #8 | `95edbb0` | `main` | 17 | 0016, 0017 |
| 2 | #9 | `639543b` | #8 | 18 | 0018 |
| 3 | #10 | `8495bd0` | #9 | 19 | 0019 |
| 4 | #11 | `a47b951` | #10 | 20 | 0020 |
| 5 | #12 | `81eb7a6` | #11 | 22 | 0021, 0022 |
| 6 | #13 | `9e4ccfa` | #12 | 23 | 0023 |
| 7 | #14 | `3668dc3` | #13 | 23 | none |
| 8 | #15 | `8b40136` | #14 | 23 | none |

- `main` is `efe7c01` with 15 migrations. Its `src`, `infra` and `sql` are the same as in `a38b15e`, the last recorded production release.
- Each head descends from the one before, and no stage changes a migration that an earlier stage added.
- `../../migration_audit_m6g.json` gives the same result for `main` to #14. It does not list #15; I checked that one separately.

## Use merge commits, in order

I simulated both strategies with `git merge-tree`:

| Strategy | Result |
| --- | --- |
| Merge commits, #8 to #15 | No conflicts. The final tree is identical to #15's tree |
| Squash merges | Six files conflict as early as #9, because its branch still has the original commits |

Do not squash or rebase. Both also break the commit references in the qualification reports.

For each PR, in the order above:

1. Check that the PR's base is `main` and its head is the SHA in the table.
2. Wait for its checks on that base, then merge with **Create a merge commit**.
3. Check the result. The first command must print nothing:

   ```sh
   git fetch origin
   git diff --stat HEAD_SHA origin/main
   git ls-tree --name-only origin/main src/jobwatch/postgres/migrations/ | grep -c '\.sql$'
   ```

4. Change the next PR's base to `main`. Keep the merged branch until the whole stack is in.

If `main` moves for another reason during the sequence, step 3 will show that difference. Stop and look at it before continuing.

## Known problems

- **#12's ordinary `tests` check fails.** Its `test_smartrecruiters.py` imports `bs4`, which that CI job does not install. I reproduced it: 1 error in 444 tests
  without the optional packages. Commit `e1bf6ed` in #13 fixes it. Merge #12 with the failure explained and #13 straight after, or
  carry that fix into #12 first, which changes every later SHA. I recommend the first.
- **`main` has no branch protection**, so nothing enforces the order or the checks. Consider protecting it before starting.
- **The ordinary CI runs only offline tests.** The full PostgreSQL run needs a manual dispatch. Run it on #15 before the first merge and on `main` after the last.
- **Do not deploy any stage from #8 to #12.** With their own backup tools, the manifest leaves out 40 to 48 tables while these are empty, and the backup is refused
  once one of them holds a row. Deploy only a commit that contains #13 or later.

## After #15: the M6g workstreams

Merge this branch first, because it changes the checks that the others rely on.

| Branch | Tested at | Conflicts with this branch |
| --- | --- | --- |
| `exp/m6g-acquisition-coverage` | `b57f32a` | Two files, both sides only add |
| `exp/m6g-er-evaluation` | `a52a8a2` | None |
| `exp/m6g-semantic-retrieval` | `35443bd` | None |

Resolution for `exp/m6g-acquisition-coverage`:

- `discovery/board_addresses.py`: keep both functions, `from_any_url` and `other_system`.
- `discovery/focused.py`: the import becomes `from jobwatch.discovery.board_addresses import from_any_url, other_system`.

I merged all three with this branch in a throwaway clone, using that resolution. The result passes both suites: 559 offline tests, and
300 PostgreSQL tests with 2 skipped. This tests the code together; it does not review the other workstreams.

**Migration numbers.** Two proposals want the next number, 0024: `identity_history.sql` here and `condition_claims_v06.sql` in the semantic branch. Neither has
reserved it. Give out numbers when the owner accepts a proposal, and add its tables to `schema_contract.ADDITIONS` in the same commit. With both applied, the read
interface's overview of all tables uses 74% of its response limit, against 67% now.

`feat/m2-identity-verification` (`c522d8a`) should not be merged. Its rules are ported here; see [the record](../integration-identity.md).
