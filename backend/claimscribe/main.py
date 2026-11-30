"""FastAPI backend. Runs stream their progress as Server-Sent Events; a paused run sends its full state to the
client, which posts it back to /api/runs/resume, so the server keeps nothing between requests."""

import json
import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

from fastapi import FastAPI, File, Form, HTTPException, UploadFile  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import FileResponse, Response, StreamingResponse  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from claimscribe.agents.transcribe import AUDIO_EXTENSIONS, find_audio_files  # noqa: E402
from claimscribe.billing.claim_form_pdf import render as render_claim_pdf  # noqa: E402
from claimscribe.config import AUDIO_DIR  # noqa: E402
from claimscribe.insurance_db import list_patient_ids, list_patients  # noqa: E402
from claimscribe.pipeline import orchestrator  # noqa: E402
from claimscribe.pipeline.run_state import new_run, resume_run  # noqa: E402

MAX_UPLOAD_BYTES = 4_500_000
SAMPLE_TITLES = {
    "dialog_0060_0126.opus": "Increased thirst and hunger",
    "dialog_0076_0135.opus": "Left ear discharge",
}
AUDIO_MEDIA_TYPES = {".opus": "audio/ogg", ".ogg": "audio/ogg", ".mp3": "audio/mpeg", ".wav": "audio/wav",
                     ".m4a": "audio/mp4", ".mp4": "audio/mp4", ".webm": "audio/webm", ".flac": "audio/flac"}

# Comma-separated front-end origins allowed to call the API, e.g. the deployed Vercel front-end URL.
CORS_ORIGINS = [o.strip().rstrip("/") for o in (
    os.environ.get("CORS_ORIGINS") or "http://localhost:3000,http://127.0.0.1:3000").split(",") if o.strip()]

app = FastAPI(title="ClaimScribe clinical pipeline")
app.add_middleware(CORSMiddleware, allow_origins=CORS_ORIGINS, allow_methods=["*"], allow_headers=["*"])


class ResumeRequest(BaseModel):
    state: dict
    answer: dict


class ClaimRequest(BaseModel):
    claim: dict


def _sse(event: dict) -> str:
    return f"event: {event['type']}\ndata: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


def _stream(state: dict, upload: Path | None = None) -> StreamingResponse:
    def events() -> Iterator[str]:
        try:
            for event in orchestrator.run(state):
                if upload and event["type"] == "step_completed" and event["step"] == "transcribe":
                    upload.unlink(missing_ok=True)
                yield _sse(event)
        finally:
            if upload:
                upload.unlink(missing_ok=True)

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok"}


def _sample_path(name: str) -> Path:
    path = next((p for p in find_audio_files(AUDIO_DIR) if p.name == name), None)
    if path is None:
        raise HTTPException(404, f"Unknown sample {name}")
    return path


@app.get("/api/samples")
def samples() -> list[dict]:
    return [{"name": path.name, "title": SAMPLE_TITLES.get(path.name, path.stem), "size_bytes": path.stat().st_size}
            for path in find_audio_files(AUDIO_DIR)]


@app.get("/api/samples/{name}/audio")
def sample_audio(name: str) -> FileResponse:
    path = _sample_path(name)
    return FileResponse(path, media_type=AUDIO_MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream"))


@app.get("/api/patients")
def patients() -> list[dict]:
    return list_patients()


@app.post("/api/runs")
async def start_run(file: UploadFile | None = File(None), sample: str | None = Form(None),
                    patient_id: str | None = Form(None)) -> StreamingResponse:
    if patient_id and patient_id not in list_patient_ids():
        raise HTTPException(400, f"Unknown patient {patient_id}")
    if (file is None) == (sample is None):
        raise HTTPException(400, "Send either an audio file or a sample name")

    if sample is not None:
        path = _sample_path(sample)
        return _stream(new_run(path.name, str(path), patient_id))

    name = Path(file.filename or "upload").name
    suffix = Path(name).suffix.lower()
    if suffix not in AUDIO_EXTENSIONS:
        raise HTTPException(400, f"Unsupported audio type {suffix or '(none)'}; use one of {', '.join(sorted(AUDIO_EXTENSIONS))}")
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "Audio files must be under 4.5 MB")
    if not data:
        raise HTTPException(400, "The audio file is empty")
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(data)
    upload = Path(tmp.name)
    return _stream(new_run(name, str(upload), patient_id), upload)


@app.post("/api/runs/resume")
def resume(request: ResumeRequest) -> StreamingResponse:
    try:
        state = resume_run(request.state, request.answer)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return _stream(state)


@app.post("/api/claims/pdf")
def claim_pdf(request: ClaimRequest) -> Response:
    claim = request.claim
    if not claim.get("cms1500"):
        raise HTTPException(400, "This claim has no CMS-1500 form (self-pay visits are billed to the patient)")
    return Response(render_claim_pdf(claim), media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{claim.get("claim_id", "claim")}.pdf"'})
