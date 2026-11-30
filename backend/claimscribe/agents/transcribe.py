from pathlib import Path

from groq import Groq

MODEL = "whisper-large-v3"

AUDIO_EXTENSIONS = {".flac", ".mp3", ".mp4", ".mpeg", ".mpga", ".m4a", ".ogg", ".opus", ".wav", ".webm"}

# Groq rejects the .opus extension but accepts the same Ogg/Opus bytes as .ogg
EXTENSION_ALIASES = {".opus": ".ogg"}

_client: Groq | None = None


def _get_client() -> Groq:
    global _client
    if _client is None:
        _client = Groq()
    return _client


def find_audio_files(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    return sorted(p for p in directory.iterdir() if p.is_file() and p.suffix.lower() in AUDIO_EXTENSIONS)


def transcribe(path: Path) -> dict:
    """Returns {"text": full transcript, "segments": [{"start", "end", "text"}, ...]} with times in seconds."""
    upload_name = path.with_suffix(EXTENSION_ALIASES.get(path.suffix.lower(), path.suffix)).name
    with path.open("rb") as f:
        result = _get_client().audio.transcriptions.create(
            file=(upload_name, f.read()),
            model=MODEL,
            response_format="verbose_json",
            timestamp_granularities=["segment"],
            temperature=0.0,
        )
    data = result.model_dump()
    segments = [
        {"start": float(s["start"]), "end": float(s["end"]), "text": s["text"].strip()}
        for s in data.get("segments") or []
    ]
    return {"text": (data.get("text") or "").strip(), "segments": segments}
