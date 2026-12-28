"""C7 fixture adapters. Local extraction, with no remote calls."""

import hashlib
import html
import io
import json
import re
import sys
from datetime import datetime
from pathlib import Path

import cassis
import yaml
from hamilton import driver

import structure as doc

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "c3"))
import contracts as c

codes = {"2:1": "UK_2_1", "2:2": "UK_2_2"}


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def fixtures():
    title = "Graduate Software Engineer"

    def ad(id, city, route, day):
        r = dict(
            id=id,
            city=city,
            title=title,
            apply="https://apply.example.org/jobs/" + route,
        )
        if id[0] == "B":
            scope = "Placement only" if id == "B1" else "Graduate intake"
            r["content"] = html.escape(
                f"<h2>{scope}</h2><p>Applications<br>Application deadline: {day} January 2027</p><h2>Qualifications</h2><p>Required: 2:1 or 2:2 with experience</p>"
            )
        else:
            r["lists"] = [
                dict(
                    text="🎓 Graduate intake",
                    content=f"<li>Application deadline: {day} January 2027</li><li>Start date: June 2027</li>",
                ),
                dict(text="Required", content="<li>2:1</li>"),
                dict(text="Preferred", content="<li>2:1</li>"),
                dict(text="Other", content="<li>Preferred: 2:2</li>"),
            ]
        return r

    return [
        ad("A1", "Manchester", "M27", 25),
        ad("B1", "Manchester", "M27", 26),
        ad("C1", "Dublin", "D27", 25),
        ad("A2", "Manchester", "M27", 27),
        ad("B2", "Manchester", "M27", 27),
    ]


def types():
    ts = doc.descriptor()
    m = ts.create_type(name="gjw.Mention", supertypeName="uima.tcas.Annotation")
    b = ts.create_type(name="gjw.Binding", supertypeName="uima.tcas.Annotation")
    for f in ("kind", "value"):
        ts.create_feature(domainType=m, name=f, rangeType=doc.STRING)
    for f in ("cue", "target"):
        ts.create_feature(domainType=b, name=f, rangeType=m)
    return ts


date_pat = r"\b(?:\d{1,2}(?:st|nd|rd|th)? )?(?:January|June|November) 20\d\d\b"


def annotate(cas, ts):
    for block in cas.select("gjw.SourceBlock"):
        body = block.get_covered_text()
        for label, pattern in [("grade", r"\b2:[12]\b"), ("date", date_pat)]:
            for m in re.finditer(pattern, body):
                begin = block.begin + m.start()
                end = block.begin + m.end()
                if label == "grade":
                    value = codes[m[0]]
                else:
                    raw = re.sub(r"(?<=\d)(st|nd|rd|th)\b", "", m[0])
                    value = (
                        datetime.strptime(raw, "%d %B %Y").date().isoformat()
                        if raw[0].isdigit()
                        else datetime.strptime(raw, "%B %Y").strftime("%Y-%m")
                    )
                mention = ts.get_type("gjw.Mention")
                target = mention(begin=begin, end=end, kind=label, value=value)
                cas.add(target)
                prefix = body[: m.start()].split("\n")[-1]
                cue = re.fullmatch(
                    r"(Required|Preferred|Application deadline|Start date): (?:Midnight, )?",
                    prefix,
                )
                if not cue:
                    continue
                start = begin - len(prefix)
                tag = mention(
                    begin=start,
                    end=start + len(cue[1]),
                    kind="modality" if label == "grade" else "event",
                    value=cue[1].lower(),
                )
                cas.add(tag)
                cas.add(
                    ts.get_type("gjw.Binding")(
                        begin=start, end=end, cue=tag, target=target
                    )
                )


def locate(cas, span):
    (b,) = [
        b
        for b in cas.select("gjw.SourceBlock")
        if b.begin <= span["start_offset"] and span["end_offset"] <= b.end
    ]
    result = dict(span, path=b.fieldPath, ordinal=b.ordinal)
    assert (
        cas.sofa_string[span["start_offset"] : span["end_offset"]]
        == span["exact_quote"]
    )
    if b.heading:
        (heading,) = [
            x for x in cas.select("gjw.SourceBlock") if x.structure is b.heading
        ]
        result["heading"] = dict(
            c._span(b.heading), path=heading.fieldPath, ordinal=heading.ordinal
        )
    return result


def extract(r, ts, graph):
    cas = doc.build(r, ts)
    annotate(cas, ts)
    xmi = cas.to_xmi().encode()
    restored = cassis.load_cas_from_xmi(io.BytesIO(xmi), typesystem=ts)

    def execute(obj):
        context = dict(
            cas=obj,
            listing_version=r["id"],
            source_path="projection",
            recipe="C7-1",
            run=r["id"],
        )
        ans = graph.execute(
            ["qualification", "timing"],
            inputs=dict(document=context, grade_codes=codes),
        )
        for result in ans.values():
            result["unresolved"] = [locate(obj, s) for s in result["unresolved"]]
            for claim in result["candidates"]:
                claim["evidence"] = [locate(obj, s) for s in claim["evidence"]]
        return ans

    before = execute(cas)
    after = execute(restored)
    assert before == after
    raw = json.dumps(r, ensure_ascii=False, sort_keys=True)
    projected = restored.sofa_string
    # Direct literal baseline, no heading model.
    direct = re.findall(
        r"(?m)^(?:Required|Preferred|Application deadline|Start date): .+$", projected
    )
    mapped = [
        x["detail"]["wording"] for part in after.values() for x in part["candidates"]
    ]
    return dict(
        raw=raw,
        text=projected,
        raw_hash=digest(raw),
        text_hash=digest(projected),
        result=after,
        direct=direct,
        mapped=mapped,
        xmi_size=len(xmi),
    )


def batch(retained):
    ts = types()
    graph = driver.Builder().with_modules(c).build()
    c._validate(
        ts,
        yaml.safe_load(
            (
                Path(__file__).resolve().parents[1] / "c1/recruitment.ossie.yaml"
            ).read_text()
        ),
        graph,
    )
    for r in retained:
        out = extract(r, ts, graph)
        print(
            "retained",
            len(out["direct"]),
            len(out["mapped"]),
            sum(len(x["unresolved"]) for x in out["result"].values()),
        )
    data = {r["id"]: extract(r, ts, graph) for r in fixtures()}
    for name, out in data.items():
        q = out["result"]["qualification"]
        if name.startswith("B"):
            assert not q["candidates"] and len(q["unresolved"]) == 2
        else:
            assert [s["heading"]["exact_quote"] for s in q["unresolved"]] == [
                "Required",
                "Preferred",
            ]
            assert [s["path"] for s in q["unresolved"]] == [
                "lists[1].content",
                "lists[2].content",
            ]
            assert out["result"]["timing"]["candidates"][1]["normalized"] == "2027-06"
    print(
        "controls",
        len(data),
        "direct labelled lines",
        sum(len(d["direct"]) for d in data.values()),
        "typed candidates",
        sum(len(d["mapped"]) for d in data.values()),
        "XMI bytes",
        sum(d["xmi_size"] for d in data.values()),
    )
    return data
