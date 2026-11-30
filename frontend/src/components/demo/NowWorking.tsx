"use client";

import { AnimatePresence, motion } from "framer-motion";
import { Brain, CircleCheck, CircleX, LoaderCircle, UserRound, Wrench } from "lucide-react";
import { elapsed, useNow } from "@/lib/format";
import { AGENT_NAMES, DECISION_TITLES, PERSON_STEP_TEXT, RAIL_BY_ID, toolLabel } from "@/lib/pipeline";
import type { RunView } from "@/lib/useRun";
import { RAIL_ICONS } from "./icons";

export function NowWorking({ view }: { view: RunView }) {
  const now = useNow(view.phase === "running");
  const active = view.active;

  if (!active) {
    return (
      <div className="flex items-center gap-3 rounded-2xl border border-dashed border-slate-300 bg-white/60 px-6 py-5 text-sm text-slate-500">
        <LoaderCircle className="h-4 w-4 animate-spin text-brand-600" /> The orchestrator is choosing what to do next…
      </div>
    );
  }

  const orchestrator = active.kind === "orchestrator";
  const person = active.kind === "person";
  const Icon = orchestrator ? Brain : person ? UserRound : RAIL_ICONS[active.rail] ?? Brain;
  const who = orchestrator ? "The AI orchestrator is deciding" : person ? "Applying your answer" : `${AGENT_NAMES[active.step] ?? active.label} is working`;
  const what = orchestrator
    ? DECISION_TITLES[active.step] ?? RAIL_BY_ID[active.rail]?.working
    : PERSON_STEP_TEXT[active.step] ?? RAIL_BY_ID[active.rail]?.working ?? active.label;
  const accent = orchestrator ? "violet" : "brand";
  const tools = view.ticker.filter((event) => event.step === active.step).slice(-5);
  const toolCount = view.rail[active.rail]?.tools ?? 0;

  return (
    <motion.div key={active.step + active.since} initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}
                className={`overflow-hidden rounded-2xl border bg-white shadow-sm ${accent === "violet" ? "border-violet-200" : "border-brand-200"}`}>
      <div className={`h-1 w-full animate-shimmer ${accent === "violet" ? "bg-gradient-to-r from-violet-100 via-violet-400 to-violet-100 bg-[length:200%_100%]" : "shimmer-bar"}`} />
      <div className="flex items-start gap-4 px-6 py-5">
        <span className={`relative flex h-11 w-11 shrink-0 items-center justify-center rounded-xl text-white ${accent === "violet" ? "bg-violet-600" : "bg-brand-600 animate-ring"}`}>
          <Icon className="h-5 w-5" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <p className="font-semibold text-slate-900">{who}</p>
            <span className="font-mono text-xs tabular-nums text-slate-500">{elapsed(now - active.since)}</span>
            {toolCount > 0 && (
              <span className="inline-flex items-center gap-1 text-xs text-slate-500"><Wrench className="h-3 w-3" />{toolCount} lookups</span>
            )}
          </div>
          <p className="mt-0.5 text-sm text-slate-600">{what}</p>

          {tools.length > 0 ? (
            <ul className="mt-3 space-y-1">
              <AnimatePresence initial={false}>
                {tools.map((event) => {
                  const { verb, detail } = toolLabel(event.tool, event.arguments);
                  return (
                    <motion.li key={event.id} layout initial={{ opacity: 0, x: -6 }} animate={{ opacity: 1, x: 0 }}
                               className="flex items-center gap-2 text-xs">
                      {event.ok ? <CircleCheck className="h-3.5 w-3.5 text-emerald-500" /> : <CircleX className="h-3.5 w-3.5 text-rose-500" />}
                      <span className="text-slate-700">{verb}</span>
                      {detail && <span className="rounded bg-slate-100 px-1.5 py-0.5 font-mono text-[11px] text-slate-600">{detail}</span>}
                      {!event.ok && <span className="text-rose-600">not found, trying again</span>}
                    </motion.li>
                  );
                })}
              </AnimatePresence>
            </ul>
          ) : (
            <p className="mt-3 flex items-center gap-2 text-xs text-slate-400">
              <span className="flex gap-1">
                {[0, 1, 2].map((i) => (
                  <span key={i} className="h-1.5 w-1.5 animate-bounce rounded-full bg-slate-300" style={{ animationDelay: `${i * 150}ms` }} />
                ))}
              </span>
              {orchestrator ? "Reasoning over the results so far" : "Thinking"}
            </p>
          )}
        </div>
      </div>
    </motion.div>
  );
}
