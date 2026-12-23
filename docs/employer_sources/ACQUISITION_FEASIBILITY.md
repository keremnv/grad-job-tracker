# Can the priority employers be collected, and how do they map to the ontology?

23 December 2026. Analysis only: no code, schema or production change, and no ATS endpoint was called. "Ready" means the board address passes the existing adapter's own validation, not that a live collection succeeded.

## Answers

- **362 of the 880 priority names (41%) have a board an existing adapter accepts:** 202 on Greenhouse, Ashby, Lever or Workable, and 160 on Workday.
- **424 (48%) need a new adapter.** SmartRecruiters, Oracle and SuccessFactors would cover 201 of the 441 names without an adapter or a usable board.
- **Almost none of the 880 needs focused crawling to find its jobs.** That follows from how the list was made: it comes from ATS data. Crawling matters for employers outside it, such as the 9,703 gender pay gap names (86%) with no known board.
- **Postings join very well to boards, but only moderately to legal employers.** Join on the board address, never on the company name.
- **The ontology needs two small extensions:** external employer identifiers, and a link from an employer to its website and candidate boards.

## 1. The 880 priority employers

The 880 are distinct names, not employers. After I merged obvious duplicates (four MUFG names, for example) and removed recruitment agencies and non-UK matches, **about 780 employers** remain. That clean-up was one manual pass.

| Route | Names (880) | Employers (about 780) | What is needed |
| --- | ---: | ---: | --- |
| Ready: Greenhouse, Ashby, Lever, Workable | 202 | 188 | Official-site check, then activation |
| Ready: Workday | 160 | 144 | Same; collection may be incomplete (below) |
| Greenhouse with job links on the employer's own site | 17 | 15 | A reviewed URL pattern per employer |
| Supported system, board not identified | 60 | 32 | Find the board, usually from the careers page |
| No adapter, system known | 424 | 390 | New adapter |
| No usable posting or board found | 17 | 11 | Website lookup, then crawl if there is no board |

An employer with several routes is counted once, in the highest row. Of the 362 ready names, 59 rest on the two smaller postings files rather than a Stapply posting, so check those first.

### Limits on "ready"

- **Workday may miss jobs.** The adapter reads a sitemap that stops at 100 jobs. 108 of the 160 names have 100 or more postings worldwide, across all their sites. Only 18 of the 159 Workday sites found have a name suggesting a separate student or early-careers site, where the limit matters less.
- **Every employer still needs an identity check.** Activation requires proof from the employer's own site. The postings give a website for 99 of the 202 non-Workday names but only 5 of the 160 Workday names.
- **The activation cap is 60 boards and 6,000 postings by default.** Adding boards for 362 names is a capacity decision, not just configuration.
- **The new evidence-capturing collector supports Greenhouse only.** The other four adapters use the older collector.

### Which adapters to add

Each row counts employers not already covered by a row above it, out of the 401 without an adapter or a usable board.

| Order | System | Employers added | Running total |
| ---: | --- | ---: | ---: |
| 1 | Oracle Recruiting | 61 | 61 |
| 2 | SmartRecruiters | 60 | 121 |
| 3 | SuccessFactors | 60 | 181 |
| 4 | Teamtailor | 47 | 228 |
| 5 | BambooHR | 36 | 264 |
| 6 | iCIMS | 20 | 284 |
| 7 | Pinpoint | 19 | 303 |
| 8 | Avature | 12 | 315 |

The first three are almost equal, so choose by ease of access. **I would start with SmartRecruiters**, which I understand has a documented public postings API. I have not tested any of these endpoints. The remaining 86 employers are spread over many systems, including in-house ones such as Amazon, Apple, Meta, Tesla and TikTok.

## 2. What each dataset contains

| | Stapply postings | Stapply company inventory | Gender pay gap 2025 | GOV.UK organisations |
| --- | --- | --- | --- | --- |
| One row is | A job | A job board | A reporting legal employer | A public body |
| Rows | About 146,000 UK jobs, 9,500 names | 208,212 boards in 103 files | 11,212 | 1,274, of which 670 open |
| Employer identifier | None | None | `EmployerId` (all, unique); `CompanyNumber` (9,688, 86%) | `content_id`, `slug` |
| Employer website | `company_website`: 91–100% on Ashby, Lever, Workable and Eightfold; 76% SmartRecruiters; none on Greenhouse, Workday, Oracle or SuccessFactors | Rarely; Eightfold has `domain` | `CompanyLinkToGPGInfo`: 6,000 (54%), a report link | GOV.UK page, not a careers site |
| ATS provider | `ats_type` | File name | None | None |
| Board identifier | No column; read it from `url` | `slug` and `url` | None | None |
| Job identifier | `ats_id`, `global_id`, `requisition_id` | – | – | – |
| Other useful fields | Title, location, country, dates, `is_stale` | – | Industry codes, size band, former name | Parent, successor, status |

Traps found in the real files:

- **`company` in the postings is mostly copied from the inventory.** A name match between the two is not independent evidence.
- **Lever EU boards hold a full URL in `slug`** (70 rows). Taken literally, 42% of UK Lever postings fail to join.
- **Greenhouse EU boards look global in the inventory.** The region appears only in the posting URL.
- **Workable posting links omit the account.** The board must be looked up by company name.
- **Phenom has no `slug` column**, and Oracle, SuccessFactors and Workday need `url` because `slug` lacks the host.
- **`career_site` rows are sitemap addresses**, not boards.
- **The pay gap file names a responsible person.** Drop that column on import.

## 3. How reliable are the joins?

**Posting to board**, for UK postings:

| System | Board readable from job URL | Board found in inventory |
| --- | ---: | ---: |
| SmartRecruiters | 100% | 99.9% |
| Lever (after the EU fix) | 100% | 100% |
| Phenom | 100% | 100% |
| BambooHR | 100% | 99.4% |
| Oracle | 100% | 99.1% |
| Workday | 100% | 98.8% |
| Ashby | 100% | 97.6% |
| iCIMS | 100% | 91.4% |
| Greenhouse | 82.5% | 80.7% |
| SuccessFactors | 100% (host only) | 78.1% |
| Pinpoint | 100% | 64.2% |
| Teamtailor | 100% (host only) | 33.6% |
| Workable | 0% | By name: 629 of 832 companies match one board |

- **Greenhouse:** 241 companies link to their own site. The existing adapter rejects a board containing such links until its pattern is reviewed, as four already are (Stripe, for example).
- **Teamtailor and SuccessFactors:** many sites use the employer's own address, which the inventory often lists differently. The posting URL is still usable.
- **Joining by name is worse.** On Workday, 145 of 1,172 names match several boards. That is normal for one employer with several sites, but a name alone cannot pick the right one.

**Posting to legal employer (gender pay gap):**

- 1,278 of 9,497 company names (13%) match a pay gap employer by name or domain. Most of the rest are too small to report, foreign, or use a different legal name.
- 160 one-to-one name matches also had a domain on both sides. 112 agreed. I read 45 of the 48 that didn't, and at least 8 were different employers, such as Wise and The Wise Group. The others were mostly one employer with two domains.
- Matching after removing only legal suffixes gave about 2 clear errors in 94. Also removing words like "Group" or "UK" gave about 6 in 66.
- **So:** accept a suffix-only name match when the domain agrees, and send everything else to review.

**Posting to GOV.UK:** only 21 public bodies match by name. Most recruit through Civil Service Jobs, so this list supplies names, not vacancies.

## 4. Mapping to the ontology

This targets the v0.2 model and its physical tables (migration 0016 on `qualify/m5-pg17`), which are not deployed.

| Dataset item | Existing concept | Notes |
| --- | --- | --- |
| Dataset file | `Resource`, with a monitoring `AcquisitionPlan` | Already allowed for a resource |
| Each download | `AcquisitionRun`, `FetchAttempt`, `CapturedRepresentation`, `DocumentVersion` | For Stapply, keep only the UK extract and its hash; the full file is 4.6 GB |
| Row used as evidence | `EvidenceLocator` | Points to the row in that version |
| Employer | `Employer` | One per recruiting organisation, created only after matching |
| "This row is that employer" | `Assertion` and `IdentityClaim` | Has candidate, accepted, disputed and rejected states |
| Inventory board | `Resource` and `DiscoveryOutcome` (`candidate_source`) | Never a `Source` until verified |
| Verified board | `Source` (`provider`, `scope_key`, `associated_employer`) | Lever EU and Greenhouse EU set `region` |
| Careers page | `Resource` and `DiscoveryOutcome` (`recruitment_hub`) | |
| Posting from Stapply | Evidence only | Not a `RecruitmentListing` until seen at the employer's own board |
| "Has early-career titles" | `AcquisitionDecision.reason` | A scheduling reason, not a fact about the employer |
| Size, industry, pay gap figures | Leave in the source document | Query when needed |

### Necessary extensions

1. **`EmployerIdentifierClaim`**: a typed claim about an employer with `scheme` (such as `companies_house`, `gpg_employer`, `govuk_content_id`), `value` and `status`.
   - *Why:* `Employer` has only an internal ID and a display name. Without this, yearly refreshes must match by name again. One employer may hold several company numbers, which covers groups like PwC without modelling corporate structure.
2. **An optional `employer` on `DiscoveryOutcome`, plus one new kind, `employer_website`.**
   - *Why:* an outcome can currently point to a source, listing or opportunity, but not an employer. "This is probably Monzo's board" or "this is its official site" cannot be recorded before verification. Status, evidence and supersession already exist there, so no new class is needed.
   - The unmerged `feat/m2-identity-verification` branch adds a similar `employer_id` to `discovered_boards`. Settle on one approach; both branches also use migration number 0016.

### Operational changes, not ontology changes

- `sources` accepts only the five current providers, so each new adapter needs a constraint change.
- `discovered_boards` accepts Greenhouse, Ashby, Lever and Workable, **not Workday**. The 160 Workday names cannot enter the current discovery queue.

### Considered and not needed

- **Corporate hierarchy:** several identifiers per employer are enough for now.
- **An alias class:** name variants stay in the evidence behind each identity claim.
- **An ATS provider class:** `Source.provider` is sufficient.
- **An employer priority score:** it would conflict with the project's rule against stored aggregate judgements.
- **A third-party posting class:** those rows are leads and evidence.

## 5. Suggested order of work

1. Decide on the two extensions and reconcile them with the identity branch.
2. Import the inventory and pay gap data as evidence, with candidate boards only.
3. Verify and activate the 202 non-Workday names in batches, raising the cap deliberately.
4. Allow Workday into the discovery queue and measure how much the 100-job limit loses.
5. Add SmartRecruiters, then Oracle and SuccessFactors, after testing access and terms.
6. Crawl official sites for the unresolved names, then for pay gap employers with no known board.

## Method and limits

- Postings were read on 23 December 2026 from all 46 systems with UK data, using only the needed columns. Counts vary slightly between runs because the source is live.
- Board addresses were checked with the repository's own parsing and link rules, offline.
- About 40 early-career postings had changed since the 880 list was made and were left out.
- The manual rulings on duplicates and agencies are not included here because they list employers from a file whose licence is unclear. Counts are in `acquisition_feasibility.json`.
