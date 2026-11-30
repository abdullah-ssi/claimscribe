"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowDown, AudioLines, Info, RotateCcw } from "lucide-react";
import type { RunSource } from "@/lib/api";
import { clock, useNow } from "@/lib/format";
import type { Patient, RunState } from "@/lib/types";
import type { RunView as View } from "@/lib/useRun";
import { AgentRail } from "./AgentRail";
import { ErrorCard, SummaryCard } from "./EndCards";
import { NowWorking } from "./NowWorking";
import { ResultFeed } from "./ResultFeed";
import { ReviewPanel } from "./ReviewPanel";

const PHASE_PILL: Record<View["phase"], { label: string; className: string; dot: string }> = {
  idle: { label: "Ready", className: "bg-slate-100 text-slate-700", dot: "bg-slate-400" },
  running: { label: "Working", className: "bg-brand-50 text-brand-700", dot: "bg-brand-500 animate-pulse" },
  paused: { label: "Waiting for you", className: "bg-amber-50 text-amber-800", dot: "bg-amber-500 animate-pulse" },
  completed: { label: "Finished", className: "bg-emerald-50 text-emerald-700", dot: "bg-emerald-500" },
  stopped: { label: "Stopped", className: "bg-slate-100 text-slate-700", dot: "bg-slate-500" },
  error: { label: "Something went wrong", className: "bg-rose-50 text-rose-700", dot: "bg-rose-500" },
};

export function RunView({ view, audioUrl, source, patient, onResume, onRetry, onReset }: {
  view: View;
  audioUrl: string | null;
  source: RunSource | null;
  patient: Patient | null;
  onResume: (state: RunState, answer: Record<string, unknown>) => void;
  onRetry: () => void;
  onReset: () => void;
}) {
  const live = view.phase === "running" || view.phase === "paused";
  const now = useNow(live, 1000);
  const [follow, setFollow] = useState(true);
  const end = useRef<HTMLDivElement | null>(null);
  const pill = PHASE_PILL[view.phase];
  const total = view.startedAt ? ((view.finishedAt ?? now) - view.startedAt) / 1000 : 0;
  const patientName = view.outputs.insurance?.patient.name ?? patient?.name ?? null;
  const recording = source?.kind === "upload" ? source.file.name : source?.name ?? "";

  useEffect(() => {
    const stopFollowing = (event: WheelEvent) => { if (event.deltaY < 0) setFollow(false); };
    window.addEventListener("wheel", stopFollowing, { passive: true });
    return () => window.removeEventListener("wheel", stopFollowing);
  }, []);

  useEffect(() => {
    if (follow) end.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [follow, view.feed.length, view.active?.step, view.phase]);

  return (
    <div className="mx-auto w-full max-w-7xl px-6 py-10">
      <div className="mb-10 rounded-2xl border border-slate-200 bg-white px-6 py-6 shadow-sm">
        <div className="flex flex-col gap-5 sm:flex-row sm:items-start">
          <div className="min-w-0 flex-1">
            <div className="flex items-center gap-3">
              <span className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-sm font-medium ${pill.className}`}>
                <span className={`h-2 w-2 rounded-full ${pill.dot}`} /> {pill.label}
              </span>
              <span className="font-mono text-sm tabular-nums text-slate-500">{clock(total)}</span>
            </div>
            <h1 className="mt-3 text-2xl font-semibold tracking-tight text-slate-900">
              {patientName ? `${patientName}'s visit` : "Visit in progress"}
            </h1>
            <p className="mt-1 flex items-center gap-1.5 text-sm text-slate-500">
              <AudioLines className="h-4 w-4" /> {recording}
              {patient?.plan && <span className="text-slate-400">· {patient.payer} {patient.plan}</span>}
            </p>
          </div>
          <button onClick={onReset} className="inline-flex shrink-0 items-center gap-2 rounded-xl border border-slate-200 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50">
            <RotateCcw className="h-4 w-4" /> {live ? "Cancel and start over" : "Start over"}
          </button>
        </div>
        <p className="mt-5 flex items-start gap-2 rounded-xl bg-slate-50 px-4 py-3 text-sm text-slate-600">
          <Info className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
          The recording is a real visit, but the patient and insurance are simulated for this demo, so names spoken in the
          audio won&apos;t match {patientName ?? "the patient shown here"}.
        </p>
      </div>

      <div className="grid gap-10 lg:grid-cols-[260px_1fr]">
        <aside className="lg:sticky lg:top-24 lg:self-start">
          <AgentRail view={view} />
        </aside>
        <div className="min-w-0 space-y-6">
          <ResultFeed view={view} audioUrl={audioUrl} patientName={patientName} />
          {view.phase === "running" && <NowWorking view={view} />}
          {view.phase === "paused" && view.pause && view.state && (
            <ReviewPanel pause={view.pause} state={view.state} onAnswer={(answer) => { setFollow(true); onResume(view.state!, answer); }} />
          )}
          {(view.phase === "completed" || view.phase === "stopped") && (
            <SummaryCard view={view} totalSeconds={total} onReset={onReset} />
          )}
          {view.phase === "error" && <ErrorCard message={view.error} onRetry={onRetry} onReset={onReset} />}
          <div ref={end} className="h-4" />
        </div>
      </div>

      {!follow && live && (
        <button onClick={() => setFollow(true)}
                className="fixed bottom-6 right-6 z-30 inline-flex items-center gap-2 rounded-full bg-slate-900 px-4 py-2.5 text-sm font-medium text-white shadow-lg hover:bg-slate-800">
          <ArrowDown className="h-4 w-4" /> Follow live
        </button>
      )}
    </div>
  );
}
