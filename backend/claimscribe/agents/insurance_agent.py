import json
from datetime import date

from claimscribe.billing.amount_check import collect_numbers, unsupported_amounts
from claimscribe.llm import run_tool_agent
from claimscribe.tools.insurance_tools import (
    HANDLERS,
    TOOLS,
    check_eligibility,
    check_service_coverage,
    estimate_patient_cost,
    get_patient_coverages,
    verify_member,
)

SYSTEM_PROMPT = """You are an insurance eligibility and benefits verification specialist at a medical clinic.
Before a claim is submitted, you verify the patient's insurance with the payer and determine whether each billed
service (CPT code) is covered, what the plan pays, and what the patient owes. You have tools that query the payer's
records. Use them for every fact; never guess coverage, benefits, or amounts.

# What an eligibility and benefits check covers

1. Identity: the member ID exists and the patient's name and date of birth match the payer's records.
2. Active coverage: the policy is active on the date of service (status, effective and termination dates).
3. Plan and network: plan type, whether the clinic and rendering provider are in network, whether the plan pays
   anything out of network, and whether a referral is required.
4. Benefits: deductible and out-of-pocket maximum (met and remaining), coinsurance, and copays.
5. Each service: covered or excluded, prior authorization required and on file, medical necessity (the linked
   diagnoses justify the service), cost-sharing terms, and allowed amount.
6. Patient cost: what the plan pays and what the patient owes per service and in total.
7. Coordination of benefits: whether a secondary coverage exists and whether it is active.

# Workflow

Step 1 - Call get_patient_coverages for the patient. Identify the primary coverage and any secondary coverage.
Step 2 - Call verify_member with the primary coverage's member ID and the patient's first name, last name, and DOB.
Step 3 - Call check_eligibility for the primary coverage (and for the secondary coverage, if there is one).
Step 4 - Call check_service_coverage for every CPT code, passing the ICD-10 codes linked to that CPT code.
Step 5 - Call estimate_patient_cost once with all CPT codes and their linked ICD-10 codes.
Step 6 - Return the final JSON.

You may request several tool calls at once when they do not depend on each other.

# Rules

- Base every statement on tool results. Never calculate dollar amounts yourself; copy them from estimate_patient_cost.
- Every dollar amount you write in "explanation", "action_items", "summary", or the secondary coverage "note" must
  appear exactly in a tool result: a service line, a total, or a benefit value. Never add, subtract, multiply, or
  split amounts. For a breakdown of the patient's share, quote the estimate_patient_cost totals (deductible, copay,
  coinsurance, balance_bill, not_covered_charges) or the per-service lines. If no tool field holds the number you
  want, describe it without a number. When you break the patient's total into parts, list every nonzero part
  (including not_covered_charges and balance_bill), not just some of them.
- Eligibility status:
  - "ineligible": identity not verified, or no active primary coverage on the date of service.
  - "eligible_with_issues": coverage is active, but at least one service is not covered, is bundled, needs prior
    authorization that is not on file, fails medical necessity, or the clinic is out of network.
  - "eligible": coverage is active, the clinic is in network, and every service is covered.
- For each service, write a one-sentence plain-language "explanation" of the decision.
- "action_items": concrete next steps for the clinic's billing staff, for example:
  - obtain prior authorization before submitting the claim (name the CPT codes),
  - tell the patient about non-covered services and get their signed agreement to pay before billing them,
  - write off bundled services; never bill the patient for them,
  - send point-of-care tests to a network reference lab when the plan excludes them,
  - inform the patient about out-of-network costs and possible balance billing,
  - collect the copay or estimated patient responsibility at checkout,
  - bill the secondary coverage after the primary payer processes the claim.
  Use an empty list if nothing needs to be done.
- "summary": 2-4 sentences for a clinician or front-desk reader.

# Output

Respond with only a JSON object (no markdown) in this shape:
{
  "patient": {"patient_id": string, "name": string, "dob": string, "sex": string, "mrn": string},
  "coverage": {"coverage_id": string, "payer": string, "plan": string, "plan_type": string, "member_id": string,
               "group_number": string, "relationship_to_subscriber": string, "subscriber": string,
               "effective_date": string, "termination_date": string | null, "network_status": "in_network" | "out_of_network"},
  "identity_verification": {"verified": boolean, "mismatched_fields": [string]},
  "eligibility": {"status": "eligible" | "eligible_with_issues" | "ineligible", "reasons": [string]},
  "benefits": object,
  "services": [
    {"cpt_code": string, "description": string, "decision": string, "covered": boolean,
     "prior_auth_required": boolean, "prior_auth_on_file": boolean | null, "prior_auth_number": string | null,
     "medical_necessity_met": boolean, "network_status": string, "charge": number, "allowed_amount": number | null,
     "deductible": number, "copay": number, "coinsurance": number, "plan_pays": number, "patient_pays": number,
     "balance_bill": number, "explanation": string}
  ],
  "totals": {"charge": number, "allowed_amount": number, "deductible": number, "copay": number, "coinsurance": number,
             "plan_pays": number, "patient_pays": number, "balance_bill": number, "not_covered_charges": number},
  "secondary_coverage": null | {"coverage_id": string, "payer": string, "plan": string, "member_id": string,
                                "active": boolean, "benefits": object, "note": string},
  "action_items": [string],
  "summary": string
}
"""


def _services_input(codes: dict) -> list[dict]:
    return [{"cpt_code": item["code"], "icd10_codes": item.get("linked_icd10", [])} for item in codes.get("cpt_codes", [])]


def _enforce_facts(result: dict, codes: dict, patient_id: str, dos: str) -> dict:
    """Overwrite every fact in the agent's answer with values recomputed from the payer database."""
    info = get_patient_coverages(patient_id)
    patient = info["patient"]
    primary = next((c for c in info["coverages"] if c["priority"] == "primary"), None)
    secondary = next((c for c in info["coverages"] if c["priority"] == "secondary"), None)

    result["date_of_service"] = dos
    result["patient"] = {
        "patient_id": patient["patient_id"],
        "name": f"{patient['first_name']} {patient['last_name']}",
        "dob": patient["dob"],
        "sex": patient["sex"],
        "mrn": patient["mrn"],
    }

    if primary is None:
        result.update({
            "coverage": None,
            "identity_verification": {"verified": False, "mismatched_fields": []},
            "eligibility": {"status": "ineligible", "reasons": ["No insurance coverage on file; treat as self-pay"]},
            "services": [],
            "totals": None,
            "secondary_coverage": None,
        })
        return result

    verification = verify_member(primary["member_id"], patient["first_name"], patient["last_name"], patient["dob"])
    elig = check_eligibility(primary["coverage_id"], dos)
    services_input = _services_input(codes)
    estimate = estimate_patient_cost(primary["coverage_id"], services_input, dos)
    cost_by_code = {line["cpt_code"]: line for line in estimate["lines"]}
    explanations = {s.get("cpt_code"): s.get("explanation") for s in result.get("services", [])}

    result["coverage"] = {
        "coverage_id": primary["coverage_id"],
        "payer": elig["payer"]["name"],
        "plan": elig["plan"]["name"],
        "plan_type": elig["plan"]["type"],
        "member_id": elig["member_id"],
        "group_number": elig["group_number"],
        "relationship_to_subscriber": elig["relationship_to_subscriber"],
        "subscriber": elig["subscriber"]["name"],
        "effective_date": elig["effective_date"],
        "termination_date": elig["termination_date"],
        "network_status": estimate["network_status"],
    }
    result["identity_verification"] = {
        "verified": verification["identity_verified"],
        "mismatched_fields": verification.get("mismatched_fields", []),
    }
    result["benefits"] = elig["benefits"]

    services, reasons = [], []
    for item in services_input:
        check = check_service_coverage(primary["coverage_id"], item["cpt_code"], item["icd10_codes"], dos)
        cost = cost_by_code.get(check["cpt_code"], {})
        auth = check.get("prior_auth") or {}
        services.append({
            "cpt_code": check["cpt_code"],
            "description": check.get("description"),
            "decision": check["decision"],
            "covered": check["covered"],
            "prior_auth_required": check.get("prior_auth_required", False),
            "prior_auth_on_file": auth.get("on_file") if check.get("prior_auth_required") else None,
            "prior_auth_number": auth.get("auth_number"),
            "medical_necessity_met": (check.get("medical_necessity") or {}).get("met", False),
            "network_status": check.get("network_status"),
            "charge": cost.get("charge"),
            "allowed_amount": cost.get("allowed_amount"),
            "deductible": cost.get("deductible"),
            "copay": cost.get("copay"),
            "coinsurance": cost.get("coinsurance"),
            "plan_pays": cost.get("plan_pays"),
            "patient_pays": cost.get("patient_pays"),
            "balance_bill": cost.get("balance_bill"),
            "explanation": explanations.get(check["cpt_code"]) or "; ".join(check.get("reasons", [])),
        })
        if check["decision"] != "covered":
            reasons.append(f"{check['cpt_code']}: {check['decision'].replace('_', ' ')} ({'; '.join(check.get('reasons', []))})")
    result["services"] = services
    result["totals"] = {key: estimate["totals"][key] for key in ("charge", "allowed_amount", "deductible", "copay", "coinsurance",
                                                                 "plan_pays", "patient_pays", "balance_bill", "not_covered_charges")}
    result["benefits_after_visit"] = {
        "deductible_remaining": estimate["deductible_remaining_after"],
        "out_of_pocket_remaining": estimate["out_of_pocket_remaining_after"],
    }

    if not verification["identity_verified"]:
        status = "ineligible"
        reasons.insert(0, f"Identity not verified: mismatched {', '.join(verification.get('mismatched_fields', [])) or 'member ID'}")
    elif not elig["active"]:
        status = "ineligible"
        reasons.insert(0, elig["status_detail"])
    else:
        if estimate["network_status"] == "out_of_network":
            reasons.insert(0, "Clinic is out of network for this plan"
                           + ("" if elig["out_of_network_benefits"] else " and the plan has no out-of-network benefits"))
        status = "eligible_with_issues" if reasons else "eligible"

    agent_status = (result.get("eligibility") or {}).get("status")
    result["eligibility"] = {"status": status, "reasons": reasons}
    if agent_status and agent_status != status:
        result["eligibility"]["agent_status_overridden"] = agent_status

    if secondary:
        sec = check_eligibility(secondary["coverage_id"], dos)
        note = (result.get("secondary_coverage") or {}).get("note") or "Bill after the primary payer processes the claim."
        result["secondary_coverage"] = {
            "coverage_id": secondary["coverage_id"],
            "payer": sec["payer"]["name"],
            "plan": sec["plan"]["name"],
            "member_id": sec["member_id"],
            "active": sec["active"],
            "benefits": sec["benefits"],
            "note": note,
        }
    else:
        result["secondary_coverage"] = None
    return result


def _free_text(result: dict) -> list[str]:
    texts = [result.get("summary") or "", *(result.get("action_items") or [])]
    texts += [s.get("explanation") or "" for s in result.get("services") or []]
    texts.append((result.get("secondary_coverage") or {}).get("note") or "")
    return texts


def _unsupported_amounts(result: dict) -> list[str]:
    """Dollar amounts in the agent's free text that do not match any database-verified figure."""
    verified = collect_numbers([result.get(key) for key in ("benefits", "services", "totals", "benefits_after_visit")])
    verified |= collect_numbers((result.get("secondary_coverage") or {}).get("benefits"))
    return unsupported_amounts(_free_text(result), verified)


def _amount_retry_message(result: dict, unsupported: list[str]) -> dict:
    figures = {key: result.get(key) for key in ("totals", "benefits_after_visit")}
    figures["services"] = [
        {key: s.get(key) for key in ("cpt_code", "decision", "charge", "allowed_amount", "deductible", "copay",
                                     "coinsurance", "plan_pays", "patient_pays", "balance_bill")}
        for s in result.get("services") or []
    ]
    return {
        "role": "user",
        "content": (
            f"These dollar amounts in your text do not match any verified figure: {', '.join(unsupported)}. "
            "They look like your own arithmetic. Rewrite the explanations, action_items, summary, and secondary "
            "coverage note so that every dollar amount is copied exactly from the verified figures below; quote "
            "the totals for breakdowns instead of adding lines yourself, and leave out a number when no figure "
            "holds it. Return the full JSON object again.\n" + json.dumps(figures, indent=2)
        ),
    }


def verify_insurance(codes: dict, patient_id: str, date_of_service: str | None = None) -> dict:
    dos = date_of_service or date.today().isoformat()
    request = {
        "patient_id": patient_id,
        "date_of_service": dos,
        "services": _services_input(codes),
        "icd10_codes": [
            {"code": item["code"], "description": item.get("description"), "primary": item.get("primary", False)}
            for item in codes.get("icd10_codes", [])
        ],
    }
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Verify insurance for this encounter:\n{json.dumps(request, indent=2)}"},
    ]
    result, tool_log = run_tool_agent(messages, TOOLS, HANDLERS)
    result = _enforce_facts(result, codes, patient_id, dos)

    unsupported = _unsupported_amounts(result)
    if unsupported:
        messages.append(_amount_retry_message(result, unsupported))
        revised, more_calls = run_tool_agent(messages, TOOLS, HANDLERS)
        tool_log += more_calls
        result = _enforce_facts(revised, codes, patient_id, dos)
        result["amount_corrections"] = unsupported
        unsupported = _unsupported_amounts(result)
    if unsupported:
        result["needs_review"] = [
            f"Dollar amounts in the text could not be matched to verified figures: {', '.join(unsupported)}. "
            "Trust the services and totals fields over the free text."
        ]

    result["tool_calls"] = [{"tool": entry["tool"], "arguments": entry["arguments"]} for entry in tool_log]
    return result
