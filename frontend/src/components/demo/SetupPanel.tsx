"use client";

import { useEffect, useRef, useState, type DragEvent } from "react";
import { ArrowRight, AudioLines, Brain, ChevronDown, CircleCheck, CircleExclamationPoint, FileHeadphone, Hand,
  LoaderCircle, Pause, Play, Shuffle, Upload, UserRound, X } from "lucide-react";
import { API_BASE, AUDIO_EXTENSIONS, getPatients, getSamples, MAX_UPLOAD_BYTES, sampleAudioUrl, type RunSource } from "@/lib/api";
import { fileSize } from "@/lib/format";
import type { Patient, Sample } from "@/lib/types";

const WHAT_HAPPENS = [
  { icon: AudioLines, title: "You pick a visit recording", body: "A real conversation between a doctor and a patient." },
  { icon: Brain, title: "AI agents do the paperwork", body: "Notes, billing codes, insurance and the claim, with an orchestrator deciding what happens next." },
  { icon: Hand, title: "You step in when asked", body: "If something needs a human eye, the run pauses for you." },
];

function SectionHeading({ number, title, hint }: { number: number; title: string; hint: string }) {
  return (
    <div className="mb-5 flex items-start gap-3">
      <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-slate-900 text-sm font-semibold text-white">{number}</span>
      <div>
        <h2 className="text-lg font-semibold text-slate-900">{title}</h2>
        <p className="mt-0.5 text-sm text-slate-500">{hint}</p>
      </div>
    </div>
  );
}

export function SetupPanel({ source, onSource, patientId, onPatient, uploadUrl, onStart }: {
  source: RunSource | null;
  onSource: (source: RunSource | null) => void;
  patientId: string | null;
  onPatient: (id: string | null) => void;
  uploadUrl: string | null;
  onStart: (patient: Patient | null) => void;
}) {
  const [samples, setSamples] = useState<Sample[] | null>(null);
  const [patients, setPatients] = useState<Patient[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [playing, setPlaying] = useState<string | null>(null);
  const [choosing, setChoosing] = useState(false);
  const player = useRef<HTMLAudioElement | null>(null);
  const fileInput = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    Promise.all([getSamples(), getPatients()])
      .then(([sampleList, patientList]) => {
        setSamples(sampleList);
        setPatients(patientList);
      })
      .catch(() => setLoadError(`Can't reach the backend at ${API_BASE || "this site"}. Start it from backend/ with: uvicorn claimscribe.main:app --port 8000`));
  }, []);

  useEffect(() => () => player.current?.pause(), []);

  function togglePlay(name: string) {
    if (!player.current) player.current = new Audio();
    const audio = player.current;
    if (playing === name) {
      audio.pause();
      setPlaying(null);
      return;
    }
    audio.src = sampleAudioUrl(name);
    audio.onended = () => setPlaying(null);
    audio.play().then(() => setPlaying(name)).catch(() => setPlaying(null));
  }

  function acceptFile(file: File | undefined) {
    if (!file) return;
    const extension = file.name.slice(file.name.lastIndexOf(".")).toLowerCase();
    if (!AUDIO_EXTENSIONS.includes(extension)) {
      setUploadError(`${file.name} isn't a supported audio file. Use ${AUDIO_EXTENSIONS.join(", ")}.`);
      return;
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      setUploadError(`${file.name} is ${fileSize(file.size)}. Uploads must be under 4.5 MB.`);
      return;
    }
    if (file.size === 0) {
      setUploadError(`${file.name} is empty.`);
      return;
    }
    setUploadError(null);
    onSource({ kind: "upload", file });
  }

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    acceptFile(event.dataTransfer.files?.[0]);
  }

  function start() {
    player.current?.pause();
    const chosen = patients.find((p) => p.patient_id === patientId)
      ?? (patients.length ? patients[Math.floor(Math.random() * patients.length)] : null);
    onStart(chosen);
  }

  const upload = source?.kind === "upload" ? source.file : null;
  const selectedPatient = patients.find((p) => p.patient_id === patientId);

  return (
    <div className="mx-auto w-full max-w-4xl px-6 py-14">
      <div className="text-center">
        <p className="text-sm font-semibold uppercase tracking-wider text-brand-600">Live demo</p>
        <h1 className="mt-3 text-3xl font-semibold tracking-tight text-slate-900 sm:text-4xl">See a doctor visit turn into a paid claim</h1>
        <p className="mx-auto mt-4 max-w-2xl text-lg leading-relaxed text-slate-600">
          It takes about two minutes. You&apos;ll see each AI agent&apos;s work as it finishes.
        </p>
      </div>

      <ol className="mt-12 grid gap-4 sm:grid-cols-3">
        {WHAT_HAPPENS.map(({ icon: Icon, title, body }) => (
          <li key={title} className="rounded-2xl border border-slate-200 bg-white p-5">
            <Icon className="h-5 w-5 text-brand-600" />
            <p className="mt-3 font-medium text-slate-900">{title}</p>
            <p className="mt-1 text-sm leading-relaxed text-slate-500">{body}</p>
          </li>
        ))}
      </ol>

      {loadError && (
        <div className="mt-10 flex items-start gap-3 rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
          <CircleExclamationPoint className="mt-0.5 h-4 w-4 shrink-0" /> {loadError}
        </div>
      )}

      <section className="mt-14">
        <SectionHeading number={1} title="Choose a recording" hint="Use one of our two real visit recordings, or upload your own." />
        <div className="grid gap-4 sm:grid-cols-2">
          {samples === null && !loadError && [0, 1].map((i) => (
            <div key={i} className="h-32 animate-pulse rounded-2xl border border-slate-200 bg-white" />
          ))}
          {samples?.map((sample) => {
            const selected = source?.kind === "sample" && source.name === sample.name;
            return (
              <div key={sample.name} role="button" tabIndex={0}
                   onClick={() => onSource({ kind: "sample", name: sample.name })}
                   onKeyDown={(e) => e.key === "Enter" && onSource({ kind: "sample", name: sample.name })}
                   className={`relative cursor-pointer rounded-2xl border bg-white p-5 text-left transition ${selected ? "border-brand-500 ring-2 ring-brand-500/20" : "border-slate-200 hover:border-slate-300"}`}>
                <div className="flex items-start gap-4">
                  <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-brand-50 text-brand-700"><AudioLines className="h-5 w-5" /></span>
                  <div className="min-w-0 flex-1">
                    <p className="font-medium text-slate-900">{sample.title}</p>
                    <p className="mt-0.5 text-sm text-slate-500">Visit recording · {fileSize(sample.size_bytes)}</p>
                  </div>
                  {selected && <CircleCheck className="h-5 w-5 text-brand-600" />}
                </div>
                <button type="button" onClick={(e) => { e.stopPropagation(); togglePlay(sample.name); }}
                        className="mt-4 inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50">
                  {playing === sample.name ? <><Pause className="h-3.5 w-3.5" /> Pause</> : <><Play className="h-3.5 w-3.5" /> Listen first</>}
                </button>
              </div>
            );
          })}
        </div>

        <div onDragOver={(e) => { e.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={onDrop}
             className={`mt-4 rounded-2xl border-2 border-dashed p-6 transition ${dragging ? "border-brand-500 bg-brand-50" : upload ? "border-brand-300 bg-white" : "border-slate-300 bg-white/60"}`}>
          {upload ? (
            <div className="space-y-4">
              <div className="flex items-center gap-4">
                <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-brand-600 text-white"><FileHeadphone className="h-5 w-5" /></span>
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium text-slate-900">{upload.name}</p>
                  <p className="text-sm text-slate-500">{fileSize(upload.size)} · your upload</p>
                </div>
                <CircleCheck className="h-5 w-5 text-brand-600" />
                <button type="button" onClick={() => onSource(null)} className="rounded-lg p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-600" aria-label="Remove upload">
                  <X className="h-4 w-4" />
                </button>
              </div>
              {uploadUrl && <audio controls src={uploadUrl} className="h-10 w-full" />}
            </div>
          ) : (
            <button type="button" onClick={() => fileInput.current?.click()} className="flex w-full flex-col items-center gap-2 py-2 text-center">
              <span className="flex h-11 w-11 items-center justify-center rounded-full bg-slate-100 text-slate-500"><Upload className="h-5 w-5" /></span>
              <span className="font-medium text-slate-800">Or upload your own recording</span>
              <span className="text-sm text-slate-500">Drag a file here or click to browse. Common audio formats, under 4.5 MB.</span>
            </button>
          )}
          <input ref={fileInput} type="file" accept={AUDIO_EXTENSIONS.join(",")} className="hidden"
                 onChange={(e) => { acceptFile(e.target.files?.[0]); e.target.value = ""; }} />
        </div>
        {uploadError && (
          <p className="mt-3 flex items-center gap-2 text-sm text-rose-700"><CircleExclamationPoint className="h-4 w-4" /> {uploadError}</p>
        )}
      </section>

      <section className="mt-14">
        <SectionHeading number={2} title="Who gets billed (optional)"
                        hint="Patients and insurance plans are simulated. Each one leads to a different insurance outcome." />
        <div className="rounded-2xl border border-slate-200 bg-white">
          <button type="button" onClick={() => setChoosing(!choosing)} className="flex w-full items-center gap-4 px-5 py-4 text-left">
            <span className="flex h-10 w-10 items-center justify-center rounded-full bg-slate-100 text-slate-600">
              {selectedPatient ? <UserRound className="h-5 w-5" /> : <Shuffle className="h-5 w-5" />}
            </span>
            <div className="min-w-0 flex-1">
              <p className="font-medium text-slate-900">{selectedPatient ? selectedPatient.name : "A random demo patient"}</p>
              <p className="truncate text-sm text-slate-500">
                {selectedPatient ? selectedPatient.scenario ?? selectedPatient.plan : "We'll pick one for you"}
              </p>
            </div>
            <span className="inline-flex items-center gap-1 text-sm font-medium text-brand-700">
              {choosing ? "Done" : "Change"} <ChevronDown className={`h-4 w-4 transition ${choosing ? "rotate-180" : ""}`} />
            </span>
          </button>
          {choosing && (
            <div className="grid gap-2 border-t border-slate-100 p-4 sm:grid-cols-2">
              <PatientOption selected={patientId === null} onClick={() => onPatient(null)} title="Random" subtitle="We'll pick one for you" />
              {patients.map((patient) => (
                <PatientOption key={patient.patient_id} selected={patientId === patient.patient_id}
                               onClick={() => onPatient(patient.patient_id)} title={patient.name}
                               subtitle={patient.scenario ?? (patient.plan ? `${patient.payer} · ${patient.plan}` : "No insurance on file")} />
              ))}
            </div>
          )}
        </div>
      </section>

      <div className="mt-14 flex flex-col items-center gap-3">
        <button onClick={start} disabled={!source || !!loadError || samples === null}
                className="inline-flex items-center gap-2 rounded-xl bg-brand-600 px-8 py-4 text-lg font-medium text-white shadow-lg shadow-brand-600/20 transition hover:bg-brand-700 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:shadow-none">
          {samples === null && !loadError ? <LoaderCircle className="h-5 w-5 animate-spin" /> : null}
          Start <ArrowRight className="h-5 w-5" />
        </button>
        {!source && <p className="text-sm text-slate-500">Choose a recording to start.</p>}
      </div>
    </div>
  );
}

function PatientOption({ selected, onClick, title, subtitle }: { selected: boolean; onClick: () => void; title: string; subtitle: string }) {
  return (
    <button type="button" onClick={onClick}
            className={`flex w-full items-start gap-3 rounded-xl border px-4 py-3 text-left transition ${selected ? "border-brand-500 bg-brand-50/40" : "border-slate-100 hover:border-slate-300"}`}>
      <span className={`mt-1 flex h-4 w-4 shrink-0 items-center justify-center rounded-full border ${selected ? "border-brand-600 bg-brand-600" : "border-slate-300"}`}>
        {selected && <span className="h-1.5 w-1.5 rounded-full bg-white" />}
      </span>
      <div className="min-w-0">
        <p className="text-sm font-medium text-slate-900">{title}</p>
        <p className="text-sm text-slate-500">{subtitle}</p>
      </div>
    </button>
  );
}
