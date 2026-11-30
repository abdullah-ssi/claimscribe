"use client";

import { useState } from "react";
import { motion } from "framer-motion";
import { ArrowRight, Brain, Check, CircleStop, Hand, Info, X } from "lucide-react";
import { money } from "@/lib/format";
import { humanize } from "@/lib/pipeline";
import type { Pause, ReviewFlag, RunState } from "@/lib/types";
import { CodePill } from "../ui";

type Answer = Record<string, unknown>;

export function ReviewPanel({ pause, state, onAnswer }: { pause: Pause; state: RunState; onAnswer: (answer: Answer) => void }) {
  const point = pause.kind === "code_review" ? "code_review" : "claim_review";
  const why = [...state.decisions].reverse().find((d) => d.point === point);

  return (
    <motion.section initial={{ opacity: 0, y: 16, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }}
                    className="overflow-hidden rounded-2xl border-2 border-amber-300 bg-white shadow-lg shadow-amber-500/10">
      <div className="flex items-start gap-4 bg-gradient-to-r from-amber-50 to-orange-50 px-6 py-5">
        <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-amber-500 text-white">
          <Hand className="h-5 w-5" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-xs font-semibold uppercase tracking-wider text-amber-700">
            {pause.kind === "code_review" ? "Your turn: check the billing codes" : "Your turn: confirm what was done"}
          </p>
          <h3 className="mt-1.5 text-lg font-semibold text-slate-900">
            {pause.kind === "code_review"
              ? "The coding agent wasn't fully sure about some codes. Keep or remove each one, then continue."
              : "Were these services actually done during the visit? Anything not done is taken off the bill."}
          </h3>
          <p className="mt-1.5 text-sm text-slate-600">Everything is paused until you answer.</p>
        </div>
      </div>
      {why && (
        <div className="flex items-start gap-3 border-b border-amber-100 bg-amber-50/40 px-6 py-4 text-sm text-slate-600">
          <Brain className="mt-0.5 h-4 w-4 shrink-0 text-violet-500" />
          <p><span className="font-medium text-slate-800">Why the orchestrator paused: </span>{why.reason}</p>
        </div>
      )}
      <div className="px-6 py-6">
        {pause.kind === "code_review"
          ? <CodeReview flags={pause.items as unknown as ReviewFlag[]} state={state} onAnswer={onAnswer} />
          : <TestConfirmation items={pause.items as unknown as Service[]} state={state} onAnswer={onAnswer} />}
      </div>
    </motion.section>
  );
}

type ReviewCode = { code: string; description: string; kind: "Diagnosis" | "Service"; issues: string[] };

function KeepToggle({ removed, onChange }: { removed: boolean; onChange: (removed: boolean) => void }) {
  return (
    <div className="inline-flex shrink-0 rounded-xl bg-slate-100 p-1">
      <button onClick={() => onChange(false)}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${!removed ? "bg-emerald-600 text-white shadow-sm" : "text-slate-600 hover:text-slate-900"}`}>
        <Check className="h-3.5 w-3.5" /> Keep
      </button>
      <button onClick={() => onChange(true)}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${removed ? "bg-rose-600 text-white shadow-sm" : "text-slate-600 hover:text-slate-900"}`}>
        <X className="h-3.5 w-3.5" /> Remove
      </button>
    </div>
  );
}

function CodeRow({ item, removed, onChange }: { item: ReviewCode; removed: boolean; onChange: (removed: boolean) => void }) {
  return (
    <li className={`flex flex-col gap-3 rounded-xl border px-4 py-3 transition sm:flex-row sm:items-start ${removed ? "border-rose-200 bg-rose-50/40" : item.issues.length ? "border-amber-200 bg-amber-50/30" : "border-slate-200"}`}>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2">
          <CodePill code={item.code} tone={item.kind === "Diagnosis" ? "brand" : "sky"} />
          <span className="text-xs font-medium text-slate-400">{item.kind}</span>
        </div>
        <p className={`mt-1.5 text-sm font-medium ${removed ? "text-slate-400 line-through" : "text-slate-800"}`}>{item.description}</p>
        {item.issues.map((issue, index) => (
          <p key={index} className="mt-1.5 text-sm leading-relaxed text-slate-600"><span className="font-medium text-amber-700">Flag: </span>{issue}</p>
        ))}
      </div>
      <KeepToggle removed={removed} onChange={onChange} />
    </li>
  );
}

function CodeReview({ flags, state, onAnswer }: { flags: ReviewFlag[]; state: RunState; onAnswer: (answer: Answer) => void }) {
  const [note, setNote] = useState("");
  const [removed, setRemoved] = useState<Record<string, boolean>>({});
  const [showOthers, setShowOthers] = useState(false);

  const issuesFor = (code: string) => flags.filter((f) => f.code && f.code.toUpperCase() === code.toUpperCase()).map((f) => f.issue);
  const all: ReviewCode[] = [
    ...(state.codes?.icd10_codes ?? []).map((c) => ({ code: c.code, description: c.description, kind: "Diagnosis" as const, issues: issuesFor(c.code) })),
    ...(state.codes?.cpt_codes ?? []).map((c) => ({ code: c.code, description: c.description, kind: "Service" as const, issues: issuesFor(c.code) })),
  ];
  const known = new Set(all.map((c) => c.code.toUpperCase()));
  const flagged = all.filter((c) => c.issues.length);
  const others = all.filter((c) => !c.issues.length);
  const generalNotes = flags.filter((f) => !f.code || !known.has(f.code.toUpperCase()));

  const rejected = all.filter((c) => removed[c.code]).map((c) => c.code);
  const noDiagnosis = all.filter((c) => c.kind === "Diagnosis").every((c) => removed[c.code]);
  const noService = all.filter((c) => c.kind === "Service").every((c) => removed[c.code]);
  const set = (code: string) => (value: boolean) => setRemoved({ ...removed, [code]: value });

  const consequence = noDiagnosis || noService
    ? `This removes every ${noDiagnosis ? "diagnosis" : "service"} code, so there is nothing to bill and the run will stop.`
    : rejected.length
      ? `${rejected.join(", ")} will be removed. The run continues to insurance with the other codes.`
      : "All codes are kept. The run continues to insurance.";

  return (
    <div className="space-y-6">
      {flagged.length > 0 && (
        <div>
          <p className="mb-3 text-sm font-medium text-slate-800">Codes the coding agent flagged ({flagged.length})</p>
          <ul className="space-y-3">
            {flagged.map((item) => <CodeRow key={item.code} item={item} removed={!!removed[item.code]} onChange={set(item.code)} />)}
          </ul>
        </div>
      )}

      {others.length > 0 && (
        <div>
          <button onClick={() => setShowOthers(!showOthers)} className="text-sm font-medium text-brand-700 hover:underline">
            {showOthers ? "Hide" : "Show"} the other {others.length} code{others.length === 1 ? "" : "s"}
          </button>
          {showOthers && (
            <ul className="mt-3 space-y-3">
              {others.map((item) => <CodeRow key={item.code} item={item} removed={!!removed[item.code]} onChange={set(item.code)} />)}
            </ul>
          )}
        </div>
      )}

      {generalNotes.length > 0 && (
        <details className="rounded-xl border border-slate-100 px-4 py-3 text-sm">
          <summary className="cursor-pointer font-medium text-slate-600">
            {generalNotes.length} general note{generalNotes.length === 1 ? "" : "s"} from the coding agent
          </summary>
          <ul className="mt-3 space-y-2">
            {generalNotes.map((flag, index) => (
              <li key={index} className="flex gap-3 text-slate-600"><CodePill code={flag.code} tone="amber" /><span>{flag.issue}</span></li>
            ))}
          </ul>
        </details>
      )}

      <div className={`flex items-start gap-2 rounded-xl px-4 py-3 text-sm ${noDiagnosis || noService ? "bg-rose-50 text-rose-800" : "bg-sky-50 text-sky-800"}`}>
        <Info className="mt-0.5 h-4 w-4 shrink-0" /> {consequence}
      </div>

      <label className="block">
        <span className="text-sm font-medium text-slate-800">Note for the record <span className="font-normal text-slate-400">(optional)</span></span>
        <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} placeholder="e.g. Reviewed with Dr. Lee"
                  className="mt-1.5 w-full resize-none rounded-xl border border-slate-200 px-3 py-2 text-sm outline-none focus:border-brand-500 focus:ring-2 focus:ring-brand-500/20" />
      </label>
      <div className="flex flex-col-reverse gap-3 sm:flex-row sm:justify-end">
        <button onClick={() => onAnswer({ approve: false, note })}
                className="inline-flex items-center justify-center gap-2 rounded-xl border border-rose-200 px-4 py-2.5 text-sm font-medium text-rose-700 hover:bg-rose-50">
          <CircleStop className="h-4 w-4" /> Stop the run
        </button>
        <button onClick={() => onAnswer({ approve: true, rejected, note })}
                className="inline-flex items-center justify-center gap-2 rounded-xl bg-brand-600 px-5 py-2.5 text-sm font-medium text-white shadow-sm hover:bg-brand-700">
          <Check className="h-4 w-4" /> {rejected.length ? `Remove ${rejected.length} and continue` : "Keep all and continue"} <ArrowRight className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
}

type Service = { cpt_code: string; description: string | null; status: string | null };
type Choice = "performed" | "not_performed";

function TestConfirmation({ items, state, onAnswer }: { items: Service[]; state: RunState; onAnswer: (answer: Answer) => void }) {
  const [choices, setChoices] = useState<Record<string, Choice>>({});
  const estimate = Object.fromEntries((state.insurance?.services ?? []).map((s) => [s.cpt_code, s]));
  const performed = items.filter((item) => choices[item.cpt_code] === "performed").map((item) => item.cpt_code);
  const notPerformed = items.filter((item) => choices[item.cpt_code] === "not_performed").map((item) => item.cpt_code);
  const complete = performed.length + notPerformed.length === items.length;
  const selfPay = state.claim?.decision === "self_pay";

  const consequence = !complete
    ? `Answer for each service (${items.length - performed.length - notPerformed.length} left).`
    : notPerformed.length
      ? `${notPerformed.join(", ")} will be taken off the bill. Insurance is checked again, then the claim is rebuilt.`
      : selfPay
        ? `${performed.join(", ")} will be marked as done and the patient's bill rebuilt.`
        : `${performed.join(", ")} will be marked as done and the claim sent to the insurer.`;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <p className="text-sm font-medium text-slate-800">The note says {items.length === 1 ? "this was" : "these were"} only ordered, not done</p>
        <button onClick={() => setChoices(Object.fromEntries(items.map((item) => [item.cpt_code, "performed"])))}
                className="text-xs font-medium text-brand-700 hover:underline">Mark all performed</button>
      </div>
      <ul className="space-y-3">
        {items.map((item) => {
          const choice = choices[item.cpt_code];
          const cost = estimate[item.cpt_code];
          return (
            <li key={item.cpt_code}
                className={`flex flex-col gap-3 rounded-xl border px-4 py-3 transition sm:flex-row sm:items-center ${choice === "not_performed" ? "border-rose-200 bg-rose-50/40" : choice === "performed" ? "border-emerald-200 bg-emerald-50/40" : "border-slate-200"}`}>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <CodePill code={item.cpt_code} />
                  <span className={`text-sm font-medium ${choice === "not_performed" ? "text-slate-400 line-through" : "text-slate-800"}`}>{item.description}</span>
                </div>
                <p className="mt-1 text-xs text-slate-500">
                  Documented as <span className="font-medium text-amber-700">{humanize(item.status) || "unknown"}</span>
                  {cost && <> · charge {money(cost.charge)} · patient would pay {money(cost.patient_pays)}</>}
                </p>
              </div>
              <div className="inline-flex shrink-0 rounded-xl bg-slate-100 p-1">
                <button onClick={() => setChoices({ ...choices, [item.cpt_code]: "performed" })}
                        className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${choice === "performed" ? "bg-emerald-600 text-white shadow-sm" : "text-slate-600 hover:text-slate-900"}`}>
                  <Check className="h-3.5 w-3.5" /> Performed
                </button>
                <button onClick={() => setChoices({ ...choices, [item.cpt_code]: "not_performed" })}
                        className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${choice === "not_performed" ? "bg-rose-600 text-white shadow-sm" : "text-slate-600 hover:text-slate-900"}`}>
                  <X className="h-3.5 w-3.5" /> Not performed
                </button>
              </div>
            </li>
          );
        })}
      </ul>
      <div className={`flex items-start gap-2 rounded-xl px-4 py-3 text-sm ${complete ? "bg-sky-50 text-sky-800" : "bg-slate-50 text-slate-500"}`}>
        <Info className="mt-0.5 h-4 w-4 shrink-0" /> {consequence}
      </div>
      <div className="flex justify-end">
        <button disabled={!complete} onClick={() => onAnswer({ performed, not_performed: notPerformed })}
                className="inline-flex items-center gap-2 rounded-xl bg-brand-600 px-5 py-2.5 text-sm font-medium text-white shadow-sm hover:bg-brand-700 disabled:cursor-not-allowed disabled:bg-slate-300">
          Confirm and continue <ArrowRight className="h-4 w-4" />
        </button>
      </div>
    </div>
  );
}
