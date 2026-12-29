"""Run from the C3 directory with C1 YAML and a C2 fixture directory."""

import sys
from copy import deepcopy
from pathlib import Path

import cassis
import yaml
from hamilton import driver

import contracts as c

ontology = yaml.safe_load(Path(sys.argv[1]).read_text())
folder = Path(sys.argv[2])
ts = cassis.load_typesystem(folder / "types.xml")
graph = driver.Builder().with_modules(c).build()
c._validate(ts, ontology, graph)
codes = {"2:1": "UK_2_1", "2:2": "UK_2_2"}


def fixture(i):
    return dict(
        cas=cassis.load_cas_from_xmi(folder / f"bind{i}.xmi", typesystem=ts),
        listing_version=f"synthetic-{i}"
        if i < 5 or "--retained" not in sys.argv
        else "84d4cbd6-039f-431b-9350-62ab820807d3",
        source_path="synthetic"
        if i < 5 or "--retained" not in sys.argv
        else "content/p[0]",
        recipe="C2-binding-v1",
        run=f"fixture-{i}",
    )


def execute(doc):
    return graph.execute(
        ["qualification", "timing"], inputs=dict(document=doc, grade_codes=codes)
    )


for i, expected in enumerate(
    [
        ["required", "preferred"],
        ["preferred", "required"],
        [],
        [],
        ["required", "preferred"],
    ]
):
    doc = fixture(i)
    result = execute(doc)["qualification"]
    assert [x["detail"]["modality"] for x in result["candidates"]] == expected
    assert len(result["unresolved"]) == [0, 0, 2, 1, 0][i]
    assert all(x["review_scope"] == (i == 4) for x in result["candidates"])
    for candidate in result["candidates"]:
        for loc in candidate["evidence"]:
            assert (
                doc["cas"].sofa_string[loc["start_offset"] : loc["end_offset"]]
                == loc["exact_quote"]
            )
    print(i, expected, len(result["unresolved"]))
timing = execute(fixture(5))["timing"]
start, close = timing["candidates"]
assert start["detail"] == dict(
    kind="employment_start", wording="Start date: June 2027", precision_label="month"
)
assert (
    close["detail"]["kind"] == "closes" and close["detail"]["earliest"] == "2026-11-29"
)
assert "instant" not in close["detail"]
print(start["detail"], close["detail"])
for node, expected in [
    ("grade_codes", {"qualification"}),
    ("document", {"qualification", "timing"}),
]:
    assert {n.name for n in graph.what_is_downstream_of(node)} - {node} == expected
    print(node, expected)


def reject(label, run):
    try:
        run()
    except ValueError as e:
        print(label, "rejected:", e)
    else:
        raise AssertionError(label)


def concept(schema, name):
    return next(x for x in schema["concepts"] if x["name"] == name)


for field, mutation in [("wording", "missing"), ("classification_code", "type")]:
    changed = deepcopy(ontology)
    rels = concept(changed, "QualificationClaim")["relationships"]
    rel = next(x for x in rels if x["name"] == field)
    if mutation == "missing":
        rels.remove(rel)
    else:
        rel["roles"][0]["concept"] = "Integer"
    reject(mutation, lambda: c._validate(ts, changed, graph))
changed = deepcopy(ontology)
concept(changed, "TimingKind")["requires"] = ["TimingKind IN ('published', 'opens')"]
reject("enum", lambda: c._validate(ts, changed, graph))
changed = deepcopy(ontology)
concept(changed, "TimingClaim")["requires"].append("TimingClaim.instant")
reject("new required field", lambda: c._validate(ts, changed, graph))
bad_ts = cassis.load_typesystem(
    (folder / "types.xml")
    .read_text()
    .replace("<name>cue</name>", "<name>oldCue</name>")
)
reject("CAS drift", lambda: c._validate(bad_ts, ontology, graph))
bad = fixture(0)
links = list(bad["cas"].select("gjw.Binding"))
links[0].target = links[1].target
reject("cross-line link", lambda: c.qualification(bad, codes))
bad = fixture(0)
list(bad["cas"].select("gjw.Binding"))[0].cue.value = "preferred"
result = execute(bad)["qualification"]
assert len(result["candidates"]) == 1 and len(result["unresolved"]) == 1
print("mislabeled cue withheld")
bad = fixture(5)
list(bad["cas"].select("gjw.Binding"))[0].target.value = "2027-07"
reject("wrong month", lambda: c.timing(bad))
