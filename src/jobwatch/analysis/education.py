"""Opt-in education slice. A single local binding, with the full statement as evidence."""
import re

import cassis

from . import cas_analysis, mappings
from .common import AnalysisError
from .condition_cas import sentences

DEGREE = re.compile(r"\b(?:bachelor(?:['’]s)?|master(?:['’]s)?|BSc|BA|BEng|MEng|MSc|PhD|doctorate|degree|HND|HNC|A[- ]levels?|GCSEs?)\b", re.I)
GRADE = re.compile(r"(?<![\d:])(?:2[:.]1|2[:.]2|upper second(?:[- ]class)?|lower second(?:[- ]class)?|first[- ]class)(?![\d:])", re.I)
CUE = re.compile(r"\b(?:must(?: have| hold| be| possess)?|required|essential|minimum|at least|need(?: to have)?|preferred|desirable|advantageous)\b", re.I)
COMPLEX = re.compile(r"\b(?:or|unless|except|equivalent|alternative\w*|subject to|if|may|might|without|not|no|rather than|instead|eligible|equivalents?|ideally|preferably|typically|possibly|working towards|predicted|expected|studying|on track|any of|one of|only|for (?:some|certain|this|the)|in (?:the|a|an))\b|[?/]", re.I)
LEVELS = {"bachelor": "bachelor", "bsc": "bachelor", "ba": "bachelor", "beng": "bachelor",
          "master": "master", "msc": "master", "meng": "master", "phd": "doctorate",
          "doctorate": "doctorate", "degree": "degree", "hnd": "HND", "hnc": "HNC",
          "a-level": "A-level", "gcse": "GCSE"}
GRADES = {"2:1": "2:1", "2:2": "2:2", "upper second": "2:1", "lower second": "2:2",
          "first": "first"}


def annotate(projection):
    ts = cas_analysis.typesystem()
    cas = cassis.Cas(typesystem=ts)
    cas.sofa_string = projection["text"]
    for block in projection["blocks"]:
        start = block["begin"]
        text = cas.sofa_string[start:block["end"]]
        if not (DEGREE.search(text) or GRADE.search(text)):
            continue
        source = ts.get_type("gjw.SourceBlock")(begin=start, end=block["end"], ordinal=block["ordinal"],
                                                 fieldPath=block["field_path"])
        cas.add(source)
        for a, b in sentences(text):
            phrase = text[a:b]
            if not (DEGREE.search(phrase) or GRADE.search(phrase)):
                continue
            for kind, pattern in (("degree", DEGREE), ("grade", GRADE), ("modality", CUE)):
                for match in pattern.finditer(phrase):
                    cas.add(ts.get_type("gjw.Mention")(begin=start+a+match.start(), end=start+a+match.end(),
                            kind=kind, value=match[0], block=source))
            cas.add(ts.get_type("gjw.Mention")(begin=start+a, end=start+b, kind="statement", value=phrase, block=source))
    return {"xmi": cas.to_xmi(), "status": projection["status"]}


def mapped(projection, education_document, contract, grade_codes):
    cas = cas_analysis.load(education_document, projection)
    result = {"candidates": [], "unresolved": [], "status": projection["status"]}
    for statement in cas.select("gjw.Mention"):
        if statement.kind != "statement":
            continue
        mentions = [m for m in cas.select_covered("gjw.Mention", statement) if m.kind != "statement"]
        cues = [m for m in mentions if m.kind == "modality"]
        levels = [m for m in mentions if m.kind == "degree"]
        grades = [m for m in mentions if m.kind == "grade"]
        evidence = [mappings.span(cas, projection, statement, "binding")]
        evidence.extend(mappings.span(cas, projection, m, "cue" if m.kind == "modality" else "target") for m in mentions)
        headings = mappings.heading_evidence(cas, projection, statement)
        evidence.extend(headings)
        wording = statement.get_covered_text()
        detail = {"wording": wording}
        reasons = []
        if not cues or len(grades) > 1 or len(levels) > 2:
            reasons.append("ambiguous_binding")
        if cues:
            modes = {"preferred" if c.value.lower() in ("preferred", "desirable", "advantageous") else "required" for c in cues}
            if len(modes) != 1:
                reasons.append("mixed_modality")
            detail["modality"] = sorted(modes)[0]
        if levels:
            keys = [re.sub(r"['’]s$|(gcse|level)s$", r"\1", m.value.lower().replace(" ", "-")) for m in levels]
            if len(keys) > 1 and keys[1] != "degree":
                reasons.append("multiple_qualifications")
            detail["degree_level"] = LEVELS[keys[0]]
        if grades:
            grade = grades[0].value.lower().replace(".", ":").replace("-", " ").removesuffix(" class")
            code = grade_codes.get(GRADES.get(grade))
            if code:
                detail["classification_code"] = code
            else:
                reasons.append("unknown_grade")
            if re.search(r"\b(?:minimum|at least|or (?:above|better|higher))\b", wording, re.I):
                detail["grade_comparator"] = "at_least"
        block = projection["blocks"][statement.block.ordinal]
        context = projection["text"][block["begin"]:block["end"]]
        for other in projection["blocks"][max(0, block["ordinal"]-1):block["ordinal"]+2]:
            if other["ordinal"] == block["ordinal"] or other["headings"] != block["headings"]:
                continue
            adjacent = projection["text"][other["begin"]:other["end"]]
            if re.search(r"\b(?:or|unless|except|equivalent|alternative\w*|instead)\b", adjacent, re.I):
                reasons.append("adjacent_alternative")
                evidence.append({"role":"context", "start_offset":other["begin"], "end_offset":other["end"],
                                 "exact_quote":adjacent, "offset_unit":"unicode_codepoint", "block_ordinal":other["ordinal"],
                                 "field_path":other["field_path"], "html_path":other["html_path"]})
        if COMPLEX.search(re.sub(r"\bor (?:above|better|higher)\b", "", context, flags=re.I)):
            reasons.append("conditional_or_alternative")
        if block["kind"] == "heading" or any(h["exact_quote"].strip().lower() in {"required", "preferred"}
                and h["exact_quote"].strip().lower() != detail.get("modality") for h in headings):
            reasons.append("heading_context")
        if any(m.value == "BA" for m in levels) and not re.search(r"\b(?:degree|bachelor)\b", wording, re.I):
            reasons.append("ambiguous_abbreviation")
        if not levels and not re.search(r"\b(?:grade|classification|honours)\b", wording, re.I):
            reasons.append("grade_without_context")
        if any(h["exact_quote"].strip().lower() not in mappings.SAFE_HEADINGS for h in headings):
            reasons.append("unverified_heading_scope")
        if not set(detail) <= set(contract["fields"]) or detail.get("modality", "required") not in contract["choices"]:
            raise AnalysisError("mapping_contract_violation")
        if reasons:
            result["unresolved"].append({"reason": ",".join(reasons), "evidence": evidence,
                                         "proposed_detail": detail})
        else:
            result["candidates"].append({"type": "QualificationClaim", "detail": detail, "evidence": evidence,
                                         "review_reasons": []})
    if len(result["candidates"]) > 1:
        for claim in result["candidates"]:
            claim["review_reasons"].append("multiple_pathways")
    return result
