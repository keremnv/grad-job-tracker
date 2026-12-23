# Employer population sources for Graduate Job Watch

Investigated 23 December 2026. Read-only: no paid APIs, no accounts created, no production changes and no crawler.

## Recommendation

Build the employer population from **three free, downloadable sources**, and use the visa sponsor register to look employers up.

| Step | Source | What it adds | Reference employers found | Distinct names |
| --- | --- | --- | ---: | ---: |
| 1 | Stapply job postings, filtered to UK jobs, with its board directory | Employers hiring in the UK now, usually with a careers URL | 101 of 129 | 10,791 |
| 2 | Gender pay gap data | Employers with 250+ staff that use their own careers site | 118 of 129 | 20,799 |
| 3 | GOV.UK organisations API | Government departments and agencies | 122 of 129 | 21,357 |
| Lookup | Register of licensed visa sponsors | Confirms a UK legal entity; adds Citadel and Oxford Ionics | 124 of 129 | 134,153 |

Each row includes the ones above it. Row 1 also includes two smaller postings files used as a cross-check; they added about 1,600 names but no reference employers, so Stapply alone is enough.

- **Do not crawl the sponsor register as a list.** It adds about 113,000 names for two more reference employers, and only 3% of its names have a current UK posting in the data.
- **Crawl in order of evidence:** first the 880 names with a UK graduate, intern or placement title, then other UK-hiring names, then pay gap employers in relevant industries (2,024 of 11,212), then the rest.
- **Read a few graduate lists by hand once a year:** TARGETjobs UK 300, the Cambridge Computer Science supporters list and Gradcracker. They are the best check on relevance, but their terms or structure do not suit automated copying.

## Main findings

1. **The ATS directory the project already uses has grown a great deal.** The project reads three of its CSVs (Greenhouse, Ashby and Lever). It now covers over 60 systems and 195,252 boards, including Workday, SuccessFactors, Oracle, SmartRecruiters, iCIMS, Phenom, Avature and Eightfold.
2. **The same publisher releases every posting it collects, under CC0.** Each job has a country code. This replaces blind probing of boards to see whether they hire in the UK. Reading only the needed columns costs about 54 MB for the 19 largest relevant systems, against 4.6 GB for the full file.
3. **About half of the early-career names are outside the systems the project can collect.** 439 of 880 use Greenhouse, Ashby, Lever, Workable or Workday, which have adapters. The other 441 don't, led by SmartRecruiters, Oracle and SuccessFactors.
4. **No source states "recruits graduates in the UK" at scale.** Job titles are the best automated evidence. December also understates it, because many autumn schemes have closed.

## How coverage was tested

I wrote a reference set of 129 employers before testing any source (`reference_employers.psv`): major schemes 18, finance and quant 20, engineering and defence 26, startups 24, Manchester and regional 20, and public bodies or employers with their own recruitment systems 21.

A match needs the same normalised name, a listed alias or the same web domain. I checked generic names and near misses by hand; changed verdicts are in `analysis/rulings.py`.

| Source | Names | All (129) | Major (18) | Finance (20) | Engineering (26) | Startup (24) | Regional (20) | Public/own site (21) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Sponsor register | 120,386 | 115 | 18 | 16 | 22 | 22 | 18 | 19 |
| ATS board directory (worldwide) | 172,937 | 105 | 16 | 19 | 20 | 21 | 14 | 15 |
| UK postings, all files | 10,791 | 101 | 15 | 18 | 20 | 21 | 12 | 15 |
| Gender pay gap | 11,218 | 98 | 18 | 12 | 21 | 11 | 19 | 17 |
| Innovate UK projects | 18,712 | 63 | 14 | 4 | 23 | 9 | 4 | 9 |
| Disability Confident | 19,192 | 61 | 17 | 5 | 17 | 2 | 10 | 10 |
| Modern slavery registry | 14,491 | 58 | 15 | 7 | 16 | 3 | 9 | 8 |
| GitHub early-career lists | 869 | 55 | 8 | 12 | 12 | 9 | 5 | 9 |
| UK postings, early-career titles | 880 | 50 | 9 | 14 | 12 | 5 | 3 | 7 |
| ISE members | 640 | 42 | 13 | 6 | 11 | 0 | 5 | 7 |
| Gradcracker | 363 | 37 | 11 | 2 | 17 | 0 | 2 | 5 |
| TARGETjobs UK 300 | 148 | 33 | 16 | 6 | 6 | 0 | 1 | 4 |
| ADS members | 2,313 | 28 | 5 | 1 | 15 | 1 | 5 | 1 |
| GOV.UK organisations | 668 | 14 | 1 | 2 | 2 | 0 | 0 | 9 |
| Investor and spinout portfolios | 1,029 | 7 | 0 | 0 | 0 | 6 | 1 | 0 |

The board directory row only shows that a board exists somewhere. It is not evidence of UK hiring.

### Check against independent graduate lists

I chose the reference set, so I also tested the recommended three sources against lists compiled by others. These use automatic matching only and are lower bounds.

| Independent list | Size | Three sources | With sponsor register and Innovate UK |
| --- | ---: | ---: | ---: |
| TARGETjobs UK 300 | 148 | 120 (81%) | 129 (87%) |
| Gradcracker | 363 | 211 (58%) | 246 (68%) |
| Cambridge Computer Science supporters | 85 | 51 (60%) | 62 (73%) |
| Project's own watchlist | 44 | 38 (86%) | 40 (91%) |

Checking the 28 UK 300 misses by hand found 15 more under a different legal name, giving **135 of 148 (91%)**. Most of the rest are scheme or service names, law firms or charities. Gradcracker's misses include similar name differences, but also many small engineering firms that are truly absent.

### Overlap

Share of each row's names also found in the column source:

| | UK postings | Sponsors | Pay gap | Innovate UK | Board directory |
| --- | ---: | ---: | ---: | ---: | ---: |
| UK postings | – | 32% | 11% | 6% | 81% |
| Early-career postings | 100% | 41% | 22% | 14% | 83% |
| Sponsor register | 3% | – | 4% | 3% | 5% |
| Gender pay gap | 11% | 45% | – | 12% | 14% |
| Gradcracker | 38% | 47% | 39% | 29% | 44% |
| TARGETjobs UK 300 | 57% | 65% | 57% | 29% | 66% |

Postings and pay gap data complement each other: only 11% of pay gap employers appear in the postings. The full matrix is in `coverage.json`.

### Domains and careers URLs

| Group | Names | Official domain found | Has a known job board |
| --- | ---: | ---: | ---: |
| Early-career postings | 880 | 408 (46%) | 728 (83%) |
| All UK postings | 10,791 | 4,239 (39%) | 8,733 (81%) |
| Gender pay gap | 11,218 | 7,452 (66%) | 1,515 (14%) |

Domains come from joining the pay gap, modern slavery, Open Company Graph, Wikidata and postings files. Pay gap and modern slavery links point to a report, so a domain can belong to a parent group or a document host. **Pay gap employers without a board are where focused crawling adds the most:** their official site is the only route to their vacancies.

## Blind spots

- **Reference employers missed by the three sources:** Citadel, Da Vinci, Google DeepMind, Oxford Ionics, Peak AI, Plextek and Spirent.
- **Employers with their own careers site and under 250 staff.** Neither postings nor pay gap data sees them. This affects specialist engineering, consultancies and small quant firms most.
- **Regional employers.** Postings alone found 12 of 20; pay gap data raised this to 19. The postings do contain 1,291 employer names with jobs in the Greater Manchester area.
- **Small startups.** Boards on Ashby, Greenhouse or Workable are well covered. Startups that hire by email or LinkedIn are not.
- **Schemes named differently from the employer,** such as Fast Stream, Nuclear Graduates and the NHS management scheme. Add these by hand.
- **Armed forces and intelligence agencies,** which use their own recruitment sites.
- **University spinouts.** The official register (2,307 spin-outs) blocks automated requests, so I could not inspect its records.
- **Career-fair exhibitors.** The Manchester list needs a student login, and I found no public list at the Imperial, Cambridge or Warwick addresses I tried.

**Source completeness is not population completeness.** The pay gap file is close to complete for employers legally required to report, yet covers few startups. The postings file is broad but limited to systems the publisher knows. The true number of UK employers recruiting graduates is unknown, so the percentages above are recall against test lists, not the share of all such employers.

## Prioritised shortlist

| Priority | Source | Use | Effort | Watch for |
| ---: | --- | --- | --- | --- |
| 1 | [Stapply postings](https://data.stapply.ai/) and [board directory](https://github.com/kalil0321/ats-scrapers/tree/main/ats-companies) | Bootstrap, weekly refresh, ongoing discovery | Low | Single publisher; keep a dated copy. CC0 covers the compilation, not advert text |
| 1 | [Gender pay gap data](https://gender-pay-gap.service.gov.uk/viewing/download) | Bootstrap, yearly | Low | Legal names; drop the named responsible person |
| 1 | [GOV.UK organisations](https://www.gov.uk/api/organisations) | Bootstrap, yearly | Low | Exclude closed bodies |
| 1 | [Sponsor register](https://www.gov.uk/government/publications/register-of-licensed-sponsors-workers) | Lookup | Low | File address changes each release |
| 2 | [Modern slavery registry](https://modern-slavery-statement-registry.service.gov.uk/download), [Open Company Graph](https://huggingface.co/datasets/locaihost/uk-companies-with-websites), [Wikidata](https://www.wikidata.org/wiki/Property:P2622) | Domains, company numbers | Low | Check the domain belongs to the employer |
| 2 | [Innovate UK projects](https://www.ukri.org/publications/innovate-uk-funded-projects-since-2004/) | Specialist engineering and deep tech | Low | Filter to recent grants; confirm the licence |
| 2 | [Y Combinator list](https://github.com/yc-oss/api) and investor portfolios | Startups | Low | Only 7 reference employers; no reuse grant on portfolio pages |
| 2 | [Reed API](https://www.reed.co.uk/developers/jobseeker) | Finding employers with no known board, using its graduate and direct-employer filters | Low | Needs a free key, so yield is untested |
| 2 | UK 300, Cambridge supporters, Gradcracker, ISE | Yearly manual check | Manual | Do not copy or republish the lists |

## Source inventory

41 sources are catalogued with all requested fields in `catalog.csv` and `catalog.json`. The `inspected` column says whether I read the data, only the documentation, or only a page. Counts are marked as verified, publisher claims, or not measured.

| Category | Sources |
| --- | --- |
| ATS and vacancy data | Stapply postings, ats-scrapers directory, wjewell3 and Job Data Labs snapshots, storesignalhq, LastRound |
| Graduate directories | Gradcracker, TARGETjobs UK 300, ISE, Times Top 100, graduate-jobs.com, GitHub lists, European Tech Opportunities |
| University partners and fairs | Cambridge Computer Science supporters, university careers fairs |
| Startups and investors | Y Combinator; nine investor and spinout portfolios |
| Deep tech and spinouts | Innovate UK, HESA spin-out register, Gateway to Research |
| Industry associations | ADS Group |
| Regional | Manchester Digital, Cambridge Network, Harwell and Daresbury |
| Finance | PRA lists, FCA register, Women in Finance Charter |
| Public sector | GOV.UK organisations |
| Government registers | Sponsor register, gender pay gap, modern slavery, Disability Confident |
| Open company data | Companies House, Open Company Graph, Wikidata, GLEIF, People Data Labs |
| Vacancy APIs | Reed, Adzuna, Find an Apprenticeship, Hacker News |

Another 29 unsuitable or unreachable sources, with reasons, are in `rejected_sources.csv`. Where a site refused automated requests I stopped, so "not found" means at the addresses I tried.

## Limits of this work

- Names are not employers. Groups appear under several legal names and unrelated firms share names, so distinct-name counts overstate employers.
- UK location is the publisher's country code where present, otherwise text matching. All 40 sampled strict early-career postings (some from the same employer) were early-career roles, but not all were technical. `Trainee`, `apprentice` and `junior` titles were excluded from the 880 because many are unrelated (bus drivers, for example).
- Results are one snapshot in late December. Repeating the title filter in September to November would find more schemes.
- Reed, Adzuna, FCA and apprenticeship results were not tested because they need an account or key, or were unavailable.
- Licences are recorded as stated by each source. This is not legal advice.

## Files

| File | Contents |
| --- | --- |
| `catalog.csv`, `catalog.json` | Source catalog |
| `ACQUISITION_FEASIBILITY.md`, `acquisition_feasibility.json` | Dataset schemas, join reliability, adapter coverage of the priority employers and ontology mapping |
| `samples.json` | Real sample records where the licence clearly allows it; field names only for the rest |
| `coverage.json` | Coverage, benchmarks and overlap |
| `reference_employers.psv`, `reference_coverage.csv` | My own reference set, and per-employer results for openly licensed sources; other sources are reported only as totals |
| `rejected_sources.csv` | Sources rejected and why |
| `analysis/` | Scripts used for the measurements, kept as a record. They expect the downloaded files, which stay outside Git |

## Licences and attribution

This folder holds no raw datasets and no employer lists copied from graduate directories, membership bodies or investors. Those sources appear only as totals.

- Contains public sector information licensed under the [Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/): sponsor register, gender pay gap data, modern slavery registry, Disability Confident and GOV.UK organisations.
- Stapply and ats-scrapers data: CC0 1.0 for the compilation. Job adverts belong to their authors and are not reproduced.
- Wikidata: CC0 1.0. storesignalhq ATS job boards directory: CC BY 4.0, one record shown with fields trimmed.
