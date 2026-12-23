import { useEffect, useRef, useState } from "react";
import { Bot, Send, UserRound } from "lucide-react";
import { api, errText, type CaseDoc, type Citation, type CopilotMsg, type CopilotReply, type Session } from "./api";
import { FLAG_NOTE, fmtTime, titleCase } from "./plain";
import { Callout, Chip, EmptyState, ErrorState, ModeBadge, Skeleton, useLoad } from "./ds";

const QUICK = ["Which documents disagree with each other?", "Summarise the open issues in this case", "What should the owner be asked to send?"];

export function EvidenceChip({ c, docs, onOpen }: { c: Citation; docs: CaseDoc[]; onOpen: (c: Citation) => void }) {
  const name = docs.find((d) => d.document_id === c.document_id)?.filename ?? (c.type ? titleCase(c.type) : "document");
  return (
    <button type="button" className="ev-chip" onClick={() => onOpen(c)} title={c.text} aria-label={`Open evidence: ${name}, page ${c.page}${c.field ? `, ${titleCase(c.field)}` : ""}`}>
      <span>{name}</span><b>p.{c.page}</b>{c.field && <i>{titleCase(c.field)}</i>}
    </button>
  );
}

type Row = Pick<CopilotMsg, "id" | "role" | "body" | "citations" | "mode" | "flags" | "created_at"> & { insufficient?: boolean; draft?: string | null; local?: boolean };

/** Officer AI Copilot. Every answer carries its execution mode, cites case evidence the officer can open,
 *  and never decides. Customer drafts it creates stay drafts until the officer reviews and sends them. */
export default function Copilot({ s, id, docs, offline, onOpenEvidence, onOpenDrafts, changedAt }: { changedAt: string; s: Session; id: string; docs: CaseDoc[]; offline: boolean; onOpenEvidence: (c: Citation) => void; onOpenDrafts: () => void }) {
  const hist = useLoad(() => api.copilotLog(s, id), [s, id]);
  const [extra, setExtra] = useState<Row[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const base: Row[] = (hist.data?.messages ?? []).map((m) => ({ id: m.id, role: m.role, body: m.body, citations: m.citations, mode: m.mode, flags: m.flags, created_at: m.created_at }));
  const seen = new Set(base.map((m) => m.id));
  const rows = [...base, ...extra.filter((m) => !seen.has(m.id))];
  const shown = useRef<number | null>(null); // the saved history must not pull the page down when it opens
  useEffect(() => {
    if (hist.data === null) return;
    if (shown.current !== null && rows.length > shown.current) end.current?.scrollIntoView({ block: "nearest" });
    shown.current = rows.length;
  }, [hist.data, rows.length]);

  async function ask(q: string) {
    const body = q.trim();
    if (!body || busy) return;
    setBusy(true); setErr("");
    const mine: Row = { id: `local-${Date.now()}`, role: "officer", body, citations: [], mode: null, flags: [], created_at: new Date().toISOString(), local: true };
    setExtra((x) => [...x, mine]); setText("");
    try {
      const r: CopilotReply = await api.copilot(s, id, body);
      setExtra((x) => [...x.filter((m) => m.id !== mine.id), { ...mine, id: r.question_id, local: false }, { id: r.id, role: "assistant", body: r.answer, citations: r.citations, mode: r.mode, flags: r.flags, created_at: new Date().toISOString(), insufficient: r.insufficient_evidence, draft: r.draft_id }]);
      void hist.reload();
    } catch (x) { setExtra((e) => e.filter((m) => m.id !== mine.id)); setText(body); setErr(errText(x)); }
    finally { setBusy(false); }
  }

  return (
    <section className="copilot" aria-label="Officer AI Copilot">
      <header className="card-h"><div><h2><Bot size={16} aria-hidden="true" /> AI Copilot</h2><p className="muted">The Reply Assistant for this case. It cites evidence, never decides and never sends anything.</p></div></header>
      <div className="chat2" role="log" aria-live="polite" aria-label="Copilot conversation" tabIndex={0}>
        {hist.data === null && !hist.error ? <Skeleton lines={3} label="Loading copilot history" />
          : hist.error && !hist.data ? <ErrorState message={hist.error} onRetry={() => void hist.reload()} />
          : rows.length === 0 ? <EmptyState title="Ask the first question">The copilot searches this case's documents and records, and says so when it cannot find enough evidence.</EmptyState>
          : rows.map((m) => (
            <div key={m.id} className={`bubble2 ${m.role === "officer" ? "me" : "ai"}`}>
              <small>{m.role === "officer" ? <UserRound size={12} aria-hidden="true" /> : <Bot size={12} aria-hidden="true" />}{m.role === "officer" ? "You" : "Copilot"} · {fmtTime(m.created_at)}</small>{m.created_at < changedAt && <Chip tone="warn">Older answer: a document has changed since</Chip>}
              <p className="pre-line">{m.body}</p>
              {m.role === "assistant" && (
                <div className="bubble-meta">
                  <ModeBadge mode={m.mode ?? "unavailable"} />
                  {m.insufficient && <Chip tone="warn">Not enough evidence</Chip>}
                </div>
              )}
              {m.citations?.length > 0 && <div className="ev-row" aria-label="Evidence">{m.citations.map((c) => <EvidenceChip key={c.evidence_id} c={c} docs={docs} onOpen={onOpenEvidence} />)}</div>}
              {m.flags?.filter((f) => FLAG_NOTE[f]).map((f) => <p key={f} className="fine">{FLAG_NOTE[f]}</p>)}
              {m.draft && <Callout tone="info" title="Draft for you to review">The copilot prepared a customer message. It is a draft and is not sent. <button className="link" onClick={onOpenDrafts}>Review it in Communication</button>.</Callout>}
            </div>))}
        <div ref={end} />
      </div>
      <div className="chip-row" aria-label="Suggested questions">{QUICK.map((q) => <button key={q} className="btn sm" disabled={busy || offline} onClick={() => void ask(q)}>{q}</button>)}</div>
      <label htmlFor="cp-q">Ask about this case</label>
      <textarea id="cp-q" className="field" rows={2} value={text} maxLength={1000} onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void ask(text); } }} placeholder="For example: which documents disagree on the PAN?" />
      <div className="err" role="alert">{err}</div>
      <button className="btn primary" disabled={busy || offline || !text.trim()} onClick={() => void ask(text)}><Send size={15} aria-hidden="true" />{busy ? "Thinking…" : "Ask the copilot"}</button>
    </section>
  );
}
