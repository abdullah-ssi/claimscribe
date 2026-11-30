import Link from "next/link";
import { Stethoscope } from "lucide-react";
import { PRODUCT_NAME } from "@/lib/brand";

export function SiteHeader() {
  return (
    <header className="sticky top-0 z-40 border-b border-slate-200/70 bg-white/80 backdrop-blur">
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-6">
        <Link href="/" className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-brand-500 to-sky-500 text-white shadow-sm">
            <Stethoscope className="h-5 w-5" />
          </span>
          <span className="text-lg font-semibold tracking-tight text-slate-900">{PRODUCT_NAME}</span>
        </Link>
        <nav className="flex items-center gap-1 text-sm font-medium">
          <Link href="/#how-it-works" className="rounded-lg px-3 py-2 text-slate-600 hover:bg-slate-100 hover:text-slate-900">
            How it works
          </Link>
          <Link href="/demo" className="ml-2 rounded-lg bg-slate-900 px-4 py-2 text-white shadow-sm hover:bg-slate-800">
            Live demo
          </Link>
        </nav>
      </div>
    </header>
  );
}
