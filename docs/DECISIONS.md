# Decisions

One entry per decision. The reasoning in full is in the [archived register](archive/ARCHITECTURE_DECISIONS.md) and the linked records. Add new decisions here, not there.

**Status:** *live* runs in production. *Built* is merged and tested, not live. *Tested* was tried, but only in an experiment. *Agreed* has no product code yet. *Dropped* and *replaced* stay listed with the reason.

The owner chose or accepted every direction below. On 20 December the owner delegated smaller engineering choices to the agents. For a new entry, say who decided.

## Direction

| Date | Decision | Status |
| --- | --- | --- |
| 19 Dec 2026 | Build evidence and knowledge infrastructure for agents. Reasons: more useful search, better daily use, learning new technology, and a project worth showing | Agreed |
| 19 Dec 2026 | Model adverts and evidence in depth. Keep opportunities and employers simple at first | Built for adverts. Opportunities have empty tables only |
| 19 Dec 2026 | Limit personal data to facts useful for filtering, such as degree, grade and availability | Agreed, not built |
| 20 Dec 2026 | Maintain a recruitment knowledge base that keeps working unattended. Leave fit and recommendations to the agent | Partly live |
| 26 Dec 2026 | Keep the explicit ontology, over a proposal to add concepts only when something uses them. Review unused parts after real use | Built |
| 27–28 Dec 2026 | First ontology release is small: right to work on one board, then sponsorship | Built |
| 29 Dec 2026 | Owner set aside the [designed but unbuilt ideas](ROADMAP.md#designed-but-never-built). After 1.1.0, work on failures, bottlenecks and deferred areas such as entity matching | Agreed |

## Technology

| Job | Choice | Status | Why |
| --- | --- | --- | --- |
| Storage and history | PostgreSQL | Live | One reliable store. Our relationships already fit in tables |
| Search | SQL, full-text search and BM25 | Live | Predictable, and keeps `C`, `C++` and `C#` apart. Vector search is optional and off on the server |
| Agent access | MCP services with separate permissions | Live | Research can only read. Owner actions need confirmation |
| Scheduling | systemd timers | Live | Enough for one server |
| Hosting | AWS EC2 and S3, Terraform | Live | Cheap and recoverable. If the server stops, everything stops until it is restored |
| Domain model | Apache Ossie | Built | States what an employer, advert, claim and piece of evidence mean |
| Database design from the model | ohi → LinkML → PostgreSQL, plus reviewed SQL | Built | Existing generators cover the structure. Hand-written SQL covers the rules they lose |
| Marking evidence in text | Apache UIMA's format with DKPro types, through Cassis | Built | Ties each finding to exact characters and keeps headings and lists |
| Tracking dependencies | Apache Hamilton | Built | A changed rule reruns only the steps that depend on it |
| Original web responses | HTTPX | Built, one board first | Keeps the exact bytes and a receipt for every request |
| Finding employers' boards | Our own bounded crawler, keyword ranking and checked address guesses | Built | See below |
| Property-based tests | Hypothesis | Agreed 21 Dec, never added | For request limits, timing and replay |

## What testing changed

| Idea | What we found | Decision now |
| --- | --- | --- |
| Jev steers the crawler | On 229 employers Jev found 133 known boards and keywords found 131 | Replaced by keywords. Jev is optional ([M6d](ontology/m6/DECISIONS_M6D.md)) |
| Jev clearly wins at matching jobs (83–84%) | A one-line title rule also scored 83%, though with 17 false merges. With equal tuning Jev scored 96% and a free local model 91%, a gap that could be chance. A model wrote the labels and no person has checked them | Spending paused. Nothing merges automatically ([results](ontology/m6/er/RESULTS.md)) |
| Match jobs only within the same employer name | Loses 41% of true matches across providers. A small word index keeps 98% within 20 candidates | Use the word index in future experiments |
| A crawler that learns which links to follow | Small pilots showed no reliable gain, with a lot of complexity | Dropped 21 December |
| Train a cheaper model on Jev's answers | The provider's published terms appeared to forbid it | Dropped |
| Learned candidate search for matching | Recovered 1 more of 153 pairs for about 1,050 extra comparisons | Postponed |
| Replace our crawler with Scrapy | No extra board, about 45 MB more memory, and its defaults broke our access rules on 45 of 408 sites | Dropped ([comparison](ontology/m6/workstreams/acquisition-coverage.md)) |
| Never guess a board address from a name | Guessing then checking confirmed 127 of 173 known boards live, and 147 after two fixes | Replaced. Guessing is allowed, but the board must link back to the employer and a person reviews it |
| Playwright as a fallback | Checked guesses recovered most boards hidden by JavaScript, and the server has 2 GB of memory | Dropped for discovery |
| Teamtailor next | None of 501 postings passed screening | Reader kept, off. SuccessFactors is next |
| Release four kinds of condition together | On 40 adverts reviewed by AI, precision was 0.87 and recall 0.80, below the limits of 0.95 and 0.85 | Replaced. Right to work first, then sponsorship |
| Extraction would find plenty straight away | 11,070 saved versions gave 112 timing claims and no qualification claims | Extraction quality comes before more claim types |

Samples are small, several labels were written by AI, and some test sets have been used too often to support new claims.

## Set aside

No current need. Return if the reason in brackets appears. The archived register has the full [shortlist](archive/ARCHITECTURE_DECISIONS.md#apache-projects-by-implementation-phase).

- Apache AGE, Neo4j, Jena, TinkerPop (path questions become hard in SQL)
- Kafka, Spark, Flink, Beam, Iceberg (volume or many separate consumers)
- Airflow, Dagster, NiFi (timers become hard to manage)
- Elasticsearch, OpenSearch, Lucene, Solr (measured search quality or speed falls short)
- Drools, Datalog, pg_ivm, Feldera (corrections outgrow the current approach)
- GLiNER, OpenNLP, Splink (a baseline is needed in an evaluation)
- Bedrock, SageMaker (rules stop running locally)
- Apache Tika (a useful source needs PDF or Office files)
- WARC (an export is needed. [Tested](archive/b3/README.md) only)
