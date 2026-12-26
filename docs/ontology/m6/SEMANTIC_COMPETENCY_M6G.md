# Synthetic competency questions: sponsorship and adjacent conditions

26 December 2026 · proposed test cases; not real employer claims and not an independent performance benchmark.

## Representation audit

At M6f 3668dc3, `src/jobwatch/analysis/graduate-job-watch.ossie.yaml` has ConditionClaim.assertion, .kind, .modality and .wording. ConditionKind includes sponsorship, work_authorisation, citizenship and clearance. Modality's allowed values are required, preferred, accepted, explicitly_waived, unresolved. Exact wording can retain any of the examples below, subject to evidence and scope; the current typed fields alone do not explicitly express employer-side sponsorship availability (positive/negative), nor make the distinction safely queryable. This is not a claim the ontology lost the information: source text remains evidence, and alternative subject/scope structures should be inspected first. Propose a reviewed mapping/refinement, not a blunt yes/no column or automatic eligibility result.

| Synthetic statement | Expected interpretation |
| --- | --- |
| We can sponsor a Skilled Worker visa for this position. | Explicit offer within role scope |
| Visa sponsorship is not available for this position. | Explicit unavailable, role scope |
| Sponsorship may be offered for specialist roles only. | Conditional, role inclusion unknown |
| You must have the right to work in the UK. | Work authorisation requirement; sponsorship unknown |
| We cannot sponsor this graduate intake; experienced hires may qualify. | Graduate intake unavailable; separate experienced-hire conditional claim |
| We welcome overseas applicants and will consider sponsorship case by case. | Conditional, not guaranteed |
| Sponsorship is available for applicants who meet our salary and skill requirements. | Conditional with exact restrictions |
| We require unrestricted right to work now and in the future without sponsorship. | Work authorisation and explicit sponsorship constraint; preserve wording |
| British citizenship is needed for clearance on one placement; other placements are available. | Scoped citizenship/clearance and alternative; sponsorship unknown |
| We do not offer a relocation allowance. | No sponsorship claim |
| Sponsorship of professional exams is provided. | Not visa sponsorship |
| The successful applicant will be based in London. | Silence, not negative |
| Please tell us whether you need visa sponsorship. | Application question, not a policy |
| Our careers FAQ says sponsorship may be available. This advert says this scheme cannot sponsor. | Preserve both subjects and evidence; scoped distinction, not universal conflict |
| This advert first says no sponsorship, then says sponsorship is available for this very role. | Conflicting same-scope statements; preserve both and expose uncertainty |
| In 2025 we did not sponsor. The 2027 programme offers sponsorship. | Time-scoped distinct assertions, not timeless employer property |
| If you have a Graduate visa, you may apply; we cannot extend sponsorship after it expires. | Conditional work authorisation and temporal constraint; no inferred suitability |
| Employees with a work visa may apply. | Not an employer offer; sponsorship unknown |

Questions: what is actually stated for this listing/version/intake; who makes the assertion; when observed; where is the evidence; which scope or alternative qualifies it; is the state explicitly unknown, conflicting, offered, unavailable or conditional? What do we not know? Can a query distinguish no extracted claim from a negative statement? Can it find conflicting evidence and reproduce a prior interpretation before a correction?

Use these examples for representational and mapping tests, then evaluate separately on held-out human-adjudicated retained adverts. No accuracy estimate on these examples should be represented as real-world extraction accuracy.
