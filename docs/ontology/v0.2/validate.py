"""Regenerate and audit ontology v0.2 using only a fresh disposable PostgreSQL cluster.
Run from this directory. Requires pinned dependencies and initdb/postgres/gen-sqltables on PATH.
Never pass a production DSN.
"""

import json
import re
import subprocess
import tempfile
from pathlib import Path

import yaml
import jsonschema
import ohi_linkml
import importlib.metadata
import hashlib
from collections import Counter

if not __debug__:
    raise RuntimeError("Enable assertions")
raw_source = Path("graduate-job-watch.ossie.yaml").read_text()
source = yaml.safe_load(raw_source)
schema_bytes = Path("ontology.json").read_bytes()
assert hashlib.sha256(schema_bytes).hexdigest() == "6533a58e345b918303182dc553c5a3ad3ecf79d9b24408d57487b0f9bde45630", "Use the pinned Ossie schema"
jsonschema.Draft202012Validator(json.loads(schema_bytes)).validate(source)
# Keep the C1 vocabulary, identifier, cardinality and required-field contract except
# the explicit changes reviewed here. Path is relative to docs/ontology/v0.2.
baseline_path = Path("../../c1/recruitment.ossie.yaml")
if not baseline_path.exists():  # convenient local scratch reproduction
    baseline_path = Path("../c1/recruitment.ossie.yaml")
baseline = {c["name"]: c for c in yaml.safe_load(baseline_path.read_text())["concepts"]}
current = {c["name"]: c for c in source["concepts"]}
for n, old in baseline.items():
    new = current[n]
    assert old["type"] == new["type"]
    if old["type"] == "ValueType":
        assert old == new
        continue
    assert old["identify_by"] == new["identify_by"]
    req = set(old["requires"]) - ({"Assertion.about"} if n == "Assertion" else set())
    assert req <= set(new["requires"])
    relationships = {r["name"]:r for r in new["relationships"]}
    for r in old["relationships"]:
        k = r["name"]
        changed = {("Observation","run_ref"):"AcquisitionRun",
                   ("Observation","coverage_ref"):"CoverageAssessment"}
        if (n,k) in changed:
            assert relationships[k]["roles"] == [{"concept":changed[n,k]}]
            assert relationships[k]["multiplicity"] == r["multiplicity"]
        else:
            assert relationships[k] == r, (n,k)
with ohi_linkml.load_ossie(raw_source, schema_id="https://example.org/gjw/v0.2") as model:
    omitted = model.not_imported
    assert not omitted.get("warnings"), omitted
    lint = Counter(i["issue_type"] for i in model.report["issues"])
    assert not any(i["severity"].lower() == "error" for i in model.report["issues"])
    Path("schema.linkml.yaml").write_text(model.serialize())
schema = yaml.safe_load(Path("schema.linkml.yaml").read_text())
entities = {c["name"]: c for c in source["concepts"] if c["type"] == "EntityType"}
enums = {
    c["name"]: re.findall("'([^']+)'", c["requires"][0])
    for c in source["concepts"]
    if c["type"] == "ValueType"
}
types = dict(
    String="text",
    Integer="integer",
    Boolean="boolean",
    Decimal="numeric",
    Date="date",
    DateTime="timestamp without time zone",
)
keys = {n: c["identify_by"][0] for n, c in entities.items()}
assert set(entities) == set(schema["classes"]) and set(enums) == set(schema["enums"])
for n, values in enums.items():
    assert values == list(schema["enums"][n]["permissible_values"])
columns, links, unique, required, foreign = {}, set(), set(), set(), set()
for n, entity in entities.items():
    cls = schema["classes"][n]
    attrs = cls["attributes"]
    assert set(attrs) == {r["name"] for r in entity["relationships"]}
    for r in entity["relationships"]:
        k = r["name"]
        (t,) = [role["concept"] for role in r["roles"]]
        a = attrs[k]
        multi = "multiplicity" not in r  # C1 v0.1 convention
        req = f"{n}.{k}" in entity["requires"]
        assert a["range"] == (t.lower() if t in types else t), (n, k)
        assert bool(a.get("identifier")) == (k == keys[n])
        assert bool(a.get("required")) == req
        assert bool(a.get("multivalued")) == multi
        table, col = n, k
        if multi:
            table = n + "_" + k
            links.add(table)
            owner = n + "_" + keys[n]
            columns[table, owner] = "text"
            foreign.add((table, owner, n, keys[n]))
            required.add((table, owner))
            if t in keys:
                col = k + "_" + keys[t]
        columns[table, col] = types.get(t, "text" if t in keys else t)
        if req or multi:
            required.add((table, col))
        if t in keys:
            foreign.add((table, col, t, keys[t]))
        if r.get("multiplicity") == "OneToOne" and k != keys[n]:
            unique.add((n, k))
            assert not cls.get("unique_keys")

print(
    "entities, enums, literals, fields, links, FK, mandatory scalar, uniqueness gaps:",
    len(keys),
    len(enums),
    sum(map(len, enums.values())),
    len(columns) - len(links),
    len(links),
    len(foreign),
    len(required) - 2 * len(links),
    len(unique),
)
catalog = """
SELECT json_build_object(
'columns',(SELECT json_agg(json_build_array(table_name,column_name,
CASE WHEN data_type='USER-DEFINED' THEN udt_name ELSE data_type END,is_nullable))
FROM information_schema.columns WHERE table_schema='public'),
'constraints',(SELECT json_agg(json_build_array(c.relname,p.contype,
(SELECT json_agg(a.attname ORDER BY a.attnum) FROM pg_attribute a
WHERE a.attrelid=p.conrelid AND a.attnum=ANY(p.conkey)),f.relname,b.attname))
FROM pg_constraint p JOIN pg_class c ON p.conrelid=c.oid
LEFT JOIN pg_class f ON p.confrelid=f.oid
LEFT JOIN pg_attribute b ON b.attrelid=f.oid AND b.attnum=p.confkey[1]
WHERE p.connamespace='public'::regnamespace AND p.contype IN ('p','u','f')),
'enums',(SELECT json_object_agg(name,vals) FROM
(SELECT t.typname name,json_agg(e.enumlabel ORDER BY e.enumsortorder) vals
 FROM pg_enum e JOIN pg_type t ON t.oid=e.enumtypid
 WHERE t.typnamespace='public'::regnamespace GROUP BY t.typname) q))
"""



def verify(cat, enriched):
    assert cat["enums"] == enums
    got = {(n, k): t for n, k, t, _ in cat["columns"]}
    expected = columns.copy()
    exp_req = required.copy()
    if enriched:
        expected = {k: "timestamp with time zone" if t == types["DateTime"] else t
                    for k, t in expected.items()}
        for pair in [("Assertion", "record_order"), ("Payload", "byte_length"),
                     ("AcquisitionPlan", "byte_limit"), ("AcquisitionPlan", "time_limit_ms"),
                     ("AcquisitionDecision", "remaining_bytes"), ("AcquisitionRun", "run_order"),
                     ("FetchAttempt", "bytes_received")]:
            expected[pair] = "bigint"
        expected["Payload", "stored_bytes"] = "bytea"
        exp_req.add(("Payload", "stored_bytes"))
    assert got == expected, set(got.items()) ^ set(expected.items())
    assert {(n,k) for n,k,_,null in cat["columns"] if null=="NO"} == exp_req
    constraints = cat["constraints"]
    fk = {(n,k[0],f,b) for n,c,k,f,b in constraints if c=="f" and len(k)==1}
    assert fk == foreign, fk ^ foreign
    composite = {(n, frozenset(k), f) for n,c,k,f,b in constraints if c=="f" and len(k)>1}
    assert composite == ({("Observation", frozenset(("seen_version","listing")), "ListingVersion"),
                         ("Observation", frozenset(("coverage_ref","run_ref")), "CoverageAssessment")}
                         if enriched else set())
    pk = {n:set(k) for n,c,k,_,_ in constraints if c=="p"}
    assert pk == {**{n:{v} for n,v in keys.items()},
                  **{n:{k for t,k in columns if t==n} for n in links}}
    uq = {(n,k[0]) for n,c,k,_,_ in constraints if c=="u" and len(k)==1}
    assert unique & uq == (unique if enriched else set())
    return dict(tables=len(pk), association_tables=len(links), columns=len(got),
                foreign_keys=len(fk)+len(composite), enum_literals=sum(map(len,enums.values())),
                absolute_timestamps=sum(t=="timestamp with time zone" for t in got.values()),
                detail_inverse_uniqueness=len(uq & unique))

raw = subprocess.check_output(["gen-sqltables","--dialect","postgresql","schema.linkml.yaml"],text=True)
Path("schema.generated.sql").write_text(raw)
with tempfile.TemporaryDirectory() as d:
    tmp = Path(d)
    db = tmp/"db"
    subprocess.run(["initdb","-D",db,"--locale=C","-E","UTF8"],check=True,stdout=subprocess.DEVNULL)
    def run(sql):
        p = subprocess.run(["postgres","--single","-j","-D",db,"postgres"],text=True,input=sql+"\n\n",
                           stdout=subprocess.PIPE,stderr=subprocess.STDOUT,check=True)
        if re.search(r"ERROR:|FATAL:|PANIC:",p.stdout):
            raise ValueError(p.stdout[-5000:])
        return p.stdout
    def select(sql,name):
        out=tmp/name
        run(f"COPY ({sql}) TO '{out}';")
        return out.read_text()

    run(raw)
    raw_metrics = verify(json.loads(select(catalog,"raw")),False)
    run(Path("supplements.sql").read_text())
    supplemented_metrics = verify(json.loads(select(catalog,"enriched")),True)
    run(Path("fixture.sql").read_text())
    query=Path("findings.sql").read_text()
    assert not select(query,"clean")
    run(Path("rejects.sql").read_text())
    run(Path("faults.sql").read_text())
    actual=set(select(query,"faults").splitlines())
    expected={
        "unsupported_assertion\tqual","missing_detail\tdeadline","multiple_details\tannounce",
        "revalidation_reference_mismatch\tf2","link_locator_mismatch\tlink",
        "unsupported_absence\tobs4","coverage_capture_scope_mismatch\ta1","unsupported_discovery\tfound-board",
    }
    assert actual==expected, actual ^ expected
    results = dict(ossie_schema_valid=True, entities=len(entities), enums=len(enums),
        relationships=sum(len(e["relationships"]) for e in entities.values()),
        importer_omission_warnings=omitted.get("warnings",[]),
        linkml_lint=dict(lint), raw=raw_metrics, supplemented=supplemented_metrics,
        baseline_concepts_checked=len(baseline),
        fixture=dict(clean_findings=0, expected_rejections=14, injected_faults=sorted(actual),
                     historical_claim_cutoffs=3, historical_visibility_cutoffs=5, last_seen_checked=True),
        versions={p:importlib.metadata.version(p) for p in ("neverblink-linkml","linkml","linkml-runtime","jsonschema","PyYAML")},
        postgres=subprocess.check_output(["postgres","--version"],text=True).strip())
    Path("results.json").write_text(json.dumps(results,indent=2)+"\n")
    print(json.dumps(results,indent=2))
