"""The dataflow. Hamilton derives all edges from these ordinary Python signatures."""
from . import projection as projectors, cas_analysis, mappings


def projection(source_document: dict) -> dict:
    return projectors.project(source_document)


def annotated_document(projection: dict) -> dict:
    return cas_analysis.annotate(projection)


def qualification(projection: dict, annotated_document: dict, grade_codes: dict,
                  qualification_contract: dict) -> dict:
    return mappings.mapped(projection,annotated_document,'qualification',qualification_contract,grade_codes)


def timing(projection: dict, annotated_document: dict, timing_contract: dict) -> dict:
    return mappings.mapped(projection,annotated_document,'timing',timing_contract)


def direct_fields(source_document: dict) -> dict:
    return projectors.direct(source_document)
