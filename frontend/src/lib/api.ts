import type { Claim, Patient, RunEvent, RunState, Sample } from "./types";

export const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "";
export const MAX_UPLOAD_BYTES = 4_500_000;
export const AUDIO_EXTENSIONS = [".flac", ".mp3", ".mp4", ".mpeg", ".mpga", ".m4a", ".ogg", ".opus", ".wav", ".webm"];

async function errorMessage(res: Response): Promise<string> {
  try {
    const body = await res.json();
    return typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
  } catch {
    return `${res.status} ${res.statusText}`;
  }
}

async function getJson<T>(path: string): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`);
  if (!res.ok) throw new Error(await errorMessage(res));
  return res.json();
}

export const getSamples = () => getJson<Sample[]>("/api/samples");
export const getPatients = () => getJson<Patient[]>("/api/patients");
export const sampleAudioUrl = (name: string) => `${API_BASE}/api/samples/${encodeURIComponent(name)}/audio`;

/** Read a text/event-stream response body (EventSource only supports GET, and runs are POSTs). */
async function readEvents(res: Response, onEvent: (event: RunEvent) => void): Promise<void> {
  if (!res.ok) throw new Error(await errorMessage(res));
  if (!res.body) throw new Error("The server returned no stream");
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value.replace(/\r\n/g, "\n");
    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const block = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      const data = block
        .split("\n")
        .filter((line) => line.startsWith("data:"))
        .map((line) => line.slice(5).trimStart())
        .join("\n");
      if (data) onEvent(JSON.parse(data) as RunEvent);
      boundary = buffer.indexOf("\n\n");
    }
  }
}

export type RunSource = { kind: "sample"; name: string } | { kind: "upload"; file: File };

export async function startRun(source: RunSource, patientId: string | null, onEvent: (event: RunEvent) => void,
                               signal?: AbortSignal): Promise<void> {
  const form = new FormData();
  if (source.kind === "sample") form.append("sample", source.name);
  else form.append("file", source.file);
  if (patientId) form.append("patient_id", patientId);
  const res = await fetch(`${API_BASE}/api/runs`, { method: "POST", body: form, signal });
  await readEvents(res, onEvent);
}

export async function resumeRun(state: RunState, answer: Record<string, unknown>, onEvent: (event: RunEvent) => void,
                                signal?: AbortSignal): Promise<void> {
  const res = await fetch(`${API_BASE}/api/runs/resume`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ state, answer }),
    signal,
  });
  await readEvents(res, onEvent);
}

export async function downloadClaimPdf(claim: Claim): Promise<void> {
  const res = await fetch(`${API_BASE}/api/claims/pdf`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ claim }),
  });
  if (!res.ok) throw new Error(await errorMessage(res));
  const url = URL.createObjectURL(await res.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = `${claim.claim_id}.pdf`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
