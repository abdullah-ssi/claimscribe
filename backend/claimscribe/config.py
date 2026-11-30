from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BACKEND_DIR / "data"
AUDIO_DIR = DATA_DIR / "audio"
INSURANCE_DIR = DATA_DIR / "insurance"
CPT_REFERENCE = DATA_DIR / "reference" / "cpt_codes.json"
# Recorded runs (trace, report, claim PDF) written by scripts/trace_run.py and replayed by scripts/dev_replay.py.
RUNS_DIR = DATA_DIR / "runs"
# Results written by scripts/cli.py.
OUTPUT_DIR = BACKEND_DIR / "output"
