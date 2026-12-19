import { useEffect, useRef } from "react";
import { X } from "lucide-react";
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
