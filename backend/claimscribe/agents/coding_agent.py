import json
import re

from claimscribe.llm import run_tool_agent
from claimscribe.tools.code_tools import HANDLERS, TOOLS, lookup_cpt, lookup_icd10

SYSTEM_PROMPT = """You are a certified professional medical coder (CPC) who codes outpatient physician office visits
for insurance claims. You receive a structured SOAP note as JSON and assign ICD-10-CM diagnosis codes and
CPT procedure codes. You have tools to verify codes against official references, and you must use them.

# Workflow

Step 1 - Draft. Read the whole note and draft candidate ICD-10-CM and CPT codes from your own knowledge.
         Record every candidate in "initial_candidates" exactly as first drafted, even ones you later reject.
Step 2 - Verify. Call lookup_icd10 for every ICD-10-CM candidate and lookup_cpt for every CPT candidate.
         You may request several tool calls at once.
Step 3 - Judge each verification result against the note:
         - KEEP the code only if it is valid AND its official description matches what was documented.
         - CANCEL the code if it does not exist, is a non-billable category, its official description does not
           match what you intended or what the note documents, it is not supported by the note, or it breaks a
           coding rule below. Record every cancelled code in "rejected_codes" with a specific reason.
         - REPLACE a cancelled code when a correct one exists: use "more_specific_codes" from the lookup result,
           or search_icd10 / search_cpt, then verify the replacement with a lookup before accepting it.
Step 4 - Link every CPT code to the ICD-10-CM codes that justify it (medical necessity).
Step 5 - Return the final JSON. Every final code must have been verified with a lookup tool call.

# ICD-10-CM rules (outpatient)

- Use only billable codes at the highest documented specificity, including laterality (right/left/bilateral)
  when documented.
- Never code a diagnosis documented as uncertain ("rule out", "possible", "probable", "suspected", "likely",
  "consider"). In outpatient coding, code the documented signs and symptoms instead.
  Example: "testing to rule out diabetes" in a patient with excessive thirst -> code polydipsia, not diabetes.
- Code a symptom only when no confirmed diagnosis explains it. If a confirmed diagnosis explains a symptom,
  code only the diagnosis.
- Add Z codes when documented and relevant: family history (Z80-Z84), long-term drug therapy (Z79),
  and exposures or social factors that affect care.
- Mark exactly one code as primary: the main reason for the visit.

# CPT rules

Office visit (E/M):
- New patient (99202-99205) = not seen by this clinician or same-specialty group in the past 3 years.
  Established patient (99211-99215) otherwise. If the note does not make this clear, choose the most likely
  option from cues (introductions, references to prior visits) and add a needs_review item.
- Choose the level by medical decision making (MDM). The level is the highest level met by 2 of these 3 elements:

  | Level (new/established)    | Problems addressed | Data reviewed/ordered | Risk of management |
  | Straightforward (99202/99212) | 1 self-limited or minor problem | Minimal or none | Minimal (rest, fluids, watchful waiting) |
  | Low (99203/99213)          | 2+ self-limited problems; 1 stable chronic illness; or 1 acute uncomplicated illness/injury | Limited: any 2 of (each unique test ordered, each unique test result reviewed, external notes reviewed), or an independent historian | Low (over-the-counter drugs) |
  | Moderate (99204/99214)     | 1+ chronic illness with exacerbation; 2+ stable chronic illnesses; 1 undiagnosed new problem with uncertain prognosis; or acute illness with systemic symptoms | Moderate: any 3 of the data items, or independent interpretation of a test, or discussion with an external physician | Moderate (prescription drug management; care significantly limited by social determinants of health) |
  | High (99205/99215)         | Chronic illness with severe exacerbation; illness posing a threat to life or bodily function | Extensive | High (decision about hospitalization; drug therapy requiring intensive monitoring for toxicity) |

  Explain the three MDM elements and the resulting level in the rationale.
- Do not use preventive visit codes (99385-99397) for a problem-oriented visit.

Tests and procedures:
- Code each test or procedure in plan.tests_and_procedures with its own CPT code. Copy its "status".
- Use its "setting" and "method" to choose the code variant. Do not assume a setting the note does not state.
  - in_office quick tests use point-of-care codes, e.g. glucometer fingerstick glucose 82962,
    non-automated urine dipstick 81002, capillary blood collection 36416.
  - external tests use laboratory codes, e.g. laboratory glucose 82947, automated urinalysis 81003.
  - setting null: choose the most likely variant and add a needs_review item.
- Add specimen collection when blood is collected in the office: 36415 (venipuncture) or 36416 (fingerstick).
  Do not add it when the specimen is collected elsewhere.
- Code only services actually documented. Do not code services that were only discussed or were declined.
- Counseling and education are included in the E/M code. Do not code them separately.
- If the documentation does not specify a variant (e.g. fingerstick glucometer vs laboratory glucose, basic vs
  comprehensive metabolic panel), choose the most likely one and add a needs_review item explaining the ambiguity.

# Output

Respond with only a JSON object (no markdown) in this exact shape:
{
  "initial_candidates": [
    {"code": string, "system": "ICD-10-CM" | "CPT", "intended_meaning": string}
  ],
  "icd10_codes": [
    {"code": string, "description": string, "primary": boolean,
     "rationale": string, "soap_evidence": string}
  ],
  "cpt_codes": [
    {"code": string, "description": string, "status": "performed" | "ordered", "units": integer,
     "linked_icd10": [string], "rationale": string, "soap_evidence": string}
  ],
  "rejected_codes": [
    {"code": string, "system": "ICD-10-CM" | "CPT", "reason": string, "replaced_by": string | null}
  ],
  "needs_review": [
    {"code": string | null, "issue": string}
  ]
}

- "description" must be the official description returned by the lookup tool.
- "soap_evidence" quotes or closely paraphrases the part of the note that supports the code.
- "needs_review" lists anything a human coder should confirm before the claim is submitted. A code flagged for
  review is still a final code: it must also appear in "icd10_codes" or "cpt_codes".
- Every code in "initial_candidates" must end up in exactly one place: "icd10_codes", "cpt_codes", or
  "rejected_codes". Every code named in "replaced_by" must appear in "icd10_codes" or "cpt_codes".
"""


def _enforce_verification(result: dict) -> dict:
    """Re-check every final code so an unverified or invalid code can never reach the claim."""
    rejected = result.setdefault("rejected_codes", [])
    needs_review = result.setdefault("needs_review", [])

    accepted_icd = []
    for item in result.get("icd10_codes", []):
        check = lookup_icd10(item["code"])
        if check["valid"]:
            item["description"] = check["official_description"]
            item["verified"] = True
            accepted_icd.append(item)
        else:
            rejected.append({
                "code": item["code"],
                "system": "ICD-10-CM",
                "reason": f"Failed automatic verification: {check['reason']}",
                "replaced_by": None,
            })
    result["icd10_codes"] = accepted_icd
    accepted_icd_codes = {item["code"].upper() for item in accepted_icd}

    for item in result.get("cpt_codes", []):
        check = lookup_cpt(item["code"])
        item["verified"] = check["found"]
        if check["found"]:
            item["description"] = check["official_description"]
        else:
            needs_review.append({"code": item["code"], "issue": "CPT code is not in the reference list, so it could not be verified."})

        item["linked_icd10"] = [code for code in item.get("linked_icd10", []) if code.upper() in accepted_icd_codes]
        if not item["linked_icd10"]:
            needs_review.append({"code": item["code"], "issue": "No verified ICD-10-CM code is linked to support medical necessity."})

    final_codes = accepted_icd_codes | {_norm(item["code"]) for item in result.get("cpt_codes", [])}
    result["rejected_codes"] = [item for item in rejected if _norm(item["code"]) not in final_codes]
    return result


CODE_PATTERN = re.compile(r"\b(?:[A-Z]\d[0-9A-Z](?:\.[0-9A-Z]{1,4})?|\d{4}[0-9A-Z])\b")


def _norm(code: str) -> str:
    return code.strip().upper()


def _unaccounted_codes(result: dict) -> list[str]:
    """Codes the agent drafted or named as replacements but then neither kept nor rejected."""
    final = {_norm(item["code"]) for item in result.get("icd10_codes", []) + result.get("cpt_codes", [])}
    rejected = {_norm(item["code"]) for item in result.get("rejected_codes", [])}

    expected = {_norm(item["code"]) for item in result.get("initial_candidates", [])}
    replacements = {
        code
        for item in result.get("rejected_codes", [])
        for code in CODE_PATTERN.findall((item.get("replaced_by") or "").upper())
    }
    return sorted((expected - rejected - final) | (replacements - final))


def extract_codes(soap_note: dict) -> dict:
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Code this SOAP note:\n{json.dumps(soap_note, indent=2, ensure_ascii=False)}"},
    ]
    result, tool_log = run_tool_agent(messages, TOOLS, HANDLERS)

    missing = _unaccounted_codes(result)
    if missing:
        messages.append({
            "role": "user",
            "content": f"These codes were drafted or named as replacements but appear in neither the final code lists "
            f"nor rejected_codes: {', '.join(missing)}. For each one, either add it to icd10_codes/cpt_codes "
            f"(verify it with a lookup first if you have not) or add it to rejected_codes with a reason. "
            f"Return the complete corrected JSON.",
        })
        result, retry_log = run_tool_agent(messages, TOOLS, HANDLERS)
        tool_log += retry_log
        for code in _unaccounted_codes(result):
            result.setdefault("needs_review", []).append(
                {"code": code, "issue": "Drafted by the coding agent but dropped without being kept or rejected."}
            )

    result = _enforce_verification(result)
    result["tool_calls"] = [{"tool": entry["tool"], "arguments": entry["arguments"]} for entry in tool_log]
    return result
