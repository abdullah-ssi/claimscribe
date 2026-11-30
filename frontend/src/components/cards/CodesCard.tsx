"use client";

import type { ReactNode } from "react";
import { BadgeCheck, CircleX, Tags } from "lucide-react";
import { humanize, WHY } from "@/lib/pipeline";
import type { Codes } from "@/lib/types";
import { Badge, CodePill, MoreDetails, ResultCard, SectionLabel } from "../ui";

function RemovedRow({ code, description, label }: { code: string; description?: string; label: string }) {
  return (
    <li className="rounded-xl border border-dashed border-rose-200 bg-rose-50/40 px-4 py-3 text-sm">
      <div className="flex items-center gap-2">
        <span className="font-mono text-xs font-semibold text-rose-400 line-through">{code}</span>
        <Badge tone="rose">{label}</Badge>
      </div>
      <p className="mt-1.5 text-slate-400 line-through">{description}</p>
    </li>
  );
}

export function CodesCard({ codes, meta, updated }: { codes: Codes; meta?: ReactNode; updated?: boolean }) {
  const flags = codes.needs_review ?? [];
  const rejected = codes.rejected_codes ?? [];
  const removed = codes.removed_after_confirmation ?? [];
  const staffRemoved = codes.rejected_by_staff ?? [];
  const details = [flags.length && `${flags.length} reviewer note${flags.length === 1 ? "" : "s"}`,
                   rejected.length && `${rejected.length} rejected code${rejected.length === 1 ? "" : "s"}`].filter(Boolean).join(" and ");

  return (
    <ResultCard icon={Tags} title="Billing codes" agent="Coding agent" why={WHY.codes} meta={meta} updated={updated}>
      <div className="grid gap-8 lg:grid-cols-2">
        <div>
          <SectionLabel>Diagnoses (ICD-10)</SectionLabel>
          <ul className="space-y-3">
            {codes.icd10_codes.map((code) => (
              <li key={code.code} title={code.rationale} className="rounded-xl border border-slate-100 px-4 py-3">
                <div className="flex items-center gap-2">
                  <CodePill code={code.code} tone="brand" />
                  {code.primary && <Badge tone="brand">Main reason</Badge>}
                </div>
                <p className="mt-1.5 text-sm text-slate-700">{code.description}</p>
              </li>
            ))}
            {staffRemoved.filter((code) => code.system !== "CPT").map((code) => (
              <RemovedRow key={code.code} code={code.code} description={code.description} label="Removed by you at code review" />
            ))}
          </ul>
        </div>
        <div>
          <SectionLabel>Services billed (CPT)</SectionLabel>
          <ul className="space-y-3">
            {codes.cpt_codes.map((code) => (
              <li key={code.code} title={code.rationale} className="rounded-xl border border-slate-100 px-4 py-3">
                <div className="flex flex-wrap items-center gap-2">
                  <CodePill code={code.code} tone="sky" />
                  <Badge tone={code.status === "performed" ? "emerald" : "amber"}>{humanize(code.status)}</Badge>
                  {code.confirmed_by_staff && <Badge tone="sky"><BadgeCheck className="h-3 w-3" /> Confirmed by you</Badge>}
                </div>
                <p className="mt-1.5 text-sm text-slate-700">{code.description}</p>
              </li>
            ))}
            {staffRemoved.filter((code) => code.system === "CPT").map((code) => (
              <RemovedRow key={code.code} code={code.code} description={code.description} label="Removed by you at code review" />
            ))}
            {removed.map((code) => (
              <RemovedRow key={code.code} code={code.code} description={code.description} label="Removed: not performed" />
            ))}
          </ul>
        </div>
      </div>

      {details && (
        <MoreDetails label={details}>
          {flags.length > 0 && (
            <div>
              <SectionLabel>Notes for a human reviewer</SectionLabel>
              <ul className="space-y-3">
                {flags.map((flag, index) => (
                  <li key={index} className="flex gap-3 text-sm leading-relaxed text-slate-700"><CodePill code={flag.code} tone="amber" /><span>{flag.issue}</span></li>
                ))}
              </ul>
            </div>
          )}
          {rejected.length > 0 && (
            <div>
              <SectionLabel>Codes considered and rejected</SectionLabel>
              <ul className="space-y-3">
                {rejected.map((code, index) => (
                  <li key={index} className="flex gap-2 text-sm text-slate-600">
                    <CircleX className="mt-0.5 h-4 w-4 shrink-0 text-slate-400" />
                    <span><span className="font-mono font-semibold text-slate-700">{code.code}</span> {code.reason}
                      {code.replaced_by && <> Replaced by <span className="font-mono font-semibold">{code.replaced_by}</span>.</>}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </MoreDetails>
      )}
    </ResultCard>
  );
}
