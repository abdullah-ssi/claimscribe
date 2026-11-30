"""Shared state for one pipeline run.

Every agent reads what it needs from this state and writes its output back. The state is JSON-serializable, so the
API can hand it to the browser when a run pauses and receive it back to resume, with no server-side storage.
"""

import operator
import uuid
from typing import Annotated, Literal, TypedDict

MAX_RELABELS = 1

RunStatus = Literal["running", "paused", "stopped", "completed", "error"]
PauseKind = Literal["code_review", "test_confirmation"]


class Decision(TypedDict):
    point: str
    options: list[str]
    choice: str
    reason: str
    decided_by: Literal["orchestrator", "rule", "person"]
    at: str


class Pause(TypedDict):
    kind: PauseKind
    question: str
    items: list[dict]


class Resume(TypedDict):
    kind: PauseKind
    answer: dict


class RunState(TypedDict, total=False):
    run_id: str
    audio_name: str
    audio_path: str | None
    patient_id: str | None
    status: RunStatus
    stop_reason: str | None

    transcript: dict
    conversation: dict
    soap_note: dict
    codes: dict
    insurance: dict
    claim: dict

    decisions: Annotated[list[Decision], operator.add]
    next_step: str
    label_feedback: str | None
    pause: Pause | None
    resume: Resume | None

    relabel_count: int
    tests_confirmed: bool
    summary: str | None


def new_run(audio_name: str, audio_path: str, patient_id: str | None = None) -> RunState:
    return RunState(
        run_id=uuid.uuid4().hex[:12],
        audio_name=audio_name,
        audio_path=audio_path,
        patient_id=patient_id,
        status="running",
        stop_reason=None,
        decisions=[],
        label_feedback=None,
        pause=None,
        resume=None,
        relabel_count=0,
        tests_confirmed=False,
        summary=None,
    )


def resume_run(state: dict, answer: dict) -> RunState:
    """Prepare a paused state, sent back by the client, to continue with the person's answer."""
    pause = state.get("pause")
    if state.get("status") != "paused" or not pause:
        raise ValueError("This run is not paused")
    resumed = dict(state)
    resumed.update(status="running", pause=None, resume=Resume(kind=pause["kind"], answer=answer))
    return resumed
