# C3 — Mapping document evidence to recruitment claims

Working proposal, 20 December 2026 · [C2 inputs](../c2/ANNOTATION_SCOPE.md) · [C1 targets](../c1/recruitment.ossie.yaml) · [Contracts](contracts.py) · [Checks](check.py)

## Agreed product direction · 20 December 2026

After two weeks unattended, a user should be able to discover potentially relevant opportunities, see material changes and deadlines, and inspect likely eligibility constraints with their evidence. Personal recommendations and final fit judgments belong to the investigating agent.

### Working implementation boundary

Compute a property continuously when delaying it until the next conversation could cause a missed opportunity, a missed change or an unreliable standing filter. Preserve enough context to investigate all other questions later.

- Maintain listing versions, attributable observations, explicit location and timing information, and evidence for stated requirements and preferences. Distinguish first observation from actual opening. Feed absence alone cannot establish closure.
- Surface uncertain matches for investigation. A conditional pathway, missing field or ambiguous qualification must not silently exclude a listing. When a relevant section changes and interpretation fails, expose the changed passage and mark its meaning unresolved.
- Give agents stable version references, contextual passages including headings and adjacent alternatives, source locators, timestamps and a way to compare versions. An agent can use these to develop a retrospective analysis. A general on-demand transformation service is outside the initial scope.
- Promote an agent-developed interpretation into continuous processing when it supports a recurring need and passes the same evidence, regression and replay checks as existing transformations.

### Acceptance scenario

Replay two weeks of observations with no interactive agent. Include a newly seen role, a moved deadline, a requirement softened to a preference, an alternative eligibility pathway and a listing missing from a feed. Check the resulting change summary against the source versions, including omissions and false exclusions. Then give an agent a previously unmodelled question and verify it can recover the relevant historical passages without refetching. This is a proposed test.

## Decision under test

Keep the document model and domain ontology separately designed. For each mapping declare the accepted cue and target kinds, destination fields, vocabulary mapping, revision and computational dependencies. Implement the interpretation in ordinary Python. Check compatibility when building the graph. Each execution returns candidates and unresolved mentions with shared context. Publication requires a separate decision.

The C2 link says which wording belongs with which value. C3 determines what the pair means for a listing version. A later decision determines if the resulting claim can support a search filter. For example, an explicit requirement may apply only to one pathway. Keep the original context accessible even when mapping succeeds.

| Input | C3 result | Consequence |
| --- | --- | --- |
| Required paired with 2:1 | QualificationClaim with required modality and UK_2_1 code | A candidate requirement. Scope still needs checking before excluding anyone. |
| Preferred paired with 2:1 | Same code, preferred modality | No hard filter. |
| Bare 2:1 or a conditional alternative in the test | Unresolved mentions | Keep available for contextual interpretation. No inferred eligibility. |
| The same grade under both labels | Two candidates marked for scope review | Preserve both readings. |
| Start date paired with June 2027 | TimingClaim with employment_start, original wording and month precision | Store 2027-06 alongside the candidate for now. C1 has no dedicated month field. |
| Application deadline paired with Midnight, 29th November 2026 | TimingClaim with closes and the stated calendar day | Preserve the wording. An exact cutoff instant remains unknown. |

### Responsibility and evidence

- C2 supplies CAS annotations. These two rules accept complete labelled lines only. The line guard intentionally repeats part of the C2 check to detect bad input during the experiment.
- C3 checks the referenced subset of the CAS type system and Ossie YAML, including selected field ranges, required claims fields and vocabulary values. The parser recognises one narrow syntax for enum constraints. Broader schema validation belongs with C4.
- Hamilton exposes possible dependencies. Both computations depend on the input document. Only qualification consumes the grade dictionary. The check compares declared inputs with graph ancestry in this two-node example. Ontology changes require rerunning validation explicitly.
- Run context records a fixture subject reference, source path, projection hash, recipe, transformation revision and dictionary hash where applicable. Cue, target and full binding carry quotes and Unicode code point offsets into the projection. These identify local evidence only. Fixture IDs stand in for resolved listing versions. The probe creates no database rows, durable assertion IDs or corrections.
- Retain Python as the initial implementation. Compare UIMA Ruta if patterns over CAS annotations become hard to maintain. SystemT is a useful reference for declarative extraction plans if rule sharing or optimisation becomes important. Neither engine was benchmarked here.

## What ran

Five synthetic qualification cases and a retained Graphcore paragraph supplied the six inputs. Both schema types and both computation paths were checked. Removing a field, changing its range, narrowing a vocabulary, adding a required property and renaming a CAS feature all failed validation. A cross-line reference and a wrong month raised errors. A mislabelled cue left its grade unresolved. The public substitute below exercises the same timing checks. These fixtures test behaviour by construction. They provide no population accuracy estimate.

## Reproduce without retained adverts

Use Python 3.12 with assertions enabled. In a disposable directory put probe.py and segmentation.jar from the [C2 instructions](../c2/README.md) and binding.py from [the scope experiment](../c2/ANNOTATION_SCOPE.md). Set REPO to the absolute repository root. The import generates the five qualification fixtures.

```sh
python -m pip install dkpro-cassis==0.12.0 beautifulsoup4==4.15.0 apache-hamilton==1.90.0 PyYAML==6.0.5
python - <<'PY'
from binding import test
test(5, "Start date: June 2027\nApplication deadline: Midnight, 29th November 2026",
     [("start date", "2027-06"), ("application deadline", "2026-11-29")])
PY
python "$REPO/docs/c3/check.py" "$REPO/docs/c1/recruitment.ossie.yaml" .
```

For a retained run, generate the C2 fixtures with binding.py --retained instead and append --retained to the check command. This flag selects the fixture metadata. Only use it with the specified C2 input.

## Before publication

1. Connect projected spans to SourceBlock and immutable document versions. Verify that the same quote in two sections resolves to the right occurrence after serialisation.
2. Compare the bound path with direct interpretation on identical held-out documents. Include inherited headings, alternative routes and early closure clauses. Measure correct scope, unsupported claims, false exclusions, abstentions and cost.
3. Preserve reduced date precision (e.g. 2027-06) and derive search bounds as needed. Compare the resulting constraints against generated PostgreSQL in C4. Keep correction and supersession history outside the mapper.
