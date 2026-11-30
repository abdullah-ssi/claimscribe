"""Orchestrator judgment calls.

Each decision point offers a fixed set of options. The LLM picks one and explains why; an invalid answer falls back
to a safe default, and a point with a single option is decided by rule without an LLM call. The orchestrator only
chooses the route. It never edits agent outputs, and every code-level check in the agents still applies.
"""

import json
from datetime import datetime, timezone

from claimscribe.llm import DEEP_MODEL, complete_json
from claimscribe.pipeline.run_state import Decision

SYSTEM_PROMPT = """You are the orchestrator of a clinical documentation and billing pipeline. Agents transcribe a
doctor-patient visit, label speakers, write a SOAP note, assign ICD-10 and CPT codes, verify insurance, and submit
the claim. At certain points you decide which way the run goes. You never change agent outputs; you only choose
among the options you are given.

Decide like an experienced clinic operations lead: keep the run moving when the work is sound, and stop, redo, or
ask a person only when there is a concrete problem you can name. Base the decision only on the context given.

Respond with only a JSON object (no markdown):
{"choice": one of the option keys, "reason": "one or two plain-language sentences", "feedback": string or null}
"feedback" is only used when an option asks for instructions to another agent; otherwise use null."""

SUMMARY_PROMPT = """You are the orchestrator of a clinical documentation and billing pipeline. Write a 2-4 sentence
summary of this run for a clinic manager: what the visit was about, the key decisions made along the way, and
where the claim ended up. Do not include any dollar amounts; the structured results carry them.
Describe only what the context shows. If "stopped" is set, the run ended early: say where and why it stopped, and
that no claim was submitted. Say a claim was submitted only when "claim_submitted" is true.
Respond with only a JSON object (no markdown): {"summary": string}"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def decide(point: str, question: str, context: dict, options: dict[str, str], default: str) -> tuple[Decision, str | None]:
    """Return the decision and optional feedback. options maps each option key to what it means."""
    keys = list(options)
    if len(keys) == 1:
        return Decision(point=point, options=keys, choice=keys[0], reason=options[keys[0]], decided_by="rule",
                        at=_now()), None

    listing = "\n".join(f"- {key}: {meaning}" for key, meaning in options.items())
    user = f"Decision point: {point}\n{question}\n\nOptions:\n{listing}\n\nContext:\n{json.dumps(context, indent=2, ensure_ascii=False)}"
    try:
        answer = complete_json(SYSTEM_PROMPT, user, max_tokens=1500, model=DEEP_MODEL)
        choice, reason = answer.get("choice"), (answer.get("reason") or "").strip()
    except Exception as exc:  # a failed decision call must not break the run
        choice, reason, answer = None, f"Decision call failed ({type(exc).__name__})", {}
    if choice not in options:
        reason = f"Invalid or missing choice {choice!r}; used the safe default. {reason}".strip()
        choice = default
    return Decision(point=point, options=keys, choice=choice, reason=reason, decided_by="orchestrator",
                    at=_now()), (answer.get("feedback") or None)


def rule(point: str, choice: str, reason: str, options: list[str] | None = None, decided_by: str = "rule") -> Decision:
    return Decision(point=point, options=options or [choice], choice=choice, reason=reason, decided_by=decided_by, at=_now())


def write_summary(digest: dict) -> str:
    try:
        return complete_json(SUMMARY_PROMPT, json.dumps(digest, indent=2, ensure_ascii=False), max_tokens=800,
                             model=DEEP_MODEL).get("summary", "")
    except Exception as exc:
        return f"Summary unavailable ({type(exc).__name__})."
