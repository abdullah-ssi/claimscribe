"""Build a CMS-1500 professional claim from verified pipeline data.

Every box is filled by code from the coding stage, the insurance check, and the payer database. The LLM never
writes form fields. Fixed rules decide which services go to the insurer, which go on a patient bill, which are
written off, and whether the claim is held.
"""

import re
from contextlib import closing
from datetime import date

from claimscribe.insurance_db import connect
from claimscribe.tools.insurance_tools import check_eligibility, check_service_coverage, verify_member

MAX_DIAGNOSES = 12
MAX_POINTERS = 4
PLACE_OF_SERVICE_OFFICE = "11"
EVALUATION_CATEGORIES = ("Office visit", "Preventive visit")
EXACT_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")

INSURER_DECISIONS = ("covered", "prior_auth_required", "unknown_code")
PATIENT_BILL_DECISIONS = ("not_covered", "medical_necessity_not_met")


def _form_name(first: str, last: str) -> str:
    return f"{last.upper()}, {first.upper()}"


def _db_context(patient_id: str) -> dict:
    with closing(connect()) as conn:
        patient = conn.execute("SELECT * FROM patients WHERE patient_id = ?", (patient_id,)).fetchone()
        coverages = conn.execute(
            """
            SELECT c.*, pl.plan_name, py.payer_id, py.name AS payer_name, py.claims_address
            FROM coverages c
            JOIN plans pl ON pl.plan_id = c.plan_id
            JOIN payers py ON py.payer_id = pl.payer_id
            WHERE c.patient_id = ?
            """,
            (patient_id,),
        ).fetchall()
        providers = {row["provider_type"]: dict(row) for row in conn.execute("SELECT * FROM providers")}
    if patient is None:
        raise LookupError(f"Patient {patient_id} not found")
    by_priority = {row["priority"]: dict(row) for row in coverages}
    return {
        "patient": dict(patient),
        "primary": by_priority.get("primary"),
        "secondary": by_priority.get("secondary"),
        "billing": providers["organization"],
        "rendering": providers["individual"],
    }


def _diagnoses(codes: dict) -> list[dict]:
    verified = [item for item in codes.get("icd10_codes", []) if item.get("verified", True)]
    verified.sort(key=lambda item: not item.get("primary", False))
    return [
        {"letter": chr(ord("A") + index), "code": item["code"], "description": item.get("description")}
        for index, item in enumerate(verified[:MAX_DIAGNOSES])
    ]


def _onset_date(soap: dict) -> str | None:
    for symptom in (soap.get("subjective") or {}).get("symptoms") or []:
        match = EXACT_DATE.search(symptom.get("onset") or "")
        if match:
            return match.group(0)
    return None


def _service_lines(codes: dict, coverage_id: str, dos: str) -> list[dict]:
    lines = []
    for item in codes.get("cpt_codes", []):
        check = check_service_coverage(coverage_id, item["code"], item.get("linked_icd10", []), dos)
        lines.append({
            "cpt_code": check["cpt_code"],
            "description": check.get("description") or item.get("description"),
            "category": check.get("category"),
            "units": int(item.get("units") or 1),
            "unit_charge": check.get("charge"),
            "linked_icd10": item.get("linked_icd10", []),
            "coding_status": item.get("status"),
            "decision": check["decision"],
            "reasons": check.get("reasons", []),
            "prior_auth_number": (check.get("prior_auth") or {}).get("auth_number"),
        })
    lines.sort(key=lambda line: not (line["category"] or "").startswith(EVALUATION_CATEGORIES))
    return lines


def _form_line(line: dict, letters: dict[str, str], dos: str, rendering_npi: str) -> dict:
    linked = sorted({letters[code] for code in line["linked_icd10"] if code in letters})
    charge = round((line["unit_charge"] or 0) * line["units"], 2)
    return {
        "24a_date_from": dos,
        "24a_date_to": dos,
        "24b_place_of_service": PLACE_OF_SERVICE_OFFICE,
        "24c_emg": None,
        "24d_cpt_code": line["cpt_code"],
        "24d_modifiers": [],
        "24e_diagnosis_pointer": "".join(linked[:MAX_POINTERS]),
        "24f_charges": charge,
        "24g_units": line["units"],
        "24h_epsdt": None,
        "24j_rendering_npi": rendering_npi,
        "description": line["description"],
        "linked_icd10": line["linked_icd10"],
        "unlinked_icd10": [code for code in line["linked_icd10"] if code not in letters],
        "pointers_dropped": linked[MAX_POINTERS:],
    }


def _address(row: dict) -> dict:
    return {"street": row.get("address_line"), "city": row.get("city"), "state": row.get("state"),
            "zip": row.get("zip"), "phone": row.get("phone")}


def _cms1500(ctx: dict, diagnoses: list[dict], form_lines: list[dict], soap: dict, dos: str) -> dict:
    patient, primary, secondary = ctx["patient"], ctx["primary"], ctx["secondary"]
    billing, rendering = ctx["billing"], ctx["rendering"]
    auth_numbers = sorted({line["prior_auth_number"] for line in form_lines if line.get("prior_auth_number")})
    onset = _onset_date(soap)
    return {
        "carrier": {"payer_id": primary["payer_id"], "name": primary["payer_name"], "address": primary["claims_address"]},
        "1_insurance_type": "Group Health Plan",
        "1a_insured_id": primary["member_id"],
        "2_patient_name": _form_name(patient["first_name"], patient["last_name"]),
        "3_patient_dob": patient["dob"],
        "3_patient_sex": patient["sex"],
        "4_insured_name": _form_name(primary["subscriber_first_name"], primary["subscriber_last_name"]),
        "5_patient_address": _address(patient),
        "6_patient_relationship": primary["relationship_to_subscriber"],
        "7_insured_address": _address(patient),
        "8_reserved": None,
        "9_other_insured_name": _form_name(secondary["subscriber_first_name"], secondary["subscriber_last_name"]) if secondary else None,
        "9a_other_insured_policy": f"{secondary['member_id']} / {secondary['group_number']}" if secondary else None,
        "9d_other_insurance_plan": f"{secondary['payer_name']} - {secondary['plan_name']}" if secondary else None,
        "10a_employment_related": False,
        "10b_auto_accident": False,
        "10b_state": None,
        "10c_other_accident": False,
        "10d_claim_codes": None,
        "11_insured_group_number": primary["group_number"],
        "11a_insured_dob": primary["subscriber_dob"],
        "11a_insured_sex": primary["subscriber_sex"],
        "11b_other_claim_id": None,
        "11c_insurance_plan_name": primary["plan_name"],
        "11d_another_health_plan": secondary is not None,
        "12_patient_signature": "SIGNATURE ON FILE",
        "12_date": dos,
        "13_insured_signature": "SIGNATURE ON FILE",
        "14_date_of_current_illness": onset,
        "14_qualifier": "431" if onset else None,
        "15_other_date": None,
        "16_unable_to_work": None,
        "17_referring_provider": None,
        "17b_referring_npi": None,
        "18_hospitalization_dates": None,
        "19_additional_claim_info": None,
        "20_outside_lab": False,
        "20_outside_lab_charges": None,
        "21_icd_indicator": "0",
        "21_diagnoses": diagnoses,
        "22_resubmission_code": None,
        "22_original_ref_no": None,
        "23_prior_authorization_number": ", ".join(auth_numbers) or None,
        "24_service_lines": [{k: v for k, v in line.items() if k != "prior_auth_number"} for line in form_lines],
        "25_federal_tax_id": billing["tax_id"],
        "25_tax_id_type": "EIN",
        "26_patient_account_no": patient["mrn"],
        "27_accept_assignment": True,
        "28_total_charge": round(sum(line["24f_charges"] for line in form_lines), 2),
        "29_amount_paid": 0.0,
        "30_reserved": None,
        "31_physician_signature": rendering["name"],
        "31_date": dos,
        "32_service_facility": {"name": billing["name"], "address": billing["address"], "npi": billing["npi"]},
        "33_billing_provider": {"name": billing["name"], "address": billing["address"], "phone": billing["phone"],
                                "npi": billing["npi"]},
    }


def build_claim(soap: dict, codes: dict, insurance: dict, date_of_service: str | None = None,
                self_pay_reason: str | None = None) -> dict:
    """self_pay_reason bills every service to the patient instead of building an insurance claim."""
    dos = date_of_service or insurance.get("date_of_service") or date.today().isoformat()
    patient_id = insurance["patient"]["patient_id"]
    ctx = _db_context(patient_id)
    patient, primary = ctx["patient"], ctx["primary"]
    claim = {
        "claim_id": f"CLM-{patient['mrn'].removeprefix('MRN-')}-{dos.replace('-', '')}",
        "patient_id": patient_id,
        "coverage_id": primary["coverage_id"] if primary else None,
        "date_of_service": dos,
        "status": None,
        "hold_reasons": [],
        "cms1500": None,
        "patient_bill": {"lines": [], "total": 0.0, "requires_signed_agreement": False, "unconfirmed": []},
        "write_offs": [],
        "documented_tests": [
            {"name": test.get("name"), "setting": test.get("setting"), "status": test.get("status")}
            for test in (soap.get("plan") or {}).get("tests_and_procedures") or []
        ] + [
            {"name": item.get("description"), "setting": "in_office", "status": "performed", "confirmed_by_staff": True}
            for item in codes.get("cpt_codes", []) if item.get("confirmed_by_staff")
        ],
    }

    if primary is None:
        claim["status"] = "self_pay"
        claim["hold_reasons"].append("No insurance coverage on file")
        return claim

    identity = verify_member(primary["member_id"], patient["first_name"], patient["last_name"], patient["dob"])
    eligibility = check_eligibility(primary["coverage_id"], dos)
    ineligible = not identity["identity_verified"] or not eligibility["active"]
    if not identity["identity_verified"]:
        claim["hold_reasons"].append(
            f"Identity not verified with the payer (mismatched: {', '.join(identity.get('mismatched_fields', [])) or 'member ID'})")
    if not eligibility["active"]:
        claim["hold_reasons"].append(eligibility["status_detail"])

    insurer_lines = []
    for line in _service_lines(codes, primary["coverage_id"], dos):
        if line["decision"] == "bundled":
            claim["write_offs"].append({"cpt_code": line["cpt_code"], "description": line["description"],
                                        "amount": round((line["unit_charge"] or 0) * line["units"], 2),
                                        "reason": "; ".join(line["reasons"])})
        elif self_pay_reason:
            claim["patient_bill"]["lines"].append({
                "cpt_code": line["cpt_code"], "description": line["description"],
                "amount": round((line["unit_charge"] or 0) * line["units"], 2), "reason": self_pay_reason,
                "coding_status": line["coding_status"],
            })
        elif line["decision"] in INSURER_DECISIONS or ineligible:
            insurer_lines.append(line)
            if line["decision"] == "prior_auth_required":
                claim["hold_reasons"].append(f"{line['cpt_code']}: prior authorization required and not on file")
            elif line["decision"] == "unknown_code":
                claim["hold_reasons"].append(f"{line['cpt_code']}: not in the payer's code list")
        elif line["decision"] in PATIENT_BILL_DECISIONS:
            claim["patient_bill"]["lines"].append({
                "cpt_code": line["cpt_code"], "description": line["description"],
                "amount": round((line["unit_charge"] or 0) * line["units"], 2),
                "reason": "; ".join(line["reasons"]),
                "coding_status": line["coding_status"],
            })

    bill = claim["patient_bill"]
    bill["total"] = round(sum(line["amount"] for line in bill["lines"]), 2)
    bill["requires_signed_agreement"] = bool(bill["lines"])
    # Patient-bill lines never reach the clearinghouse, so its "ordered" warning does not cover them.
    bill["unconfirmed"] = [line["cpt_code"] for line in bill["lines"] if line["coding_status"] not in (None, "performed")]

    if not insurer_lines:
        claim["status"] = "self_pay"
        claim["hold_reasons"].append(self_pay_reason or "No services are payable by the insurer; bill the patient directly")
        return claim

    diagnoses = _diagnoses(codes)
    letters = {item["code"]: item["letter"] for item in diagnoses}
    form_lines = []
    for line in insurer_lines:
        form_line = _form_line(line, letters, dos, ctx["rendering"]["npi"])
        form_line["prior_auth_number"] = line["prior_auth_number"]
        form_line["coding_status"] = line["coding_status"]
        form_lines.append(form_line)
    claim["cms1500"] = _cms1500(ctx, diagnoses, form_lines, soap, dos)
    claim["status"] = "on_hold" if claim["hold_reasons"] else "ready"
    return claim
