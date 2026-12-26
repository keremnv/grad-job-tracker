"""The dataflow. Hamilton derives all edges from these ordinary Python signatures."""
from . import projection as projectors, cas_analysis, mappings, condition_cas, condition_mappings, education as education_rules


def projection(source_document: dict) -> dict:
    return projectors.project(source_document)


def annotated_document(projection: dict) -> dict:
    return cas_analysis.annotate(projection)


def qualification(projection: dict, annotated_document: dict, grade_codes: dict,
                  qualification_contract: dict) -> dict:
    return mappings.mapped(projection,annotated_document,'qualification',qualification_contract,grade_codes)


def timing(projection: dict, annotated_document: dict, timing_contract: dict) -> dict:
    return mappings.mapped(projection,annotated_document,'timing',timing_contract)


def condition_document(projection: dict) -> dict:
    return condition_cas.annotate(projection)


def conditions(projection: dict, condition_document: dict, condition_mapping: dict, condition_contract: dict) -> dict:
    return condition_mappings.mapped(projection,condition_document,condition_contract,condition_mapping)


def education_document(projection: dict) -> dict:
    return education_rules.annotate(projection)


def education(projection: dict, education_document: dict, grade_codes: dict, qualification_contract: dict) -> dict:
    return education_rules.mapped(projection, education_document, qualification_contract, grade_codes)


def direct_fields(source_document: dict) -> dict:
    return projectors.direct(source_document)
