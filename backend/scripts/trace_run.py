"""Run one scenario through the orchestrator and record every step in order: what the orchestrator handed each
agent, every LLM request, every tool call with its result, what came back into the shared state, and each
orchestrator decision with the exact context it was given. Writes data/runs/<name>.trace.json and
data/runs/<name>.report.md. Staff answers at pauses are scripted by the flags.

    python -m scripts.trace_run --help     (run from backend/)
"""

import argparse
import json
import time
from pathlib import Path
from types import SimpleNamespace

from dotenv import load_dotenv

load_dotenv()

from claimscribe import llm  # noqa: E402
from claimscribe.agents import claim_agent, coding_agent, insurance_agent  # noqa: E402
from claimscribe.billing.claim_form_pdf import render as render_claim_pdf  # noqa: E402
from claimscribe.config import RUNS_DIR as OUT_DIR  # noqa: E402
from claimscribe.pipeline import orchestrator as o  # noqa: E402
from claimscribe.pipeline.run_state import new_run, resume_run  # noqa: E402

TRACE: list[dict] = []
ACTOR = {"name": "Orchestrator"}
T0 = time.time()


def log(kind: str, **data) -> None:
    TRACE.append({"seq": len(TRACE) + 1, "t": round(time.time() - T0, 1), "kind": kind, "actor": ACTOR["name"], **data})


# LLM requests ------------------------------------------------------------------------------------------

class _Completions:
    def __init__(self, inner):
        self.inner = inner

    def create(self, **kwargs):
        start = time.time()
        response = self.inner.create(**kwargs)
        message = response.choices[0].message
        usage = getattr(response, "usage", None)
        log("llm_call",
            messages_sent=len(kwargs["messages"]),
            last_message_role=kwargs["messages"][-1]["role"],
            tools_offered=[t["function"]["name"] for t in kwargs.get("tools") or []],
            tool_calls_requested=[{"tool": c.function.name, "arguments": c.function.arguments} for c in message.tool_calls or []],
            reply=(message.content or "")[:600],
            prompt_tokens=getattr(usage, "prompt_tokens", None),
            completion_tokens=getattr(usage, "completion_tokens", None),
            seconds=round(time.time() - start, 1))
        return response


_real_get_client = llm._get_client
_proxy = None


def _traced_client():
    global _proxy
    if _proxy is None:
        _proxy = SimpleNamespace(chat=SimpleNamespace(completions=_Completions(_real_get_client().chat.completions)))
    return _proxy


llm._get_client = _traced_client


# Tool calls --------------------------------------------------------------------------------------------

def _wrap_tool(name, fn):
    def call(args):
        try:
            result = fn(args)
        except Exception as exc:
            log("tool_call", tool=name, arguments=args, error=f"{type(exc).__name__}: {exc}")
            raise
        log("tool_call", tool=name, arguments=args, result=result)
        return result
    return call


def _traced_run_tool_agent(messages, tools, handlers, **kwargs):
    return llm.run_tool_agent(messages, tools, {n: _wrap_tool(n, f) for n, f in handlers.items()}, **kwargs)


for module in (coding_agent, insurance_agent, claim_agent):
    module.run_tool_agent = _traced_run_tool_agent


# Agents ------------------------------------------------------------------------------------------------

def _codes_brief(codes: dict) -> dict:
    return {"icd10": [c["code"] for c in codes.get("icd10_codes", [])],
            "cpt": [f"{c['code']} ({c.get('status')})" for c in codes.get("cpt_codes", [])],
            "rejected": [c["code"] for c in codes.get("rejected_codes", [])],
            "needs_review": len(codes.get("needs_review", []))}


AGENTS = {
    "transcribe": ("Speech-to-text (Groq Whisper)",
                   lambda path: {"audio_file": Path(path).name},
                   lambda out: {"words": len(out["text"].split()), "segments": len(out["segments"]),
                                "seconds": out["segments"][-1]["end"] if out["segments"] else 0}),
    "label_speakers": ("Speaker labeling agent",
                       lambda segments, feedback=None: {"segments": len(segments), "reviewer_feedback": feedback},
                       lambda out: {"doctor": out.get("doctor_name"), "patient": out.get("patient_name"),
                                    "turns": len(out["conversation"])}),
    "generate_soap_note": ("Clinical documentation agent",
                           lambda conv: {"conversation_turns": len(conv["conversation"])},
                           lambda out: {"chief_complaint": (out.get("subjective") or {}).get("chief_complaint"),
                                        "tests": [(t.get("name"), t.get("setting"), t.get("status"))
                                                  for t in (out.get("plan") or {}).get("tests_and_procedures") or []],
                                        "needs_review": len(out.get("needs_review", []))}),
    "extract_codes": ("Medical coding agent", lambda soap: {"soap_note": "full SOAP note"}, _codes_brief),
    "verify_insurance": ("Insurance verification agent",
                         lambda codes, patient_id: {"patient_id": patient_id, **_codes_brief(codes)},
                         lambda out: {"eligibility": out["eligibility"], "totals": out.get("totals"),
                                      "services": [(s["cpt_code"], s["decision"], s["plan_pays"], s["patient_pays"]) for s in out["services"]],
                                      "needs_review": out.get("needs_review", [])}),
    "submit_claim_for_encounter": ("Claim submission agent",
                                   lambda soap, codes, ins: {"patient_id": ins["patient"]["patient_id"], **_codes_brief(codes)},
                                   lambda out: {k: out.get(k) for k in ("claim_id", "decision", "status", "hold_reasons", "review_reasons",
                                                                         "agent_decision_overridden", "clinic_totals", "needs_review")}
                                   | {"control_number": (out.get("submission") or {}).get("control_number"),
                                      "remittance": (out.get("remittance") or {}).get("totals")}),
}


def _wrap_agent(attr, label, brief_in, brief_out):
    fn = getattr(o, attr)

    def call(*args, **kwargs):
        log("agent_started", agent=label, handed=brief_in(*args, **kwargs))
        previous, ACTOR["name"] = ACTOR["name"], label
        start = time.time()
        try:
            out = fn(*args, **kwargs)
        finally:
            ACTOR["name"] = previous
        log("agent_finished", agent=label, seconds=round(time.time() - start, 1), returned=brief_out(out))
        return out
    return call


for _attr, (_label, _in, _out) in AGENTS.items():
    setattr(o, _attr, _wrap_agent(_attr, _label, _in, _out))

_real_decide, _real_summary = o.decide, o.write_summary


def _traced_decide(point, question, context, options, default):
    log("decision_request", point=point, question=question, context=context, options=options, default=default)
    decision, feedback = _real_decide(point, question, context, options, default)
    log("decision_result", point=point, choice=decision["choice"], reason=decision["reason"], feedback=feedback)
    return decision, feedback


def _traced_summary(digest):
    log("summary_request", digest=digest)
    summary = _real_summary(digest)
    log("summary_result", summary=summary)
    return summary


o.decide, o.write_summary = _traced_decide, _traced_summary

_real_writer = o.get_stream_writer


def _traced_writer():
    forward = _real_writer()

    def write(event):
        if event["type"] == "step_started":
            log("step_started", step=event["step"], label=event["label"], step_kind=event["kind"])
        forward(event)
    return write


o.get_stream_writer = _traced_writer


# Run ---------------------------------------------------------------------------------------------------

def _answer(pause: dict, not_performed: set[str]) -> dict:
    if pause["kind"] == "code_review":
        return {"approve": True, "note": "Reviewed the flags; codes approved for billing."}
    codes = [item["cpt_code"] for item in pause["items"]]
    return {"performed": [c for c in codes if c not in not_performed], "not_performed": [c for c in codes if c in not_performed]}


def run_scenario(name: str, audio: Path, patient_id: str, not_performed: set[str]) -> dict:
    state = new_run(audio.name, str(audio), patient_id)
    while True:
        final = None
        for event in o.run(state):
            if event["type"] == "step_completed":
                log("step_completed", step=event["step"], wrote_to_state=sorted(event["output"].keys()))
            elif event["type"] == "decision":
                log("decision", **event["decision"])
            elif event["type"] in ("paused", "completed", "error"):
                final = event
            print(f"[{name}] {event['type']} {event.get('step', '')}", flush=True)
        if final["type"] == "error":
            log("error", message=final["message"])
            break
        if final["type"] != "paused":
            break
        pause = final["state"]["pause"]
        log("pause", pause_kind=pause["kind"], question=pause["question"], items=pause["items"])
        answer = _answer(pause, not_performed)
        log("staff_answer", answer=answer)
        state = resume_run(final["state"], answer)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    record = {"scenario": name, "audio": audio.name, "patient_id": patient_id,
              "staff_not_performed": sorted(not_performed), "trace": TRACE, "final_state": final["state"]}
    (OUT_DIR / f"{name}.trace.json").write_text(json.dumps(record, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    (OUT_DIR / f"{name}.report.md").write_text(render_report(record), encoding="utf-8")
    claim = final["state"].get("claim") or {}
    if claim.get("cms1500"):
        (OUT_DIR / f"{name}.claim.pdf").write_bytes(render_claim_pdf(claim))
    return record


# Report ------------------------------------------------------------------------------------------------

def _json(value, limit: int = 2500) -> str:
    text = json.dumps(value, indent=2, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[:limit] + f"\n... ({len(text) - limit} more characters in the trace JSON)"


def _details(summary: str, value, limit: int = 2500) -> str:
    return f"<details><summary>{summary}</summary>\n\n```json\n{_json(value, limit)}\n```\n</details>\n"


def render_report(record: dict) -> str:
    trace, state = record["trace"], record["final_state"]
    claim = state.get("claim") or {}
    llm_calls = [e for e in trace if e["kind"] == "llm_call"]
    tool_calls = [e for e in trace if e["kind"] == "tool_call"]
    lines = [
        f"# Scenario `{record['scenario']}`", "",
        f"- **Audio:** `{record['audio']}`",
        f"- **Patient profile:** {record['patient_id']}",
        f"- **Scripted staff answers:** approve codes at code review; services not performed: "
        f"{', '.join(record['staff_not_performed']) or 'none (all performed)'}",
        f"- **Final status:** {state.get('status')}" + (f" (stop reason: {state.get('stop_reason')})" if state.get("stop_reason") else ""),
        f"- **Claim:** {claim.get('claim_id')} - {claim.get('decision')}",
        f"- **Patient owes:** {(claim.get('clinic_totals') or {}).get('patient_owes_total')}",
        f"- **Totals:** {len(llm_calls)} LLM requests, {len(tool_calls)} tool calls, "
        f"{sum(e['kind'] == 'decision' for e in trace)} orchestrator decisions, {trace[-1]['t'] if trace else 0} seconds",
        f"- **Orchestrator summary:** {state.get('summary')}", "",
        "## Decisions at a glance", "",
        "| # | Point | Decided by | Choice | Reason |", "|---|---|---|---|---|",
    ]
    for i, d in enumerate((e for e in trace if e["kind"] == "decision"), 1):
        lines.append(f"| {i} | {d['point']} | {d['decided_by']} | {d['choice']} | {d['reason'].replace('|', '/')} |")
    lines += ["", "## Step-by-step timeline", ""]

    step_no, llm_no = 0, 0
    for e in trace:
        kind = e["kind"]
        if kind == "step_started":
            step_no += 1
            lines += ["", f"### Step {step_no}: {e['label']} (`{e['step']}`, {e['step_kind']}) at {e['t']}s", ""]
        elif kind == "agent_started":
            lines.append(f"- **Orchestrator -> {e['agent']}:** handed {_json(e['handed'], 600).replace(chr(10), ' ')}")
        elif kind == "llm_call":
            llm_no += 1
            asked = e["tool_calls_requested"]
            outcome = ("asked to call " + ", ".join(f"`{c['tool']}`" for c in asked)) if asked else "returned its final JSON answer"
            tokens = f", {e['prompt_tokens']} prompt / {e['completion_tokens']} completion tokens" if e["prompt_tokens"] else ""
            context = f"tools offered: {len(e['tools_offered'])}" if e["tools_offered"] else "no tools"
            lines.append(f"- **LLM request #{llm_no}** by *{e['actor']}* ({e['messages_sent']} messages, last from "
                         f"`{e['last_message_role']}`, {context}): {outcome} [{e['seconds']}s{tokens}]")
        elif kind == "tool_call":
            status = f"ERROR {e['error']}" if "error" in e else "result sent back to the agent's LLM"
            lines.append(f"  - **Tool `{e['tool']}`** called by *{e['actor']}* with `{json.dumps(e['arguments'], ensure_ascii=False)[:300]}` -> {status}")
            if "result" in e:
                lines.append("    " + _details("tool result", e["result"], 1800).replace("\n", "\n    "))
        elif kind == "agent_finished":
            lines.append(f"- **{e['agent']} -> Orchestrator** after {e['seconds']}s, returned:")
            lines.append(_details("returned to the orchestrator", e["returned"], 3000))
        elif kind == "decision_request":
            lines += [f"- **Orchestrator decision `{e['point']}`** asks the orchestrator LLM: *{e['question']}*",
                      "  - Options: " + "; ".join(f"`{k}` = {v}" for k, v in e["options"].items()) + f" (fallback `{e['default']}`)",
                      "  " + _details("context given to the orchestrator", e["context"], 3000).replace("\n", "\n  ")]
        elif kind == "decision_result":
            lines.append(f"  - **Orchestrator chose `{e['choice']}`:** {e['reason']}" + (f" Feedback: {e['feedback']}" if e["feedback"] else ""))
        elif kind == "decision" and e["decided_by"] != "orchestrator":
            lines.append(f"- **Decision `{e['point']}` by {e['decided_by']}:** `{e['choice']}` - {e['reason']}")
        elif kind == "step_completed":
            lines.append(f"- **Written to shared state:** {', '.join(e['wrote_to_state']) or 'nothing'}")
        elif kind == "pause":
            lines += [f"- **Run paused ({e['pause_kind']}):** {e['question']} The full state went back to the caller "
                      "(this is where the browser would show buttons).", _details("items shown to staff", e["items"])]
        elif kind == "staff_answer":
            lines += ["", "### Staff answer (new request: resume)", "",
                      f"- Scripted answer sent with the state: `{json.dumps(e['answer'])}`"]
        elif kind == "summary_request":
            lines.append(_details("digest given to the orchestrator for the summary", e["digest"], 3000))
        elif kind == "summary_result":
            lines.append(f"- **Summary:** {e['summary']}")
        elif kind == "error":
            lines.append(f"- **ERROR:** {e['message']}")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    parser.add_argument("audio", type=Path)
    parser.add_argument("--patient", required=True)
    parser.add_argument("--not-performed", default="", help="Comma-separated CPT codes staff say were not performed")
    args = parser.parse_args()
    not_performed = {c.strip().upper() for c in args.not_performed.split(",") if c.strip()}
    record = run_scenario(args.name, args.audio, args.patient, not_performed)
    print(f"Done: {record['final_state'].get('status')}, claim {(record['final_state'].get('claim') or {}).get('decision')}")


if __name__ == "__main__":
    main()
