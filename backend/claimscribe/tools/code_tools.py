import json
from functools import lru_cache

import httpx

from claimscribe.config import CPT_REFERENCE

ICD10_API = "https://clinicaltables.nlm.nih.gov/api/icd10cm/v3/search"

def _search_icd10_api(terms: str, max_results: int) -> list[dict]:
    response = httpx.get(
        ICD10_API,
        params={"sf": "code,name", "df": "code,name", "terms": terms, "maxList": max_results},
        timeout=15,
    )
    response.raise_for_status()
    _, _, _, rows = response.json()
    return [{"code": code, "description": name} for code, name in rows]


@lru_cache(maxsize=512)
def lookup_icd10(code: str) -> dict:
    code = code.strip().upper()
    matches = _search_icd10_api(code, 50)
    exact = next((m for m in matches if m["code"] == code), None)
    if exact:
        return {"code": code, "valid": True, "billable": True, "official_description": exact["description"]}

    more_specific = [m for m in matches if m["code"].startswith(code)]
    if more_specific:
        return {
            "code": code,
            "valid": False,
            "billable": False,
            "reason": "This is a category, not a billable code. Choose one of the more specific codes.",
            "more_specific_codes": more_specific,
        }
    return {"code": code, "valid": False, "billable": False, "reason": "Code does not exist in ICD-10-CM."}


def search_icd10(query: str) -> dict:
    return {"query": query, "results": _search_icd10_api(query, 15)}


@lru_cache(maxsize=1)
def _cpt_reference() -> dict[str, dict]:
    return {entry["code"]: entry for entry in json.loads(CPT_REFERENCE.read_text(encoding="utf-8"))}


def lookup_cpt(code: str) -> dict:
    code = code.strip().upper()
    entry = _cpt_reference().get(code)
    if entry:
        return {"code": code, "found": True, "official_description": entry["description"], "category": entry["category"]}
    return {
        "code": code,
        "found": False,
        "reason": "Not in the reference list. The reference covers common codes only, so this code may still be valid but cannot be verified.",
    }


def search_cpt(query: str) -> dict:
    words = [w for w in query.lower().split() if len(w) > 2]
    scored = []
    for entry in _cpt_reference().values():
        text = f"{entry['category']} {entry['description']}".lower()
        score = sum(word in text for word in words)
        if score:
            scored.append((score, entry))
    scored.sort(key=lambda item: -item[0])
    return {"query": query, "results": [entry for _, entry in scored[:10]]}


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "lookup_icd10",
            "description": "Verify an ICD-10-CM code against the official code set (US National Library of Medicine). "
            "Returns whether it is a valid billable code and its official description. "
            "If the code is only a category, returns the more specific billable codes to choose from.",
            "parameters": {
                "type": "object",
                "properties": {"code": {"type": "string", "description": "ICD-10-CM code, e.g. R63.1"}},
                "required": ["code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_icd10",
            "description": "Search ICD-10-CM billable codes by clinical term (e.g. 'polyuria', 'otitis externa left ear'). "
            "Use this to find the correct code when a candidate is wrong, too broad, or unknown.",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Clinical term to search for"}},
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "lookup_cpt",
            "description": "Verify a CPT code against the reference list of common outpatient CPT codes and get its description.",
            "parameters": {
                "type": "object",
                "properties": {"code": {"type": "string", "description": "5-digit CPT code, e.g. 99213"}},
                "required": ["code"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "search_cpt",
            "description": "Search the CPT reference list by keyword (e.g. 'urinalysis', 'glucose', 'new patient office visit').",
            "parameters": {
                "type": "object",
                "properties": {"query": {"type": "string", "description": "Keywords describing the service"}},
                "required": ["query"],
            },
        },
    },
]

HANDLERS = {
    "lookup_icd10": lambda args: lookup_icd10(args["code"]),
    "search_icd10": lambda args: search_icd10(args["query"]),
    "lookup_cpt": lambda args: lookup_cpt(args["code"]),
    "search_cpt": lambda args: search_cpt(args["query"]),
}
