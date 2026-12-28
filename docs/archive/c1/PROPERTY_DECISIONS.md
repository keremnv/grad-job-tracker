# C1 decision · Direct properties and assertions

20 December 2026 · Hybrid is the working default. Revisit with counterexamples from C2 and retrieval. [Model](recruitment.ossie.yaml) · [Alternatives and SQL checks](README.md)

**Can our understanding of this property change while the underlying evidence remains unchanged?** If yes, ask what must be corrected independently and whether users must recover the old answer. Changing a parser may also change a faithful projection. In that case version the projection and retain its source instead of recording a fictitious change by the employer.

## Checklist and answers

Use these questions in order. They diagnose what kind of history is needed. A majority vote would conflate a value copied verbatim with the interpretation that gives it meaning.

1. Is it an exact source value?
2. Does its lifecycle coincide with its containing version or record?
3. Is its source or origin unambiguous and recoverable?
4. Could plausible methods produce competing interpretations?
5. Could our understanding change with the evidence fixed?
6. Could it have independent effective time or scope?
7. Could distinct evidence support or contradict it?
8. Does it need independent correction or explanation?

Y = yes, N = no, C = conditional on the case. Each row describes a unit of information. In particular, the words inside a claim may be direct copies even though the claim itself needs a history.

| Unit and policy | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Copy · property of source version | Y | Y | Y | N | N | N | N | N |
| Record · system key, event or audit metadata | N | Y | Y | N | N | N | N | N |
| Projection · reproducible, versioned processing output | N | Y | Y | C | Y | N | N | C |
| Label · convenience display only | C | C | Y | Y | Y | C | C | N |
| Identity · independently evidenced link | N | N | C | Y | Y | Y | Y | Y |
| Interpretation · scoped reading of content | C | N | C | Y | Y | Y | Y | Y |
| Detail · value that travels with an assertion | C | Y | C | C | C | N | N | N |

A C in column 3 means the source might be a set of passages, mappings and external references. Record each one. An unresolved interpretation stays unresolved. An untraceable claim must not be promoted to an established fact.

## Application to the C1 properties

Every identifier ending in `_id` uses Record. A detail's `assertion` foreign key also uses Record. The groups below cover the remaining relationships. The unit in the policy column determines when to version the property.

| Type | Fields | Policy and rationale |
| --- | --- | --- |
| Employer | display_name | Label. A preferred spelling can change. Legal or historic name claims would need separate evidence. |
| Source | provider, scope_key | Record. Keep the original scope for each collection run when configuration changes. |
| RecruitmentListing | source, native_key | Record for source membership, Copy for the supplied key. Reuse of a provider key is an identity question. |
| DocumentVersion | content_digest, representation, derived_from | Record of an immutable representation and its origin. Normalisation changes create another representation. |
| ListingVersion | listing, documents | Record of what was captured together. Resolve other links separately. |
| ListingVersion | title, advertised_url, application_url | Copy when supplied verbatim. A constructed URL is a Projection. A claim that applications are open has its own evidence. |
| RecruitmentProgramme, RecruitmentOpportunity | programme_name, label | Label. Retain employer wording on the original version. Inferring that two annual intakes are the same programme is Identity. |
| Observation | listing, window_ref, run_ref, seen_version, observed_at, recorded_at | Record. Preserve the run receipt and original ordering. |
| Observation | outcome, coverage_ref | Projection from run membership and coverage policy. Retain its derivation and policy revision. A correction about coverage must not rewrite what was fetched. |
| EvidenceLocator | document, field_path, exact_quote, start_offset, end_offset, offset_unit | Record for the anchor and Copy for its quote. Different text views require their own anchors. |
| Transformation, Execution | definition_key, revision, operation, executed_at, input_documents, reference_versions | Record. Future executions refer to the new revision. |
| Assertion | about, basis, produced_by, support, derived_from, recorded_at, record_order, supersedes, revision_reason | Record of this specific assertion. Correct by issuing another assertion. |
| Assertion | effective_from, effective_until, scope_text | Detail. Changing validity or scope revises the assertion it qualifies. |
| IdentityClaim | status, employer, opportunity, programme | Identity. A corrected match need not invalidate unrelated qualifications. |
| ProgrammeMembershipClaim | status, opportunity, programme | Identity. Preserve the basis for the pairing and later disputes. |
| RoleClaim | kind, occupation_uri | Interpretation. Split the occupation mapping if it needs an independent review cycle. |
| TimingClaim | kind, wording, earliest, latest, precision_label, instant, zone_name | Interpretation per event or policy, with Detail fields. A rolling policy, deadline and early-closure warning can coexist. |
| LocationClaim | place, role, working_pattern | Interpretation per scoped offer. Split a separately stated working policy if it applies across offices. |
| QualificationClaim | modality, wording, degree_level, grade_comparator, classification_code, education_system, subjects, related_subjects, enrolment_condition, pathway_group, alternative_text, condition_text | Interpretation per pathway with Detail fields. Keep qualifying text with the grade. Separate independent requirements and preserve alternatives. |
| CompensationClaim | component, wording, lower_amount, upper_amount, currency, period | Interpretation per scoped component. Keep range, currency and pay period together. Split London and Manchester rates or base and bonus. |
| ConditionClaim | kind, modality, wording | Interpretation per condition. A citizenship condition and a clearance condition can be revised independently. |

**Granularity rule.** Give independent history to the smallest meaningful conclusion that can be independently supported, disputed or revised. Never split values that only make sense together. A flattened search result is a read projection and need not reveal the underlying storage complexity.

## Tests that could change the decision

- Keep a source title fixed, change the role classifier and recover both historical classifications. The title stays unchanged.
- Keep the source URL, correct a broken decoder and compare old and new projections. If independent disputes about that URL are common, promote verification to an assertion.
- Correct a heading interpretation. Revisit claims using that heading while leaving other claims intact. Include omitted claims when a new extraction rule broadens recognition.
- Keep a salary figure and currency together. Prohibit mixing two offices' figures. If independent corrections repeatedly require duplicating unrelated facts, split the unit.
- Compare direct properties plus version history, hybrid and universal assertions against the same retrieval questions before making performance claims. Record replay accuracy, explanation quality, writes, query cost and maintenance effort.
