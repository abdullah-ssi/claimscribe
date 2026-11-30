"use client";

import { useState } from "react";
import { motion } from "framer-motion";
import { Brain, Scale, UserRound, type LucideIcon } from "lucide-react";
import { choiceLabel, DECISION_TITLES, humanize } from "@/lib/pipeline";
import type { DecidedBy, Decision } from "@/lib/types";

export const DECIDER: Record<DecidedBy, { label: string; heading: string; icon: LucideIcon; box: string; iconBox: string; text: string; dot: string }> = {
  orchestrator: { label: "AI orchestrator", heading: "The AI orchestrator decided", icon: Brain,
                  box: "border-violet-200 bg-violet-50/40", iconBox: "bg-violet-100 text-violet-700", text: "text-violet-700", dot: "bg-violet-500" },
  rule: { label: "Automatic rule", heading: "Decided automatically by a rule", icon: Scale,
          box: "border-slate-200 bg-slate-50/60", iconBox: "bg-slate-200 text-slate-600", text: "text-slate-500", dot: "bg-slate-500" },
  person: { label: "You", heading: "You decided", icon: UserRound,
            box: "border-sky-200 bg-sky-50/50", iconBox: "bg-sky-100 text-sky-700", text: "text-sky-700", dot: "bg-sky-500" },
};

export function DecisionChip({ decision }: { decision: Decision }) {
  const [expanded, setExpanded] = useState(false);
  const decider = DECIDER[decision.decided_by] ?? DECIDER.rule;
  const Icon = decider.icon;
  return (
    <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3 }}>
      <button onClick={() => setExpanded(!expanded)}
              className={`flex w-full items-start gap-4 rounded-2xl border border-dashed px-5 py-4 text-left transition hover:shadow-sm ${decider.box}`}>
        <span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full ${decider.iconBox}`}><Icon className="h-4 w-4" /></span>
        <div className="min-w-0 flex-1">
          <p className={`text-xs font-semibold uppercase tracking-wider ${decider.text}`}>{decider.heading}</p>
          <p className="mt-1 text-sm text-slate-800">
            <span className="font-medium">{DECISION_TITLES[decision.point] ?? humanize(decision.point)}</span>
            <span className="mx-2 text-slate-300">→</span>
            <span className="rounded-md bg-white px-2 py-0.5 font-semibold text-slate-900 ring-1 ring-slate-200">{choiceLabel(decision.point, decision.choice)}</span>
          </p>
          <p className={`mt-2 text-sm leading-relaxed text-slate-600 ${expanded ? "" : "line-clamp-1"}`}>{decision.reason}</p>
        </div>
      </button>
    </motion.div>
  );
}
