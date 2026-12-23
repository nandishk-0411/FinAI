import { useCallback, useEffect, useId, useRef, useState } from "react";
import type { ReactNode } from "react";
import { AlertTriangle, Check, CheckCircle2, Circle, CircleDashed, Copy, Inbox, Info, Loader2, OctagonAlert, Sparkles, X } from "lucide-react";
import { errText, isAbort } from "./api";
import { MODE_LABEL, STAGES, fmtTime, type Tone } from "./plain";

/* ------------------------------------------------------------------ hooks */

/** Loads real data with abort-on-supersede. Keeps the last good data while reloading. `every` polls. */
export function useLoad<T>(fn: (signal: AbortSignal) => Promise<T>, deps: unknown[], every?: (d: T | null) => number | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const ctl = useRef<AbortController | null>(null);
  const fnRef = useRef(fn); fnRef.current = fn;
  const everyRef = useRef(every); everyRef.current = every;
  const timer = useRef(0);
  const alive = useRef(true);
  const load = useCallback(async () => {
    window.clearTimeout(timer.current);
    ctl.current?.abort();
    const c = new AbortController(); ctl.current = c;
    setLoading(true);
    let next: T | null | undefined;
    try {
      const v = await fnRef.current(c.signal);
      if (!alive.current || ctl.current !== c) return;
      setData(v); setError(""); next = v;
    } catch (x) {
      if (isAbort(x) || !alive.current || ctl.current !== c) return;
      setError(errText(x)); next = undefined;
    } finally {
      if (alive.current && ctl.current === c) setLoading(false);
    }
    const ms = everyRef.current?.(next === undefined ? null : next);
    if (ms && alive.current && ctl.current === c) timer.current = window.setTimeout(() => { void load(); }, ms);
  }, []);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { alive.current = true; void load(); return () => { alive.current = false; window.clearTimeout(timer.current); ctl.current?.abort(); }; }, deps);
  return { data, error, loading, reload: load, setData };
}

export function useMedia(q: string) {
  const [m, setM] = useState(() => window.matchMedia(q).matches);
  useEffect(() => {
    const mq = window.matchMedia(q); const on = () => setM(mq.matches);
    mq.addEventListener("change", on); on();
    return () => mq.removeEventListener("change", on);
  }, [q]);
  return m;
}

/* ------------------------------------------------------------- primitives */

const TONE_ICON = { ok: Check, warn: AlertTriangle, danger: OctagonAlert, info: Info, neutral: CircleDashed, ai: Sparkles } as const;

/** Status is an icon and a word; colour only repeats what they already say. */
export function Chip({ tone = "neutral", children, title, icon }: { tone?: Tone; children: ReactNode; title?: string; icon?: ReactNode }) {
  const Icon = TONE_ICON[tone];
  return <span className={`chip tone-${tone}`} title={title}>{icon ?? <Icon size={13} strokeWidth={2.4} aria-hidden="true" />}{children}</span>;
}

/** Honest execution-mode label. Sample or fallback output is never styled as an AI model. */
export function ModeBadge({ mode, prefix }: { mode: string | null | undefined; prefix?: string }) {
  const m = MODE_LABEL[mode ?? ""] ?? { label: mode ? mode : "Not recorded", tone: "neutral" as Tone, hint: "No execution mode was recorded." };
  return <Chip tone={m.tone} title={m.hint}>{prefix ? `${prefix}: ` : ""}{m.label}</Chip>;
}

export function Card({ title, sub, actions, children, id, tone, label }: { title?: ReactNode; sub?: ReactNode; actions?: ReactNode; children: ReactNode; id?: string; tone?: "plain" | "accent"; label?: string }) {
  const hid = useId();
  return (
    <section className={`card ${tone === "accent" ? "accent" : ""}`} id={id} aria-labelledby={title ? hid : undefined} aria-label={!title ? label : undefined}>
      {(title || actions) && (
        <header className="card-h">
          <div><h2 id={hid}>{title}</h2>{sub && <p className="muted">{sub}</p>}</div>
          {actions && <div className="card-actions">{actions}</div>}
        </header>
      )}
      {children}
    </section>
  );
}

export function PageHead({ title, sub, back, actions, chips }: { title: ReactNode; sub?: ReactNode; back?: { label: string; onClick: () => void }; actions?: ReactNode; chips?: ReactNode }) {
  return (
    <div className="page-head">
      {back && <button className="btn sm ghost" onClick={back.onClick}>← {back.label}</button>}
      <div className="page-head-row">
        <div className="page-head-t"><h1>{title}</h1>{sub && <p className="muted">{sub}</p>}{chips && <div className="chip-row">{chips}</div>}</div>
        {actions && <div className="page-head-a">{actions}</div>}
      </div>
    </div>
  );
}

export function Metric({ label, value, hint, tone }: { label: string; value: ReactNode; hint?: ReactNode; tone?: Tone }) {
  return <div className={`metric ${tone ? `tone-${tone}` : ""}`}><span className="metric-l">{label}</span><b className="metric-v">{value}</b>{hint && <span className="metric-h">{hint}</span>}</div>;
}

export function Skeleton({ lines = 3, label = "Loading" }: { lines?: number; label?: string }) {
  return (
    <div className="skel" role="status" aria-busy="true" aria-label={label}>
      {Array.from({ length: lines }, (_, i) => <i key={i} style={{ width: `${92 - ((i * 17) % 40)}%` }} />)}
      <span className="sr-only">{label}…</span>
    </div>
  );
}

export function EmptyState({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return <div className="empty-s"><Inbox size={28} aria-hidden="true" /><b>{title}</b>{children && <p>{children}</p>}{action}</div>;
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="error-s" role="alert"><AlertTriangle size={18} aria-hidden="true" /><span>{message}</span>{onRetry && <button className="btn sm" onClick={onRetry}>Try again</button>}</div>
  );
}

export function Callout({ tone = "info", children, title }: { tone?: Tone; children: ReactNode; title?: string }) {
  return <div className={`callout tone-${tone}`} role="note">{title && <b>{title}</b>}<div>{children}</div></div>;
}

export function Spinner({ label }: { label?: string }) {
  return <span className="spin" role="status"><Loader2 size={15} aria-hidden="true" />{label ?? <span className="sr-only">Working</span>}</span>;
}

export type TabItem<T extends string> = { id: T; label: string; count?: number; hint?: string; icon?: ReactNode; group?: string };
export function Tabs<T extends string>({ items, value, onChange, label, vertical }: { items: TabItem<T>[]; value: T; onChange: (v: T) => void; label: string; vertical?: boolean }) {
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});
  useEffect(() => { const el = refs.current[value]; if (!vertical && el?.parentElement) el.parentElement.scrollTo({ left: el.offsetLeft - 60, behavior: "smooth" }); }, [value, vertical]);
  const key = (e: React.KeyboardEvent, i: number) => {
    const n = ["ArrowRight", "ArrowDown"].includes(e.key) ? i + 1 : ["ArrowLeft", "ArrowUp"].includes(e.key) ? i - 1 : e.key === "Home" ? 0 : e.key === "End" ? items.length - 1 : null;
    if (n === null) return;
    e.preventDefault();
    const t = items[(n + items.length) % items.length]; onChange(t.id); refs.current[t.id]?.focus();
  };
  return (
    <div className={vertical ? "vtabs" : "tabs2"} role="tablist" aria-label={label} aria-orientation={vertical ? "vertical" : undefined}>
      {items.map((t, i) => (
        <button key={t.id} ref={(el) => { refs.current[t.id] = el; }} role="tab" id={`tab-${t.id}`} data-group={vertical && t.group !== items[i - 1]?.group ? t.group : undefined} aria-selected={value === t.id} aria-controls={value === t.id ? `panel-${t.id}` : undefined} tabIndex={value === t.id ? 0 : -1} onKeyDown={(e) => key(e, i)} onClick={() => onChange(t.id)}>
          {t.icon}<span>{t.label}{vertical && t.hint && <small>{t.hint}</small>}</span>{t.count !== undefined && <span className="tab-n">{t.count}</span>}
        </button>
      ))}
    </div>
  );
}
export const Panel = ({ id, children }: { id: string; children: ReactNode }) => <div role="tabpanel" id={`panel-${id}`} aria-labelledby={`tab-${id}`} tabIndex={0} className="tabpanel">{children}</div>;

/** The eight real processing stages. `reached` comes from the API, never from a timer. */
export function StageTrack({ stages, current, message }: { stages: { name: string; reached: boolean }[]; current: string; message?: string }) {
  const list = stages.length ? stages : STAGES.map((n) => ({ name: n, reached: false }));
  return (
    <div>
      <ol className="track" aria-label="Processing stages">
        {list.map((s) => {
          const now = s.name === current;
          const done = s.reached && !now;
          return (
            <li key={s.name} className={now ? "now" : done ? "done" : ""} aria-current={now ? "step" : undefined}>
              <span className="track-dot" aria-hidden="true">{done ? <Check size={12} /> : now ? <Circle size={8} fill="currentColor" /> : null}</span>
              <span className="track-l">{s.name}<span className="sr-only">{now ? " (current stage)" : done ? " (done)" : " (not reached)"}</span></span>
            </li>
          );
        })}
      </ol>
      {message && <p className="track-msg" role="status"><b>{current}.</b> {message}</p>}
    </div>
  );
}

/** Horizontal bars for one measure. Every bar carries its number, so nothing depends on hovering. */
export function Bars({ items, max, label }: { items: { name: ReactNode; value: number; of?: number; note?: string; tone?: Tone }[]; max?: number; label: string }) {
  const top = max ?? Math.max(1, ...items.map((i) => i.value));
  return (
    <ul className="bars" aria-label={label}>{items.map((i, n) => (
      <li key={n} title={i.note}><span className="bar-n">{i.name}</span>
        <span className="bar-t" aria-hidden="true"><i data-zero={i.value === 0 || undefined} className={i.tone ? `f-${i.tone}` : ""} style={{ width: `${Math.min(100, (i.value / (i.of || top)) * 100)}%` }} /></span>
        <b>{i.value}{i.of !== undefined && <span className="muted"> / {i.of}</span>}</b></li>))}</ul>
  );
}

/** Parts of one whole. The legend always shows the word and the count beside the colour. */
export function SplitBar({ parts, label }: { parts: { name: string; value: number; tone: Tone }[]; label: string }) {
  const shown = parts.filter((p) => p.value > 0);
  if (!shown.length) return <p className="muted">Nothing recorded yet.</p>;
  return (
    <figure style={{ margin: 0 }} aria-label={label}>
      <div className="split-bar" aria-hidden="true">{shown.map((p) => <i key={p.name} className={`f-${p.tone}`} style={{ flexGrow: p.value }} title={`${p.name}: ${p.value}`} />)}</div>
      <ul className="legend">{shown.map((p) => <li key={p.name}><i className={`f-${p.tone}`} aria-hidden="true" />{p.name} <b>{p.value}</b></li>)}</ul>
    </figure>
  );
}

export type TimelineItem = { at: string; title: string; detail?: string; tone?: Tone; meta?: ReactNode };
export function Timeline({ items, label }: { items: TimelineItem[]; label: string }) {
  return (
    <ol className="timeline2" aria-label={label}>
      {items.map((e, i) => (
        <li key={i} className={`tone-${e.tone ?? "neutral"}`}>
          <span className="tl-dot" aria-hidden="true" />
          <div><div className="tl-t"><b>{e.title}</b>{e.meta}</div>{e.detail && <p className="muted">{e.detail}</p>}<time dateTime={e.at}>{fmtTime(e.at)}</time></div>
        </li>
      ))}
    </ol>
  );
}

export function CopyId({ value, label = "Copy" }: { value: string; label?: string }) {
  const [ok, setOk] = useState(false);
  return (
    <span className="copyid"><code>{value}</code>
      <button className="btn sm ghost" aria-label={`${label} ${value}`} onClick={async () => { try { await navigator.clipboard.writeText(value); setOk(true); window.setTimeout(() => setOk(false), 1500); } catch { /* clipboard blocked */ } }}>
        {ok ? <CheckCircle2 size={14} aria-hidden="true" /> : <Copy size={14} aria-hidden="true" />}<span className="sr-only">{ok ? "Copied" : label}</span>
      </button></span>
  );
}

/** Accessible modal: focus moves in, Tab stays inside, Escape closes, focus returns. */
export function Dialog({ title, onClose, children, wide }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  const hid = useId();
  useEffect(() => {
    const prev = document.activeElement as HTMLElement | null;
    const first = box.current?.querySelector<HTMLElement>("textarea, input, select, button:not(.dlg-x)");
    (first ?? box.current)?.focus();
    const k = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.stopPropagation(); onClose(); return; }
      if (e.key !== "Tab" || !box.current) return;
      const f = [...box.current.querySelectorAll<HTMLElement>("button:not(:disabled), input, textarea, select, a[href], [tabindex]:not([tabindex='-1'])")];
      if (!f.length) return;
      const a = f[0], z = f[f.length - 1];
      if (e.shiftKey && document.activeElement === a) { e.preventDefault(); z.focus(); }
      else if (!e.shiftKey && document.activeElement === z) { e.preventDefault(); a.focus(); }
    };
    document.addEventListener("keydown", k);
    return () => { document.removeEventListener("keydown", k); prev?.focus(); };
  }, [onClose]);
  return (
    <div className="dlg-scrim" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className={`dlg ${wide ? "wide" : ""}`} role="dialog" aria-modal="true" aria-labelledby={hid} ref={box} tabIndex={-1}>
        <div className="dlg-h"><h2 id={hid}>{title}</h2><button className="btn sm ghost dlg-x" aria-label="Close" onClick={onClose}><X size={16} aria-hidden="true" /></button></div>
        {children}
      </div>
    </div>
  );
}
