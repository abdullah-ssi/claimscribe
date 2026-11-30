import Link from "next/link";
import {
  ArrowRight, AudioLines, BadgeCheck, Brain, CircleDollarSign, CircleStop, ClipboardCheck, FileCheck, FileText, Hand,
  ListChecks, Receipt, RotateCcw, Route, Scale, ShieldCheck, Sparkles, Tags, UserCheck, Users,
} from "lucide-react";
import { HeroVisual } from "@/components/home/HeroVisual";
import { PRODUCT_NAME } from "@/lib/brand";

const AGENTS = [
  { icon: AudioLines, name: "Transcription agent", role: "Turns the recorded conversation into text." },
  { icon: Users, name: "Speaker agent", role: "Works out which lines the doctor said and which the patient said." },
  { icon: FileText, name: "Note-writing agent", role: "Writes the doctor's visit note in the standard SOAP format." },
  { icon: Tags, name: "Coding agent", role: "Picks the billing codes and checks each one in the official code lists." },
  { icon: ShieldCheck, name: "Insurance agent", role: "Checks the patient's coverage and what they will owe." },
  { icon: Receipt, name: "Claim agent", role: "Fills in the claim form, sends it, and reads the insurer's reply." },
];

const DECISIONS = [
  { icon: CircleStop, question: "Is this really a doctor visit?", action: "If not, it stops before any work is wasted." },
  { icon: RotateCcw, question: "Did an agent get something wrong?", action: "It sends the work back to be redone." },
  { icon: Hand, question: "Is a billing code uncertain?", action: "It pauses and asks a person to check." },
  { icon: Route, question: "Bill the insurer or the patient?", action: "It picks the route based on the patient's coverage." },
  { icon: ShieldCheck, question: "Is the claim safe to send?", action: "If a test may not have happened, it asks before billing." },
];

const TRUST = [
  { icon: Scale, title: "Facts are double-checked",
    body: "Codes, coverage and prices are re-checked against the real data after every agent, so made-up details don't slip through." },
  { icon: CircleDollarSign, title: "Every dollar adds up",
    body: "Any amount an agent writes must match the calculated figure. If it doesn't, it's corrected before you see it." },
  { icon: UserCheck, title: "A person stays in control",
    body: "When something could change what gets billed, the system pauses and asks a person instead of guessing." },
  { icon: ListChecks, title: "Every decision is explained",
    body: "You can see each choice the orchestrator made, who made it, and why." },
];

const OUTPUTS = [
  { icon: FileText, title: "Visit note", body: "What the patient said, what the doctor found, and the plan." },
  { icon: Tags, title: "Billing codes", body: "The diagnoses and services, in the codes insurers expect." },
  { icon: ShieldCheck, title: "Insurance estimate", body: "What the insurer pays and what the patient pays." },
  { icon: FileCheck, title: "Claim form (PDF)", body: "The standard CMS-1500 form, filled in and ready." },
  { icon: BadgeCheck, title: "Insurer's reply", body: "What was paid, adjusted, or denied, in plain language." },
  { icon: ClipboardCheck, title: "Next steps", body: "What the clinic's billing staff should do next." },
];

export default function Home() {
  return (
    <div className="bg-grid">
      <section className="mx-auto grid max-w-7xl items-center gap-16 px-6 pb-24 pt-16 lg:grid-cols-[1.05fr_1fr] lg:pt-24">
        <div>
          <span className="inline-flex items-center gap-2 rounded-full border border-brand-200 bg-white px-3 py-1 text-xs font-medium text-brand-700 shadow-sm">
            <Sparkles className="h-3.5 w-3.5" /> A multi-agent AI system
          </span>
          <h1 className="mt-6 text-4xl font-semibold leading-tight tracking-tight text-slate-900 sm:text-5xl lg:text-6xl">
            From the exam room conversation to a <span className="bg-gradient-to-r from-brand-600 to-sky-600 bg-clip-text text-transparent">paid claim</span>.
          </h1>
          <p className="mt-6 max-w-xl text-lg leading-relaxed text-slate-600">
            Record a doctor visit. A team of AI agents writes the note, picks the billing codes, checks insurance and
            files the claim. An AI orchestrator watches their work and decides on its own what happens next, including
            when to ask a person.
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            <Link href="/demo"
                  className="inline-flex items-center gap-2 rounded-xl bg-brand-600 px-6 py-3 font-medium text-white shadow-lg shadow-brand-600/20 transition hover:bg-brand-700">
              Try the live demo <ArrowRight className="h-4 w-4" />
            </Link>
            <a href="#how-it-works"
               className="inline-flex items-center gap-2 rounded-xl border border-slate-200 bg-white px-6 py-3 font-medium text-slate-700 hover:border-slate-300">
              See how it works
            </a>
          </div>
          <dl className="mt-12 grid max-w-lg grid-cols-3 gap-6">
            {[["6", "AI agents"], ["1", "orchestrator in charge"], ["~2 min", "per visit"]].map(([value, label]) => (
              <div key={label}>
                <dt className="text-2xl font-semibold text-slate-900">{value}</dt>
                <dd className="text-sm text-slate-500">{label}</dd>
              </div>
            ))}
          </dl>
        </div>
        <HeroVisual />
      </section>

      <section id="how-it-works" className="scroll-mt-20 border-y border-slate-200 bg-white py-24">
        <div className="mx-auto max-w-7xl px-6">
          <div className="mx-auto max-w-2xl text-center">
            <p className="text-sm font-semibold uppercase tracking-wider text-brand-600">How it works</p>
            <h2 className="mt-3 text-3xl font-semibold tracking-tight text-slate-900 sm:text-4xl">
              A team of AI agents, with an orchestrator in charge
            </h2>
            <p className="mt-5 text-lg leading-relaxed text-slate-600">
              Each agent is an expert at one job. The orchestrator reads what every agent produces and decides for
              itself what should happen next: carry on, send work back, take a different route, or stop and ask a person.
            </p>
          </div>

          <div className="mt-16 grid gap-10 lg:grid-cols-2">
            <div className="rounded-3xl border border-violet-200 bg-gradient-to-br from-violet-50 to-white p-8">
              <div className="flex items-center gap-3">
                <span className="flex h-11 w-11 items-center justify-center rounded-xl bg-violet-600 text-white"><Brain className="h-5 w-5" /></span>
                <div>
                  <p className="font-semibold text-slate-900">The orchestrator</p>
                  <p className="text-sm text-slate-500">Judgment calls it makes on its own</p>
                </div>
              </div>
              <ul className="mt-8 space-y-5">
                {DECISIONS.map(({ icon: Icon, question, action }) => (
                  <li key={question} className="flex gap-4">
                    <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-white text-violet-600 ring-1 ring-violet-200">
                      <Icon className="h-4 w-4" />
                    </span>
                    <div>
                      <p className="font-medium text-slate-900">{question}</p>
                      <p className="mt-0.5 text-sm text-slate-600">{action}</p>
                    </div>
                  </li>
                ))}
              </ul>
            </div>

            <div>
              <p className="mb-5 font-semibold text-slate-900">The specialist agents</p>
              <div className="grid gap-4 sm:grid-cols-2">
                {AGENTS.map(({ icon: Icon, name, role }) => (
                  <div key={name} className="rounded-2xl border border-slate-200 bg-white p-5 transition hover:border-brand-200 hover:shadow-md">
                    <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-50 text-brand-700"><Icon className="h-5 w-5" /></span>
                    <p className="mt-4 font-semibold text-slate-900">{name}</p>
                    <p className="mt-1 text-sm leading-relaxed text-slate-600">{role}</p>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-7xl px-6 py-24">
        <div className="mx-auto max-w-2xl text-center">
          <p className="text-sm font-semibold uppercase tracking-wider text-brand-600">Built to be trusted</p>
          <h2 className="mt-3 text-3xl font-semibold tracking-tight text-slate-900">AI that shows its work and knows when to ask</h2>
        </div>
        <div className="mt-12 grid gap-5 md:grid-cols-2">
          {TRUST.map(({ icon: Icon, title, body }) => (
            <div key={title} className="flex gap-4 rounded-2xl border border-slate-200 bg-white p-6">
              <span className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-sky-50 text-sky-700"><Icon className="h-5 w-5" /></span>
              <div>
                <p className="font-semibold text-slate-900">{title}</p>
                <p className="mt-1 text-sm leading-relaxed text-slate-600">{body}</p>
              </div>
            </div>
          ))}
        </div>
      </section>

      <section className="border-y border-slate-200 bg-white py-24">
        <div className="mx-auto max-w-7xl px-6">
          <div className="mx-auto max-w-2xl text-center">
            <p className="text-sm font-semibold uppercase tracking-wider text-brand-600">What you get</p>
            <h2 className="mt-3 text-3xl font-semibold tracking-tight text-slate-900">Everything billing needs, from one recording</h2>
          </div>
          <div className="mt-12 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {OUTPUTS.map(({ icon: Icon, title, body }) => (
              <div key={title} className="rounded-2xl border border-slate-100 bg-slate-50/60 p-6">
                <Icon className="h-5 w-5 text-brand-600" />
                <p className="mt-3 font-semibold text-slate-900">{title}</p>
                <p className="mt-1 text-sm text-slate-600">{body}</p>
              </div>
            ))}
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-7xl px-6 py-24">
        <div className="relative overflow-hidden rounded-3xl bg-gradient-to-br from-brand-600 via-brand-700 to-sky-700 px-8 py-16 text-center text-white shadow-xl">
          <div className="bg-grid absolute inset-0 opacity-20" />
          <h2 className="relative text-3xl font-semibold tracking-tight">Watch it work on a real visit recording</h2>
          <p className="relative mx-auto mt-4 max-w-xl text-brand-50">
            Pick a recording, watch the agents and the orchestrator work live, step in when you&apos;re asked, and
            download the finished claim. {PRODUCT_NAME} handles the rest.
          </p>
          <Link href="/demo" className="relative mt-8 inline-flex items-center gap-2 rounded-xl bg-white px-6 py-3 font-medium text-brand-700 shadow-lg hover:bg-brand-50">
            Start the demo <ArrowRight className="h-4 w-4" />
          </Link>
        </div>
      </section>
    </div>
  );
}
