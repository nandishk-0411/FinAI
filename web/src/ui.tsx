import { useEffect, useRef } from "react";
import { X } from "lucide-react";
import type { Cite } from "./api";
import { reduced } from "./anim";

export function GlassOrb() {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = ref.current;
    if (!el || reduced()) return; // reduced motion: crisp still plate
    const anims = [
      el.querySelector(".core")!.animate([{ transform: "rotate(0)" }, { transform: "rotate(360deg)" }], { duration: 4000, iterations: Infinity }),
      el.querySelector(".core2")!.animate([{ transform: "scale(1)" }, { transform: "scale(1.07)" }, { transform: "scale(1)" }], { duration: 4000, iterations: Infinity, easing: "ease-in-out" }),
      el.querySelector(".sheen")!.animate([{ transform: "rotate(-6deg)" }, { transform: "rotate(6deg)" }, { transform: "rotate(-6deg)" }], { duration: 4000, iterations: Infinity, easing: "ease-in-out" }),
    ];
    return () => anims.forEach((a) => a.cancel());
  }, []);
  return (
    <div ref={ref} className="orb" data-a="orb" aria-hidden="true">
      <div className="core" /><div className="core2" /><div className="sheen" />
    </div>
  );
}

const VERDICTS = ["PASS", "SOFT_FLAG", "HARD_FAIL", "UNREADABLE_NEEDS_RESCAN"];
/** Semantic colour is reserved for the four verification verdicts; everything else is neutral. */
export function Status({ v }: { v: string }) {
  return <span className={`stat ${VERDICTS.includes(v) ? "s-" + v : "s-NEUTRAL"}`}>{v}</span>;
}

export const where = (c: Cite) =>
  `${c.source_file} · p${c.page}` + (c.line != null ? ` · line ${c.line}` : c.json_pointer ? ` · ${c.json_pointer}` : "");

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
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
        <h2 style={{ margin: 0, fontSize: 16, fontWeight: 500 }}>{title}</h2>
        <button ref={btn} className="itile" onClick={onClose} aria-label="Close"><X size={16} /></button>
      </div>
      {children}
    </aside>
  );
}
