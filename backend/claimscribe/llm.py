import json
import os
import re
from contextvars import ContextVar
from typing import Any, Callable

from openai import OpenAI

SPEAKERS = {"DOCTOR", "PATIENT"}

# Called as listener(tool_name, arguments, ok) after each tool call, so a caller can report live activity.
TOOL_LISTENER: ContextVar[Callable[[str, Any, bool], None] | None] = ContextVar("tool_listener", default=None)

SYSTEM_PROMPT = """You label speakers in transcripts of doctor-patient conversations.

The transcript comes from speech-to-text, so it has no speaker labels. It is given as timestamped segments:
  [start -> end] text
Split it into speaking turns and decide for each turn whether the DOCTOR or the PATIENT is speaking.

How to find speaker changes:
- Speaker changes usually happen between segments, often after a pause (a gap between one segment's end and
  the next segment's start). A single segment can still contain the end of one turn and the start of another;
  split it when the content clearly changes speaker.
- Most turns alternate: a question is usually followed by the other person's answer.
- The DOCTOR asks clinical questions, gives instructions, describes exam findings, explains tests and plans.
  Short follow-up questions that repeat or check the patient's words ("A couple of weeks, you say?",
  "Divorce finalized... very recent?") are the DOCTOR clarifying, not the patient continuing.
- The PATIENT describes symptoms, history, and feelings, and asks about their condition.
- Remarks made after the other person has left the room (e.g. after "I'll be as swift as possible" and a
  closing door) belong to whoever stayed, which is usually the DOCTOR.
- Check each turn against the one before it: does it make sense as a reply from that speaker?

Rules:
- Fix obvious speech-to-text mistakes:
  - Restore missing punctuation, capitalization, and contractions ("I going" -> "I'm going", "don feel" -> "don't feel").
  - Correct misheard words when the intended word is clear from context, especially medical terms
    (e.g. "pengecula" -> "pinguecula").
  - Spell each person's name consistently throughout, using the most plausible spelling.
- Otherwise keep the speaker's wording, including casual speech, filler words, and grammar quirks.
  Do not summarize, paraphrase, or add content that was not said.
- Every part of the transcript must appear exactly once, in the original order. Do not include timestamps.
- Merge consecutive sentences from the same speaker into one turn.
- "speaker" must be exactly "DOCTOR" or "PATIENT".
- Use null for a name that is never mentioned.

Respond with only a JSON object, no markdown, in this shape:
{
  "doctor_name": "Dr. Nooruddin",
  "patient_name": "Mr. Pipolo",
  "conversation": [
    {"speaker": "DOCTOR", "text": "Good morning. What brings you in today?"},
    {"speaker": "PATIENT", "text": "Morning, Doctor. My eyes feel really dry."}
  ]
}"""

_client: OpenAI | None = None

# Environment variables naming the models: BASE for the agents, DEEP for judgment calls that steer the run.
BASE_MODEL = "LITELLM_BASE_MODEL"
DEEP_MODEL = "LITELLM_DEEP_MODEL"


def _get_client() -> OpenAI:
    global _client
    if _client is None:
        _client = OpenAI(api_key=os.environ["LITELLM_API_KEY"], base_url=os.environ["LITELLM_BASE_URL"])
    return _client


def _parse_json(content: str) -> dict:
    match = re.search(r"\{.*\}", content, re.DOTALL)
    if not match:
        raise ValueError(f"LLM did not return JSON:\n{content}")
    return json.loads(match.group(0))


def _json_retry_message(error: Exception) -> dict:
    return {
        "role": "user",
        "content": f"Your response was not valid JSON ({error}). Return the same answer again as one valid JSON object "
        f"only, with every quote inside string values escaped.",
    }


def complete_json(system_prompt: str, user_content: str, max_tokens: int = 8000, model: str = BASE_MODEL) -> dict:
    """`model` is the name of the environment variable holding the model id (BASE_MODEL or DEEP_MODEL)."""
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_content},
    ]
    for attempt in range(2):
        response = _get_client().chat.completions.create(
            model=os.environ[model],
            messages=messages,
            temperature=0,
            max_tokens=max_tokens,
        )
        content = response.choices[0].message.content or ""
        try:
            return _parse_json(content)
        except ValueError as exc:
            if attempt:
                raise
            messages += [{"role": "assistant", "content": content}, _json_retry_message(exc)]
    raise AssertionError("unreachable")


def run_tool_agent(
    messages: list[dict],
    tools: list[dict],
    handlers: dict[str, Callable[[dict], Any]],
    max_steps: int = 25,
    max_tokens: int = 8000,
    model: str = BASE_MODEL,
) -> tuple[dict, list[dict]]:
    """Let the model call tools until it gives a final JSON answer. Returns (result, tool_call_log).

    `messages` is extended in place with the whole exchange, so the caller can append a follow-up
    user message and call this again to continue the same conversation.
    """
    tool_log: list[dict] = []
    json_retried = False

    for _ in range(max_steps):
        response = _get_client().chat.completions.create(
            model=os.environ[model],
            messages=messages,
            tools=tools,
            temperature=0,
            max_tokens=max_tokens,
        )
        message = response.choices[0].message
        if not message.tool_calls:
            messages.append({"role": "assistant", "content": message.content or ""})
            try:
                return _parse_json(message.content or ""), tool_log
            except ValueError as exc:
                if json_retried:
                    raise
                json_retried = True
                messages.append(_json_retry_message(exc))
                continue

        messages.append({
            "role": "assistant",
            "content": message.content,
            "tool_calls": [
                {"id": call.id, "type": "function", "function": {"name": call.function.name, "arguments": call.function.arguments}}
                for call in message.tool_calls
            ],
        })
        for call in message.tool_calls:
            try:
                args = json.loads(call.function.arguments or "{}")
                result = handlers[call.function.name](args)
            except Exception as exc:  # report tool failures back to the model instead of crashing
                args, result = call.function.arguments, {"error": f"{type(exc).__name__}: {exc}"}
            tool_log.append({"tool": call.function.name, "arguments": args, "result": result})
            messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(result)})
            listener = TOOL_LISTENER.get()
            if listener:
                listener(call.function.name, args, not (isinstance(result, dict) and "error" in result))

    raise RuntimeError(f"Agent did not finish within {max_steps} steps")


def _format_segments(segments: list[dict]) -> str:
    return "\n".join(f"[{s['start']:.1f}s -> {s['end']:.1f}s] {s['text'].strip()}" for s in segments)


def label_speakers(segments: list[dict], feedback: str | None = None) -> dict:
    content = f"Transcript segments:\n{_format_segments(segments)}"
    if feedback:
        content += f"\n\nA reviewer found problems in a previous labeling of this transcript. Fix them:\n{feedback}"
    result = complete_json(SYSTEM_PROMPT, content)

    for turn in result.get("conversation", []):
        if turn.get("speaker") not in SPEAKERS:
            raise ValueError(f"Unexpected speaker label: {turn.get('speaker')!r}")
    return result
