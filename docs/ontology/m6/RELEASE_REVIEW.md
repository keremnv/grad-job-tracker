# M6g release review

26 December 2026. The owner approved development pushes, hosted checks and the
bounded Teamtailor experiment. The [previous qualification](QUALIFICATION_M6G.md)
supplies the original local evidence. This record updates the merge heads and
clarifies the remaining release gates. No merge, production change, model spending,
agent grant or source activation follows from this review.

**Outcome.** The [mainline receipt](MAINLINE_M6G.md) records the executed sequence,
final checks and owner-record rehearsal. The original approval scope and pre-merge
findings below remain historical.

## Hosted verification

The public development push was checked against the published #15 head, including
intermediate blobs from all four workstreams and the #12 repair. The scan covered
credentials, binary and private artifacts, sensitive filenames, private host identifiers
and per-record data. Flagged URLs were invalid-input test fixtures. The JSON artifacts
contained aggregates, synthetic examples and digests. Private inputs, labels, review
files, host-level records and live receipts stay outside Git.

The [pinned chain run](https://github.com/keremnv/grad-job-tracker/actions/runs/51949743602)
finished successfully on all seven jobs. The original #12 failed its base tests because
the SmartRecruiters test imported an optional HTML dependency. Its isolated fix was
fast-forwarded to `qualify/m6b-pg17` at `7056c4a`. Both [base checks](https://github.com/keremnv/grad-job-tracker/actions/runs/51989091654)
and the [synthetic portfolio job](https://github.com/keremnv/grad-job-tracker/actions/runs/51989091674)
passed. The #13 merge result retains the original tree. All eight draft PRs now
show successful checks and clean merge states.

The integrated branch passed [base CI](https://github.com/keremnv/grad-job-tracker/actions/runs/51989097217),
[disposable PostgreSQL](https://github.com/keremnv/grad-job-tracker/actions/runs/51989100588)
and the [synthetic portfolio demo](https://github.com/keremnv/grad-job-tracker/actions/runs/51989103684)
at `ad30cb7`. The hosted optional suite ran 565 tests with 17 skipped. PostgreSQL
ran 303 with three skips, two cached-model checks and the optional word index. The
local full-extras run covered the index. The live probe correction at `24702dc`
changes only the saved-page inspector and its tests. All 566 local offline tests
passed with optional dependencies, including 25 Teamtailor cases. The corrected head
passed [base CI](https://github.com/keremnv/grad-job-tracker/actions/runs/51989758783)
and [hosted PostgreSQL qualification](https://github.com/keremnv/grad-job-tracker/actions/runs/51989772548).
The latter ran 566 offline tests with 18 optional skips and 303 PostgreSQL tests
with three skips. The expected negative test cases produced diagnostic annotations.
The jobs completed successfully.

## Proposed merge order

Use merge commits in this order. These are development reviews only. Each expected
head is immutable for the review. Recheck the remote base and head before each
action and stop on any drift. The verified base is
`efe7c016467d77ca17a0fcace24e5858956f473a`.

| Order | Head | Expected ledger |
| --- | --- | --- |
| [#8](https://github.com/keremnv/grad-job-tracker/pull/8) | 95edbb006e36050ddab5a3e578359e1a23e37536 | 17 |
| [#9](https://github.com/keremnv/grad-job-tracker/pull/9) | 639543ba2c65c51211b879f3ac7e13688f793d42 | 18 |
| [#10](https://github.com/keremnv/grad-job-tracker/pull/10) | 8495bd0217869bca3a24cc2cdc577fe7e6b9074a | 19 |
| [#11](https://github.com/keremnv/grad-job-tracker/pull/11) | a47b95117b002f2176a2e88b0c74635d7d5e1998 | 20 |
| [#12](https://github.com/keremnv/grad-job-tracker/pull/12) | 7056c4a63031671069b7411c5d8d6c052571865f | 22 |
| [#13](https://github.com/keremnv/grad-job-tracker/pull/13) | 9e4ccfa23880a5460489e4ddde26f325eeb53c26 | 23 |
| [#14](https://github.com/keremnv/grad-job-tracker/pull/14) | 3668dc393ab4fd82390a527e627d320d9c78f672 | 23 |
| [#15](https://github.com/keremnv/grad-job-tracker/pull/15) | 8b401365307eef4747a768549944a33c62611b96 | 23 |
| Integrated follow-up | 24702dce3705f03069b0431085b126369e9c6a17 plus this decision record | 24 |

1. After approval, make each draft ready for review in sequence. Confirm the required
   reviews and checks on the actual base. Use main as the base for #8 and retarget
   each next draft only after its predecessor is accepted. Keep the original refs.
2. Verify the merge tree against the reviewed stage. The effective #13 tree after
   #12 is `6db81f8cb87f6b9258410f6fb502a281ade2b235`. The repair is already present.
   The local manifest and patches are in the private review folder. The complete
   integrated follow-up contains 110 changed files with the original 23 migrations intact.
3. Open one follow-up from `feat/m6g-integrated` after #15, review it against the
   accepted base and require the same checks. The qualified code tree is
   `186c5e362a0321d85b562675a8493cfe989219ad`. The final documentation commit
   adds this record and four cross-references. Verify the final tree against the
   owner-local manifest. No intermediate deployment.
4. Recheck the final merged tree, package contents and full suite. The [production
   runbook](workstreams/integration-identity/PRODUCTION_UPGRADE_RUNBOOK.md) is a
   separate owner decision. The 0024 read grants remain separate from migration.

## Teamtailor qualification

The 26 December first observation used 30 HTTPS requests and 3,166,673 response
bytes. All seven robots checks permitted the requested paths. There were no
refusals, redirects or retries. The 17 feed responses yielded 501 distinct
host-scoped job IDs with 501 unique-per-host GUIDs. All seven boards reached an
empty page. The largest board returned 100, 100, 100 and 93 records before the
terminal page. All six sampled descriptions appeared in the corresponding page
after normalising markup and spacing. The large board used all its first-day feed
slots, so it had no advert sample. These checks do not establish completeness or
closure. Confirm applicable terms separately before operational use.

Offline replay reproduced 501 postings exactly from stored feed items. All had
a description and publication date. Location text was present for 476, department
for 436 and role for 110. Three records carried multiple countries. GUIDs differ
from job numbers and URLs. The original independent probe assumed fixed page-size
offsets and incorrectly flagged every short-page continuation. The revised probe
advances by actual item count, detects gaps and refuses repeated offsets. It
reported seven contiguous sequences with no field issues on the retained pages.

The second observation is due 27 December at 18:30 UTC, over 24 hours after the
first pass. A one-shot local user timer is set for the original host list, with
fresh robots checks and the first feed page only. The remaining pass takes at
most 14 requests. Both passes share the 56-request and 40 MB limits. Compare
overlapping job IDs and GUIDs, recording changes, missing overlap and any
renumbering. No automatic retry, routing or activation. The owner-local result
file records the observed counts and stops. Until the second observation is
verified, identifier stability remains open. SuccessFactors follows Teamtailor
under its own scope. Education and ER remain experimental. No new Jev work.

## Full backup rehearsal

The existing 22 December 12:00 UTC local v15 archive and matching format-2 manifest
passed the SHA-256 check. The prior authority covered a public subset. To run the
whole rehearsal, the owner needs to approve use of that exact pair including private
owner records in disposable local PostgreSQL. No production connection, download,
credential or upload is required. The same approval can specify temporary files
and their disposal after verification. A recent production backup is a separate
pre-window requirement, not necessary for this offline exercise.

Use a fresh private short path, mode 0700, outside Git and shared storage. Use
[the existing rehearsal](workstreams/integration-identity/rehearse_upgrade.py)
with `--work`, `--archive` and `--manifest` on the local pair. Use the v15 path,
not `--from-23`. The script uses local network-isolated containers and checks
the approved ledger, original row fingerprints, privileges, sequences, interrupted
upgrades, staged migrations, fresh backup and independent restore. The real-archive
path skips synthetic owner actions and scheduler exercises. Compare the receipt
locally and report only aggregate outcomes, timing and any failed check. Keep all
dumps, manifests, transcripts and raw receipts private. Preserve the original
pair and dispose of the new copies under the owner's instructions. A pass
qualifies the dated backup, without authorising cutover.
