import { AudioLines, Brain, FileText, Hand, Receipt, RotateCcw, ShieldCheck, Tags, Users } from "lucide-react";

const AGENTS = [
  { icon: AudioLines, name: "Transcribe" },
  { icon: Users, name: "Who said what" },
  { icon: FileText, name: "Visit note" },
  { icon: Tags, name: "Billing codes" },
  { icon: ShieldCheck, name: "Insurance" },
  { icon: Receipt, name: "Claim" },
];

const RADIUS = 38;
const GLOW_ORDER = [0, 3, 1, 5, 2, 4];

const nodes = AGENTS.map((agent, index) => {
  const angle = ((-90 + index * 60) * Math.PI) / 180;
  return { ...agent, x: 50 + RADIUS * Math.cos(angle), y: 50 + RADIUS * Math.sin(angle), delay: GLOW_ORDER[index] * 1.5 };
});

export function HeroVisual() {
  return (
    <div className="relative mx-auto w-full max-w-[500px]">
      <div className="absolute inset-6 rounded-full bg-gradient-to-br from-brand-200/50 via-sky-200/40 to-transparent blur-3xl" />
      <div className="relative aspect-square">
        <svg viewBox="0 0 100 100" className="absolute inset-0 h-full w-full" aria-hidden>
          <circle cx="50" cy="50" r={RADIUS} fill="none" stroke="rgb(203 213 225 / 0.6)" strokeWidth="0.3" strokeDasharray="0.8 1.2" />
          {nodes.map((node) => (
            <line key={node.name} x1="50" y1="50" x2={node.x} y2={node.y} stroke="rgb(38 186 169 / 0.55)" strokeWidth="0.45"
                  strokeDasharray="1.5 1.5" className="animate-dash" />
          ))}
        </svg>

        <div className="absolute left-1/2 top-1/2 flex h-36 w-36 -translate-x-1/2 -translate-y-1/2 flex-col items-center justify-center rounded-full bg-gradient-to-br from-violet-600 to-brand-600 text-center text-white shadow-xl shadow-violet-500/20">
          <Brain className="h-7 w-7" />
          <p className="mt-1.5 text-sm font-semibold">AI orchestrator</p>
          <p className="px-4 text-[11px] leading-tight text-white/80">decides what happens next</p>
        </div>

        {nodes.map(({ icon: Icon, name, x, y, delay }) => (
          <div key={name} style={{ left: `${x}%`, top: `${y}%`, animationDelay: `${delay}s` }}
               className="absolute flex w-28 -translate-x-1/2 -translate-y-1/2 animate-glow flex-col items-center gap-1.5 rounded-2xl border border-slate-200 bg-white px-2 py-3 shadow-sm">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand-50 text-brand-700"><Icon className="h-4 w-4" /></span>
            <span className="text-center text-xs font-medium text-slate-700">{name}</span>
          </div>
        ))}
      </div>

      <div className="absolute -bottom-2 left-0 hidden max-w-[180px] animate-float rounded-2xl border border-violet-200 bg-white px-4 py-3 shadow-lg sm:block">
        <p className="flex items-center gap-1.5 text-xs font-semibold text-violet-700"><RotateCcw className="h-3.5 w-3.5" /> Orchestrator</p>
        <p className="mt-1 text-xs leading-snug text-slate-600">Two lines were labeled wrong. Sending them back to be redone.</p>
      </div>
      <div className="absolute -top-2 right-0 hidden max-w-[180px] animate-float rounded-2xl border border-amber-200 bg-white px-4 py-3 shadow-lg [animation-delay:3s] sm:block">
        <p className="flex items-center gap-1.5 text-xs font-semibold text-amber-700"><Hand className="h-3.5 w-3.5" /> Orchestrator</p>
        <p className="mt-1 text-xs leading-snug text-slate-600">A test may not have been done. Asking a person before billing.</p>
      </div>
    </div>
  );
}
