"""Actual Hamilton signatures. Pair scoring does not depend on candidate ranking."""
from . import matching


def candidate_set(query:dict,population:list,block_policy:dict)->dict:
    return matching.candidates(query,population,block_policy)


def deterministic_assessment(left:dict,right:dict,relation:str,rule_policy:dict)->dict:
    return matching.rules(left,right,relation,rule_policy)


def jev_question(left:dict,right:dict,relation:str,model_config:dict)->dict:
    return matching.question(left,right,relation,model_config)


def hybrid_assessment(deterministic_assessment:dict,jev_question:dict,response_receipt:dict,threshold_policy:dict)->dict:
    return matching.hybrid(deterministic_assessment,jev_question,response_receipt,threshold_policy)


def reconciliation(query_version:str,assessments:list,relation:str)->dict:
    return matching.reconcile(query_version,assessments,relation)
