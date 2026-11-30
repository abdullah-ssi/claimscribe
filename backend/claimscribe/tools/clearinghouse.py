"""Mock clearinghouse and payer for claim submission.

Claims live in memory for the current run only (no database writes), so this works on a read-only deployment.
The payer adjudicates with the same rules as the insurance check, so the payment explanation matches the estimate.
"""

import copy
import hashlib
import re
from datetime import date, timedelta

from claimscribe.tools.insurance_tools import check_eligibility, check_service_coverage, estimate_patient_cost

ICD10_FORMAT = re.compile(r"^[A-Z][0-9][0-9A-Z](\.[0-9A-Z]{1,4})?$")
MAX_BOX_19 = 80
MAX_LINES_PER_FORM = 6

_claims: dict[str, dict] = {}
_submissions: dict[str, dict] = {}


def register_claim(claim: dict) -> None:
    _claims[claim["claim_id"]] = copy.deepcopy(claim)


def stored_claim(claim_id: str) -> dict:
    if claim_id not in _claims:
        raise LookupError(f"Claim {claim_id} not found")
    return copy.deepcopy(_claims[claim_id])


def _npi_valid(npi: str | None) -> bool:
    if not npi or not re.fullmatch(r"\d{10}", npi):
        return False
    total = 0
    for i, digit in enumerate(reversed([int(d) for d in "80840" + npi[:9]])):
        if i % 2 == 0:
            digit = digit * 2 - 9 if digit * 2 > 9 else digit * 2
        total += digit
    return (10 - total % 10) % 10 == int(npi[9])


def _line_checks(claim: dict) -> list[dict]:
    form, dos = claim["cms1500"], claim["date_of_service"]
    return [
        check_service_coverage(claim["coverage_id"], line["24d_cpt_code"], line["linked_icd10"], dos)
        for line in form["24_service_lines"]
    ]


def _findings(claim: dict) -> list[dict]:
    findings: list[dict] = []

    def add(severity: str, box: str, message: str) -> None:
        findings.append({"severity": severity, "box": box, "message": message})

    if claim["status"] in ("on_hold", "self_pay"):
        for reason in claim["hold_reasons"]:
            add("error", "claim", f"Claim is {claim['status'].replace('_', ' ')}: {reason}")
    form = claim.get("cms1500")
    if not form:
        return findings

    required = {
        "1a": form["1a_insured_id"], "2": form["2_patient_name"], "3": form["3_patient_dob"] and form["3_patient_sex"],
        "4": form["4_insured_name"], "5": (form["5_patient_address"] or {}).get("street"),
        "6": form["6_patient_relationship"], "11": form["11_insured_group_number"], "21": form["21_diagnoses"],
        "24": form["24_service_lines"], "25": form["25_federal_tax_id"], "31": form["31_physician_signature"],
        "33": form["33_billing_provider"].get("phone"),
    }
    for box, value in required.items():
        if not value:
            add("error", box, f"Box {box} is required")

    for box, npi in (("32a", form["32_service_facility"]["npi"]), ("33a", form["33_billing_provider"]["npi"])):
        if not _npi_valid(npi):
            add("error", box, f"NPI {npi} fails the NPI check digit")

    letters = {dx["letter"] for dx in form["21_diagnoses"]}
    for dx in form["21_diagnoses"]:
        if not ICD10_FORMAT.match(dx["code"]):
            add("error", "21", f"{dx['code']} is not a valid ICD-10-CM code format")

    eligibility = check_eligibility(claim["coverage_id"], claim["date_of_service"])
    if not eligibility["active"]:
        add("error", "24A", f"Date of service is outside active coverage: {eligibility['status_detail']}")

    documented_in_office = any(test.get("setting") == "in_office" for test in claim.get("documented_tests", []))
    for number, (line, check) in enumerate(zip(form["24_service_lines"], _line_checks(claim)), start=1):
        box = f"24 line {number}"
        if not _npi_valid(line["24j_rendering_npi"]):
            add("error", box, f"Rendering NPI {line['24j_rendering_npi']} fails the NPI check digit")
        if not line["24e_diagnosis_pointer"]:
            add("error", box, f"{line['24d_cpt_code']} has no diagnosis pointer")
        elif not set(line["24e_diagnosis_pointer"]) <= letters:
            add("error", box, f"{line['24d_cpt_code']} points to a diagnosis letter not listed in box 21")
        if line["24g_units"] < 1:
            add("error", box, f"{line['24d_cpt_code']} has invalid units")
        if check.get("charge") is not None and round(check["charge"] * line["24g_units"], 2) != line["24f_charges"]:
            add("error", box, f"{line['24d_cpt_code']} charge does not match the clinic fee schedule")
        if check["decision"] == "unknown_code":
            add("error", box, f"{line['24d_cpt_code']} is not a valid CPT code for this payer")
        if check["decision"] == "prior_auth_required":
            add("error", "23", f"{line['24d_cpt_code']} requires prior authorization that is not on file")
        elif check.get("prior_auth_required") and not form["23_prior_authorization_number"]:
            add("error", "23", f"{line['24d_cpt_code']} requires the prior authorization number in box 23")
        if (check.get("category") or "").startswith("Laboratory") and not documented_in_office:
            add("error", box, f"{line['24d_cpt_code']} is a lab test with no in-office test documented; "
                              "an outside lab bills its own tests")
        if line.get("coding_status") and line["coding_status"] != "performed":
            add("warning", box, f"{line['24d_cpt_code']} is documented as '{line['coding_status']}'; confirm it was "
                                "performed on the date of service before submitting")
        if line.get("unlinked_icd10"):
            add("warning", box, f"{line['24d_cpt_code']} was linked to codes not on the claim: {', '.join(line['unlinked_icd10'])}")
        if line.get("pointers_dropped"):
            add("warning", box, f"{line['24d_cpt_code']} has more than 4 linked diagnoses; extra pointers dropped")

    if len(form["24_service_lines"]) > MAX_LINES_PER_FORM:
        add("warning", "24", f"More than {MAX_LINES_PER_FORM} service lines; the claim prints on multiple forms")
    return findings


def _control_number(claim_id: str) -> str:
    return "CCN" + str(int(hashlib.sha1(claim_id.encode()).hexdigest(), 16))[:10]


# Tools ----------------------------------------------------------------------------------------------

def get_claim(claim_id: str) -> dict:
    claim = stored_claim(claim_id)
    return {key: claim[key] for key in ("claim_id", "status", "hold_reasons", "date_of_service", "cms1500",
                                        "patient_bill", "write_offs", "documented_tests")}


def scrub_claim(claim_id: str) -> dict:
    findings = _findings(stored_claim(claim_id))
    errors = [f for f in findings if f["severity"] == "error"]
    return {"claim_id": claim_id, "passed": not errors, "error_count": len(errors),
            "warning_count": len(findings) - len(errors), "findings": findings}


def submit_claim(claim_id: str, box_19_note: str | None = None) -> dict:
    claim = stored_claim(claim_id)
    if claim["status"] != "ready":
        return {"accepted": False, "claim_id": claim_id,
                "errors": [f"Claim is {claim['status'].replace('_', ' ')} and cannot be submitted"] + claim["hold_reasons"]}
    note = (box_19_note or "").strip() or None
    if note and len(note) > MAX_BOX_19:
        return {"accepted": False, "claim_id": claim_id, "errors": [f"Box 19 note exceeds {MAX_BOX_19} characters"]}

    errors = [f["message"] for f in _findings(claim) if f["severity"] == "error"]
    if errors:
        return {"accepted": False, "claim_id": claim_id, "errors": errors}

    claim["cms1500"]["19_additional_claim_info"] = note
    _claims[claim_id] = claim
    control_number = _control_number(claim_id)
    ack = {
        "accepted": True,
        "claim_id": claim_id,
        "control_number": control_number,
        "clearinghouse": "MockClear Clearinghouse",
        "payer": claim["cms1500"]["carrier"]["name"],
        "received_date": date.today().isoformat(),
        "box_19_note": note,
    }
    _submissions[control_number] = {"claim_id": claim_id, "ack": ack}
    return ack


def _adjustments(line: dict, decision: str, in_network: bool) -> list[dict]:
    denials = {
        "prior_auth_required": ("CO", "197", "Precertification/authorization absent"),
        "not_covered": ("PR", "96", "Non-covered charge"),
        "medical_necessity_not_met": ("CO", "50", "Not deemed a medical necessity by the payer"),
        "bundled": ("CO", "97", "Included in the payment for another service"),
        "unknown_code": ("CO", "181", "Procedure code was invalid on the date of service"),
    }
    if decision in denials:
        group, code, reason = denials[decision]
        return [{"group": group, "code": code, "reason": reason, "amount": line["charge"]}]

    adjustments = []
    above_allowed = round(line["charge"] - (line["allowed_amount"] or 0), 2)
    if above_allowed:
        adjustments.append({"group": "CO" if in_network else "PR", "code": "45",
                            "reason": "Charge exceeds the allowed amount", "amount": above_allowed})
    for key, code, reason in (("deductible", "1", "Deductible"), ("coinsurance", "2", "Coinsurance"),
                              ("copay", "3", "Copay")):
        if line[key]:
            adjustments.append({"group": "PR", "code": code, "reason": reason, "amount": line[key]})
    return adjustments


def get_remittance(control_number: str) -> dict:
    if control_number not in _submissions:
        return {"found": False, "detail": f"No accepted claim with control number {control_number}"}
    claim = stored_claim(_submissions[control_number]["claim_id"])
    form, dos = claim["cms1500"], claim["date_of_service"]
    services = [{"cpt_code": line["24d_cpt_code"], "icd10_codes": line["linked_icd10"]} for line in form["24_service_lines"]]
    estimate = estimate_patient_cost(claim["coverage_id"], services, dos)
    in_network = estimate["network_status"] == "in_network"

    lines = []
    for line in estimate["lines"]:
        adjustments = _adjustments(line, line["decision"], in_network)
        patient_responsibility = round(sum(a["amount"] for a in adjustments if a["group"] == "PR"), 2)
        denied = line["decision"] != "covered"
        lines.append({
            "cpt_code": line["cpt_code"],
            "status": "denied" if denied else ("paid" if line["plan_pays"] else "processed_no_payment"),
            "charge": line["charge"],
            "allowed_amount": line["allowed_amount"] or 0.0,
            "paid": line["plan_pays"],
            "patient_responsibility": patient_responsibility,
            "adjustments": adjustments,
        })

    denied_count = sum(line["status"] == "denied" for line in lines)
    status = "denied" if denied_count == len(lines) else "partially_paid" if denied_count else "paid"

    def total(key):
        return round(sum(line[key] for line in lines), 2)

    paid = total("paid")
    return {
        "found": True,
        "control_number": control_number,
        "claim_id": claim["claim_id"],
        "payer": form["carrier"]["name"],
        "claim_status": status,
        "processed_as": "primary",
        "network_status": estimate["network_status"],
        "lines": lines,
        "totals": {
            "charge": total("charge"),
            "allowed_amount": total("allowed_amount"),
            "paid": paid,
            "patient_responsibility": total("patient_responsibility"),
            "contractual_adjustment": round(sum(a["amount"] for line in lines for a in line["adjustments"]
                                                if a["group"] == "CO"), 2),
        },
        "payment": {
            "method": "EFT" if paid else None,
            "trace_number": "EFT" + control_number[3:] if paid else None,
            "expected_date": (date.fromisoformat(dos) + timedelta(days=14)).isoformat() if paid else None,
        },
    }


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_claim",
            "description": "Get the draft claim: status (ready, on_hold, self_pay), hold reasons, the filled CMS-1500 boxes, "
            "the patient bill (services the plan does not cover), write-offs (bundled services), and the tests documented "
            "in the SOAP note.",
            "parameters": {"type": "object", "properties": {"claim_id": {"type": "string"}}, "required": ["claim_id"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "scrub_claim",
            "description": "Run the clearinghouse's pre-submission checks: required boxes, NPI check digits, diagnosis pointers, "
            "ICD-10 format, fee schedule charges, prior authorization, outside-lab tests, coverage dates, and service "
            "status. Returns findings with severity error (blocks submission) or warning (review).",
            "parameters": {"type": "object", "properties": {"claim_id": {"type": "string"}}, "required": ["claim_id"]},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "submit_claim",
            "description": "Submit a ready claim to the clearinghouse. Returns an acknowledgment with a control number if "
            "accepted, or the rejection errors. Claims on hold or self-pay cannot be submitted.",
            "parameters": {
                "type": "object",
                "properties": {
                    "claim_id": {"type": "string"},
                    "box_19_note": {"type": "string", "description": f"Optional additional claim information, at most {MAX_BOX_19} characters"},
                },
                "required": ["claim_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_remittance",
            "description": "Get the payer's decision for an accepted claim (an electronic remittance advice): each line paid, "
            "denied, or adjusted, with standard adjustment codes (group CO = clinic writes off, PR = patient owes), the "
            "amount paid, patient responsibility, and payment details.",
            "parameters": {"type": "object", "properties": {"control_number": {"type": "string"}}, "required": ["control_number"]},
        },
    },
]

HANDLERS = {
    "get_claim": lambda args: get_claim(args["claim_id"]),
    "scrub_claim": lambda args: scrub_claim(args["claim_id"]),
    "submit_claim": lambda args: submit_claim(args["claim_id"], args.get("box_19_note")),
    "get_remittance": lambda args: get_remittance(args["control_number"]),
}
