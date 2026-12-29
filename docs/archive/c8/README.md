# C8 · How much interpretation should run at ingestion?

20 December 2026 · Offline comparison and read-only discovery audit

## Decision

Extract explicit dates with their stated precision, positive evidence of rolling recruitment, explicit statements of no fixed date and grade mentions. Keep the source wording, heading, location and programme context available. Send exceptions for review. An absent year stays absent. A grade mention alone cannot establish an eligibility rule. Early closure language is compatible with a stated date.

The first practical change to C3 should be a scope check and a distinction between no fixed date, rolling intake and missing evidence. Keep all three available to agents. Only promote supported and correctly scoped claims. C8 has no publication path.

## Design and results

Two SQL snapshots select cue windows in retained descriptions. The development title substring filter matched 328 records including incidental matches such as internal. A stricter early-career word filter matches 303 of those. The development set includes up to four hits per record. The second set takes the first cue on other titles preselected for deadline or grade wording. The first context rules were written before inspecting this second set. Employers overlap. Both samples favour specific phrases.

I assigned reference labels by reading the marked windows. There was no independent adjudication. Exact matches require the calendar value and precision or the expected category. The baseline takes the first supported date after the cue. Both arms recognise numeric grade cues. Context adds rules for opening dates, ongoing intake, offer deadlines and exceptions. Revised adds explicit no-fixed-date wording, local exception scope and a placement guard.

| Sample | Distinct employer/windows | First date | Context | Revised after inspection |
| --- | ---: | ---: | ---: | ---: |
| Development, 192 records, 11 employers | 126 | 81 | 126 | 126 |
| Other titles, 76 records, 6 employers | 43 | 19 | 20 | 43 |

With repeated windows counted, scores were 162/236, 236/236 and 236/236 on development and 20/76, 27/76 and 76/76 on other titles. Exact duplicate removal still leaves similar templates. The revised numbers measure regression coverage only.

- On development, 14 of 55 distinct dated windows had an opening date selected by the baseline. A further opening date had no stated closing day, and one location exception required review.
- On other titles, context missed all 22 distinct no-fixed-date statements (48 occurrences). Salary wording triggered one unnecessary review. The first-date baseline got all 13 date windows right in this sample.
- All 15 distinct grade windows in development were positive mentions. This provides no estimate of grade false positives, modality or eligibility accuracy.

This measures interpretation conditional on a marked cue. SQL strips tags and loses structural evidence. The experiment does not measure whole-document recall, C7 CAS accuracy, exact times, coverage of arbitrary formats or superiority over the existing production extractor. Before publication, evaluate full documents from unseen employers with negative examples, grade alternatives and location-specific exceptions through the actual C7 path.

## Reproduction

Run python -m unittest in docs/archive/c8 with Python 3.12 for ten synthetic cases. For the original data, execute sample.sql and test.sql separately against the same private snapshot. Export ordered arrays of rows as JSON, including all pages. Then run

```sh
python evaluate.py sample.json labels.tsv
python evaluate.py test.json test.tsv
```

The TSVs contain SHA-256 of the marked normalised window, reference label and frequency. Advert text and record identifiers are excluded. A changed snapshot requires relabelling. Do not treat mismatched fingerprints as errors in extraction.

## Discovery and acquisition come next

The coverage.sql snapshot found 60 monitored sources. Three Lloyds Workday sources last succeeded on 1 December and failed on 20 December. Inspect collector failures and preserve uncertainty about listings during the gap.

Of 209 UK-relevant boards without a source link, ten had priority vacancies. A whole-word early-career title check found 22 candidate records on 14 boards without linked postings. Six were priority and 16 were review. Probing only boards with priority vacancies would include seven of the 22. Titles do not establish relevance, uniqueness, eligibility or current availability.

First compare priority-only selection against a union with title-based review. Replay at equal request budgets and add a small deterministic sample from the 6,391 unprobed boards without source links. Verify board identity, pagination completeness and retained source structure. Count verified unique relevant opportunities per request, missed opportunities on a reviewed reference set, time to detection and failed or partial fetches. Keep discovery deterministic and separate source activation from candidate ranking.
