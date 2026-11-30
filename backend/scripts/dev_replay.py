"""Serve the FastAPI app with recorded agent outputs, for front-end work without Groq or LLM calls.

    python -m scripts.dev_replay [--speed 3] [--port 8000]     (run from backend/)

The graph, rules, pause and resume, and HTTP layer are the real ones. Only the agents, the orchestrator's LLM
decisions, and the run summary are replaced, in memory, by data that trace_run.py recorded in
data/runs/*.trace.json. Agent durations and tool calls are replayed (sped up), so the UI sees the same event
stream as a real run.

Replayed runs pause for the coding review. When the recording has services documented only as ordered, the first
claim is held and the run pauses again for staff to confirm them; the claim after confirmation is the recorded
final one. A sample uses the recording made with the chosen patient if there is one, otherwise the first
recording of that audio; uploads use the first recording. The insurance result is always the recorded patient's.
"""

import argparse
import copy
import glob
import json
import time
from collections.abc import Iterator
from contextvars import ContextVar
from pathlib import Path

import uvicorn

from claimscribe import llm, main
from claimscribe.config import RUNS_DIR
from claimscribe.pipeline import orchestrator
from claimscribe.pipeline.decisions import rule

CURRENT: ContextVar[dict] = ContextVar("replay_trace")
SPEED = 3.0


def _parse(value):
    if isinstance(value, str):
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def _load(path: str) -> dict:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    agents, current = [], None
    for entry in data["trace"]:
        if entry["kind"] == "agent_started":
            current = {"agent": entry["agent"], "seconds": 1.0, "tools": [], "returned": None}
            agents.append(current)
        elif entry["kind"] == "agent_finished" and current:
            current["seconds"] = float(entry.get("seconds") or 1.0)
            current["returned"] = _parse(entry.get("returned"))
            current = None
        elif entry["kind"] == "tool_call" and current:
            result = _parse(entry.get("result"))
            current["tools"].append((entry["tool"], _parse(entry.get("arguments")) or {},
                                     not (isinstance(result, dict) and "error" in result)))
    decisions = [e for e in data["trace"] if e["kind"] == "decision" and e.get("decided_by") == "orchestrator"]
    summary = next((e["summary"] for e in data["trace"] if e["kind"] == "summary_result"), None)
    return {"name": Path(path).name.removesuffix(".trace.json"), "audio": data["audio"], "patient_id": data["patient_id"],
            "state": data["final_state"], "agents": agents, "decisions": decisions, "summary": summary}


TRACES = [_load(path) for path in sorted(glob.glob(str(RUNS_DIR / "*.trace.json")))]


def _pick(state: dict) -> dict:
    audio = state.get("audio_name")
    recorded_patient = ((state.get("insurance") or {}).get("patient") or {}).get("patient_id")
    for patient in (recorded_patient, state.get("patient_id")):
        match = next((t for t in TRACES if t["audio"] == audio and patient and t["patient_id"] == patient), None)
        if match:
            return match
    return next((t for t in TRACES if t["audio"] == audio), TRACES[0])


def replay_run(state: dict, _real_run=orchestrator.run) -> Iterator[dict]:
    """orchestrator.run with the recording for this run set on every step, so the graph's nodes see it."""
    trace = _pick(state)
    events = _real_run(state)
    while True:
        token = CURRENT.set(trace)
        try:
            event = next(events)
        except StopIteration:
            return
        finally:
            CURRENT.reset(token)
        yield event


def _agent_run(name: str, index: int = 0) -> dict:
    runs = [a for a in CURRENT.get()["agents"] if a["agent"].startswith(name)]
    return runs[min(index, len(runs) - 1)] if runs else {"seconds": 1.0, "tools": [], "returned": None}


def _work(name: str, index: int = 0) -> dict:
    """Take as long as the recorded agent did (divided by SPEED), reporting its tool calls along the way."""
    run = _agent_run(name, index)
    duration = max(0.6, run["seconds"] / SPEED)
    listener = llm.TOOL_LISTENER.get()
    gap = duration / (len(run["tools"]) + 1)
    for tool, arguments, ok in run["tools"]:
        time.sleep(gap)
        if listener:
            listener(tool, arguments, ok)
    time.sleep(gap)
    return run


def _recorded(key: str) -> dict:
    return copy.deepcopy(CURRENT.get()["state"][key])


# Agent stubs ------------------------------------------------------------------------------------------

def transcribe(_path):
    _work("Speech-to-text")
    return _recorded("transcript")


def label_speakers(_segments, _feedback=None):
    _work("Speaker labeling")
    conversation = _recorded("conversation")
    conversation.pop("source_file", None)
    return conversation


def generate_soap_note(_conversation):
    _work("Clinical documentation")
    return _recorded("soap_note")


def extract_codes(_soap):
    """The recorded codes as the coding agent first returned them, before staff confirmed or removed services."""
    run = _work("Medical coding")
    codes = _recorded("codes")
    original = {}
    for item in (run.get("returned") or {}).get("cpt", []):
        code, _, status = str(item).partition(" (")
        original[code.strip()] = status.rstrip(")") or "performed"
    primary = next((c["code"] for c in codes["icd10_codes"] if c.get("primary")), None)
    for item in codes["cpt_codes"]:
        if item.pop("confirmed_by_staff", None):
            item["status"] = original.get(item["code"], "ordered")
    for removed in codes.pop("removed_after_confirmation", []):
        codes["cpt_codes"].append({"code": removed["code"], "description": removed.get("description") or "",
                                   "status": original.get(removed["code"], "ordered"), "units": 1,
                                   "linked_icd10": [primary] if primary else [], "rationale": "Restored by replay"})
    return codes


def _keep(lines: list[dict], codes: set[str], key: str = "cpt_code") -> list[dict]:
    return [line for line in lines if line.get(key) in codes]


def verify_insurance(codes, _patient_id):
    _work("Insurance verification")
    insurance = _recorded("insurance")
    billed = {c["code"] for c in codes["cpt_codes"]}
    services = _keep(insurance["services"], billed)
    if len(services) != len(insurance["services"]) and insurance.get("totals"):
        insurance["services"] = services
        for field in ("charge", "allowed_amount", "deductible", "copay", "coinsurance", "plan_pays", "patient_pays"):
            insurance["totals"][field] = round(sum(s.get(field) or 0 for s in services), 2)
    return insurance


def submit_claim_for_encounter(_soap, codes, _insurance):
    """First pass: the recorded claim held for review while services are still unconfirmed. After staff confirm
    the services: the recorded final claim, limited to the services still billed."""
    unconfirmed = [c for c in codes["cpt_codes"] if c.get("status") != "performed"]
    _work("Claim submission", 0 if unconfirmed else 1)
    claim = _recorded("claim")
    billed = {c["code"] for c in codes["cpt_codes"]}
    if claim.get("cms1500"):
        claim["cms1500"]["24_service_lines"] = _keep(claim["cms1500"]["24_service_lines"], billed, "24d_cpt_code")
        claim["cms1500"]["28_total_charge"] = round(sum(line["24f_charges"] for line in claim["cms1500"]["24_service_lines"]), 2)
    bill = claim["patient_bill"]
    bill["lines"] = _keep(bill["lines"], billed)
    bill["total"] = round(sum(line["amount"] for line in bill["lines"]), 2)
    totals = claim["clinic_totals"]
    remittance = claim.get("remittance")
    if remittance:
        remittance["lines"] = _keep(remittance["lines"], billed)
        for key in ("charge", "allowed_amount", "paid", "patient_responsibility"):
            remittance["totals"][key] = round(sum(line[key] for line in remittance["lines"]), 2)
        remittance["totals"]["contractual_adjustment"] = round(sum(
            adj["amount"] for line in remittance["lines"] for adj in line["adjustments"] if adj["group"] == "CO"), 2)
    if totals.get("patient_owes_total") is not None:
        insurer_share = remittance["totals"]["patient_responsibility"] if remittance else totals["patient_owes_total"] - totals["patient_bill"]
        totals["patient_owes_total"] = round(insurer_share + bill["total"], 2)
    totals["patient_bill"] = bill["total"]
    status = {c["code"]: c.get("status") for c in codes["cpt_codes"]}
    for line in bill["lines"]:
        line["coding_status"] = status.get(line["cpt_code"])
    bill["unconfirmed"] = [line["cpt_code"] for line in bill["lines"] if status.get(line["cpt_code"]) != "performed"]
    if not unconfirmed:
        return claim

    held = next((a["returned"] for a in CURRENT.get()["agents"] if a["agent"].startswith("Claim submission")
                 and isinstance(a["returned"], dict) and a["returned"].get("decision") == "held_for_review"), None)
    claim.update(
        decision="held_for_review",
        review_reasons=(held or {}).get("review_reasons") or [
            f"CPT {c['code']} ({c.get('description', '')}): documented as '{c.get('status')}', not confirmed as performed."
            for c in unconfirmed],
        submission=None, remittance=None, remittance_explanation=None,
        clinic_totals={**claim["clinic_totals"], "patient_owes_total": None},
        action_items=["Confirm with the clinician which ordered services were performed, then resubmit."],
        summary="The claim is ready but held: some services are documented only as ordered.",
    )
    return claim


# Orchestrator stubs -----------------------------------------------------------------------------------

def decide(point, _question, _context, options, default):
    time.sleep(max(0.5, 2.0 / SPEED))
    recorded = [d for d in CURRENT.get()["decisions"] if d["point"] == point]
    choice = "ask_person" if point == "claim_review" else (recorded[0]["choice"] if recorded else default)
    match = next((d for d in recorded if d["choice"] == choice), None)
    reason = match["reason"] if match else options.get(choice, "Replayed decision.")
    return rule(point, choice, reason, list(options), "orchestrator"), None


def write_summary(digest):
    """The recorded summary describes a finished run, so a stopped replay gets a summary built from the digest."""
    time.sleep(max(0.5, 2.0 / SPEED))
    if digest.get("stopped"):
        return (f"The visit was about: {digest.get('chief_complaint') or 'an unknown complaint'} "
                f"The run stopped early. {digest['stopped']} No claim was submitted.")
    return CURRENT.get()["summary"] or "Replayed run complete."


def install() -> None:
    orchestrator.transcribe = transcribe
    orchestrator.label_speakers = label_speakers
    orchestrator.generate_soap_note = generate_soap_note
    orchestrator.extract_codes = extract_codes
    orchestrator.verify_insurance = verify_insurance
    orchestrator.submit_claim_for_encounter = submit_claim_for_encounter
    orchestrator.decide = decide
    orchestrator.write_summary = write_summary
    orchestrator.run = replay_run


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--speed", type=float, default=3.0, help="how many times faster than the recording (default 3)")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    if not TRACES:
        raise SystemExit(f"No recordings in {RUNS_DIR}; run scripts/trace_run.py first")
    SPEED = max(0.1, args.speed)
    install()
    print(f"Replaying {', '.join(t['name'] for t in TRACES)} at {SPEED:g}x on http://127.0.0.1:{args.port}")
    uvicorn.run(main.app, host="127.0.0.1", port=args.port)
