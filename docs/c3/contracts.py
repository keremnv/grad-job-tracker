"""C3 prototype: C2 label/value bindings to review candidates. No publishing."""

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date, datetime


@dataclass(frozen=True)
class Contract:
    node: str
    revision: str
    cue: str
    target: str
    detail: str
    field: str
    enum: str
    labels: tuple
    extra: tuple
    dependencies: tuple


GRADE = Contract(
    "qualification",
    "0.1",
    "modality",
    "grade",
    "QualificationClaim",
    "modality",
    "Modality",
    (("required", "required"), ("preferred", "preferred")),
    (("classification_code", "String"),),
    ("document", "grade_codes"),
)
TIME = Contract(
    "timing",
    "0.1",
    "event",
    "date",
    "TimingClaim",
    "kind",
    "TimingKind",
    (("start date", "employment_start"), ("application deadline", "closes")),
    (("earliest", "Date"), ("latest", "Date"), ("precision_label", "String")),
    ("document",),
)
CONTRACTS = (GRADE, TIME)


def _validate(ts, ontology, graph):
    """Checks the small subset used here. No arbitrary Ossie expression evaluation."""
    for owner, field, target in [
        ("gjw.Binding", "cue", "gjw.Mention"),
        ("gjw.Binding", "target", "gjw.Mention"),
        ("gjw.Mention", "value", "uima.cas.String"),
        ("gjw.Mention", "kind", "uima.cas.String"),
    ]:
        feature = ts.get_type(owner).get_feature(field)
        if not feature or feature.rangeType.name != target:
            raise ValueError(f"Incompatible CAS field {owner}.{field}")
    concepts = {c["name"]: c for c in ontology["concepts"]}

    def fields(name, expected):
        rels = {r["name"]: r for r in concepts[name]["relationships"]}
        for field, target in expected:
            r = rels.get(field, {})
            if [v["concept"] for v in r.get("roles", [])] != [target]:
                raise ValueError(f"Incompatible Ossie field {name}.{field}")
            if field != "support" and r.get("multiplicity") not in (
                "ManyToOne",
                "OneToOne",
            ):
                raise ValueError(f"Expected scalar {name}.{field}")

    fields(
        "Assertion",
        [
            ("about", "ListingVersion"),
            ("support", "EvidenceLocator"),
            ("produced_by", "Execution"),
        ],
    )
    fields(
        "EvidenceLocator",
        [
            ("document", "DocumentVersion"),
            ("exact_quote", "String"),
            ("start_offset", "Integer"),
            ("end_offset", "Integer"),
            ("offset_unit", "String"),
        ],
    )
    for spec in CONTRACTS:
        expected = {"assertion", "wording", spec.field}
        expected.add("timing_claim_id" if spec == TIME else "qualification_claim_id")
        if set(concepts[spec.detail]["requires"]) != {
            spec.detail + "." + k for k in expected
        }:
            raise ValueError(f"Changed required fields for {spec.detail}")
        fields(
            spec.detail,
            [
                ("assertion", "Assertion"),
                ("wording", "String"),
                (spec.field, spec.enum),
                *spec.extra,
            ],
        )
        rules = concepts[spec.enum]["requires"]
        if len(rules) != 1 or not re.fullmatch(
            spec.enum + r" IN \('[a-z_]+'(?:, '[a-z_]+')*\)", rules[0]
        ):
            raise ValueError(f"Unsupported vocabulary declaration for {spec.enum}")
        choices = set(re.findall(r"'([a-z_]+)'", rules[0]))
        if not {v for _, v in spec.labels} <= choices:
            raise ValueError(f"Unknown output in {spec.enum}")
        upstream = {v.name for v in graph.what_is_upstream_of(spec.node)} - {spec.node}
        if upstream != set(spec.dependencies):
            raise ValueError(f"Dependency mismatch for {spec.node}")


def _span(m):
    return dict(
        start_offset=m.begin,
        end_offset=m.end,
        offset_unit="unicode_codepoint",
        exact_quote=m.get_covered_text(),
    )


def _map(spec, document, codes=None):
    cas = document["cas"]
    text = cas.sofa_string
    projection = hashlib.sha256(text.encode()).hexdigest()
    source = {
        k: document[k] for k in ("listing_version", "source_path", "recipe", "run")
    }
    if not all(source.values()):
        raise ValueError("Missing context")
    source.update(
        projected_sha256=projection, transformation=spec.node, revision=spec.revision
    )
    if codes is not None:
        source["grade_codes_sha256"] = hashlib.sha256(
            json.dumps(codes, sort_keys=True).encode()
        ).hexdigest()
    candidates, unresolved = [], []
    bound = set()
    mentions = list(cas.select("gjw.Mention"))
    for binding in cas.select("gjw.Binding"):
        cue, target = binding.cue, binding.target
        if not cue or not target:
            raise ValueError("Incomplete binding")
        if target.kind != spec.target:
            continue
        if not (
            any(x is cue for x in mentions)
            and any(x is target for x in mentions)
            and 0
            <= binding.begin
            == cue.begin
            < cue.end
            <= target.begin
            < target.end
            == binding.end
            <= len(text)
        ):
            raise ValueError("Invalid evidence span or reference")
        label = dict(spec.labels).get(cue.value)
        if (
            cue.kind != spec.cue
            or not label
            or cue.get_covered_text().lower() != cue.value
        ):
            continue
        # Only a complete labelled line is in scope. A stray label in quoted prose is unsafe.
        line = text[text.rfind("\n", 0, cue.begin) + 1 :].split("\n", 1)[0].strip()
        separator = r"\s*:\s*(?:Midnight,\s*)?" if spec == TIME else r"\s*:\s*"
        if line != binding.get_covered_text() or not re.fullmatch(
            separator, text[cue.end : target.begin]
        ):
            continue
        detail = {spec.field: label, "wording": line}
        if spec == GRADE:
            code = codes.get(target.get_covered_text())
            if not code or code != target.value:
                continue
            detail["classification_code"] = code
        elif re.fullmatch(r"[0-9]{4}-[0-9]{2}", target.value):
            if (
                datetime.strptime(target.get_covered_text(), "%B %Y").strftime("%Y-%m")
                != target.value
            ):
                raise ValueError("Month normalization differs from evidence")
            detail["precision_label"] = "month"
        else:
            day = date.fromisoformat(target.value).isoformat()
            raw = re.sub(r"(?<=\d)(st|nd|rd|th)\b", "", target.get_covered_text())
            if datetime.strptime(raw, "%d %B %Y").date().isoformat() != day:
                raise ValueError("Day normalization differs from evidence")
            detail.update(precision_label="day", earliest=day, latest=day)
        bound.add(target.xmiID)
        candidates.append(
            dict(
                type=spec.detail,
                detail=detail,
                normalized=target.value,
                evidence=[_span(cue), _span(target), _span(binding)],
            )
        )
    for m in mentions:
        if m.kind == spec.target and m.xmiID not in bound:
            unresolved.append(_span(m))
    # Multiple readings for the same value require a decision about scope.
    for c in candidates:
        c["review_scope"] = any(
            (
                x["normalized"] == c["normalized"]
                and x["detail"][spec.field] != c["detail"][spec.field]
            )
            or (
                spec == TIME
                and x["normalized"] != c["normalized"]
                and x["detail"][spec.field] == c["detail"][spec.field]
            )
            for x in candidates
        )
    return dict(context=source, candidates=candidates, unresolved=unresolved)


def qualification(document: dict, grade_codes: dict) -> dict:
    return _map(GRADE, document, grade_codes)


def timing(document: dict) -> dict:
    return _map(TIME, document)
