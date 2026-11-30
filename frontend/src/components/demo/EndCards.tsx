"use client";

import { motion } from "framer-motion";
import { CircleCheck, CircleExclamationPoint, CircleStop, RotateCcw } from "lucide-react";
import { clock, money } from "@/lib/format";
import { choiceLabel, DECISION_TITLES, humanize, RAIL } from "@/lib/pipeline";
import type { RunView } from "@/lib/useRun";
import { MoreDetails, Stat } from "../ui";
import { DownloadPdfButton } from "../cards/ClaimCard";
import { DECIDER } from "./DecisionChip";

export function SummaryCard({ view, totalSeconds, onReset }: { view: RunView; totalSeconds: number; onReset: () => void }) {
  const stopped = view.phase === "stopped";
  const decisions = view.state?.decisions ?? [];
  const claim = view.outputs.claim;
  const agentsRun = RAIL.filter((item) => item.kind === "agent" && view.rail[item.id].status === "done").length;
  const toolCalls = Object.values(view.rail).reduce((sum, rail) => sum + rail.tools, 0);
  const byDecider = (who: string) => decisions.filter((d) => d.decided_by === who).length;

  return (
    <motion.section initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }}
                    className={`overflow-hidden rounded-2xl border bg-white shadow-sm ${stopped ? "border-slate-300" : "border-emerald-200"}`}>
      <div className={`flex items-center gap-3 px-6 py-5 ${stopped ? "bg-slate-50" : "bg-gradient-to-r from-emerald-50 to-brand-50"}`}>
        {stopped ? <CircleStop className="h-8 w-8 text-slate-500" /> : <CircleCheck className="h-8 w-8 text-emerald-600" />}
        <div>
          <h3 className="text-lg font-semibold text-slate-900">{stopped ? "Stopped" : "All done"}</h3>
          <p className="text-sm text-slate-600">
            {stopped ? view.state?.stop_reason ?? "The run was stopped." : "Here's a short summary of what happened."}
          </p>
        </div>
      </div>

      <div className="space-y-8 px-6 py-7">
        {view.outputs.summary && <p className="leading-relaxed text-slate-700">{view.outputs.summary}</p>}

        <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
          <Stat label="Total time" value={clock(totalSeconds)} hint={view.resumes ? `including your ${view.resumes} review${view.resumes > 1 ? "s" : ""}` : undefined} />
          <Stat label="AI agents used" value={agentsRun} hint={`${toolCalls} lookups and checks`} />
          <Stat label="Decisions made" value={decisions.length}
                hint={`${byDecider("orchestrator")} by AI · ${byDecider("rule")} automatic · ${byDecider("person")} by you`} />
          {claim
            ? <Stat label="Patient pays" tone="brand" value={money(claim.clinic_totals.patient_owes_total ?? claim.patient_bill.total)}
                    hint={claim.remittance ? `Insurer paid ${money(claim.remittance.totals.paid)}` : humanize(claim.decision)} />
            : <Stat label="Claim" value="Not reached" />}
        </div>

        {decisions.length > 0 && (
          <MoreDetails label={`all ${decisions.length} decisions, in order`}>
            <ol className="divide-y divide-slate-100 rounded-xl border border-slate-100">
              {decisions.map((decision, index) => {
                const decider = DECIDER[decision.decided_by] ?? DECIDER.rule;
                return (
                  <li key={index} className="flex items-start gap-3 px-4 py-2.5 text-sm">
                    <span className="mt-0.5 w-5 shrink-0 text-right font-mono text-xs text-slate-400">{index + 1}</span>
                    <span className={`mt-1.5 h-2 w-2 shrink-0 rotate-45 ${decider.dot}`} />
                    <div className="min-w-0 flex-1">
                      <span className="font-medium text-slate-800">{DECISION_TITLES[decision.point] ?? humanize(decision.point)}</span>
                      <span className="text-slate-400"> → </span>
                      <span className="font-medium text-slate-900">{choiceLabel(decision.point, decision.choice)}</span>
                      <span className="text-slate-400"> · {decider.label}</span>
                      <p className="text-slate-500">{decision.reason}</p>
                    </div>
                  </li>
                );
              })}
            </ol>
          </MoreDetails>
        )}

        <div className="flex flex-wrap gap-3">
          {claim?.cms1500 && <DownloadPdfButton claim={claim} />}
          <button onClick={onReset} className="inline-flex items-center gap-2 rounded-xl bg-slate-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-slate-800">
            <RotateCcw className="h-4 w-4" /> Run another visit
          </button>
        </div>
      </div>
    </motion.section>
  );
}

export function ErrorCard({ message, onRetry, onReset }: { message: string | null; onRetry: () => void; onReset: () => void }) {
  return (
    <motion.section initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0 }}
                    className="rounded-2xl border border-rose-200 bg-rose-50 px-6 py-5">
      <div className="flex items-start gap-3">
        <CircleExclamationPoint className="mt-0.5 h-6 w-6 shrink-0 text-rose-600" />
        <div className="min-w-0 flex-1">
          <h3 className="font-semibold text-rose-900">The run hit an error</h3>
          <p className="mt-1 break-words text-sm text-rose-800">{message ?? "Something went wrong."}</p>
          <div className="mt-4 flex flex-wrap gap-3">
            <button onClick={onRetry} className="inline-flex items-center gap-2 rounded-xl bg-rose-600 px-4 py-2 text-sm font-medium text-white hover:bg-rose-700">
              <RotateCcw className="h-4 w-4" /> Try again
            </button>
            <button onClick={onReset} className="rounded-xl border border-rose-200 bg-white px-4 py-2 text-sm font-medium text-rose-800 hover:bg-rose-100">
              Choose another recording
            </button>
          </div>
        </div>
      </div>
    </motion.section>
  );
}
