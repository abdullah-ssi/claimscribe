import json

from claimscribe.billing.amount_check import collect_numbers, unsupported_amounts
from claimscribe.billing.claim_builder import build_claim
from claimscribe.llm import run_tool_agent
from claimscribe.tools.clearinghouse import HANDLERS, TOOLS, get_remittance, register_claim, scrub_claim, stored_claim, submit_claim

SYSTEM_PROMPT = """You are a medical billing specialist at a clinic. The clinic's billing system has already built a
CMS-1500 professional claim from the verified SOAP note, codes, and insurance check. Your job is to review it, run the
clearinghouse checks, submit it when it is ready, read the payer's response, and tell the billing staff what to do next.
You have tools for the clearinghouse and the payer. Base every statement on tool results.

# Claim terms

- Status "ready": the claim can be submitted. "on_hold": something blocks payment (identity mismatch, inactive
  coverage, missing prior authorization); do not submit. "self_pay": nothing is payable by the insurer; there is no
  claim and the patient is billed directly.
- Patient bill: services the plan does not cover. They are not on the claim; the patient must sign an agreement to pay
  before the clinic bills them. Codes in patient_bill.unconfirmed are documented only as "ordered"; the patient must
  not be billed for them until staff confirm they were performed.
- Write-offs: bundled services the plan treats as part of another payment. The clinic cannot bill the patient for them.
- Remittance adjustment groups: CO = contractual, the clinic writes it off; PR = patient responsibility. Common codes:
  45 charge above allowed amount, 1 deductible, 2 coinsurance, 3 copay, 96 non-covered, 50 medical necessity,
  97 bundled, 197 missing authorization.

# Workflow

Step 1 - Call get_claim once and review the status, the form, the patient bill, and the write-offs.
Step 2 - Call scrub_claim once. Errors block submission; warnings need judgment.
Step 3 - If the status is "ready" and scrub_claim passed, decide:
         - Submit with submit_claim when the warnings are routine. Add a box_19_note only when the payer needs
           information that the boxes cannot carry; otherwise leave it out. Never invent clinical facts.
         - Or hold the claim for staff review (decision "held_for_review") when a warning means the claim could bill
           something that may not have happened or may be wrong. Name the warnings in "review_reasons".
Step 4 - If the claim was accepted, call get_remittance with the control_number from the submit_claim result.
Step 5 - Return the final JSON. Do not repeat a tool call whose result you already have.

# Rules

- Never submit a claim that is on hold or self-pay. "held_for_review" is only for a ready claim that passed the checks.
- Every dollar amount you write must appear exactly in a tool result. Never add, subtract, or split amounts. The
  patient's combined balance (remittance patient responsibility plus the patient bill) is in get_remittance
  clinic_totals.patient_owes_total; for self-pay or held claims, quote the patient bill total or the line charges.
- The visit has already happened. Write action items for after the visit: for example collect the patient's balance,
  get the signed agreement for patient-bill services, confirm services marked "ordered" were performed, obtain prior
  authorization and resubmit, correct identity or coverage details, bill the secondary coverage after the primary
  remittance, or write off bundled services.
- "scrub_notes": one plain-language sentence per scrub finding saying what it means and what to do.
- "remittance_explanation": 2-3 sentences explaining the payer's decision, or null if nothing was submitted.
- "summary": 2-4 sentences for the billing staff.

# Output

Respond with only a JSON object (no markdown) in this shape:
{
  "claim_id": string,
  "decision": "submitted" | "held_for_review" | "on_hold" | "self_pay" | "rejected",
  "review_reasons": [string],
  "box_19_note": string | null,
  "scrub_notes": [string],
  "remittance_explanation": string | null,
  "action_items": [string],
  "summary": string
}
"""

TEXT_FIELDS = ("summary", "remittance_explanation")
LIST_FIELDS = ("action_items", "scrub_notes", "review_reasons")


def _clinic_totals(claim: dict, remittance: dict | None) -> dict:
    remittance_patient = remittance["totals"]["patient_responsibility"] if remittance else 0.0
    unknown = claim["status"] == "on_hold" or (claim["status"] == "ready" and remittance is None)
    return {
        "patient_bill": claim["patient_bill"]["total"],
        "write_offs": round(sum(item["amount"] for item in claim["write_offs"]), 2),
        "patient_owes_total": None if unknown else round(remittance_patient + claim["patient_bill"]["total"], 2),
    }


def _remittance_with_totals(control_number: str) -> dict:
    remittance = get_remittance(control_number)
    if remittance.get("found"):
        remittance["clinic_totals"] = _clinic_totals(stored_claim(remittance["claim_id"]), remittance)
    return remittance


AGENT_HANDLERS = {**HANDLERS, "get_remittance": lambda args: _remittance_with_totals(args["control_number"])}


def _accepted_submission(tool_log: list[dict]) -> dict | None:
    for entry in tool_log:
        if entry["tool"] == "submit_claim" and isinstance(entry["result"], dict) and entry["result"].get("accepted"):
            return entry["result"]
    return None


def _enforce_facts(result: dict, claim_id: str, tool_log: list[dict], insurance: dict) -> dict:
    """Replace every fact in the agent's answer with values from the claim store, clearinghouse, and payer."""
    claim = stored_claim(claim_id)
    scrub = scrub_claim(claim_id)
    ack = _accepted_submission(tool_log)
    agent_decision = result.get("decision")
    warnings = [f["message"] for f in scrub["findings"] if f["severity"] == "warning"]
    agent_holds = (ack is None and claim["status"] == "ready" and scrub["passed"] and bool(warnings)
                   and agent_decision in ("held_for_review", "on_hold"))
    review = []

    if ack is None and claim["status"] == "ready" and scrub["passed"] and not agent_holds:
        ack = submit_claim(claim_id)
        review.append("The agent did not submit a ready claim without warnings; the billing system submitted it "
                      "without a box 19 note.")
        claim = stored_claim(claim_id)

    if claim["status"] != "ready":
        decision = claim["status"]
    elif ack and ack.get("accepted"):
        decision = "submitted"
    elif agent_holds:
        decision = "held_for_review"
    else:
        decision = "rejected"
    result["review_reasons"] = (result.get("review_reasons") or warnings) if decision == "held_for_review" else []

    remittance = _remittance_with_totals(ack["control_number"]) if ack and ack.get("accepted") else None
    result.update({
        "claim_id": claim_id,
        "decision": decision,
        "status": claim["status"],
        "hold_reasons": claim["hold_reasons"],
        "date_of_service": claim["date_of_service"],
        "patient_id": claim["patient_id"],
        "coverage_id": claim["coverage_id"],
        "box_19_note": (claim["cms1500"] or {}).get("19_additional_claim_info"),
        "cms1500": claim["cms1500"],
        "patient_bill": claim["patient_bill"],
        "write_offs": claim["write_offs"],
        "scrub": scrub,
        "submission": ack if ack else None,
        "remittance": remittance,
        "clinic_totals": _clinic_totals(claim, remittance),
    })
    if agent_decision and agent_decision != decision:
        result["agent_decision_overridden"] = agent_decision

    estimate = (insurance.get("totals") or {}).get("patient_pays")
    owes = result["clinic_totals"]["patient_owes_total"]
    if decision == "submitted" and estimate is not None and owes is not None and abs(owes - estimate) > 0.01:
        review.append(
            f"Patient balance after the remittance ({owes:.2f}) differs from "
            f"the insurance estimate ({estimate:.2f}); check whether the insurance result is out of date."
        )
    if claim["patient_bill"].get("unconfirmed"):
        review.append(
            f"The patient bill includes services documented only as ordered ({', '.join(claim['patient_bill']['unconfirmed'])}); "
            "confirm they were performed before billing the patient."
        )
    if review:
        result["needs_review"] = review
    return result


def _verified_numbers(result: dict) -> set[float]:
    return collect_numbers([result.get(key) for key in ("cms1500", "patient_bill", "write_offs", "remittance", "clinic_totals")])


def _free_text(result: dict) -> list[str]:
    texts = [result.get(field) or "" for field in TEXT_FIELDS]
    for field in LIST_FIELDS:
        texts += result.get(field) or []
    return texts


def _amount_retry_message(result: dict, unsupported: list[str]) -> dict:
    figures = {
        "clinic_totals": result.get("clinic_totals"),
        "patient_bill": result.get("patient_bill"),
        "write_offs": result.get("write_offs"),
        "remittance_totals": (result.get("remittance") or {}).get("totals"),
        "remittance_lines": [
            {key: line[key] for key in ("cpt_code", "status", "charge", "allowed_amount", "paid", "patient_responsibility")}
            for line in (result.get("remittance") or {}).get("lines", [])
        ],
    }
    return {
        "role": "user",
        "content": (
            f"These dollar amounts in your text do not match any verified figure: {', '.join(unsupported)}. "
            "They look like your own arithmetic. Rewrite scrub_notes, remittance_explanation, action_items, and "
            "summary so that every dollar amount is copied exactly from the verified figures below, and leave out a "
            "number when no figure holds it. Do not call submit_claim again. Return the full JSON object again.\n"
            + json.dumps(figures, indent=2)
        ),
    }


def _override_message(result: dict) -> dict:
    final = {
        "decision": result["decision"],
        "hold_reasons": result["hold_reasons"],
        "review_reasons": result["review_reasons"],
        "submission": result["submission"],
        "remittance": result["remittance"],
        "clinic_totals": result["clinic_totals"],
        "patient_bill": result["patient_bill"],
        "write_offs": result["write_offs"],
    }
    return {
        "role": "user",
        "content": (
            f"The billing system's rules overrode your decision '{result['agent_decision_overridden']}'. The final "
            f"decision is '{result['decision']}'. A ready claim that passes the checks is submitted unless scrub "
            "warnings justify holding it for review. Rewrite scrub_notes, remittance_explanation, action_items, "
            "review_reasons, and summary so they describe what actually happened, using only the final facts below. "
            "Do not call any tools. Return the full JSON object again.\n" + json.dumps(final, indent=2)
        ),
    }


def _rewrite_text(result: dict, messages: list[dict], tool_log: list[dict], message: dict) -> None:
    messages.append(message)
    revised, more_calls = run_tool_agent(messages, TOOLS, AGENT_HANDLERS)
    tool_log += more_calls
    for field in TEXT_FIELDS + LIST_FIELDS:
        if field != "review_reasons" or result["decision"] == "held_for_review":
            result[field] = revised.get(field, result.get(field))


def submit_claim_for_encounter(soap: dict, codes: dict, insurance: dict) -> dict:
    claim = build_claim(soap, codes, insurance)
    register_claim(claim)
    request = {
        "claim_id": claim["claim_id"],
        "patient": insurance.get("patient"),
        "insurance_eligibility": insurance.get("eligibility"),
        "secondary_coverage": insurance.get("secondary_coverage"),
    }
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": f"Process the claim for this encounter:\n{json.dumps(request, indent=2)}"},
    ]
    result, tool_log = run_tool_agent(messages, TOOLS, AGENT_HANDLERS)
    result = _enforce_facts(result, claim["claim_id"], tool_log, insurance)

    if result.get("agent_decision_overridden"):
        _rewrite_text(result, messages, tool_log, _override_message(result))
        result["text_rewritten_after_override"] = True

    unsupported = unsupported_amounts(_free_text(result), _verified_numbers(result))
    if unsupported:
        _rewrite_text(result, messages, tool_log, _amount_retry_message(result, unsupported))
        result["amount_corrections"] = unsupported
        unsupported = unsupported_amounts(_free_text(result), _verified_numbers(result))
    if unsupported:
        result.setdefault("needs_review", []).append(
            f"Dollar amounts in the text could not be matched to verified figures: {', '.join(unsupported)}. "
            "Trust the remittance, patient_bill, and clinic_totals fields over the free text."
        )

    result["tool_calls"] = [{"tool": entry["tool"], "arguments": entry["arguments"]} for entry in tool_log]
    return result
