import { useCallback, useEffect, useRef, useState } from "react";
import { Send, UserRound } from "lucide-react";
import { api, errText, type Msg, type Session } from "./api";
import { fmtDate } from "./plain";

/** Owner side: Help Chat with an optional "Ask a Bank Officer". Officer side: drafts to edit and send. */
export default function Chat({ s, id, mode, offline }: { s: Session; id: string; mode: "owner" | "officer"; offline?: boolean }) {
  const [log, setLog] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [e, setE] = useState("");
  const [ok, setOk] = useState("");
  const [busy, setBusy] = useState(false);
  const [edit, setEdit] = useState<Record<string, string>>({});
  const end = useRef<HTMLDivElement>(null);
  const load = useCallback(() => api.chatLog(s, id).then(setLog).catch((x) => setE(errText(x))), [s, id]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { end.current?.scrollIntoView({ block: "nearest" }); }, [log]);

  async function ask(escalate: boolean, preset?: string) {
    const q = (preset ?? text).trim();
    if (!q) return;
    setBusy(true); setE(""); setOk("");
    try {
      const r = await api.chatSend(s, id, q, escalate);
      setText("");
      if (r.escalated || escalate) setOk("Your question has gone to a bank officer. You will see their reply here.");
      await load();
    } catch (x) { setE(errText(x)); } finally { setBusy(false); }
  }
  async function act(fn: () => Promise<unknown>, done = "") { setE(""); setOk(""); try { await fn(); setOk(done); await load(); } catch (x) { setE(errText(x)); } }

  const quick = mode === "owner" ? ["What papers are still missing?", "Where is my file right now?", "What happens next?"] : ["Why was this flagged?", "Summarise this case", "What should I ask on the call?"];
  const enter = (ev: React.KeyboardEvent) => { if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); if (!busy && !offline) ask(false); } };
  return (
    <section className="card" aria-label={mode === "owner" ? "Help Chat" : "Case chat"}>
      <h2>{mode === "owner" ? "Help Chat" : "Case Chat & Draft Replies"}</h2>
      <p className="t2">{mode === "owner"
        ? "Ask anything about your file. Answers come from your own documents. A bank officer makes every decision."
        : "Owner questions and suggested replies with sources. Edit a draft, then send it. Nothing reaches the owner until you do."}</p>
      <div className="chat" role="log" aria-live="polite">
        {log.length === 0 && <p className="hint">No messages yet.</p>}
        {log.map((m) => {
          const mine = m.sender_role === s.user.role;
          return (
            <div key={m.id} className={`bubble ${mine ? "me" : ""} ${m.is_draft ? "draft" : ""}`}>
              <small>{m.sender_role === "owner" ? "Owner" : m.sender_role === "officer" ? "Bank Officer" : "Assistant"}{m.is_draft ? " · draft, not sent" : ""}{m.escalated_to_officer ? " · asked for an officer" : ""} · {fmtDate(m.created_at)}</small>
              {mode === "officer" && m.is_draft ? (
                <>
                  <textarea className="field" rows={4} aria-label="Edit draft reply" value={edit[m.id] ?? m.body} onChange={(x) => setEdit({ ...edit, [m.id]: x.target.value })} />
                  <div className="row" style={{ marginTop: 8 }}>
                    <button className="btn sm" onClick={() => act(() => api.draftEdit(s, id, m.id, edit[m.id] ?? m.body), "Draft saved.")}>Save draft</button>
                    <button className="btn sm primary" onClick={() => act(async () => { if (edit[m.id] !== undefined && edit[m.id] !== m.body) await api.draftEdit(s, id, m.id, edit[m.id]); await api.draftSend(s, id, m.id); }, "Sent to the owner.")}><Send size={14} aria-hidden="true" /> Send to Owner</button>
                  </div>
                </>
              ) : <p>{m.body}</p>}
              {m.citations?.length > 0 && <small>Sources: {m.citations.join(", ")}</small>}
            </div>
          );
        })}
        <div ref={end} />
      </div>
      <div className="err" role="alert">{e}</div><div className="okmsg" role="status">{ok}</div>
      <div className="chips" aria-label="Quick questions" style={{ marginBottom: 10 }}>{quick.map((q) => <button key={q} type="button" className="chip" disabled={busy || offline} onClick={() => ask(false, q)}>{q}</button>)}</div>
      {mode === "owner" ? (
        <>
          <label htmlFor="q">Your question</label>
          <textarea id="q" className="field" rows={2} value={text} onChange={(x) => setText(x.target.value)} onKeyDown={enter} placeholder="Type your question. Press Enter to send." />
          <div className="row wrap" style={{ marginTop: 10 }}>
            <button className="btn primary" disabled={busy || !text.trim() || offline} onClick={() => ask(false)}><Send size={15} aria-hidden="true" /> {busy ? "Sending…" : "Ask"}</button>
            <button className="btn" disabled={busy || !text.trim() || offline} onClick={() => ask(true)}><UserRound size={15} aria-hidden="true" /> Ask a Bank Officer</button>
          </div>
        </>
      ) : (
        <>
          <label htmlFor="oq">Ask about this case</label>
          <textarea id="oq" className="field" rows={2} value={text} onChange={(x) => setText(x.target.value)} onKeyDown={enter} placeholder="Ask about this case. Press Enter to send." />
          <button className="btn primary" style={{ marginTop: 10 }} disabled={busy || !text.trim() || offline} onClick={() => ask(false)}>{busy ? "Thinking…" : "Ask the case"}</button>
        </>
      )}
    </section>
  );
}
