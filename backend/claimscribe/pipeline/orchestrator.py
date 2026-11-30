"""LangGraph orchestration of the pipeline agents.

A fixed backbone of agents (speech-to-text, speaker labeling, SOAP note, coding, insurance, claim) shares one
RunState. At five points the orchestrator makes a judgment call from a fixed set of options. A run can pause for a
person's answer: the paused state goes back to the caller, and run() continues it when the state returns with an
answer, so nothing is stored on the server between requests.
"""

import copy
import functools
from collections.abc import Iterator
from pathlib import Path

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph

from claimscribe.agents.claim_agent import submit_claim_for_encounter
from claimscribe.agents.coding_agent import extract_codes
from claimscribe.agents.insurance_agent import verify_insurance
from claimscribe.agents.soap_agent import generate_soap_note
from claimscribe.agents.transcribe import transcribe
from claimscribe.billing.claim_builder import build_claim
from claimscribe.insurance_db import pick_random_patient
from claimscribe.llm import TOOL_LISTENER, label_speakers
from claimscribe.pipeline.decisions import decide, rule, write_summary
from claimscribe.pipeline.run_state import MAX_RELABELS, Pause, RunState

MIN_TRANSCRIPT_WORDS = 20
RECURSION_LIMIT = 40

STEPS = {
    "transcribe": ("Speech-to-text", "agent"),
    "triage": ("Orchestrator: is this a usable visit recording?", "orchestrator"),
    "label_speakers": ("Speaker labeling agent", "agent"),
    "label_review": ("Orchestrator: are the speaker labels right?", "orchestrator"),
    "soap": ("Clinical documentation agent (SOAP note)", "agent"),
    "coding": ("Medical coding agent (ICD-10 and CPT)", "agent"),
    "code_review": ("Orchestrator: do the coding flags need a person?", "orchestrator"),
    "apply_code_review": ("Staff code review", "person"),
    "insurance": ("Insurance verification agent", "agent"),
    "coverage_route": ("Orchestrator: claim or self-pay?", "orchestrator"),
    "claim": ("Claim submission agent", "agent"),
    "self_pay": ("Patient self-pay bill", "agent"),
    "claim_review": ("Orchestrator: does the claim need a person?", "orchestrator"),
    "apply_tests": ("Staff confirmation of services performed", "person"),
    "pause": ("Waiting for staff", "orchestrator"),
    "finalize": ("Orchestrator: run summary", "orchestrator"),
}


def _step(name: str):
    """Announce the step on the custom stream before it runs, and report its agent's tool calls while it runs,
    so clients can show live progress."""
    def wrap(fn):
        @functools.wraps(fn)
        def node(state: RunState) -> dict:
            label, kind = STEPS[name]
            writer = get_stream_writer()
            writer({"type": "step_started", "step": name, "label": label, "kind": kind})
            token = TOOL_LISTENER.set(lambda tool, arguments, ok: writer(
                {"type": "tool_call", "step": name, "tool": tool, "arguments": arguments, "ok": ok}))
            try:
                return fn(state)
            finally:
                TOOL_LISTENER.reset(token)
        return node
    return wrap


def _last_reason(state: RunState, point: str) -> str:
    return next((d["reason"] for d in reversed(state.get("decisions", [])) if d["point"] == point), "")


# Agent steps ------------------------------------------------------------------------------------------

@_step("transcribe")
def transcribe_node(state: RunState) -> dict:
    transcript = transcribe(Path(state["audio_path"]))
    segments = transcript["segments"]
    return {"transcript": {**transcript, "duration": segments[-1]["end"] if segments else 0.0}, "audio_path": None}


@_step("label_speakers")
def label_node(state: RunState) -> dict:
    result = label_speakers(state["transcript"]["segments"], state.get("label_feedback"))
    return {"conversation": {"source_file": state["audio_name"], **result}, "label_feedback": None}


@_step("soap")
def soap_node(state: RunState) -> dict:
    return {"soap_note": generate_soap_note(state["conversation"])}


@_step("coding")
def coding_node(state: RunState) -> dict:
    return {"codes": extract_codes(state["soap_note"])}


@_step("insurance")
def insurance_node(state: RunState) -> dict:
    patient_id = state.get("patient_id") or pick_random_patient()
    return {"patient_id": patient_id, "insurance": verify_insurance(state["codes"], patient_id)}


@_step("claim")
def claim_node(state: RunState) -> dict:
    return {"claim": submit_claim_for_encounter(state["soap_note"], state["codes"], state["insurance"])}


@_step("self_pay")
def self_pay_node(state: RunState) -> dict:
    claim = build_claim(state["soap_note"], state["codes"], state["insurance"],
                        self_pay_reason=f"Routed to self-pay by the orchestrator: {_last_reason(state, 'coverage_route')}")
    claim.update(
        decision="self_pay",
        review_reasons=[],
        scrub=None,
        submission=None,
        remittance=None,
        clinic_totals={
            "patient_bill": claim["patient_bill"]["total"],
            "write_offs": round(sum(item["amount"] for item in claim["write_offs"]), 2),
            "patient_owes_total": claim["patient_bill"]["total"],
        },
        action_items=["Bill the patient directly for the services on the patient bill and collect payment.",
                      "Ask the patient for current insurance details; if valid coverage is found, rerun the claim."],
        summary="No insurance claim was submitted. Every service is on the patient bill.",
    )
    if claim["patient_bill"]["unconfirmed"]:
        claim["needs_review"] = [f"The patient bill includes services documented only as ordered "
                                 f"({', '.join(claim['patient_bill']['unconfirmed'])}); confirm they were performed "
                                 "before billing the patient."]
    return {"claim": claim}


# Orchestrator decision points -------------------------------------------------------------------------

@_step("triage")
def triage_node(state: RunState) -> dict:
    transcript = state["transcript"]
    words = len(transcript["text"].split())
    if words < MIN_TRANSCRIPT_WORDS:
        decision = rule("triage", "stop", f"The transcript has only {words} words, too little to document a visit.",
                        ["continue", "stop"])
        return {"decisions": [decision], "next_step": "stop", "stop_reason": decision["reason"]}
    decision, _ = decide(
        "triage",
        "Is this recording a usable doctor-patient visit to document and bill?",
        {"duration_seconds": round(transcript["duration"]), "word_count": words, "transcript_start": transcript["text"][:2500]},
        {"continue": "It is a clinical conversation between a clinician and a patient; continue the pipeline.",
         "stop": "It is not a usable visit (not clinical, not a conversation, or unintelligible); stop the run."},
        default="continue",
    )
    update = {"decisions": [decision], "next_step": decision["choice"]}
    if decision["choice"] == "stop":
        update["stop_reason"] = decision["reason"]
    return update


@_step("label_review")
def label_review_node(state: RunState) -> dict:
    if state.get("relabel_count", 0) >= MAX_RELABELS:
        return {"decisions": [rule("label_review", "continue", "Speakers were already relabeled once; continuing.",
                                   ["continue", "relabel"])], "next_step": "continue"}
    turns = [f"{turn['speaker']}: {turn['text']}" for turn in state["conversation"]["conversation"]]
    decision, feedback = decide(
        "label_review",
        "Check the speaker labels. A turn is mislabeled when its content clearly belongs to the other person "
        "(for example the patient asking clinical questions, or the doctor describing their own symptoms).",
        {"turns": turns},
        {"continue": "The labels are right, or any doubt is minor; continue.",
         "relabel": "One or more turns are clearly mislabeled; redo the labeling. Put the specific turns and the "
                    "correct speaker in feedback."},
        default="continue",
    )
    update = {"decisions": [decision], "next_step": decision["choice"]}
    if decision["choice"] == "relabel":
        update["label_feedback"] = feedback or decision["reason"]
        update["relabel_count"] = state.get("relabel_count", 0) + 1
    return update


@_step("code_review")
def code_review_node(state: RunState) -> dict:
    codes = state["codes"]
    flags = codes.get("needs_review") or []
    if not flags:
        return {"decisions": [rule("code_review", "continue", "The coding agent raised no review flags.",
                                   ["continue", "pause"])], "next_step": "continue"}
    decision, _ = decide(
        "code_review",
        "The coding agent flagged items for review. Decide whether a person must review the codes before the "
        "insurance check and claim, or whether staff can review the flags later.",
        {
            "flags": flags,
            "icd10_codes": [{"code": c["code"], "description": c.get("description"), "primary": c.get("primary")}
                            for c in codes.get("icd10_codes", [])],
            "cpt_codes": [{"code": c["code"], "description": c.get("description"), "status": c.get("status")}
                          for c in codes.get("cpt_codes", [])],
        },
        {"continue": "The flags are routine confirmations that do not change the main codes; continue.",
         "pause": "A flag could change a billed code or the visit level; pause for a person to approve the codes."},
        default="continue",
    )
    update = {"decisions": [decision], "next_step": decision["choice"]}
    if decision["choice"] == "pause":
        update["pause"] = Pause(
            kind="code_review",
            question="Review the coding flags. Keep or remove each code, then continue to insurance and billing, or stop the run.",
            items=flags,
        )
    return update


@_step("coverage_route")
def coverage_route_node(state: RunState) -> dict:
    insurance = state["insurance"]
    eligibility = insurance.get("eligibility") or {}
    if eligibility.get("status") != "ineligible":
        return {"decisions": [rule("coverage_route", "claim", "Coverage is active; building the insurance claim.",
                                   ["claim", "self_pay"])], "next_step": "claim"}
    decision, _ = decide(
        "coverage_route",
        "The patient is not eligible for coverage on the date of service. Decide whether to build a held claim so "
        "staff can fix the problem, or to bill the patient directly.",
        {
            "eligibility_reasons": eligibility.get("reasons"),
            "identity_verification": insurance.get("identity_verification"),
            "coverage": insurance.get("coverage"),
            "secondary_coverage": insurance.get("secondary_coverage"),
        },
        {"claim": "The problem looks fixable (for example a typo in identity details); build the claim and hold it.",
         "self_pay": "There is no usable coverage (for example it has ended); bill the patient directly."},
        default="claim",
    )
    return {"decisions": [decision], "next_step": decision["choice"]}


def _unconfirmed_services(codes: dict) -> list[dict]:
    return [{"cpt_code": c["code"], "description": c.get("description"), "status": c.get("status")}
            for c in codes.get("cpt_codes", []) if c.get("status") != "performed"]


@_step("claim_review")
def claim_review_node(state: RunState) -> dict:
    claim = state["claim"]
    held = claim.get("decision") == "held_for_review"
    unconfirmed_bill = (claim.get("patient_bill") or {}).get("unconfirmed") or []
    options = ["ask_person", "done"]
    if not held and not unconfirmed_bill:
        return {"decisions": [rule("claim_review", "done", f"Claim result: {claim.get('decision', '').replace('_', ' ')}.",
                                   options)], "next_step": "done"}
    if state.get("tests_confirmed"):
        return {"decisions": [rule("claim_review", "done", "Staff already confirmed the services once; leaving the rest to staff.",
                                   options)], "next_step": "done"}
    services = _unconfirmed_services(state["codes"])
    if held:
        decision, _ = decide(
            "claim_review",
            "The claim agent held a ready claim for staff review. Decide whether to ask a person to confirm the "
            "services now and resubmit, or to end the run with the claim held.",
            {"review_reasons": claim.get("review_reasons"), "unconfirmed_services": services,
             "unconfirmed_patient_bill_services": unconfirmed_bill},
            {"ask_person": "A quick confirmation of which services were performed would let the claim go out now.",
             "done": "The review needs more than a quick confirmation; leave the claim held for staff."},
            default="ask_person",
        )
    else:
        decision = rule("claim_review", "ask_person",
                        f"The patient bill includes services documented only as ordered ({', '.join(unconfirmed_bill)}); "
                        "the patient cannot be billed for them until staff confirm they were performed.", options)
    update = {"decisions": [decision], "next_step": decision["choice"]}
    if decision["choice"] == "ask_person":
        update["pause"] = Pause(
            kind="test_confirmation",
            question="Were these services performed on the date of service? Services not performed are removed from the "
                     "claim and the patient bill.",
            items=services,
        )
    return update


# Resume steps -----------------------------------------------------------------------------------------

def _remove_codes(codes: dict, rejected: set[str]) -> tuple[dict, list[dict]]:
    """Drop rejected ICD-10 and CPT codes, unlink removed diagnoses from services, and keep one primary diagnosis."""
    codes = copy.deepcopy(codes)
    removed = []
    for system, key in (("ICD-10-CM", "icd10_codes"), ("CPT", "cpt_codes")):
        kept = []
        for item in codes.get(key, []):
            if item["code"].upper() in rejected:
                removed.append({"code": item["code"], "system": system, "description": item.get("description"),
                                "reason": "Rejected by staff at code review"})
            else:
                kept.append(item)
        codes[key] = kept
    icd = codes["icd10_codes"]
    if icd and not any(item.get("primary") for item in icd):
        icd[0]["primary"] = True
    remaining = {item["code"] for item in icd}
    for item in codes["cpt_codes"]:
        item["linked_icd10"] = [code for code in item.get("linked_icd10", []) if code in remaining] or (
            [icd[0]["code"]] if icd else [])
    codes["needs_review"] = [flag for flag in codes.get("needs_review", []) if (flag.get("code") or "").upper() not in rejected]
    codes["rejected_by_staff"] = codes.get("rejected_by_staff", []) + removed
    return codes, removed


@_step("apply_code_review")
def apply_code_review_node(state: RunState) -> dict:
    """The answer approves the codes, optionally rejecting some ({"approve": true, "rejected": [...]}), or stops the run."""
    answer = state["resume"]["answer"]
    note = (answer.get("note") or "").strip()
    note_text = f" Note: {note}" if note else ""
    options = ["approve", "approve_with_changes", "stop"]
    if not answer.get("approve"):
        reason = f"Staff stopped the run at code review.{note_text}"
        return {"decisions": [rule("code_review_answer", "stop", reason, options, "person")],
                "next_step": "stop", "stop_reason": reason, "resume": None}

    rejected = {str(code).strip().upper() for code in answer.get("rejected", []) if str(code).strip()}
    codes, removed = _remove_codes(state["codes"], rejected)
    if not removed:
        return {"decisions": [rule("code_review_answer", "approve", f"Staff approved every code.{note_text}", options, "person")],
                "next_step": "insurance", "resume": None}

    listing = ", ".join(item["code"] for item in removed)
    if not codes["icd10_codes"] or not codes["cpt_codes"]:
        missing = "diagnosis" if not codes["icd10_codes"] else "service"
        reason = f"Staff rejected {listing}, which leaves no {missing} code to bill, so the run stopped.{note_text}"
        return {"codes": codes, "decisions": [rule("code_review_answer", "stop", reason, options, "person")],
                "next_step": "stop", "stop_reason": reason, "resume": None}
    reason = f"Staff approved the codes and removed {listing}; the rest continue to insurance.{note_text}"
    return {"codes": codes, "decisions": [rule("code_review_answer", "approve_with_changes", reason, options, "person")],
            "next_step": "insurance", "resume": None}


@_step("apply_tests")
def apply_tests_node(state: RunState) -> dict:
    answer = state["resume"]["answer"]
    performed = {code.strip().upper() for code in answer.get("performed", [])}
    not_performed = {code.strip().upper() for code in answer.get("not_performed", [])}
    codes = copy.deepcopy(state["codes"])
    kept, removed = [], []
    for item in codes.get("cpt_codes", []):
        code = item["code"].upper()
        if code in not_performed:
            removed.append(item)
            continue
        if code in performed:
            item["status"] = "performed"
            item["confirmed_by_staff"] = True
        kept.append(item)
    codes["cpt_codes"] = kept
    codes["removed_after_confirmation"] = codes.get("removed_after_confirmation", []) + [
        {"code": item["code"], "description": item.get("description"), "reason": "Staff confirmed it was not performed"}
        for item in removed
    ]
    reason = (f"Staff confirmed performed: {', '.join(sorted(performed)) or 'none'}; "
              f"not performed: {', '.join(sorted(not_performed)) or 'none'}.")
    if removed:
        next_step = "insurance"
    else:
        next_step = "self_pay" if (state.get("claim") or {}).get("decision") == "self_pay" else "claim"
    return {"codes": codes, "tests_confirmed": True, "resume": None, "next_step": next_step,
            "decisions": [rule("test_confirmation_answer", next_step, reason, ["insurance", "claim", "self_pay"], "person")]}


# Terminal steps ---------------------------------------------------------------------------------------

@_step("pause")
def pause_node(state: RunState) -> dict:
    return {"status": "paused"}


@_step("finalize")
def finalize_node(state: RunState) -> dict:
    claim = state.get("claim") or {}
    digest = {
        "audio": state.get("audio_name"),
        "chief_complaint": ((state.get("soap_note") or {}).get("subjective") or {}).get("chief_complaint"),
        "stopped": state.get("stop_reason"),
        "decisions": [{"point": d["point"], "choice": d["choice"], "by": d["decided_by"], "reason": d["reason"]}
                      for d in state.get("decisions", [])],
        "codes": [c["code"] for c in (state.get("codes") or {}).get("icd10_codes", []) + (state.get("codes") or {}).get("cpt_codes", [])],
        "insurance_status": ((state.get("insurance") or {}).get("eligibility") or {}).get("status"),
        "claim_decision": claim.get("decision"),
        "claim_submitted": claim.get("decision") == "submitted" and not state.get("stop_reason"),
        "claim_hold_reasons": claim.get("hold_reasons"),
        "claim_review_reasons": claim.get("review_reasons"),
        "remittance_status": (claim.get("remittance") or {}).get("claim_status"),
    }
    return {"status": "stopped" if state.get("stop_reason") else "completed", "summary": write_summary(digest)}


# Graph ------------------------------------------------------------------------------------------------

def _start_route(state: RunState) -> str:
    resume = state.get("resume")
    if not resume:
        return "transcribe"
    return "apply_code_review" if resume["kind"] == "code_review" else "apply_tests"


def _next(state: RunState) -> str:
    return state["next_step"]


def build_graph():
    graph = StateGraph(RunState)
    nodes = {
        "transcribe": transcribe_node, "triage": triage_node, "label_speakers": label_node,
        "label_review": label_review_node, "soap": soap_node, "coding": coding_node, "code_review": code_review_node,
        "apply_code_review": apply_code_review_node, "insurance": insurance_node, "coverage_route": coverage_route_node,
        "claim": claim_node, "self_pay": self_pay_node, "claim_review": claim_review_node, "apply_tests": apply_tests_node,
        "pause": pause_node, "finalize": finalize_node,
    }
    for name, fn in nodes.items():
        graph.add_node(name, fn)

    graph.add_conditional_edges(START, _start_route, ["transcribe", "apply_code_review", "apply_tests"])
    graph.add_edge("transcribe", "triage")
    graph.add_conditional_edges("triage", _next, {"continue": "label_speakers", "stop": "finalize"})
    graph.add_edge("label_speakers", "label_review")
    graph.add_conditional_edges("label_review", _next, {"relabel": "label_speakers", "continue": "soap"})
    graph.add_edge("soap", "coding")
    graph.add_edge("coding", "code_review")
    graph.add_conditional_edges("code_review", _next, {"continue": "insurance", "pause": "pause"})
    graph.add_conditional_edges("apply_code_review", _next, {"insurance": "insurance", "stop": "finalize"})
    graph.add_edge("insurance", "coverage_route")
    graph.add_conditional_edges("coverage_route", _next, {"claim": "claim", "self_pay": "self_pay"})
    graph.add_edge("claim", "claim_review")
    graph.add_conditional_edges("claim_review", _next, {"ask_person": "pause", "done": "finalize"})
    graph.add_conditional_edges("apply_tests", _next, {"insurance": "insurance", "claim": "claim", "self_pay": "self_pay"})
    graph.add_edge("self_pay", "claim_review")
    graph.add_edge("pause", END)
    graph.add_edge("finalize", END)
    return graph.compile()


GRAPH = build_graph()
HIDDEN_KEYS = {"decisions", "next_step", "audio_path", "resume"}


def run(state: RunState) -> Iterator[dict]:
    """Run or resume the graph, yielding events: step_started, decision, step_completed, then paused,
    completed, or error. The final event carries the full state."""
    latest = dict(state)
    try:
        for mode, chunk in GRAPH.stream(state, stream_mode=["custom", "updates", "values"],
                                        config={"recursion_limit": RECURSION_LIMIT}):
            if mode == "custom":
                yield chunk
            elif mode == "updates":
                for step, update in chunk.items():
                    update = update or {}
                    for decision in update.get("decisions", []):
                        yield {"type": "decision", "step": step, "decision": decision}
                    label, kind = STEPS.get(step, (step, "agent"))
                    yield {"type": "step_completed", "step": step, "label": label, "kind": kind,
                           "output": {k: v for k, v in update.items() if k not in HIDDEN_KEYS}}
            else:
                latest = chunk
    except Exception as exc:
        latest["status"] = "error"
        yield {"type": "error", "message": f"{type(exc).__name__}: {exc}", "state": _public_state(latest)}
        return
    yield {"type": "paused" if latest.get("status") == "paused" else "completed", "state": _public_state(latest)}


def _public_state(state: dict) -> dict:
    return {k: v for k, v in state.items() if k not in ("audio_path", "next_step")}
