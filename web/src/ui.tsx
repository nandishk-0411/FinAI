import { useEffect, useRef } from "react";
import { X } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import type { Pill as PillT } from "./plain";

export const Pill = ({ p }: { p: PillT }) => <span className={`pill ${p.tone}`}>{p.label}</span>;

export function Drawer({ title, onClose, children }: { title: string; onClose: () => void; children: React.ReactNode }) {
  const btn = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    btn.current?.focus();
    const k = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", k);
    return () => { window.removeEventListener("keydown", k); prev?.focus(); };
  }, [onClose]);
  return (
    <aside className="drawer" role="dialog" aria-label={title}>
      <div className="drawer-h"><h2>{title}</h2><button ref={btn} className="itile" onClick={onClose} aria-label="Close"><X size={16} /></button></div>
      {children}
    </aside>
  );
}

/** Page heading band. */
export function Hero({ eyebrow, title, sub, children }: { eyebrow: string; title: string; sub: string; children?: React.ReactNode }) {
  return (
    <section className="hero-card">
      <div className="hero-copy">
        <span className="hero-eyebrow">{eyebrow}</span>
        <h2>{title}</h2>
        <p>{sub}</p>
        {children && <div className="hero-actions">{children}</div>}
      </div>
    </section>
  );
}

export function Stat({ Icon, n, label, tone = "blue", onClick, active }: { Icon: LucideIcon; n: number | string; label: string; tone?: "blue" | "peach" | "mint" | "rose" | "lilac" | "sun"; onClick?: () => void; active?: boolean }) {
  const inner = (<><span className="stat-ico"><Icon size={20} aria-hidden="true" /></span><b>{n}</b><span>{label}</span></>);
  return onClick
    ? <button type="button" className={`stat-tile ${tone} ${active ? "active" : ""}`} aria-pressed={!!active} onClick={onClick}>{inner}</button>
    : <div className={`stat-tile ${tone}`}>{inner}</div>;
}

export function Empty({ title, children }: { title: string; children?: React.ReactNode }) {
  return (<div className="empty"><b>{title}</b>{children && <p>{children}</p>}</div>);
}

/** Four-step progress for a case: Saved, Reading, Checked, With the bank team. */
export function Stepper({ at, labels }: { at: number; labels: string[] }) {
  return (
    <ol className="stepper" aria-label="Progress">
      {labels.map((l, i) => <li key={l} className={i < at ? "done" : i === at ? "now" : ""}><span>{i < at ? "✓" : i + 1}</span>{l}</li>)}
    </ol>
  );
}
