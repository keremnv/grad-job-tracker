# Semantic extraction and retrieval: sponsorship and related conditions

Workstream C of [M6g](../AGENT_HANDOFF_M6G.md). 26 December 2026, branch `exp/m6g-semantic-retrieval`, from `8b40136`. Offline only. Nothing is deployed, migrated or merged.

## Outcome

An advert's sentence about sponsorship now becomes a typed, versioned claim that an agent can query and trace back to the exact words. The slice covers four conditions: sponsorship, right to work, citizenship and clearance. It ran on all 11,070 retained listing versions in a disposable copy of the 22 December backup.

**Recommendation:** adopt the condition claims, after a person has checked a sample of the labels. Next, extract degree and grade requirements the same way.

- **The structure helps more than the extraction accuracy does.** On adverts nobody had read, claims scored F1 0.94, against 0.76 for a local embedding classifier and 0.74 for a careful regular expression. On wording never seen before, the recall lead over the expression is small: 25 of 29 statements against 22.
- **Claims give an agent the evidence at the reading cost of a search snippet.** Both are about 230 characters. The claim contained the labelled statement in 90 of 93 cases, the snippet in 40.
- **Silence stays separate from refusal.** 93% of current listings say nothing we recognised about sponsorship. The database reports that as `no_statement_found`, never as a refusal.

The labels come from the coding agent that wrote the rules. They were made before seeing any output, but they are not an independent human judgement.

## What changed in the ontology

Ossie v0.6 changes one concept, `ConditionClaim`, which has never had a stored row.

| Change | Reason |
| --- | --- |
| New `availability`: offered, conditional, unavailable | Sponsorship is something the employer provides. The old `modality` (required, preferred…) describes what binds the applicant and could not say "not offered". |
| `modality` becomes optional, and exactly one of the two is set | Sponsorship always has an availability. Every other kind always has a modality. The database enforces both. |
| New optional `condition_text` | Holds the exact limiting words, such as "unless you already work here". `QualificationClaim` already has this field. |

Alternatives considered:

- **Add offered/unavailable to `Modality`:** one list would mix two different questions.
- **Put polarity in the kind** (`no_sponsorship`): every new value would double the kinds.
- **A separate provision concept:** cleaner in theory, but it duplicates evidence and history handling for one kind of fact.
- **Typed scopes and linked alternatives:** deferred. Exact scope words were enough in 10 of 12 labelled cases, and one advert in 164 needed linked alternatives.

## How it works

1. **Annotate.** `condition_cas.py` marks each sentence with its target, cue, qualifier, scope and a reading such as `refusal`, `hedged` or `question`. This describes wording only.
2. **Map.** `condition_mappings.py` holds a versioned table from reading to claim value, checked against Ossie. A reading missing from the table stays visible as an unanswered mention.
3. **Store.** Claims, exact quotes with offsets, scope and provenance go into the existing assertion tables. Every claim is about one listing version.
4. **Read.** Four views in an [unnumbered SQL proposal](../../../../sql/postgresql/proposals/condition_claims_v06.sql) give claims, evidence, interpretation history and a state for each listing.

The state is one of `stated`, `conflicting`, `differs_by_scope_or_condition`, `mentioned_without_answer`, `no_statement_found`, `no_text_to_read` or `not_analysed`.

Opposite statements are both kept and reported as conflicting. Withholding them would look like silence.

## Extraction results

Employers were split by hash before any text was read: 25 for development, 32 held out. Development used older adverts as well. The [codebook](semantic/CODEBOOK.md) was written first, and samples, labels and code were committed before each run.

| Held-out run | Adverts, employers, labels | Claims | Embedding classifier | Regular expression | M6 keyword patterns |
| --- | --- | ---: | ---: | ---: | ---: |
| Round 1, version 1 | 103, 27, 53 | **0.82** | 0.77 | 0.73 | 0.42 |
| Round 2, version 2 | 61, 9, 40 | **0.94** | 0.76 | 0.74 | 0.48 |

Values are F1 on (kind, value) per advert.

- **Round 1 did not show a clear lead.** Against the classifier the difference was +0.055 (95% interval −0.06 to +0.22), and against the expression +0.09 (−0.02 to +0.19). Development data had scored 1.00, which was far too optimistic.
- **Round 2 used unread wording from employers already in round 1.** The rules, the classifier and the expression were all corrected with round 1 first. Claims scored precision 0.97 and recall 0.90 (F1 interval 0.82 to 0.99, resampling employers). With nine employers, that interval is rough.
- **New wording only:** claims found 25 of 29 statements, the expression 22 and the classifier 19. Across all 61 adverts they made 1, 8 and 9 false claims.
- **Known misses in version 2:** encouragement ("particularly interested in applicants who…"), preference stated only by a plain-text section title, and "with the right to work there".
- **Quotes:** all 89 correct claims contain the labelled words. All 15,263 stored evidence spans match their source text.
- **Weakest field:** `condition_text` held the labelled qualifier in 24 of 38 cases. Most misses are "eligible for" wording; five are in the following sentence. The claim's full sentence is always kept, so the first group loses no text.
- **Silent adverts:** 16 were read in full with nothing missed. A wider word search over all 2,662 held-out silent adverts found one missed right-to-work statement.

## Retrieval results

164 held-out adverts from 27 employers. Each cell shows correct answers out of adverts returned.

| Question | True answers | Claims | Regular expression | Full-text search | BM25 | MiniLM sentences |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Which refuse sponsorship? | 15 | 15 / 15 | 10 / 10 | 5 / 5 | 7 / 15 | 10 / 15 |
| Which offer it, fully or conditionally? | 3 | 3 / 3 | 3 / 10 | 3 / 12 | 2 / 3 | 1 / 3 |
| Which need the right to work but do not mention sponsorship? | 24 | 23 / 23 | 15 / 16 | 15 / 83 | 2 / 24 | 6 / 24 |
| Which need, or may need, clearance? | 30 | 30 / 31 | 30 / 31 | 24 / 28 | 24 / 30 | 2 / 30 |
| Which only prefer clearance? | 4 | 3 / 3 | 3 / 3 | 2 / 7 | 1 / 4 | 1 / 4 |
| Which need a nationality or citizenship? | 3 | 3 / 3 | 2 / 2 | 3 / 67 | 1 / 3 | 1 / 3 |

BM25 and MiniLM were cut at the true number of answers, which a real agent would not know. Most of these adverts were in round 1, so this table flatters version 2. On round 2 alone, claims answered "does this listing sponsor visas?" correctly for 61 of 61 adverts, the classifier 60 and the expression 56; only six of those adverts state an answer.

This measures what each method hands to an agent. No language model was run, because none was approved for this work.

| Whole-corpus query | Median |
| --- | ---: |
| Current refusals, from claims | 20 ms |
| State of one listing | 1.9 ms |
| Sponsorship state of every version | 470 ms |
| Full-text search | 13 ms |
| BM25, prefiltered / full | 127 ms / 2.1 s |

The first version of the views took 34 seconds for current refusals. The rewrite gives identical results on all 44,280 rows.

## What history and scope showed

- **Statements change.** Seven listings gained a sponsorship refusal in a later version and two lost one. Older claims stay readable but are marked as not current.
- **Employers are not uniform.** Three employers offer sponsorship on some current listings and refuse it on others. A company-wide field would be wrong for them.
- **Interpretations can change safely.** Changing the mapping on 575 versions re-ran only the mapping step, reused every earlier result and kept the old claims.

## Cost

| Measure | Result |
| --- | --- |
| Annotate and map one advert | 1.7 ms median, 15 ms at the 95th percentile |
| Full first run including storage | about 60 ms per version, or 5.3 minutes for the corpus with four workers |
| Database growth | 350 MB to 570 MB for 11,070 versions |
| Largest part | The text projection, shared with the other claim families and stored twice |
| Ontology parsing | 91 ms per listing before, now once per process |

## Where the architecture earns its place

- **Keep the claim tables, exact evidence, listing versions and explicit states.** They answer questions that search cannot: complete lists, silence, conflict, change over time and proof.
- **Keep wording separate from meaning.** The mapping can be reviewed and changed without touching the text rules.
- **The UIMA file format itself showed no measured benefit.** Annotation is so fast that caching it saves little. The separation matters; the XML file is a convenience for inspection.
- **For one fact at one moment, a good regular expression gets much of the way.** The extra structure pays off when several facts, versions or corrections matter.

| Ontology part | Recommendation | Evidence |
| --- | --- | --- |
| `ConditionClaim`: the four kinds here | Populate | This report |
| `QualificationClaim` | Populate next | 49% of the 320 current adverts that screening keeps mention a degree or grade. M5 produced no claims. |
| `TimingClaim`: closing and rolling dates | Then this | 15% mention them |
| `TimingClaim`: graduation window | Small, but answers L1 directly | 4% mention one, from six employers |
| Other `ConditionKind` values | Keep unpopulated | Years of experience 12%, duration 2%; no question needs them yet |
| Typed scope, linked alternatives, employer-wide claims | Do not add yet | One advert in 164 needed alternatives; employers vary by listing |
| `assertion_support` | Consider adding each quote's role | The table cannot say which quote is the statement and which is a heading |

The percentages are keyword mentions, not checked claims. Identity, programme and role claims were not tested here, so this gives no reason to drop them.

## Other directions

1. **Show conditions beside screening results**, with the quote, and never as a suitability score.
2. **Alert on change**, such as a listing that starts refusing sponsorship.
3. **Analyse only current adverts that screening keeps** at first. That is 320 adverts instead of 11,070 versions.
4. **Use the embedding classifier as a second reader.** Disagreements with the rules would make a short, useful review list.

## Limits

- One non-human reader made all labels. Agreement with a person is unknown.
- Few examples of some values: three offers or conditional offers, three citizenship requirements.
- Adverts were sampled by distinct wording, so scores describe wording variety. Weighted by how many adverts use each wording, round 2 F1 is 0.96.
- English only, and only employers already in the tracker.
- If an older mapping is run again, its stored result is reused and does not become the latest. Choosing the current mapping should be an explicit setting.

## Decisions for the owner

1. **Check labels.** A blank private sheet covers the 164 adverts; [`agreement.py`](semantic/agreement.py) compares it with the frozen labels. About 40 adverts would already be informative.
2. **Approve the v0.6 change**, so the SQL proposal can get a migration number at integration.
3. **Choose the first production scope.** I suggest current adverts that screening keeps.
4. **Decide whether agents may read the new views.** They have no access now.

## Integration note

- **Changed:** `analysis/{contracts,nodes,runtime,postgres}.py` and the packaged Ossie model.
- **New:** `analysis/condition_{cas,mappings,store}.py`, the SQL proposal, `tests/test_conditions.py`, `tests/postgres/test_condition_claims.py` and `semantic/`.
- **Default behaviour is unchanged.** Conditions run only when a caller asks for `outputs=('conditions',)`, and that needs the SQL proposal applied first.
- **Conflicts to expect:** any branch that edits those four modules or the Ossie file. Editing them also gives every analysis step a new revision, so earlier results are recomputed. The 22 December backup holds none.
- **Dependencies:** no new package. Migrations 0016 to 0020 must be present.
- **Shared registers were not edited.** Add this workstream there at integration.

Tests, files and commands are in the [reproduction guide](semantic/README.md).
