import { ReactNode } from "react";

const tone: Record<string, string> = {
  PASS: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  FOUND: "bg-emerald-50 text-emerald-700 ring-emerald-200",
  SOFT_FLAG: "bg-amber-50 text-amber-700 ring-amber-200",
  UNGROUNDED: "bg-amber-50 text-amber-700 ring-amber-200",
  HARD_FAIL: "bg-red-50 text-red-700 ring-red-200",
  NEEDS_ATTENTION: "bg-orange-50 text-orange-700 ring-orange-200",
  UNREADABLE_NEEDS_RESCAN: "bg-slate-100 text-slate-600 ring-slate-300",
  NOT_PRESENT: "bg-slate-100 text-slate-600 ring-slate-300",
  "read-only": "bg-sky-50 text-sky-700 ring-sky-200",
  "human-gated": "bg-violet-50 text-violet-700 ring-violet-200",
};

export function Badge({ s }: { s: string }) {
  return (
    <span className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-semibold ring-1 ring-inset ${tone[s] ?? tone.NOT_PRESENT}`}>
      {s}
    </span>
  );
}

export function Card({ title, right, children, className = "" }: { title?: string; right?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`rounded-xl border border-slate-200 bg-white shadow-sm ${className}`}>
      {title && (
        <header className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
          <h3 className="text-sm font-semibold text-slate-900">{title}</h3>
          {right}
        </header>
      )}
      <div className="p-4">{children}</div>
    </section>
  );
}

export function PageTitle({ title, sub }: { title: string; sub: string }) {
  return (
    <div className="mb-5">
      <h1 className="text-xl font-semibold text-slate-900">{title}</h1>
      <p className="text-sm text-slate-500">{sub}</p>
    </div>
  );
}
