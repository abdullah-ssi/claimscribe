"use client";

import { Check, Hand, LoaderCircle, Minus } from "lucide-react";
import { elapsed, useNow } from "@/lib/format";
import { choiceLabel, RAIL, type RailItem } from "@/lib/pipeline";
import type { Decision } from "@/lib/types";
import type { RailState, RunView } from "@/lib/useRun";
import { DECIDER } from "./DecisionChip";
import { DEFAULT_ICON, RAIL_ICONS } from "./icons";

const ANSWER_POINT: Record<string, string> = { code_review_answer: "code_review", test_confirmation_answer: "claim_review" };

function statusText(item: RailItem, rail: RailState, now: number): string {
  const duration = rail.startedAt ? elapsed((rail.endedAt ?? now) - rail.startedAt) : "";
  switch (rail.status) {
    case "working": return item.kind === "agent" ? `Working… ${duration}` : "Deciding…";
    case "review": return "Waiting for you";
    case "skipped": return "Not needed";
    case "done": return item.kind === "agent" ? `Done in ${duration}` : "Decided";
    default: return item.subtitle;
  }
}

export function AgentRail({ view }: { view: RunView }) {
  const now = useNow(view.phase === "running", 500);
  const lastDecision: Record<string, Decision> = {};
  for (const item of view.feed) {
    if (item.type === "decision") lastDecision[ANSWER_POINT[item.decision.point] ?? item.decision.point] = item.decision;
  }

  return (
    <nav className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
      <p className="px-1 text-xs font-semibold uppercase tracking-wider text-slate-400">Progress</p>
      <div className="mb-4 mt-2 flex gap-4 px-1 text-[11px] text-slate-500">
        <span className="flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-full bg-brand-500" />AI agent</span>
        <span className="flex items-center gap-1.5"><span className="h-2 w-2 rotate-45 bg-violet-500" />Decision</span>
      </div>
      <ol className="relative">
        <span className="absolute bottom-5 left-[19px] top-5 w-px bg-slate-200" />
        {RAIL.map((item) => {
          const rail = view.rail[item.id];
          const decision = lastDecision[item.id];
          return item.kind === "agent"
            ? <AgentRow key={item.id} item={item} rail={rail} text={statusText(item, rail, now)} />
            : <CheckpointRow key={item.id} item={item} rail={rail} decision={decision} text={statusText(item, rail, now)} />;
        })}
      </ol>
    </nav>
  );
}

function AgentRow({ item, rail, text }: { item: RailItem; rail: RailState; text: string }) {
  const Icon = RAIL_ICONS[item.id] ?? DEFAULT_ICON;
  const circle = {
    waiting: "bg-slate-50 text-slate-400 ring-1 ring-slate-200",
    working: "bg-brand-600 text-white animate-ring",
    done: "bg-brand-50 text-brand-700 ring-1 ring-brand-200",
    review: "bg-amber-50 text-amber-700 ring-1 ring-amber-300",
    skipped: "bg-white text-slate-300 border border-dashed border-slate-300",
  }[rail.status];
  return (
    <li className={`relative flex items-center gap-3 py-2.5 ${rail.status === "skipped" ? "opacity-60" : ""}`}>
      <span className={`relative z-10 flex h-10 w-10 shrink-0 items-center justify-center rounded-full transition ${circle}`}>
        {rail.status === "working" ? <LoaderCircle className="h-5 w-5 animate-spin" /> : <Icon className="h-[18px] w-[18px]" />}
        {rail.status === "done" && (
          <span className="absolute -bottom-0.5 -right-0.5 flex h-4 w-4 items-center justify-center rounded-full bg-emerald-500 text-white ring-2 ring-white">
            <Check className="h-2.5 w-2.5" strokeWidth={3} />
          </span>
        )}
      </span>
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-1.5">
          <p className={`truncate text-sm font-medium ${rail.status === "waiting" || rail.status === "skipped" ? "text-slate-500" : "text-slate-900"}`}>{item.title}</p>
          {rail.runs > 1 && <span className="rounded bg-sky-100 px-1 text-[10px] font-semibold text-sky-700">×{rail.runs}</span>}
        </div>
        <p className={`truncate text-xs ${rail.status === "working" ? "text-brand-700" : "text-slate-500"}`}>{text}</p>
      </div>
    </li>
  );
}

function CheckpointRow({ item, rail, decision, text }: { item: RailItem; rail: RailState; decision?: Decision; text: string }) {
  const diamond = {
    waiting: "bg-white ring-1 ring-slate-300",
    working: "bg-violet-500 animate-pulse",
    done: "bg-violet-500",
    review: "bg-amber-500 animate-pulse",
    skipped: "bg-white ring-1 ring-slate-200",
  }[rail.status];
  const decider = decision ? DECIDER[decision.decided_by] : null;
  return (
    <li className={`relative flex items-start gap-3 py-2 ${rail.status === "skipped" ? "opacity-50" : ""}`}>
      <span className="relative z-10 flex h-6 w-10 shrink-0 items-center justify-center">
        <span className={`flex h-3 w-3 rotate-45 items-center justify-center ${diamond}`} />
        {rail.status === "review" && <Hand className="absolute -right-0.5 h-3.5 w-3.5 text-amber-600" />}
      </span>
      <div className="min-w-0 flex-1 pt-0.5">
        <p className="truncate text-xs font-medium text-slate-600">{item.title}</p>
        {decision && rail.status !== "review" ? (
          <p className="mt-0.5 flex items-center gap-1 text-[11px] text-slate-500">
            <span className={`h-1.5 w-1.5 rounded-full ${decider?.dot}`} />
            {choiceLabel(decision.point, decision.choice)} · {decider?.label}
          </p>
        ) : (
          <p className={`text-[11px] ${rail.status === "review" ? "font-medium text-amber-700" : "text-slate-400"}`}>
            {rail.status === "skipped" ? <span className="inline-flex items-center gap-1"><Minus className="h-3 w-3" />{text}</span> : text}
          </p>
        )}
      </div>
    </li>
  );
}
