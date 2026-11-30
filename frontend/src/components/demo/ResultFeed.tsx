"use client";

import type { ReactNode } from "react";
import { Wrench } from "lucide-react";
import { elapsed } from "@/lib/format";
import type { CardKind, RunView } from "@/lib/useRun";
import { ClaimCard } from "../cards/ClaimCard";
import { CodesCard } from "../cards/CodesCard";
import { ConversationCard } from "../cards/ConversationCard";
import { InsuranceCard } from "../cards/InsuranceCard";
import { SoapCard } from "../cards/SoapCard";
import { TranscriptCard } from "../cards/TranscriptCard";
import { DecisionChip } from "./DecisionChip";

const CARD_RAIL: Record<CardKind, string> = {
  transcript: "transcribe", conversation: "label_speakers", soap: "soap", codes: "coding", insurance: "insurance", claim: "claim",
};

function Meta({ view, card }: { view: RunView; card: CardKind }) {
  const rail = view.rail[CARD_RAIL[card]];
  if (!rail?.startedAt || !rail.endedAt) return null;
  return (
    <>
      {rail.tools > 0 && <span className="inline-flex items-center gap-1"><Wrench className="h-3 w-3" />{rail.tools}</span>}
      <span className="rounded-md bg-slate-100 px-1.5 py-0.5 font-mono tabular-nums">{elapsed(rail.endedAt - rail.startedAt)}</span>
    </>
  );
}

export function ResultFeed({ view, audioUrl, patientName }: { view: RunView; audioUrl: string | null; patientName: string | null }) {
  const { outputs } = view;
  return (
    <div className="space-y-6">
      {view.feed.map((item) => {
        if (item.type === "decision") return <DecisionChip key={item.key} decision={item.decision} />;
        const meta = <Meta view={view} card={item.card} />;
        const props = { meta, updated: item.updated };
        let card: ReactNode = null;
        switch (item.card) {
          case "transcript":
            if (outputs.transcript) card = <TranscriptCard {...props} transcript={outputs.transcript} audioUrl={audioUrl} />;
            break;
          case "conversation":
            if (outputs.conversation) card = <ConversationCard {...props} conversation={outputs.conversation} />;
            break;
          case "soap":
            if (outputs.soap_note) card = <SoapCard {...props} soap={outputs.soap_note} patientName={patientName} />;
            break;
          case "codes":
            if (outputs.codes) card = <CodesCard {...props} codes={outputs.codes} />;
            break;
          case "insurance":
            if (outputs.insurance) card = <InsuranceCard {...props} insurance={outputs.insurance} />;
            break;
          case "claim":
            if (outputs.claim) card = <ClaimCard {...props} claim={outputs.claim} />;
            break;
        }
        return card && <div key={item.key}>{card}</div>;
      })}
    </div>
  );
}
