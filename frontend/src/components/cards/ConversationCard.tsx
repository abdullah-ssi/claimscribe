"use client";

import { useState, type ReactNode } from "react";
import { Users } from "lucide-react";
import { WHY } from "@/lib/pipeline";
import type { Conversation } from "@/lib/types";
import { ResultCard } from "../ui";

const PREVIEW_TURNS = 6;

export function ConversationCard({ conversation, meta, updated }: { conversation: Conversation; meta?: ReactNode; updated?: boolean }) {
  const [showAll, setShowAll] = useState(false);
  const turns = conversation.conversation;
  const shown = showAll ? turns : turns.slice(0, PREVIEW_TURNS);
  const doctorTurns = turns.filter((turn) => turn.speaker === "DOCTOR").length;

  return (
    <ResultCard icon={Users} title="Who said what" agent="Speaker agent" why={WHY.conversation} meta={meta} updated={updated}>
      <div className="mb-5 flex flex-wrap gap-2 text-sm">
        <span className="inline-flex items-center gap-2 rounded-full bg-brand-50 px-3 py-1 text-brand-800">
          <span className="h-2 w-2 rounded-full bg-brand-600" /> Doctor · {doctorTurns} lines
        </span>
        <span className="inline-flex items-center gap-2 rounded-full bg-slate-100 px-3 py-1 text-slate-700">
          <span className="h-2 w-2 rounded-full bg-slate-400" /> Patient · {turns.length - doctorTurns} lines
        </span>
      </div>
      <div className="space-y-4">
        {shown.map((turn, index) => {
          const doctor = turn.speaker === "DOCTOR";
          return (
            <div key={index} className={`flex flex-col ${doctor ? "items-start" : "items-end"}`}>
              <span className={`mb-1 px-1 text-xs font-medium ${doctor ? "text-brand-700" : "text-slate-500"}`}>{doctor ? "Doctor" : "Patient"}</span>
              <p className={`max-w-[85%] rounded-2xl px-4 py-2.5 text-sm leading-relaxed ${doctor ? "rounded-tl-sm bg-brand-50 text-slate-800" : "rounded-tr-sm bg-slate-100 text-slate-800"}`}>
                {turn.text}
              </p>
            </div>
          );
        })}
      </div>
      {turns.length > PREVIEW_TURNS && (
        <button onClick={() => setShowAll(!showAll)} className="mt-5 w-full rounded-xl border border-slate-200 py-2.5 text-sm font-medium text-slate-600 hover:bg-slate-50">
          {showAll ? "Show less" : `Show the whole conversation (${turns.length} lines)`}
        </button>
      )}
    </ResultCard>
  );
}
