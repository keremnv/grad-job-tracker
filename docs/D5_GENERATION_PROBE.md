# D5 · Ossie to PostgreSQL feasibility probe

20 December 2026 · Isolated experiment, synthetic data only

**Decision.** Use the existing ohi importer and LinkML SQL generator first for the supported structural subset. Keep the original Ossie ontology, formal interpretation contracts and reviewed PostgreSQL migrations. No bespoke general-purpose compiler is justified by this test.

## Results

Validated the YAML against [Apache Ossie's ontology JSON Schema](https://github.com/apache/ossie/blob/main/ontology/ontology.json) (Git blob 36f17b5d9627df40f09c93ddf331b7e489ad5874). This checks the document shape, not expression semantics. Ran [ohi](https://linkml.ohi.dev/docs/importers/ossie/) and [LinkML](https://linkml.io/linkml/generators/sqltable.html) without editing intermediate output. PostgreSQL 16.2 in disposable single-user mode applied the DDL. Five positive INSERT statements succeeded and eight negative statements failed as expected. Final counts were 2 listings, 2 versions, 2 opportunities, 3 links and 2 source records.

- Simple identifiers became primary keys. Title and the version's listing reference were required. Multiple versions could reference one listing.
- An optional many-to-many relationship became a join table. Duplicate links and nonexistent references were rejected.
- The composite source and native identifier became a UNIQUE constraint alongside a generated serial primary key. Different sources could reuse a native key. This tests uniqueness, not preservation of physical primary key strategy.
- A two-value enumeration was enforced. This small fixture does not prescribe the actual modality vocabulary.
- Adding a derived_by expression to a test relationship produced identical serialised LinkML with and without that expression. The comparison tests import behaviour only. The source must be checked separately for unsupported constructs even when a SQL file is successfully produced.

Listing title and source modality here are test columns. Actual mutable content belongs to a version or an assertion. The simple join cannot carry identity confidence, scope, evidence or revision history. Represent evidenced identity links explicitly when integrating. Next test real identifiers, timestamp precision and zone handling, scoped evidence, multi-role relations, provenance, migrations and replay. Check each required invariant against the target and assign an explicit implementation or block generation on a gap.

## Reproduce in an isolated environment

Use Python 3.12, neverblink-linkml 0.19.3, linkml and linkml-runtime 1.12.2, SQLAlchemy 2.1.10, PyYAML and jsonschema. Save the fixture as extra.yaml and the matching Apache schema as ontology.json. Run the following Python, then run `gen-sqltables --dialect postgresql extra-link.yaml > extra.sql`. Apply only to an empty disposable database. Run the SQL examples individually in autocommit mode because failures are intentional.

```python
import ohi_linkml as o
from pathlib import Path
with o.load_ossie(Path('extra.yaml').read_text(),schema_id='https://example.org/gjw') as s:
    Path('extra-link.yaml').write_text(s.serialize())

import yaml,json,jsonschema,ohi_linkml
d=yaml.safe_load(open('extra.yaml'))
r=dict(name='linked',roles=[],verbalizes=['{Listing} is linked'])
d['concepts'][0]['relationships'].append(r)
def convert():
    jsonschema.Draft202012Validator(json.load(open('ontology.json'))).validate(d)
    with ohi_linkml.load_ossie(yaml.safe_dump(d,sort_keys=False),schema_id='https://example.org/gjw') as s:
        print(getattr(s,'warnings',None))
        return s.serialize()
a=convert()
r['derived_by']=['Listing.opportunities']
b=convert()
print(a==b)
```

The comparison should print True. The warnings attribute is optional and is not used to establish fidelity.

### Fixture

```yaml
version: 0.3.0.dev0
name: JobWatch
concepts:
- name: Listing
  type: EntityType
  identify_by:
  - listing_id
  requires:
  - Listing.title
  relationships:
  - name: listing_id
    roles:
    - concept: String
    multiplicity: OneToOne
    verbalizes:
    - '{Listing} has listing_id {String}'
  - name: title
    roles:
    - concept: String
    multiplicity: ManyToOne
    verbalizes:
    - '{Listing} has title {String}'
  - name: opportunities
    roles:
    - concept: Opportunity
    verbalizes:
    - '{Listing} has opportunities {Opportunity}'
- name: Opportunity
  type: EntityType
  identify_by:
  - opportunity_id
  relationships:
  - name: opportunity_id
    roles:
    - concept: String
    multiplicity: OneToOne
    verbalizes:
    - '{Opportunity} has opportunity_id {String}'
- name: ListingVersion
  type: EntityType
  identify_by:
  - version_id
  requires:
  - ListingVersion.listing
  relationships:
  - name: version_id
    roles:
    - concept: String
    multiplicity: OneToOne
    verbalizes:
    - '{ListingVersion} has version_id {String}'
  - name: listing
    roles:
    - concept: Listing
    multiplicity: ManyToOne
    verbalizes:
    - '{ListingVersion} has listing {Listing}'
- name: Modality
  type: ValueType
  extends:
  - String
  requires:
  - Modality IN ('required', 'preferred')
- name: SourcePosting
  type: EntityType
  identify_by:
  - source
  - native_key
  relationships:
  - name: source
    roles:
    - concept: String
    multiplicity: ManyToOne
    verbalizes:
    - '{SourcePosting} has source {String}'
  - name: native_key
    roles:
    - concept: String
    multiplicity: ManyToOne
    verbalizes:
    - '{SourcePosting} has native_key {String}'
  - name: modality
    roles:
    - concept: Modality
    multiplicity: ManyToOne
    verbalizes:
    - '{SourcePosting} has modality {Modality}'
  requires:
  - SourcePosting.source
  - SourcePosting.native_key
```

### Checks

Expected SQLSTATE by statement in order, excluding the final SELECT

```text
ok 23505 23502 ok 23503 23502 ok ok 23505 23503 ok 23505 22P02
```

```sql
INSERT INTO "Listing" VALUES ('l1','Engineer'),('l2','Engineer');
INSERT INTO "Listing" VALUES ('l1','Other');
INSERT INTO "Listing" VALUES ('l3',NULL);
INSERT INTO "ListingVersion" VALUES ('v1','l1'),('v2','l1');
INSERT INTO "ListingVersion" VALUES ('v3','bad');
INSERT INTO "ListingVersion" VALUES ('v4',NULL);
INSERT INTO "Opportunity" VALUES ('o1'),('o2');
INSERT INTO "Listing_opportunities" VALUES ('l1','o1'),('l1','o2'),('l2','o1');
INSERT INTO "Listing_opportunities" VALUES ('l1','o1');
INSERT INTO "Listing_opportunities" VALUES ('l2','bad');
INSERT INTO "SourcePosting"(source,native_key,modality) VALUES ('a','1','required'),('b','1','preferred');
INSERT INTO "SourcePosting"(source,native_key) VALUES ('a','1');
INSERT INTO "SourcePosting"(source,native_key,modality) VALUES ('a','2','unknown');
SELECT (SELECT count(*) FROM "Listing") AS l, (SELECT count(*) FROM "ListingVersion") AS v, (SELECT count(*) FROM "Opportunity") AS o, (SELECT count(*) FROM "Listing_opportunities") AS links, (SELECT count(*) FROM "SourcePosting") AS sources;
```
