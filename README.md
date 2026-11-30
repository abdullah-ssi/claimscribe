# ClaimScribe

ClaimScribe turns a recorded doctor–patient visit into a submitted insurance claim. A team of AI agents transcribes
the audio, writes the visit note, picks the billing codes, checks the patient's insurance, and files the claim,
while an orchestrator agent decides what happens next at each step and pauses for a person when a human should
weigh in.

## How it works

1. **Transcribe**: Groq Whisper turns the audio into text, and an LLM labels who is speaking (doctor or patient).
2. **Visit note**: the SOAP agent writes a structured note (Subjective, Objective, Assessment, Plan).
3. **Billing codes**: the coding agent picks ICD-10 diagnosis codes and CPT service codes, checking them against
   the NIH ICD-10 API and a CPT reference list.
4. **Insurance**: the insurance agent verifies the patient's coverage and estimates costs against a mock payer
   database.
5. **Claim**: the claim agent builds a CMS-1500 claim, scrubs it, submits it to a mock clearinghouse, and reads the
   payer's remittance.

The orchestrator (a LangGraph state graph) routes between these steps. Its judgment calls run on the deep model:
whether the recording is a real visit, whether codes need human review, and whether a claim can go out. Staff can
keep or remove individual codes and confirm which ordered services were performed, and the run picks up from there.

## Project layout

```
backend/                      FastAPI + LangGraph (Python 3.12)
  claimscribe/
    main.py                   API: start and resume runs (Server-Sent Events), samples, patients, claim PDF
    config.py                 data and output paths
    llm.py                    LiteLLM client helpers and speaker labeling
    insurance_db.py           read-only access to the mock payer database
    pipeline/                 orchestrator graph, orchestrator decisions, run state
    agents/                   transcription, SOAP, coding, insurance, claim agents
    tools/                    tools the agents call: code lookup, insurance checks, clearinghouse
    billing/                  CMS-1500 claim builder and PDF, amount checks
  scripts/
    cli.py                    run the pipeline in the terminal
    trace_run.py              record a full run (trace, report, claim PDF) into data/runs/
    dev_replay.py             serve the API from recorded runs, with no LLM or Groq calls
  data/
    audio/                    sample visit recordings
    insurance/                mock payer database (SQLite) and the SQL it is built from
    reference/                CPT code reference list
    runs/                     recorded runs used by dev_replay.py
  index.py, vercel.json, .python-version    Vercel deployment config
frontend/                     Next.js 16 + React 19 + Tailwind 4 web app
```

## Run it locally

You need Python 3.12 and Node.js 20 or newer. The commands below are for Windows PowerShell; on macOS or Linux,
activate the virtual environment with `source .venv/bin/activate` and use `cp` instead of `copy`.

**Backend** (first time):

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env        # then fill in your keys
```

**Backend** (every time):

```powershell
cd backend
.\.venv\Scripts\Activate.ps1
uvicorn claimscribe.main:app --reload --port 8000
```

**Frontend** (in a second terminal):

```powershell
cd frontend
npm install                   # first time only
copy .env.example .env.local  # first time only
npm run dev
```

Open http://localhost:3000.

### Other ways to run the backend

```powershell
python -m scripts.dev_replay --speed 3   # replay recorded runs: free, no API keys used
python -m scripts.cli --save             # run the sample recordings in the terminal
python -m claimscribe.insurance_db       # rebuild the mock payer database from the SQL files
```

## Environment variables

| Where | Variable | Purpose |
| --- | --- | --- |
| backend | `LITELLM_API_KEY`, `LITELLM_BASE_URL` | LiteLLM proxy used for all LLM calls |
| backend | `LITELLM_BASE_MODEL` | model for the agents |
| backend | `LITELLM_DEEP_MODEL` | model for the orchestrator's decisions and the run summary |
| backend | `GROQ_API_KEY` | Whisper transcription |
| backend | `CORS_ORIGINS` | optional; comma-separated front-end URLs allowed to call the API |
| frontend | `NEXT_PUBLIC_API_BASE` | backend URL, e.g. `http://127.0.0.1:8000` |

Real values go in `backend/.env` and `frontend/.env.local`, which git ignores. The `.env.example` files list the
names.

## Deploy on Vercel

Deploy the repository as two Vercel projects:

- **Backend**: Root Directory `backend`. Vercel detects FastAPI and loads `app` from `index.py`. Add the backend
  environment variables, with `CORS_ORIGINS` set to the front-end URL.
- **Frontend**: Root Directory `frontend`. Vercel detects Next.js. Set `NEXT_PUBLIC_API_BASE` to the backend URL.

Each request (starting a run, or resuming after a review) must finish within Vercel's 5-minute function limit;
recorded full runs take about 2 minutes in total. Uploaded audio is limited to 4.5 MB, Vercel's request size limit.
