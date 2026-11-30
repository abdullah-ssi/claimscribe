"use client";

import { useState, type ReactNode } from "react";
import { CircleCheck, CircleExclamationPoint, CirclePause, CircleX, Download, LoaderCircle, Receipt, Wallet,
  type LucideIcon } from "lucide-react";
import { downloadClaimPdf } from "@/lib/api";
import { money } from "@/lib/format";
import { humanize, WHY } from "@/lib/pipeline";
import type { Claim } from "@/lib/types";
import { Badge, BulletList, CodePill, MoreDetails, ResultCard, SectionLabel, Stat } from "../ui";

const BANNER: Record<Claim["decision"], { title: string; icon: LucideIcon; box: string; iconColor: string }> = {
  submitted: { title: "Sent to the insurer", icon: CircleCheck, box: "border-emerald-200 bg-emerald-50", iconColor: "text-emerald-600" },
  held_for_review: { title: "Waiting for a staff check before sending", icon: CirclePause, box: "border-amber-200 bg-amber-50", iconColor: "text-amber-600" },
  on_hold: { title: "On hold", icon: CircleExclamationPoint, box: "border-rose-200 bg-rose-50", iconColor: "text-rose-600" },
  self_pay: { title: "Billed to the patient (no insurance claim)", icon: Wallet, box: "border-sky-200 bg-sky-50", iconColor: "text-sky-600" },
  rejected: { title: "Rejected before reaching the insurer", icon: CircleX, box: "border-rose-200 bg-rose-50", iconColor: "text-rose-600" },
};

export function DownloadPdfButton({ claim }: { claim: Claim }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function download() {
    setBusy(true);
    setError(null);
    try {
      await downloadClaimPdf(claim);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <span className="inline-flex flex-col">
      <button onClick={download} disabled={busy}
              className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-4 py-2.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60">
        {busy ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />} Download claim form (PDF)
      </button>
      {error && <span className="mt-1 text-xs text-rose-600">{error}</span>}
    </span>
  );
}

export function ClaimCard({ claim, meta, updated }: { claim: Claim; meta?: ReactNode; updated?: boolean }) {
  const banner = BANNER[claim.decision] ?? BANNER.on_hold;
  const BannerIcon = banner.icon;
  const remittance = claim.remittance;
  const remitByCode = Object.fromEntries((remittance?.lines ?? []).map((line) => [line.cpt_code, line]));
  const reasons = [...claim.hold_reasons, ...(claim.review_reasons ?? [])];
  const unconfirmed = new Set(claim.patient_bill.unconfirmed ?? []);
  const owes = claim.clinic_totals.patient_owes_total;
  const lines = claim.cms1500?.["24_service_lines"] ?? [];
  const hasDetails = claim.write_offs.length > 0 || !!claim.scrub || !!claim.action_items?.length || !!claim.needs_review?.length;

  return (
    <ResultCard icon={Receipt} title="Insurance claim" agent="Claim agent" why={WHY.claim} meta={meta} updated={updated}>
      <div className={`flex items-start gap-3 rounded-xl border px-5 py-4 ${banner.box}`}>
        <BannerIcon className={`mt-0.5 h-6 w-6 shrink-0 ${banner.iconColor}`} />
        <div className="min-w-0 flex-1">
          <p className="font-semibold text-slate-900">
            {banner.title}{remittance && <> · <span className="capitalize">{humanize(remittance.claim_status)}</span></>}
          </p>
          {claim.submission && (
            <p className="mt-1 text-sm text-slate-600">Sent to {claim.submission.payer} · reference {claim.submission.control_number}</p>
          )}
          {reasons.length > 0 && <div className="mt-3"><BulletList items={reasons} /></div>}
        </div>
      </div>

      <div className="mt-6 grid grid-cols-2 gap-4 md:grid-cols-3">
        <Stat label="Patient pays" tone="brand" value={owes == null ? "Not yet known" : money(owes)}
              hint={owes == null ? "Known once the insurer replies" : undefined} />
        <Stat label="Insurer paid" tone="emerald" value={remittance ? money(remittance.totals.paid) : "-"} />
        <Stat label="Total billed" value={claim.cms1500 ? money(claim.cms1500["28_total_charge"]) : money(claim.patient_bill.total)} />
      </div>

      {lines.length > 0 && (
        <div className="mt-8">
          <SectionLabel>Services on the claim</SectionLabel>
          <div className="overflow-x-auto rounded-xl border border-slate-100">
            <table className="w-full text-sm">
              <thead className="bg-slate-50 text-left text-xs text-slate-500">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Service</th>
                  <th className="px-4 py-2.5 text-right font-medium">Charged</th>
                  {remittance && <><th className="px-4 py-2.5 text-right font-medium">Insurer paid</th>
                    <th className="px-4 py-2.5 text-right font-medium">Patient pays</th></>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {lines.map((line) => {
                  const remit = remitByCode[line["24d_cpt_code"]];
                  return (
                    <tr key={line["24d_cpt_code"]}>
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-2">
                          <CodePill code={line["24d_cpt_code"]} />
                          <span className="line-clamp-1 text-slate-700">{line.description}</span>
                          {remit && remit.status !== "paid" && <Badge tone="amber">{humanize(remit.status)}</Badge>}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-right tabular-nums text-slate-600">{money(line["24f_charges"])}</td>
                      {remittance && <>
                        <td className="px-4 py-3 text-right tabular-nums text-emerald-700">{money(remit?.paid)}</td>
                        <td className="px-4 py-3 text-right font-medium tabular-nums text-slate-900">{money(remit?.patient_responsibility)}</td>
                      </>}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {claim.patient_bill.lines.length > 0 && (
        <div className="mt-8">
          <SectionLabel>Billed straight to the patient</SectionLabel>
          <ul className="space-y-3">
            {claim.patient_bill.lines.map((line) => {
              const pending = unconfirmed.has(line.cpt_code);
              return (
                <li key={line.cpt_code} className={`rounded-xl border px-4 py-3 ${pending ? "border-amber-300 bg-amber-50" : "border-slate-100"}`}>
                  <div className="flex items-center gap-2">
                    <CodePill code={line.cpt_code} tone={pending ? "amber" : "slate"} />
                    <span className="line-clamp-1 text-sm text-slate-700">{line.description}</span>
                    <span className="ml-auto font-semibold tabular-nums text-slate-900">{money(line.amount)}</span>
                  </div>
                  <p className="mt-1.5 text-sm text-slate-500">Why: {line.reason}</p>
                  {pending && <p className="mt-1 text-sm font-medium text-amber-800">Not confirmed as done yet, so it can&apos;t be billed.</p>}
                </li>
              );
            })}
          </ul>
        </div>
      )}

      {claim.remittance_explanation && (
        <div className="mt-8 rounded-xl bg-slate-50 px-5 py-4">
          <SectionLabel>What the insurer said</SectionLabel>
          <p className="text-sm leading-relaxed text-slate-700">{claim.remittance_explanation}</p>
        </div>
      )}

      {claim.cms1500 && <div className="mt-6"><DownloadPdfButton claim={claim} /></div>}

      {hasDetails && (
        <MoreDetails label="details for billing staff">
          {claim.scrub && (
            <div>
              <SectionLabel>Automatic claim checks</SectionLabel>
              <p className="flex items-center gap-2 text-sm">
                {claim.scrub.passed
                  ? <Badge tone="emerald"><CircleCheck className="h-3 w-3" /> Passed</Badge>
                  : <Badge tone="rose"><CircleX className="h-3 w-3" /> Failed</Badge>}
                <span className="text-slate-500">{claim.scrub.findings.length} finding{claim.scrub.findings.length === 1 ? "" : "s"}</span>
              </p>
              {claim.scrub.findings.length > 0 && <div className="mt-3"><BulletList items={claim.scrub.findings.map((f) => `${f.box}: ${f.message}`)} /></div>}
            </div>
          )}
          {claim.write_offs.length > 0 && (
            <div>
              <SectionLabel>Written off by the clinic</SectionLabel>
              <BulletList items={claim.write_offs.map((item) => `${item.cpt_code} · ${money(item.amount)} · ${item.reason}`)} />
            </div>
          )}
          {!!claim.action_items?.length && <div><SectionLabel>Next steps</SectionLabel><BulletList items={claim.action_items} /></div>}
          {!!claim.needs_review?.length && <div><SectionLabel>Needs a look</SectionLabel><BulletList items={claim.needs_review} /></div>}
        </MoreDetails>
      )}
    </ResultCard>
  );
}
