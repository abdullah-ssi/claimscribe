from contextlib import closing
from datetime import date
from sqlite3 import Connection, Row

from claimscribe.insurance_db import connect

PLAN_DEFAULT_RULE = {
    "source": "plan_default",
    "covered": 1,
    "requires_prior_auth": 0,
    "copay": None,
    "coinsurance": None,
    "deductible_applies": 1,
    "frequency_limit": None,
    "bundled": 0,
    "notes": "Plan default: covered, subject to deductible and coinsurance",
}


def _today() -> str:
    return date.today().isoformat()


def _money(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def _coverage(conn: Connection, coverage_id: str) -> Row:
    row = conn.execute(
        """
        SELECT c.*, pl.*, py.name AS payer_name, py.payer_type, py.phone AS payer_phone
        FROM coverages c
        JOIN plans pl ON pl.plan_id = c.plan_id
        JOIN payers py ON py.payer_id = pl.payer_id
        WHERE c.coverage_id = ?
        """,
        (coverage_id,),
    ).fetchone()
    if row is None:
        raise LookupError(f"Coverage {coverage_id} not found")
    return row


def _is_active(cov: Row, dos: str) -> tuple[bool, str]:
    if cov["status"] != "active":
        return False, f"Coverage status is {cov['status']}"
    if cov["effective_date"] > dos:
        return False, f"Coverage starts {cov['effective_date']}, after the date of service"
    if cov["termination_date"] and cov["termination_date"] < dos:
        return False, f"Coverage ended {cov['termination_date']}, before the date of service"
    return True, "Coverage active on the date of service"


def _clinic(conn: Connection) -> dict[str, Row]:
    rows = conn.execute("SELECT * FROM providers").fetchall()
    return {row["provider_type"]: row for row in rows}


def _network(conn: Connection, plan_id: str) -> dict:
    clinic = _clinic(conn)
    status = {}
    for role, provider_type in (("billing_provider", "organization"), ("rendering_provider", "individual")):
        provider = clinic[provider_type]
        row = conn.execute(
            "SELECT in_network FROM provider_networks WHERE npi = ? AND plan_id = ?", (provider["npi"], plan_id)
        ).fetchone()
        status[role] = {"name": provider["name"], "npi": provider["npi"], "in_network": bool(row and row["in_network"])}
    status["in_network"] = status["billing_provider"]["in_network"] and status["rendering_provider"]["in_network"]
    return status


def _cpt(conn: Connection, cpt_code: str) -> Row | None:
    return conn.execute(
        "SELECT c.*, ch.charge FROM cpt_codes c JOIN clinic_charges ch ON ch.cpt_code = c.code WHERE c.code = ?",
        (cpt_code,),
    ).fetchone()


def _rule(conn: Connection, plan_id: str, cpt_code: str) -> dict:
    row = conn.execute("SELECT * FROM plan_code_rules WHERE plan_id = ? AND cpt_code = ?", (plan_id, cpt_code)).fetchone()
    if row:
        return {"source": f"code rule ({cpt_code})", **dict(row)}
    row = conn.execute(
        """
        SELECT r.* FROM plan_category_rules r
        JOIN cpt_codes c ON c.category LIKE r.category_pattern
        WHERE r.plan_id = ? AND c.code = ?
        ORDER BY length(r.category_pattern) DESC
        LIMIT 1
        """,
        (plan_id, cpt_code),
    ).fetchone()
    if row:
        return {"source": f"category rule ({row['category_pattern']})", **dict(row)}
    return dict(PLAN_DEFAULT_RULE)


def _prior_auth(conn: Connection, coverage_id: str, cpt_code: str, dos: str) -> dict:
    rows = conn.execute(
        """
        SELECT pa.* FROM prior_authorizations pa
        LEFT JOIN cpt_codes c ON c.code = ?
        WHERE pa.coverage_id = ?
          AND (pa.cpt_code = ? OR (pa.category_pattern IS NOT NULL AND c.category LIKE pa.category_pattern))
        """,
        (cpt_code, coverage_id, cpt_code),
    ).fetchall()
    for row in rows:
        if row["status"] == "approved" and row["valid_from"] <= dos <= row["valid_to"]:
            return {"on_file": True, "auth_number": row["auth_number"], "valid_from": row["valid_from"], "valid_to": row["valid_to"]}
    if rows:
        row = rows[0]
        return {"on_file": False, "detail": f"Authorization {row['auth_number']} is {row['status']} or outside its valid dates"}
    return {"on_file": False, "detail": "No authorization on file"}


def _medical_necessity(conn: Connection, cpt_code: str, icd10_codes: list[str]) -> dict:
    rows = conn.execute("SELECT * FROM medical_necessity_rules WHERE cpt_code = ?", (cpt_code,)).fetchall()
    if not rows:
        return {"met": True, "policy": None, "detail": "No diagnosis restriction for this code"}
    prefixes = sorted({p.strip().upper() for row in rows for p in row["icd10_prefixes"].split(",") if p.strip()})
    supporting = [code for code in icd10_codes if any(code.strip().upper().startswith(p) for p in prefixes)]
    return {
        "met": bool(supporting),
        "policy": rows[0]["policy_name"],
        "supporting_icd10": supporting,
        "accepted_icd10_prefixes": prefixes,
        "detail": "Supported by linked diagnosis" if supporting else "No linked diagnosis meets the policy",
    }


def _service(conn: Connection, coverage_id: str, cpt_code: str, icd10_codes: list[str], dos: str) -> dict:
    cpt_code = cpt_code.strip().upper()
    cov = _coverage(conn, coverage_id)
    cpt = _cpt(conn, cpt_code)
    if cpt is None:
        return {"cpt_code": cpt_code, "decision": "unknown_code", "covered": False,
                "reasons": ["CPT code is not in the payer's code list"]}

    active, active_detail = _is_active(cov, dos)
    network = _network(conn, cov["plan_id"])
    rule = _rule(conn, cov["plan_id"], cpt_code)
    necessity = _medical_necessity(conn, cpt_code, icd10_codes)
    auth = _prior_auth(conn, coverage_id, cpt_code, dos) if rule["requires_prior_auth"] else None
    in_network = network["in_network"]

    reasons = []
    if not active:
        decision, reasons = "not_covered", [active_detail]
    elif not in_network and not cov["out_of_network_covered"]:
        decision, reasons = "not_covered", ["Clinic is out of network and the plan has no out-of-network benefits"]
    elif not rule["covered"] and rule["bundled"]:
        decision, reasons = "bundled", [rule["notes"] or "Bundled into another service"]
    elif not rule["covered"]:
        decision, reasons = "not_covered", [rule["notes"] or "Excluded by plan"]
    elif not necessity["met"]:
        decision, reasons = "medical_necessity_not_met", [f"{necessity['policy']}: {necessity['detail']}"]
    elif rule["requires_prior_auth"] and not auth["on_file"]:
        decision, reasons = "prior_auth_required", [f"Prior authorization required: {auth['detail']}"]
    else:
        decision = "covered"
        if rule["requires_prior_auth"]:
            reasons.append(f"Prior authorization {auth['auth_number']} on file")
        if not in_network:
            reasons.append("Covered at out-of-network benefit level; clinic may balance bill")

    allowed_pct = cov["allowed_percent_in_network"] if in_network else cov["allowed_percent_out_of_network"]
    coinsurance = rule["coinsurance"] if rule["coinsurance"] is not None else (
        cov["coinsurance_in_network"] if in_network else cov["coinsurance_out_of_network"]
    )
    return {
        "cpt_code": cpt_code,
        "description": cpt["description"],
        "category": cpt["category"],
        "decision": decision,
        "covered": decision == "covered",
        "reasons": reasons,
        "rule_applied": rule["source"],
        "rule_notes": rule["notes"],
        "network_status": "in_network" if in_network else "out_of_network",
        "prior_auth_required": bool(rule["requires_prior_auth"]),
        "prior_auth": auth,
        "medical_necessity": necessity,
        "cost_sharing": {
            "copay": rule["copay"] if in_network else None,
            "coinsurance": coinsurance,
            "deductible_applies": bool(rule["deductible_applies"]),
            "frequency_limit": rule["frequency_limit"],
        },
        "charge": _money(cpt["charge"]),
        "allowed_amount": _money(cpt["charge"] * allowed_pct) if allowed_pct is not None else None,
    }


# Tools ----------------------------------------------------------------------------------------------

def get_patient_coverages(patient_id: str) -> dict:
    with closing(connect()) as conn:
        patient = conn.execute("SELECT * FROM patients WHERE patient_id = ?", (patient_id,)).fetchone()
        if patient is None:
            return {"found": False, "detail": f"Patient {patient_id} not found"}
        coverages = conn.execute(
            """
            SELECT c.coverage_id, c.priority, c.status, c.member_id, c.group_number, c.relationship_to_subscriber,
                   c.subscriber_first_name || ' ' || c.subscriber_last_name AS subscriber_name,
                   py.name AS payer_name, pl.plan_name, pl.plan_type
            FROM coverages c
            JOIN plans pl ON pl.plan_id = c.plan_id
            JOIN payers py ON py.payer_id = pl.payer_id
            WHERE c.patient_id = ?
            ORDER BY c.priority = 'secondary', c.coverage_id
            """,
            (patient_id,),
        ).fetchall()
        return {"found": True, "patient": dict(patient), "coverages": [dict(row) for row in coverages]}


def verify_member(member_id: str, first_name: str, last_name: str, dob: str) -> dict:
    with closing(connect()) as conn:
        row = conn.execute(
            """
            SELECT c.coverage_id, p.first_name, p.last_name, p.dob
            FROM coverages c JOIN patients p ON p.patient_id = c.patient_id
            WHERE c.member_id = ?
            """,
            (member_id.strip().upper(),),
        ).fetchone()
        if row is None:
            return {"member_found": False, "identity_verified": False, "detail": "No member with this ID"}
        checks = {
            "first_name": row["first_name"].lower() == first_name.strip().lower(),
            "last_name": row["last_name"].lower() == last_name.strip().lower(),
            "dob": row["dob"] == dob.strip(),
        }
        return {
            "member_found": True,
            "coverage_id": row["coverage_id"],
            "identity_verified": all(checks.values()),
            "field_matches": checks,
            "mismatched_fields": [field for field, ok in checks.items() if not ok],
        }


def check_eligibility(coverage_id: str, date_of_service: str | None = None) -> dict:
    dos = date_of_service or _today()
    with closing(connect()) as conn:
        cov = _coverage(conn, coverage_id)
        acc = conn.execute("SELECT * FROM accumulators WHERE coverage_id = ?", (coverage_id,)).fetchone()
        active, detail = _is_active(cov, dos)
        network = _network(conn, cov["plan_id"])
        pcp = conn.execute("SELECT name, npi FROM providers WHERE npi = ?", (cov["pcp_npi"],)).fetchone() if cov["pcp_npi"] else None

        def remaining(limit, met):
            return None if limit is None else _money(max(0.0, limit - met))

        return {
            "coverage_id": coverage_id,
            "date_of_service": dos,
            "active": active,
            "status_detail": detail,
            "payer": {"name": cov["payer_name"], "payer_id": cov["payer_id"], "type": cov["payer_type"], "phone": cov["payer_phone"]},
            "plan": {"plan_id": cov["plan_id"], "name": cov["plan_name"], "type": cov["plan_type"], "network": cov["network_name"]},
            "member_id": cov["member_id"],
            "group_number": cov["group_number"],
            "priority": cov["priority"],
            "relationship_to_subscriber": cov["relationship_to_subscriber"],
            "subscriber": {
                "name": f"{cov['subscriber_first_name']} {cov['subscriber_last_name']}",
                "dob": cov["subscriber_dob"],
            },
            "effective_date": cov["effective_date"],
            "termination_date": cov["termination_date"],
            "network": network,
            "out_of_network_benefits": bool(cov["out_of_network_covered"]),
            "referral_required": bool(cov["requires_referral"]),
            "primary_care_provider": dict(pcp) if pcp else None,
            "benefits": {
                "plan_year_start": acc["plan_year_start"] if acc else None,
                "in_network": {
                    "deductible": cov["deductible_individual"],
                    "deductible_met": acc["deductible_met"] if acc else 0,
                    "deductible_remaining": remaining(cov["deductible_individual"], acc["deductible_met"] if acc else 0),
                    "out_of_pocket_max": cov["oop_max_individual"],
                    "out_of_pocket_met": acc["oop_met"] if acc else 0,
                    "out_of_pocket_remaining": remaining(cov["oop_max_individual"], acc["oop_met"] if acc else 0),
                    "coinsurance": cov["coinsurance_in_network"],
                    "copay_primary_care": cov["copay_primary_care"],
                    "copay_specialist": cov["copay_specialist"],
                },
                "out_of_network": None if not cov["out_of_network_covered"] else {
                    "deductible": cov["oon_deductible_individual"],
                    "deductible_met": acc["oon_deductible_met"] if acc else 0,
                    "deductible_remaining": remaining(cov["oon_deductible_individual"], acc["oon_deductible_met"] if acc else 0),
                    "out_of_pocket_max": cov["oon_oop_max_individual"],
                    "out_of_pocket_met": acc["oon_oop_met"] if acc else 0,
                    "out_of_pocket_remaining": remaining(cov["oon_oop_max_individual"], acc["oon_oop_met"] if acc else 0),
                    "coinsurance": cov["coinsurance_out_of_network"],
                },
            },
        }


def check_service_coverage(coverage_id: str, cpt_code: str, icd10_codes: list[str] | None = None,
                           date_of_service: str | None = None) -> dict:
    with closing(connect()) as conn:
        return _service(conn, coverage_id, cpt_code, icd10_codes or [], date_of_service or _today())


def estimate_patient_cost(coverage_id: str, services: list[dict], date_of_service: str | None = None) -> dict:
    """services: [{"cpt_code": str, "icd10_codes": [str]}]. Lines are adjudicated in order against the accumulators."""
    dos = date_of_service or _today()
    with closing(connect()) as conn:
        cov = _coverage(conn, coverage_id)
        acc = conn.execute("SELECT * FROM accumulators WHERE coverage_id = ?", (coverage_id,)).fetchone()
        in_network = _network(conn, cov["plan_id"])["in_network"]

        if in_network:
            ded_left = max(0.0, cov["deductible_individual"] - (acc["deductible_met"] if acc else 0))
            oop_left = max(0.0, cov["oop_max_individual"] - (acc["oop_met"] if acc else 0))
        else:
            ded_left = max(0.0, (cov["oon_deductible_individual"] or 0) - (acc["oon_deductible_met"] if acc else 0))
            oop_left = max(0.0, (cov["oon_oop_max_individual"] or 0) - (acc["oon_oop_met"] if acc else 0))

        lines = []
        for item in services:
            svc = _service(conn, coverage_id, item["cpt_code"], item.get("icd10_codes") or [], dos)
            line = {"cpt_code": svc["cpt_code"], "decision": svc["decision"], "charge": svc.get("charge"),
                    "allowed_amount": None, "deductible": 0.0, "copay": 0.0, "coinsurance": 0.0,
                    "plan_pays": 0.0, "patient_pays": 0.0, "balance_bill": 0.0, "contractual_adjustment": 0.0,
                    "notes": []}

            if svc["decision"] == "unknown_code":
                line["notes"].append("Cannot estimate: unknown CPT code")
            elif svc["decision"] == "bundled":
                line["contractual_adjustment"] = svc["charge"]
                line["notes"].append("Bundled: not separately payable; the clinic writes it off and cannot bill the patient")
            elif svc["decision"] in ("not_covered", "medical_necessity_not_met"):
                line["patient_pays"] = svc["charge"]
                line["notes"].append("Not payable by the plan; patient responsible for the full charge if they agreed to pay in advance")
            else:
                charge, allowed = svc["charge"], svc["allowed_amount"]
                terms = svc["cost_sharing"]
                line["allowed_amount"] = allowed
                if terms["copay"] is not None:
                    cost_share = min(terms["copay"], allowed)
                    line["copay"] = cost_share
                else:
                    deductible = min(ded_left, allowed) if terms["deductible_applies"] else 0.0
                    ded_left -= deductible
                    coinsurance = (allowed - deductible) * (terms["coinsurance"] or 0)
                    line["deductible"], line["coinsurance"] = deductible, coinsurance
                    cost_share = deductible + coinsurance

                capped = min(cost_share, oop_left)
                if capped < cost_share:
                    line["notes"].append("Out-of-pocket maximum reached; plan pays the rest")
                    scale = capped / cost_share if cost_share else 0
                    line["deductible"] *= scale
                    line["copay"] *= scale
                    line["coinsurance"] *= scale
                oop_left -= capped

                line["plan_pays"] = allowed - capped
                if in_network:
                    line["contractual_adjustment"] = charge - allowed
                    line["patient_pays"] = capped
                else:
                    line["balance_bill"] = charge - allowed
                    line["patient_pays"] = capped + line["balance_bill"]
                    line["notes"].append("Out of network: patient may be balance billed the difference between charge and allowed amount")
                if svc["decision"] == "prior_auth_required":
                    line["notes"].append("Estimate assumes authorization is obtained; without it the claim will be denied")

            for key in ("charge", "allowed_amount", "deductible", "copay", "coinsurance", "plan_pays",
                        "patient_pays", "balance_bill", "contractual_adjustment"):
                line[key] = _money(line[key])
            lines.append(line)

        def total(key, decisions=None):
            return _money(sum(line[key] or 0.0 for line in lines if decisions is None or line["decision"] in decisions))

        totals = {key: total(key) for key in ("charge", "allowed_amount", "deductible", "copay", "coinsurance",
                                              "plan_pays", "patient_pays", "balance_bill", "contractual_adjustment")}
        totals["not_covered_charges"] = total("patient_pays", ("not_covered", "medical_necessity_not_met"))

        return {
            "coverage_id": coverage_id,
            "network_status": "in_network" if in_network else "out_of_network",
            "lines": lines,
            "totals": totals,
            "deductible_remaining_after": _money(ded_left),
            "out_of_pocket_remaining_after": _money(oop_left),
        }


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_patient_coverages",
            "description": "Get the patient's demographics and every insurance coverage on file (primary and secondary), "
            "with payer, plan, member ID, group number, and policy holder.",
            "parameters": {
                "type": "object",
                "properties": {"patient_id": {"type": "string", "description": "Patient ID, e.g. P003"}},
                "required": ["patient_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "verify_member",
            "description": "Verify the patient's identity with the payer: checks that the member ID exists and that first name, "
            "last name, and date of birth match the payer's records. Reports any mismatched fields.",
            "parameters": {
                "type": "object",
                "properties": {
                    "member_id": {"type": "string"},
                    "first_name": {"type": "string"},
                    "last_name": {"type": "string"},
                    "dob": {"type": "string", "description": "Date of birth, YYYY-MM-DD"},
                },
                "required": ["member_id", "first_name", "last_name", "dob"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_eligibility",
            "description": "Check whether a coverage is active on the date of service, and get plan details, clinic network status, "
            "referral requirement, deductible and out-of-pocket amounts (met and remaining), coinsurance, and copays.",
            "parameters": {
                "type": "object",
                "properties": {
                    "coverage_id": {"type": "string"},
                    "date_of_service": {"type": "string", "description": "YYYY-MM-DD; defaults to today"},
                },
                "required": ["coverage_id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "check_service_coverage",
            "description": "Check one CPT code against the plan: whether it is covered, which rule applied, whether prior "
            "authorization is required and on file, whether the linked ICD-10 codes meet medical necessity, the cost-sharing "
            "terms, and the allowed amount. decision is one of covered, prior_auth_required, medical_necessity_not_met, "
            "not_covered, bundled (included in another service's payment; the clinic writes it off and cannot bill the "
            "patient), unknown_code.",
            "parameters": {
                "type": "object",
                "properties": {
                    "coverage_id": {"type": "string"},
                    "cpt_code": {"type": "string"},
                    "icd10_codes": {"type": "array", "items": {"type": "string"}, "description": "ICD-10 codes linked to this CPT code"},
                    "date_of_service": {"type": "string", "description": "YYYY-MM-DD; defaults to today"},
                },
                "required": ["coverage_id", "cpt_code", "icd10_codes"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "estimate_patient_cost",
            "description": "Estimate what the plan pays and what the patient owes for each service and in total, applying the "
            "remaining deductible, copays, coinsurance, the out-of-pocket maximum, and out-of-network balance billing. "
            "Totals also break the patient's share down into deductible, copay, coinsurance, balance_bill, and "
            "not_covered_charges (full charges of services the plan does not pay).",
            "parameters": {
                "type": "object",
                "properties": {
                    "coverage_id": {"type": "string"},
                    "services": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "cpt_code": {"type": "string"},
                                "icd10_codes": {"type": "array", "items": {"type": "string"}},
                            },
                            "required": ["cpt_code", "icd10_codes"],
                        },
                    },
                    "date_of_service": {"type": "string", "description": "YYYY-MM-DD; defaults to today"},
                },
                "required": ["coverage_id", "services"],
            },
        },
    },
]

HANDLERS = {
    "get_patient_coverages": lambda args: get_patient_coverages(args["patient_id"]),
    "verify_member": lambda args: verify_member(args["member_id"], args["first_name"], args["last_name"], args["dob"]),
    "check_eligibility": lambda args: check_eligibility(args["coverage_id"], args.get("date_of_service")),
    "check_service_coverage": lambda args: check_service_coverage(
        args["coverage_id"], args["cpt_code"], args.get("icd10_codes"), args.get("date_of_service")
    ),
    "estimate_patient_cost": lambda args: estimate_patient_cost(args["coverage_id"], args["services"], args.get("date_of_service")),
}
