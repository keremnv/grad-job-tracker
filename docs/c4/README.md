# C4 · Can the existing toolchain carry the recruitment ontology?

20 December 2026 · [C1](../c1/README.md) · [C3](../c3/README.md) · [Earlier D5 experiment](../D5_GENERATION_PROBE.md)

**Recommendation.** Keep Ossie as the domain source, ohi_linkml as importer, and LinkML gen-sqltables as the PostgreSQL generator for the tested C1 subset. Keep the five [C1 SQL supplements](../c1/supplements.sql) for this baseline. No new compiler. Treat generation as an input to migration review. The audit uses disposable clusters only.

## What survived

The [audit](audit.py) compares the source with LinkML attributes and the PostgreSQL 16.2 catalogue. It checks names, identifiers, scalar requiredness, scalar versus collection shape, expected storage types, enumeration values, primary keys and foreign keys for this schema. It detects known gaps by requiring the observed results below. A change in those results should trigger review.

- 20 entity types, 115 relationships including IDs, 66 mandatory scalar fields, 9 enumerations with 52 values.
- 20 entity tables plus 8 association tables. The associations add 8 owner columns for 123 columns in all. All 35 expected foreign keys present. Composite primary keys give collection members set semantics. The schema does not preserve their order or duplicates.
- All three variants preserved the four C3 detail payloads and 12 quote links in the fixtures. Catalogue equivalence covers only the tested properties. It says nothing about arbitrary Ossie expressions.

| Variant | Unique assertion links within each detail table | Offset-aware timestamp columns |
| --- | --- | --- |
| Generated directly | 0 of 8 | 0 of 7 |
| Add LinkML unique_keys to the intermediate schema, then generate | 8 of 8 | 0 of 7 |
| Direct generation plus C1-S01 through S05 | 8 of 8 | 7 of 7 |

The intermediate schema contains scalar references but lacks the inverse uniqueness of these OneToOne relationships. A small enrichment restores this in LinkML. It is an alternative to S02. Do not apply both. Keep S02 while PostgreSQL is the only consumer needing this repair. Revisit if another generator needs the same information. LinkML keeps datetime as a range. The generated SQL uses timestamp without time zone. For our absolute instants S01 remains necessary. Retain original zone information separately. See C1 for the equivalent-instant test.

S03–S05 are application safeguards, including replay order and observation shape. They would still need explicit specification in a custom compiler. Reject untested constructs such as derived_by in schema review until an implementation and regression test exist. This audit assumes the C1 idioms and does not enforce a general allowlist. Compare catalogues in CI. Raw script ordering varied for independent index statements across runs.

## What the candidate adapter must do

[export.py](export.py) executes the Python C3 contracts on synthetic C2 fixtures 0 and 5. [cases.sql](cases.sql) assigns test identifiers, maps run and dictionary references, and compares each detail field and linked quote to the projection. The separate C1 and C3 environments exchange JSON. No retained adverts are needed.

| Payload | Proposed destination |
| --- | --- |
| C3 detail fields | Typed C1 detail plus Assertion |
| Context, recipe and dictionary version | DocumentVersion, Execution, Transformation and input links |
| Cue, target and binding | EvidenceLocator and Assertion_support. Add explicit evidence roles or retain the versioned envelope if those distinctions must survive. |
| Month-only normalisation, scope review flag, unresolved mentions | Keep in a versioned candidate record before publication. C1 detail tables cannot reconstruct the entire envelope. Preserve month precision and derive filtering bounds as needed. |

The exercise maps selected data with synthetic IDs. It does not establish full envelope fidelity, listing identity, durable replay or automatic publication. The unresolved and scope-review paths need their own persistence tests.

## What generation cannot guarantee here

[findings.sql](findings.sql) is a batch diagnostic. A clean fixture produced zero findings. Even the supplemented schema admitted all six injected faults. The query identified the exact affected IDs for unsupported assertions, absent details, multiple detail types, invalid offsets, revision cycles and reversed dates. Two cycle members produce seven rows across six classes. The transaction rolls back.

For C6, put local checks such as date order and span shape in reviewed SQL. Run multi-record checks against the complete proposed publication before commit, with concurrency protection. Test concurrent writers, immutability, correct document scope, quote fidelity, evidence roles and historical replay separately. The diagnostic assumes every published assertion requires direct support. Revisit that rule for purely derived claims. The full recursive scan is a test oracle, with no production scaling claim.

## Reproduction

Use an unprivileged account, Python 3.12, a disposable directory and the pinned dependencies from C1 and C3. Make PostgreSQL 16.2 initdb and postgres available on PATH. Single-user mode creates temporary clusters without network listeners. Use only trusted local inputs. Keep assertions enabled.

1. Follow the C1 validation instructions to produce schema.yaml alongside recruitment.ossie.yaml. Copy supplements.sql and the four C4 files into the same working directory.
2. Generate synthetic C2 bindings as in C3. With the C3 environment active, run `python export.py /absolute/path/to/docs/c3 /absolute/path/to/bindings`. It writes cases.json.
3. With the C1 environment active and gen-sqltables on PATH, run `python audit.py`. Expect the three rows above and six detected defect classes per variant. The fault injection intentionally expects the current database to allow the examples. When constraints improve, change the tests to verify rejection at the earlier boundary.

Reconsider a compiler only if supported domain constructs repeatedly lose meaning across targets and the cost of maintaining narrow corrections exceeds owning a translation layer. Revisit the schema target if identity or publication requirements force a different physical model.
