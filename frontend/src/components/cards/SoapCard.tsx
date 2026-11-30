"use client";

import { useState, type ReactNode } from "react";
import { FileText } from "lucide-react";
import { humanize, WHY } from "@/lib/pipeline";
import type { SoapNote } from "@/lib/types";
import { Badge, BulletList, ResultCard, SectionLabel, type Tone } from "../ui";

const TABS = [
  { id: "S", label: "Subjective", hint: "What the patient told the doctor" },
  { id: "O", label: "Objective", hint: "What the doctor observed or measured" },
  { id: "A", label: "Assessment", hint: "What the doctor thinks is going on" },
  { id: "P", label: "Plan", hint: "What happens next" },
] as const;

const CERTAINTY: Record<string, Tone> = { confirmed: "emerald", suspected: "amber", differential: "slate" };
const STATUS: Record<string, Tone> = { performed: "emerald", ordered: "amber", recommended: "sky", planned: "sky" };

const join = (...parts: (string | null | undefined)[]) => parts.filter(Boolean).join(" · ");

function Block({ label, items }: { label: string; items?: (string | null | undefined)[] }) {
  if (!items?.filter(Boolean).length) return null;
  return <div><SectionLabel>{label}</SectionLabel><BulletList items={items} /></div>;
}

export function SoapCard({ soap, patientName, meta, updated }: {
  soap: SoapNote; patientName?: string | null; meta?: ReactNode; updated?: boolean;
}) {
  const [tab, setTab] = useState<(typeof TABS)[number]["id"]>("S");
  const { subjective: s, objective: o, assessment: a, plan: p } = soap;
  const vitals = Object.entries(o.vital_signs ?? {}).filter(([, value]) => value);
  const active = TABS.find((item) => item.id === tab)!;
  const about = join(patientName, soap.patient?.age && `age ${soap.patient.age}`, soap.patient?.sex);

  return (
    <ResultCard icon={FileText} title="Visit note (SOAP)" agent="Note-writing agent" why={WHY.soap} meta={meta} updated={updated}>
      <div className="mb-6 rounded-xl border border-brand-100 bg-brand-50/50 px-5 py-4">
        <p className="text-xs font-semibold uppercase tracking-wider text-brand-700">Reason for the visit</p>
        <p className="mt-1.5 text-base font-medium text-slate-900">{s.chief_complaint}</p>
        {about && <p className="mt-1 text-sm text-slate-500">Patient: {about}</p>}
      </div>

      <div className="flex gap-1 rounded-xl bg-slate-100 p-1">
        {TABS.map((item) => (
          <button key={item.id} onClick={() => setTab(item.id)}
                  className={`flex flex-1 items-center justify-center gap-2 rounded-lg px-2 py-2 text-sm font-medium transition ${tab === item.id ? "bg-white text-slate-900 shadow-sm" : "text-slate-500 hover:text-slate-800"}`}>
            <span className={`flex h-5 w-5 items-center justify-center rounded text-xs font-bold ${tab === item.id ? "bg-brand-600 text-white" : "bg-slate-200 text-slate-600"}`}>{item.id}</span>
            <span className="hidden sm:inline">{item.label}</span>
          </button>
        ))}
      </div>
      <p className="mb-6 mt-3 text-center text-sm text-slate-500">{active.hint}</p>

      {tab === "S" && (
        <div className="space-y-6">
          {s.history_of_present_illness && (
            <div><SectionLabel>The story so far</SectionLabel><p className="text-sm leading-relaxed text-slate-700">{s.history_of_present_illness}</p></div>
          )}
          <Block label="Symptoms" items={s.symptoms?.map((x) => join(x.symptom, x.onset, x.duration, x.severity))} />
          <div className="grid gap-6 sm:grid-cols-2">
            <Block label="Not experiencing" items={s.pertinent_negatives} />
            <Block label="Medical history" items={s.past_medical_history} />
            <Block label="Current medicines" items={s.current_medications?.map((m) => join(m.name, m.dose, m.frequency))} />
            <Block label="Allergies" items={s.allergies?.map((al) => join(al.allergen, al.reaction))} />
            <Block label="Lifestyle" items={s.social_history} />
            <Block label="Family history" items={s.family_history} />
          </div>
        </div>
      )}

      {tab === "O" && (
        <div className="space-y-6">
          {vitals.length > 0 && (
            <div>
              <SectionLabel>Vital signs</SectionLabel>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
                {vitals.map(([name, value]) => (
                  <div key={name} className="rounded-lg border border-slate-100 bg-slate-50 px-3 py-2">
                    <p className="text-xs text-slate-500">{humanize(name)}</p><p className="font-medium text-slate-900">{value}</p>
                  </div>
                ))}
              </div>
            </div>
          )}
          <Block label="Examination" items={o.physical_exam?.map((e) => `${e.system}: ${e.findings}`)} />
          <Block label="Test results" items={o.diagnostic_results?.map((r) => `${r.test}: ${r.result}`)} />
          {!vitals.length && !o.physical_exam?.length && !o.diagnostic_results?.length && (
            <p className="text-sm text-slate-500">Nothing measured or examined was said out loud during this visit.</p>
          )}
        </div>
      )}

      {tab === "A" && (
        <div className="space-y-6">
          {a.clinical_summary && <div><SectionLabel>Summary</SectionLabel><p className="text-sm leading-relaxed text-slate-700">{a.clinical_summary}</p></div>}
          {!!a.diagnoses?.length && (
            <div>
              <SectionLabel>Possible diagnoses</SectionLabel>
              <ul className="space-y-3">
                {a.diagnoses.map((diagnosis, index) => (
                  <li key={index} className="rounded-xl border border-slate-100 px-4 py-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium text-slate-900">{diagnosis.diagnosis}</span>
                      <Badge tone={CERTAINTY[diagnosis.certainty] ?? "slate"}>{diagnosis.certainty}</Badge>
                    </div>
                    <p className="mt-1 text-sm text-slate-600">{diagnosis.supporting_evidence}</p>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {tab === "P" && (
        <div className="space-y-6">
          {!!p.tests_and_procedures?.length && (
            <div>
              <SectionLabel>Tests</SectionLabel>
              <ul className="space-y-3">
                {p.tests_and_procedures.map((test, index) => (
                  <li key={index} className="rounded-xl border border-slate-100 px-4 py-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium text-slate-900">{test.name}</span>
                      <Badge tone={STATUS[test.status] ?? "slate"}>{humanize(test.status)}</Badge>
                    </div>
                    {test.details && <p className="mt-1 text-sm text-slate-600">{test.details}</p>}
                  </li>
                ))}
              </ul>
            </div>
          )}
          <div className="grid gap-6 sm:grid-cols-2">
            <Block label="Medicines" items={p.medications?.map((m) => join(m.name, m.dose, m.frequency, m.duration))} />
            <Block label="Referrals" items={p.referrals} />
            <Block label="Advice given" items={[...(p.patient_education ?? []), ...(p.non_pharmacological ?? [])]} />
            <Block label="Follow-up" items={[p.follow_up, ...(p.return_precautions ?? [])]} />
          </div>
        </div>
      )}
    </ResultCard>
  );
}
