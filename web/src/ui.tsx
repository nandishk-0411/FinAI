import { useEffect, useRef } from "react";
import { X } from "lucide-react";
import type { Cite } from "./api";

const VERDICTS = ["PASS", "SOFT_FLAG", "HARD_FAIL", "UNREADABLE_NEEDS_RESCAN"];
const CLIENT = ["UNDER_REVIEW", "ACTION_NEEDED", "APPROVED"];
/** Semantic colour is reserved for verification verdicts and packet status; the label is always text too. */
export function Status({ v }: { v: string }) {
  return <span className={`stat ${VERDICTS.includes(v) || CLIENT.includes(v) ? "s-" + v : "s-NEUTRAL"}`}>{v.replace(/_/g, " ")}</span>;
}

export const where = (c: Cite) =>
  `${c.source_file} · p${c.page}` + (c.line != null ? ` · line ${c.line}` : c.json_pointer ? ` · ${c.json_pointer}` : "");

export const fmtDate = (iso: string) =>
  new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });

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
      <div className="drawer-h">
        <h2>{title}</h2>
        <button ref={btn} className="itile" onClick={onClose} aria-label="Close"><X size={16} /></button>
      </div>
      {children}
    </aside>
  );
}
