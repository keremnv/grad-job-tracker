# Codebook: sponsorship and adjacent conditions

Version 1, 26 December 2026. Written from the synthetic cases and development employers only, before any test advert was read.

A label records what **this advert says**, read in full context. It never records what is probably true of the employer.

## Units

One label per distinct reading in an advert: `kind`, `value`, and an exact quote that carries it. Repeating the same reading adds nothing.
Two different values for one kind are both labelled.

| Kind | Values | Counts | Does not count |
| --- | --- | --- | --- |
| `sponsorship` | `offered`, `conditional`, `unavailable` | The employer sponsoring a visa or work permit | Exam fees, training, events, executive or financial sponsors, company-sponsored benefits |
| `work_authorisation` | `required`, `preferred`, `accepted`, `unresolved` | Right to work, permission to work, holding a named visa | Checks the employer will run, documents handled as part of the job |
| `citizenship` | same four | Nationality, citizenship, "US person" | Equal-opportunity lists, "citizen developer" |
| `clearance` | same four | SC, DV, CTC, BPSS, NPPV and other national security clearance or vetting | Customs clearance, vetting as a job duty, ordinary background checks |

## Rules

1. **Sponsorship is something an employer provides**, so it takes an availability. The other kinds bind the applicant, so they take a modality.
2. "Without requiring sponsorship", "unsponsored" and "must not need sponsorship" are labelled **twice**: `work_authorisation: required` and
   `sponsorship: unavailable`. The advert excludes relying on sponsorship, whoever's choice that is.
3. A right-to-work requirement alone says nothing about sponsorship.
4. `conditional`: the text leaves it open or restricts it. Examples: "may", "case by case", "for some roles", "not for every candidate", "if you meet the salary threshold".
   "Currently" or "at this time" alone does not make a refusal conditional.
5. An offer with an exception ("for the UK, not Spain") is `offered`, with the exception noted.
6. `unresolved` for the other kinds: the advert itself makes the requirement contingent ("some projects may need SC clearance").
7. Items in a list of requirements are `required` unless marked otherwise. Being eligible for clearance is `required`, with the eligibility wording noted.
8. Questions to the applicant, and questions left unanswered, are **mentions**, not readings. So is a heading with nothing under it.
9. Silence gets no label. It is never `unavailable`.

Notes record a **condition** (exact qualifying or excepting words) and a **scope** (exact words saying which roles, people or places it covers) when stated.

## Who labels

The coding agent that also wrote the rules reads each advert and labels it. That is one non-human reader, not independent adjudication. Test labels are written
after the rules are committed and before any rule output for those adverts is seen, then frozen by digest. A blank sheet for a human reader is produced from the same adverts.
