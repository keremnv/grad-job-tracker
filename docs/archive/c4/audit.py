"""Run beside C1's generated schema.yaml, Ossie source and supplements.sql.
Needs initdb, postgres and gen-sqltables on PATH. Uses only a new temporary cluster.
"""

import json
import re
import subprocess
import tempfile
from pathlib import Path

import yaml

if not __debug__:
    raise RuntimeError("Enable assertions")
source = yaml.safe_load(Path("recruitment.ossie.yaml").read_text())
schema = yaml.safe_load(Path("schema.yaml").read_text())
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
            cls["unique_keys"] = {k + "_key": {"unique_key_slots": [k]}}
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


def verify(cat, mode):
    assert cat["enums"] == enums
    got = {(n, k): t for n, k, t, _ in cat["columns"]}
    expected = columns.copy()
    if mode == "supplemented":
        for key, t in columns.items():
            if t == types["DateTime"]:
                expected[key] = "timestamp with time zone"
        expected["Assertion", "record_order"] = "bigint"
    assert got == expected, set(got.items()) ^ set(expected.items())
    assert {
        (n, k) for n, k, _, nullable in cat["columns"] if nullable == "NO"
    } == required
    constraints = cat["constraints"]
    fk = {(n, k[0], f, b) for n, c, k, f, b in constraints if c == "f"}
    assert fk == foreign, fk ^ foreign
    pk = {n: set(k) for n, c, k, _, _ in constraints if c == "p"}
    assert pk == {
        **{n: {v} for n, v in keys.items()},
        **{n: {k for t, k in columns if t == n} for n in links},
    }
    uq = {(n, k[0]) for n, c, k, _, _ in constraints if c == "u" and len(k) == 1}
    assert unique & uq == (set() if mode == "raw" else unique)
    print(
        mode,
        len(got),
        "columns verified,",
        len(uq & unique),
        "detail keys,",
        sum(t == "timestamp with time zone" for t in got.values()),
        "absolute timestamps",
    )


def generate(path):
    return subprocess.check_output(
        ["gen-sqltables", "--dialect", "postgresql", str(path)], text=True
    )


with tempfile.TemporaryDirectory() as d:
    tmp = Path(d)
    enriched = tmp / "enriched.yaml"
    enriched.write_text(yaml.safe_dump(schema, sort_keys=False))
    raw = generate("schema.yaml")
    for mode, ddl in [
        ("raw", raw),
        ("enriched", generate(enriched)),
        ("supplemented", raw + "\n" + Path("supplements.sql").read_text()),
    ]:
        db = tmp / mode
        subprocess.run(
            ["initdb", "-D", db, "--locale=C", "-E", "UTF8"],
            check=True,
            stdout=subprocess.DEVNULL,
        )

        def run(sql):
            p = subprocess.run(
                ["postgres", "--single", "-j", "-D", db, "postgres"],
                text=True,
                input=sql + "\n\n",
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                check=True,
            )
            if re.search(r"ERROR:|FATAL:|PANIC:", p.stdout):
                raise ValueError(p.stdout[-1600:])
            return p.stdout

        run(ddl)
        out = tmp / "catalog.json"
        run(f"COPY ({catalog}) TO '{out}';")
        verify(json.loads(out.read_text()), mode)
        cases = (
            Path("cases.sql")
            .read_text()
            .replace("FIXTURE_HEX", Path("cases.json").read_bytes().hex())
        )
        query = Path("findings.sql").read_text()
        before, after = tmp / "before", tmp / "after"
        cases = cases.replace(
            "-- These should fail",
            f"COPY ({query}) TO '{before}';\n-- These should fail",
        )
        cases = cases.replace("ROLLBACK;", f"COPY ({query}) TO '{after}';\nROLLBACK;")
        run(cases)
        assert not before.read_text()
        actual = set(after.read_text().splitlines())
        assert actual == {
            "unsupported\ta1",
            "missing_detail\ta2",
            "multiple_details\ta3",
            "invalid_span\te10",
            "cycle\ta1",
            "cycle\ta2",
            "reversed_dates\ta4",
        }, actual
        print(
            "4 details and 12 evidence links verified. 0 initial findings, 6 defect classes detected."
        )
