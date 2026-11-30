"use client";

import { useState, type ReactNode } from "react";
import { ChevronDown, type LucideIcon } from "lucide-react";
import { motion } from "framer-motion";

export type Tone = "slate" | "brand" | "emerald" | "amber" | "rose" | "sky" | "violet";

const TONES: Record<Tone, string> = {
  slate: "bg-slate-100 text-slate-700 ring-slate-200",
  brand: "bg-brand-50 text-brand-700 ring-brand-200",
  emerald: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  amber: "bg-amber-50 text-amber-800 ring-amber-200",
  rose: "bg-rose-50 text-rose-700 ring-rose-200",
  sky: "bg-sky-50 text-sky-700 ring-sky-200",
  violet: "bg-violet-50 text-violet-700 ring-violet-200",
};

export function Badge({ tone = "slate", children, className = "" }: { tone?: Tone; children: ReactNode; className?: string }) {
  return (
    <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${TONES[tone]} ${className}`}>
      {children}
    </span>
  );
}

export function CodePill({ code, tone = "slate" }: { code: string; tone?: Tone }) {
  return (
    <span className={`h-fit shrink-0 rounded-md px-1.5 py-0.5 text-xs font-semibold ring-1 ring-inset ${code ? "font-mono" : ""} ${TONES[tone]}`}>
      {code || "General"}
    </span>
  );
}

export function SectionLabel({ children }: { children: ReactNode }) {
  return <p className="mb-3 text-xs font-semibold uppercase tracking-wider text-slate-400">{children}</p>;
}

export function BulletList({ items, empty }: { items?: (string | null | undefined)[]; empty?: string }) {
  const shown = (items ?? []).filter(Boolean) as string[];
  if (!shown.length) return empty ? <p className="text-sm text-slate-400">{empty}</p> : null;
  return (
    <ul className="space-y-1.5">
      {shown.map((item, index) => (
        <li key={index} className="flex gap-2 text-sm leading-relaxed text-slate-700">
          <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-slate-300" />
          {item}
        </li>
      ))}
    </ul>
  );
}

export function ResultCard({ icon: Icon, title, agent, why, meta, updated, children, defaultOpen = true }: {
  icon: LucideIcon;
  title: string;
  agent: string;
  why?: string;
  meta?: ReactNode;
  updated?: boolean;
  children: ReactNode;
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <motion.section
      initial={{ opacity: 0, y: 16 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.35, ease: "easeOut" }}
      className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm"
    >
      <button onClick={() => setOpen(!open)} className="flex w-full items-start gap-4 px-6 py-5 text-left hover:bg-slate-50/70">
        <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-brand-50 text-brand-700">
          <Icon className="h-5 w-5" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-lg font-semibold text-slate-900">{title}</h3>
            {updated && <Badge tone="sky">Updated after your review</Badge>}
          </div>
          <p className="mt-0.5 text-sm text-slate-500">{agent}</p>
          {why && open && <p className="mt-2 text-sm leading-relaxed text-slate-600"><span className="font-medium text-brand-700">Why this step: </span>{why}</p>}
        </div>
        {meta && <div className="hidden items-center gap-2 pt-1 text-xs text-slate-500 sm:flex">{meta}</div>}
        <ChevronDown className={`mt-1 h-5 w-5 shrink-0 text-slate-400 transition ${open ? "rotate-180" : ""}`} />
      </button>
      {open && <div className="border-t border-slate-100 px-6 py-6">{children}</div>}
    </motion.section>
  );
}

/** Secondary detail, hidden until asked for, so cards stay readable. */
export function MoreDetails({ label, children }: { label: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="mt-6 border-t border-slate-100 pt-4">
      <button onClick={() => setOpen(!open)} className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900">
        <ChevronDown className={`h-4 w-4 transition ${open ? "rotate-180" : ""}`} /> {open ? "Hide" : "Show"} {label}
      </button>
      {open && <div className="mt-4 space-y-6">{children}</div>}
    </div>
  );
}

export function Stat({ label, value, tone = "slate", hint }: { label: string; value: ReactNode; tone?: Tone; hint?: string }) {
  const color = { slate: "text-slate-900", brand: "text-brand-700", emerald: "text-emerald-600", amber: "text-amber-600",
                  rose: "text-rose-600", sky: "text-sky-700", violet: "text-violet-700" }[tone];
  return (
    <div className="rounded-xl border border-slate-100 bg-slate-50/60 px-4 py-3">
      <p className="text-xs font-medium text-slate-500">{label}</p>
      <p className={`mt-1 text-xl font-semibold ${color}`}>{value}</p>
      {hint && <p className="mt-0.5 text-xs text-slate-400">{hint}</p>}
    </div>
  );
}
