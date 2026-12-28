# Project record: what we decided, what we tried and where it stands

28 December 2026 · Start here. The linked records hold the detail and take precedence where they differ.

Graduate Job Watch collects public job adverts and keeps the evidence behind them, so that AI agents and people can ask questions about graduate roles and check the answers. It began as a job tracker. On 19 December 2026 we chose a wider aim: **evidence and knowledge infrastructure for agents**. The system finds, preserves and structures information. The agent using it does the reasoning.

There were four reasons for that direction: a more useful job search, better answers for daily use, learning unfamiliar technology, and a project worth showing to employers. A tool earns its place through a real job in the system. A negative result is still worth recording.

## Where it stands

| State | What it covers |
| --- | --- |
| **Live** (application 1.0.0) | Daily collection from monitored boards, original parsed records, version history, screening with reasons, search, application tracking, calendar, agent access and twice-daily backups |
| **Merged, not live** (application 1.1.0) | The ontology, captured web responses, evidence extraction, dependency tracking, employer discovery and the expanded agent evidence views |
| **First ontology release** (v0.1.0) | Right-to-work statements from one Greenhouse board, each with its exact wording. Sponsorship follows separately once its source collects reliably |
| **Experimental** | Matching the same job across sites, and degree and grade extraction |

The first release is small on purpose. It proves the whole path, from collection to a quoted answer, on real data before it widens. Current gates: [acceptance checklist](ontology/releases/v0.1/ACCEPTANCE.md). Deployed versions: [register](ontology/releases/DEPLOYMENTS.md).

## Technology: what we chose and what happened

| Job | Choice | State | Why |
| --- | --- | --- | --- |
| Storage and history | PostgreSQL | Live | One reliable store. Our relationships already fit in tables, so a graph database would add upkeep without adding knowledge |
| Search | SQL, full-text search and BM25 | Live | Predictable, and keeps `C`, `C++` and `C#` apart. Vector search is optional and off on the server |
| Agent access | MCP services with separate permissions | Live | Research can only read. Owner actions need confirmation |
| Domain model | Apache Ossie | Merged | States what an employer, advert, claim and piece of evidence mean. Version 0.6 has 33 entity types and 21 value types |
| Database design from the model | ohi → LinkML → PostgreSQL, plus reviewed SQL | Merged | Existing generators cover the structure. Hand-written SQL covers the rules they lose |
| Marking evidence in text | Apache UIMA's document format with DKPro types, through the Python library Cassis | Merged | Ties each finding to exact characters and keeps headings and lists. No Java service is needed |
| Tracking dependencies | Apache Hamilton | Merged | A changed rule reruns only the steps that depend on it |
| Original web responses | HTTPX | Merged, one board first | Keeps the exact bytes and a receipt for every request |
| Finding employers' boards | Our own bounded crawler, keyword ranking and checked address guesses | Merged | See the next section |
| Scheduling | systemd timers | Live | Enough for one server. Airflow and Dagster would be extra services to run |
| Hosting | AWS EC2 and S3, Terraform | Live | One small server is cheap and recoverable. If it stops, everything stops until it is restored |

## Ideas that testing changed or ruled out

| Idea | What we found | Decision now |
| --- | --- | --- |
| **Jev should steer the crawler** (chosen 21 December) | On 229 employers Jev found 133 known boards and keyword rules found 131. Keywords cost nothing | Keywords are the default. Jev is optional ([M6d](ontology/m6/DECISIONS_M6D.md)) |
| **Jev clearly wins at matching jobs** (22 December: 83–84% correct, no false merges) | The comparison was weak. A one-line title rule also scored 83%, though with 17 false merges. With equal tuning Jev scored 96% and a free local model 91%, a gap that could be chance. A model wrote the labels and no person has checked them | Spending on Jev is paused. Nothing merges automatically. Improve candidate search and labels first ([results](ontology/m6/er/RESULTS.md)) |
| **Match jobs only within the same employer name** | This loses 41% of true matches across providers. A small word index keeps 98% within 20 candidates | Use the word index in future experiments |
| **A crawler that learns from experience** | The small pilots showed no reliable gain, and it added a lot of complexity | Deferred, with case retrieval (CBRkit), automatic feature tools and relational deep learning |
| **Training a cheaper model on Jev's answers** | The provider's published terms appeared to forbid it | Not pursued. The learned-crawler experiment used real outcomes, never Jev's scores |
| **Learned candidate search for matching** | It recovered 1 more of 153 pairs than ordinary methods, for about 1,050 extra comparisons | Deferred ([C5](ARCHITECTURE_DECISIONS.md#c5--blocking-and-matching--21-december-2026)) |
| **Replace our crawler with Scrapy** | No genuine extra board, about 45 MB more memory, and its defaults broke our access rules on 45 of 408 sites | Keep our crawler ([comparison](ontology/m6/workstreams/acquisition-coverage.md)) |
| **Never guess a board address from a name** | Guessing and then checking confirmed the known board for 127 of 173 new employers in a live run, and 147 when the same pages were re-read after two fixes | Allowed. A name is never evidence: the board must link back to the employer, and a person reviews it |
| **Browser rendering (Playwright) as a fallback** | Checked guesses recovered most boards hidden by JavaScript, and the server has only 2 GB of memory | Not planned |
| **Add Teamtailor next** | The feeds were stable, but none of 501 postings passed screening | Reader kept, not switched on. SuccessFactors is next |
| **Release four kinds of condition together** | On 40 adverts reviewed by AI, precision was 0.87 and recall 0.80, below the limits of 0.95 and 0.85 | Right to work first, then sponsorship. Citizenship and clearance wait |
| **The extraction pipeline would find plenty straight away** | A replay of 11,070 saved versions worked mechanically but gave only 112 timing claims and no qualification claims | Extraction quality became the priority. Conditions came first because the wording is clearer |
| **Apache Tika for documents** | PDF and Office files were left out of scope on 20 December | Revisit only if a useful source needs it |

Limits on these results: samples are small, several labels were written by AI, and some test sets have now been used too often to support new claims. The linked records give the details.

## Considered and set aside

These were discussed but had no job that needed them yet. Reasons to return to each are in the [Apache shortlist](ARCHITECTURE_DECISIONS.md#apache-projects-by-implementation-phase) and the [knowledge maintenance decision](ARCHITECTURE_DECISIONS.md#c6--knowledge-maintenance--accepted-20-december-2026).

- **Graphs and formal reasoning:** Apache AGE, Neo4j, Jena, TinkerPop. Return if path questions become hard to write in SQL.
- **Large-scale processing:** Kafka, Spark, Flink, Beam, Iceberg. Return if volume or many separate consumers demand it.
- **Workflow services:** Airflow, Dagster, NiFi. Return if timers become hard to manage.
- **Search engines:** Elasticsearch, OpenSearch, Lucene, Solr. Return if measured search quality or speed falls short.
- **Rule and incremental engines:** Drools, Datalog, pg_ivm, Feldera. Return if corrections or recomputation outgrow the current approach.
- **Extraction and matching tools:** GLiNER, OpenNLP, Splink. Possible baselines for later evaluations. We did test the statistical matching method Splink is known for (Fellegi–Sunter), without the tool.
- **Cloud AI services:** Bedrock, SageMaker. No need while rules run locally.
- **WARC archives:** tested as an export format, not built into the product ([B3](b3/README.md)).

## Principles that have held

1. **Keep the evidence.** Every stored conclusion points to the exact wording and version behind it.
2. **Separate what we saw from what we think.** A new reading of an old advert must not look like a change by the employer.
3. **Silence is not an answer.** A missing advert is not closed. No sponsorship statement does not mean no sponsorship.
4. **Prefer uncertainty to a wrong exclusion.** Unclear and conflicting statements stay visible.
5. **Similar is not the same.** A score can suggest a match. It cannot establish identity.
6. **Extract what helps filtering, search or comparison.** Leave personal fit and wider judgement to the agent and the owner.
7. **Keep the explicit ontology.** The owner chose this on 26 December, over a proposal to add concepts only when something uses them. Review unused parts after real use.
8. **Merging, deploying and granting access are separate decisions,** each made by the owner.

## How we got here

| Date | Step | Record |
| --- | --- | --- |
| October–November | Tracker, PostgreSQL history, AWS hosting, agent access, discovery directory | [V1 release](V1_RELEASE_REPORT.md), [integrations](INTEGRATION_RELEASE.md) |
| 19–20 December | New aim, seven work areas (A–G), first ontology and technology choices | [Architecture v0.1](ARCHITECTURE_V0_1.md) |
| 20–21 December | Experiments in extraction, matching, history and discovery. Ontology v0.2 | [Decision register](ARCHITECTURE_DECISIONS.md), [v0.2](ontology/v0.2/README.md) |
| 21–24 December | Milestones M1 to M6c: database, capture, analysis, matching, replay, employer discovery | [Implementation status](ontology/IMPLEMENTATION_STATUS.md) |
| 25 December | Live discovery tests. Keywords replaced Jev, and checked guessing was added | [M6d](ontology/m6/DECISIONS_M6D.md), [M6e](ontology/m6/DECISIONS_M6E.md) |
| 26 December | Four parallel workstreams, a stricter look at matching, everything merged | [M6f](ontology/m6/DECISIONS_M6F.md), [M6g](ontology/m6/INTEGRATED_M6G.md) |
| 27–28 December | First usable release defined, scope frozen, then narrowed to right to work first | [Release roadmap](ontology/releases/README.md) |

## What comes next

| Release | Focus |
| --- | --- |
| v0.1.0 | Right to work on one board, then sponsorship. An evening collection follows only after its own checks and approval |
| v0.2.0 | More employers and job systems, starting with SuccessFactors |
| v0.3.0 | Degrees, grades and qualifications |
| v0.4.0 | Matching the same job, programme and employer across sites |
| v0.5.0 | Testing whether all this helps agents answer better than plain search |

The [versioned roadmap](ontology/releases/README.md) sets the evidence each step needs.

## Keeping this page useful

Update it when a release ships or a decision here changes. Move an overturned idea to the table above with its result. Never delete it. Put detail in the linked records and keep this page short.

Sources: the repository records linked above, and the owner's planning conversations of 18–28 December 2026. Private and unrelated parts of those conversations are left out.
