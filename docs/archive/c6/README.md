# C6 · Current knowledge and conflicting dates

20 December 2026 · Stack accepted · deadline policy draft · [D7 decisions](../ARCHITECTURE_DECISIONS.md) · [C4 constraints](../c4/README.md)

## First implementation · PostgreSQL and Apache Hamilton

See the [C6 decision and review criteria](../ARCHITECTURE_DECISIONS.md). Start with scoped recomputation and retain full recomputation as a correctness check. Persist decisions needed for historical replay and calculate simple read-time values on demand. The deadline policy below remains illustrative.

## Maintenance investigation

[Replay SQL](replay.sql) · [Disposable runner](run.sh) · [Negative controls](controls.py)

The experiment asks whether three storage strategies agree given one shared interpretation policy. It does not choose the policy or an engine. The earlier Lloyds observation study is separate. The replay uses two synthetic subjects plus 173 unchanged controls, 12 changes and 13 cutoffs including the initial state. Each single-date claim is already scoped to the same predicate. A support is a claim revision, with an origin used for counting distinct source families. The example threshold change is deliberately artificial.

With PostgreSQL 16.2 binaries on the absolute PATH and an unprivileged user, run `sh run.sh` then `python controls.py` in this directory. The runner creates and removes a temporary cluster in single-user mode.

| Approach | What was exercised | What remains |
| --- | --- | --- |
| Dynamic | Reconstruct from the event ledger at each recording cutoff | Archive or reproduce old policy implementations when logic changes |
| Full refresh | Replace a native materialized view after every event and copy it to a separate snapshot table for comparison | Refresh scheduling, stale reads and snapshot retention |
| Scoped recomputation | Re-evaluate affected subjects and append changed resolution rows including reasons and policy | Complete detection of affected subjects and concurrent publication |

All three agreed at every cutoff. Full snapshots after the twelve changes contained 2,100 rows in total. The scoped path wrote 187 revisions after initialisation. Eleven local changes required twelve subject updates and one global policy change touched all 175. These are logical row counts. The example may still scan the full ledger internally. No latency, disk usage or throughput conclusion follows.

The controls deliberately miss a new contradiction, omit the former subject of a moved claim, ignore a policy change and count correlated copies as independent. They fail at steps 4, 5, 8 and 9 respectively. An empty invalidation set must stay empty. Treating it as a request for a full rebuild hid the first fault in an earlier test harness.

### What the experiment leaves open

- A new objection did not contribute to the earlier answer. Track the query scope as well as positive supports. Moving a linked claim affects both subjects. Policy and clock changes need their own triggers.
- A support can disappear while the date stays constant. A changed explanation can warrant a new recorded revision without a new user alert.
- This is bounded recomputation, not tuple-level delta evaluation. The latest operation per claim models a linear chain only. No independent writers, recursive proofs, effective-time ranges, production C1 joins, model replay or external effects were tested.
- Historical publication and retrospective interpretation are distinct questions. A stored output can preserve what was shown even if the code is later unavailable. A cache alone cannot establish publication.
- Compare the three paths under representative read and change volumes, delayed evidence, identity splits, time passage and interrupted workers to check whether the initial approach still meets requirements.

### Reading

[Doyle on truth maintenance](https://dspace.mit.edu/entities/publication/5377b306-4ecc-4687-b1f5-78cbb4a0543a) · [Drools logical insertion](https://docs.drools.org/latest/drools-docs/drools/rule-engine/index.html) · [Counting and rederivation](https://www.cs.umd.edu/projects/hermes/publications/abstracts/mvi.html) · [PostgreSQL refresh](https://www.postgresql.org/docs/current/sql-refreshmaterializedview.html) · [pg_ivm](https://github.com/sraoss/pg_ivm) · [DBSP](https://arxiv.org/abs/2203.16684) · [Hamilton caching](https://hamilton.apache.org/concepts/caching/)

## Proposed rule

For each question, expose the best supported answer, its precision, competing evidence and any reason to investigate. Compute operational actions separately. A reminder can err early without inventing an employer cutoff. Preserve unresolved listings in searches and surface them in monitoring.

1. Select the listing version, identity scope and recording cutoff. Distinguish collection gaps from missing statements. Follow explicit supersession and correction links visible at the cutoff. Never use arrival order alone to settle disagreements.
2. Keep each source statement and its evidence. Compare like predicates within the same scope. In particular, a job posting validity date and an application deadline are different. Keep a possible correspondence between them as a versioned hypothesis.
3. Compare only known date components. A yearless January date can disagree with a January day even when its year is unknown. A matching day and month do not establish a year. Correlated copies from one upstream employer do not count as independent votes.
4. Publish the per-question read projection with supporting assertion IDs, alternatives, rule version and reason codes. Agents may inspect nearby text and supply better evidence. A durable revision must identify its basis, scope and prior reading. Recompute dependent views and preserve earlier answers.
5. Derive search, review and reminder actions separately. An earlier reminder is a policy choice. No date discrepancy alone proves closure.

## Observed replay

A read-only snapshot included 179 Lloyds postings. Of 175 with both parsed fields, 173 showed validThrough one calendar day after the heading. The two outliers differed by 8 and 16 days. A narrow phrase matcher also found 35 explicit closing phrases, 18 without a year. Two of the 35 disagreed with the heading on day or month. They are mirrored adverts for one likely requisition. The four review flags are listing-level results. This pattern is neither a verified Workday convention nor a measure of conflict detection accuracy.

Example with an end heading of 25 January 2027, a closing phrase of 26 January and validity through 26 January 2027. Preserve all three. Show the unresolved difference and advise acting before the earlier date. Do not choose a winner on frequency. The database's existing deadline claim preserved the phrase with no parsed value in both copies.

## Reproduce

Export the SQL result as one JSON array of row arrays, with pagination inside a consistent snapshot. Run the Python block as projection.py with that file as argument, Python assertions enabled and English date parsing. With no input file it runs seven controls. The example exercises comparison after selection only. It assumes one Lloyds feed convention for anomaly detection. It omits source joins, supersession and persistence, general date parsing, time zones, early-closure detection and action execution. The snapshot used live paginated reads. The SQL match is deliberately narrow.

```sql
select company,native_id,source_dates->>'validThrough',
substring(description_text from '(?i)End Date[[:space:]]+[a-z]+[[:space:]]+([0-9]{1,2} [a-z]+ [0-9]{4})'),
substring(description_text from '(?i)closing date to apply for this opportunity (?:is )?([0-9]{1,2}(?:st|nd|rd|th)? [a-z]+(?: [0-9]{4})?)') 
FROM jobwatch.research_postings WHERE company='Lloyds Banking Group' AND provider='workday' and source_dates->>'validThrough' is not null and description_text~*'End Date[[:space:]]+[a-z]+[[:space:]]+[0-9]{1,2} [a-z]+ [0-9]{4}' 
ORDER BY company,native_id;
```

```python
"""C6 exploratory read projection. Input is an already selected, single-version snapshot."""

import json
import re
import sys
from collections import Counter
from datetime import date, datetime


def project(end, valid, wording, *, early=False):
    """Compare calendar components only. Inputs are ISO dates or None, plus a parsed English phrase."""
    header = date.fromisoformat(end) if end else None
    expiry = date.fromisoformat(valid) if valid else None
    gap = (expiry - header).days if expiry and header else None
    flags = []
    closing = None
    if wording:
        phrase = re.sub(r"(?<=\d)(st|nd|rd|th)\b", "", wording)
        explicit = bool(re.search(r" \d{4}$", phrase))
        parsed = datetime.strptime(
            phrase if explicit else phrase + " 2000", "%d %B %Y"
        ).date()
        if explicit:
            closing = parsed.isoformat()
        else:
            flags.append("year_missing")
        if header and (
            (parsed.month, parsed.day) != (header.month, header.day)
            or (explicit and parsed != header)
        ):
            flags.append("application_and_header_differ")
    if gap is not None and gap != 1:
        flags.append("outside_observed_pattern")
    if early:
        flags.append("early_closure_possible")
    return dict(
        end=end,
        valid_through=valid,
        application_wording=wording,
        explicit_application_day=closing,
        gap_days=gap,
        flags=flags,
        confirmed_cutoff=None,
        requires_review=any(
            f in flags
            for f in ("application_and_header_differ", "outside_observed_pattern")
        ),
    )


def check():
    x = project("2027-01-25", "2027-01-26", "26th January", early=True)
    assert (
        x["requires_review"]
        and x["explicit_application_day"] is None
        and len(x["flags"]) == 3
    )
    assert project(None, "2027-01-26", None)["explicit_application_day"] is None
    assert project("2027-01-25", None, "25th January 2028")["requires_review"]
    assert project("2026-11-15", "2026-12-01", None)["requires_review"]
    assert not project("2027-01-25", "2027-01-26", "25th January 2027")[
        "requires_review"
    ]
    assert project(None, None, "29th February")["explicit_application_day"] is None
    assert project(None, None, None)["confirmed_cutoff"] is None


if __name__ == "__main__":
    check()
    if len(sys.argv) > 1:
        rows = json.load(open(sys.argv[1]))
        results = [
            project(datetime.strptime(h, "%d %B %Y").date().isoformat(), v, p)
            for company, key, v, h, p in rows
        ]
        print("gaps", Counter(r["gap_days"] for r in results))
        print("flags", Counter(f for r in results for f in r["flags"]))
        print("review", sum(r["requires_review"] for r in results))
```
