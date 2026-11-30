"use client";

import type { ReactNode } from "react";
import { CircleCheck, CircleExclamationPoint, CircleX, ShieldCheck } from "lucide-react";
import { money } from "@/lib/format";
import { humanize, WHY } from "@/lib/pipeline";
import type { BenefitBucket, Insurance } from "@/lib/types";
import { Badge, BulletList, CodePill, MoreDetails, ResultCard, SectionLabel, type Tone } from "../ui";

const ELIGIBILITY = {
  eligible: { label: "Eligible", tone: "emerald", icon: CircleCheck, box: "border-emerald-200 bg-emerald-50" },
  eligible_with_issues: { label: "Eligible, with issues", tone: "amber", icon: CircleExclamationPoint, box: "border-amber-200 bg-amber-50" },
  ineligible: { label: "Not eligible", tone: "rose", icon: CircleX, box: "border-rose-200 bg-rose-50" },
} as const;

const DECISION_TONE: Record<string, Tone> = {
  covered: "emerald", not_covered: "rose", bundled: "slate", medical_necessity_not_met: "rose", prior_auth_required: "amber",
  unknown_code: "rose",
};

function Progress({ label, used, total }: { label: string; used: number; total: number }) {
  const percent = total ? Math.min(100, (used / total) * 100) : 0;
  return (
    <div>
      <div className="mb-1 flex justify-between text-xs">
        <span className="font-medium text-slate-600">{label}</span>
        <span className="text-slate-500">{money(used)} of {money(total)}</span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-slate-100">
        <div className="h-full rounded-full bg-brand-500" style={{ width: `${percent}%` }} />
      </div>
    </div>
  );
}

function Benefits({ bucket }: { bucket: BenefitBucket }) {
  return (
    <div className="space-y-3">
      <Progress label="Deductible met" used={bucket.deductible_met} total={bucket.deductible} />
      <Progress label="Out-of-pocket met" used={bucket.out_of_pocket_met} total={bucket.out_of_pocket_max} />
      <p className="text-xs text-slate-500">
        {Math.round(bucket.coinsurance * 100)}% coinsurance{bucket.copay_primary_care ? ` · ${money(bucket.copay_primary_care)} primary care copay` : ""}
      </p>
    </div>
  );
}

export function InsuranceCard({ insurance, meta, updated }: { insurance: Insurance; meta?: ReactNode; updated?: boolean }) {
  const eligibility = ELIGIBILITY[insurance.eligibility.status] ?? ELIGIBILITY.eligible_with_issues;
  const EligibilityIcon = eligibility.icon;
  const totals = insurance.totals;
  const coverage = insurance.coverage;
  const inNetwork = insurance.benefits?.in_network;
  const split = totals ? totals.plan_pays + totals.patient_pays : 0;

  return (
    <ResultCard icon={ShieldCheck} title="Insurance check" agent="Insurance agent" why={WHY.insurance} meta={meta} updated={updated}>
      <div className="grid gap-5 md:grid-cols-[1fr_auto]">
        <div className="rounded-xl border border-slate-100 px-5 py-4">
          <p className="flex items-center gap-2 font-medium text-slate-900">{insurance.patient.name} <Badge>Demo patient</Badge></p>
          <p className="mt-0.5 text-xs text-slate-500">
            {insurance.patient.patient_id} · DOB {insurance.patient.dob}{insurance.patient.mrn ? ` · MRN ${insurance.patient.mrn}` : ""}
          </p>
          {coverage ? (
            <div className="mt-2 flex flex-wrap items-center gap-2 text-sm text-slate-700">
              <span className="font-medium">{coverage.payer}</span>
              <span className="text-slate-400">·</span>
              <span>{coverage.plan}</span>
              <Badge>{coverage.plan_type}</Badge>
              <Badge tone={coverage.network_status === "in_network" ? "emerald" : "amber"}>{humanize(coverage.network_status)}</Badge>
            </div>
          ) : <p className="mt-2 text-sm text-rose-700">No active coverage found</p>}
          {coverage && <p className="mt-1 font-mono text-xs text-slate-400">Member {coverage.member_id} · Group {coverage.group_number}</p>}
          {insurance.identity_verification && !insurance.identity_verification.verified && (
            <p className="mt-2 text-xs text-amber-700">Identity mismatch: {insurance.identity_verification.mismatched_fields.join(", ")}</p>
          )}
        </div>
        <div className={`flex min-w-52 flex-col justify-center rounded-xl border px-4 py-3 ${eligibility.box}`}>
          <p className="flex items-center gap-2 font-semibold text-slate-900"><EligibilityIcon className="h-5 w-5" /> {eligibility.label}</p>
          {insurance.eligibility.reasons.slice(0, 2).map((reason, index) => (
            <p key={index} className="mt-1 text-xs text-slate-600">{reason}</p>
          ))}
        </div>
      </div>

      {insurance.services.length > 0 && (
        <div className="mt-8">
          <SectionLabel>What the insurance covers</SectionLabel>
          <div className="overflow-x-auto rounded-xl border border-slate-100">
            <table className="w-full text-sm">
              <thead className="bg-slate-50 text-left text-xs text-slate-500">
                <tr>
                  <th className="px-3 py-2 font-medium">Service</th>
                  <th className="px-3 py-2 font-medium">Covered?</th>
                  <th className="px-3 py-2 text-right font-medium">Charge</th>
                  <th className="px-3 py-2 text-right font-medium">Insurer pays</th>
                  <th className="px-3 py-2 text-right font-medium">Patient pays</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {insurance.services.map((service) => (
                  <tr key={service.cpt_code} title={service.explanation}>
                    <td className="px-3 py-2">
                      <div className="flex items-center gap-2"><CodePill code={service.cpt_code} /><span className="line-clamp-1 text-slate-700">{service.description}</span></div>
                    </td>
                    <td className="px-3 py-2">
                      <Badge tone={DECISION_TONE[service.decision] ?? "slate"}>{humanize(service.decision)}</Badge>
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums text-slate-600">{money(service.charge)}</td>
                    <td className="px-3 py-2 text-right tabular-nums text-slate-600">{money(service.plan_pays)}</td>
                    <td className="px-3 py-2 text-right font-medium tabular-nums text-slate-900">{money(service.patient_pays)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <div className="mt-8 grid gap-6 md:grid-cols-2">
        {totals && (
          <div className="rounded-xl border border-slate-100 px-5 py-5">
            <SectionLabel>Who pays what (estimate)</SectionLabel>
            <div className="flex h-4 overflow-hidden rounded-full bg-slate-100">
              {split > 0 && <div className="bg-brand-500" style={{ width: `${(totals.plan_pays / split) * 100}%` }} />}
              {split > 0 && <div className="bg-amber-400" style={{ width: `${(totals.patient_pays / split) * 100}%` }} />}
            </div>
            <div className="mt-3 flex justify-between text-sm">
              <span className="flex items-center gap-1.5 text-slate-600"><span className="h-2.5 w-2.5 rounded-full bg-brand-500" />Insurer <b className="text-slate-900">{money(totals.plan_pays)}</b></span>
              <span className="flex items-center gap-1.5 text-slate-600"><span className="h-2.5 w-2.5 rounded-full bg-amber-400" />Patient <b className="text-slate-900">{money(totals.patient_pays)}</b></span>
            </div>
            <p className="mt-2 text-xs text-slate-400">Billed {money(totals.charge)} · allowed {money(totals.allowed_amount)}</p>
          </div>
        )}
        {inNetwork && (
          <div className="rounded-xl border border-slate-100 px-5 py-5">
            <SectionLabel>Patient&apos;s yearly limits so far</SectionLabel>
            <Benefits bucket={inNetwork} />
          </div>
        )}
      </div>

      {insurance.secondary_coverage && (
        <p className="mt-6 text-sm text-slate-600">Second insurance: <b>{insurance.secondary_coverage.payer}</b> · {insurance.secondary_coverage.plan}</p>
      )}
      {!!insurance.action_items?.length && (
        <MoreDetails label="next steps for the front desk"><BulletList items={insurance.action_items} /></MoreDetails>
      )}
    </ResultCard>
  );
}
