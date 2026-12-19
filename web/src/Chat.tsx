import { useCallback, useEffect, useRef, useState } from "react";
import { Send, Siren } from "lucide-react";
import { api, ApiError, OfflineError, type Msg, type Session } from "./api";
import { fmtDate } from "./ui";

const err = (x: unknown) => x instanceof OfflineError ? "Service offline." : x instanceof ApiError ? x.message : "Request failed.";

/** One chat panel for both sides. Owners can escalate; officers see AI drafts they edit and send. */
export default function Chat({ s, id, mode }: { s: Session; id: string; mode: "owner" | "officer" }) {
  const [log, setLog] = useState<Msg[]>([]);
  const [text, setText] = useState("");
  const [e, setE] = useState("");
  const [busy, setBusy] = useState(false);
  const [edit, setEdit] = useState<Record<string, string>>({});
  const end = useRef<HTMLDivElement>(null);
  const load = useCallback(() => api.chatLog(s, id).then(setLog).catch((x) => setE(err(x))), [s, id]);
  useEffect(() => { load(); }, [load]);
  useEffect(() => { end.current?.scrollIntoView({ block: "nearest" }); }, [log]);

  async function ask(escalate = false) {
    if (!text.trim()) return;
    setBusy(true); setE("");
    try { await api.chatSend(s, id, text.trim(), escalate); setText(""); await load(); } catch (x) { setE(err(x)); } finally { setBusy(false); }
  }
  async function act(fn: () => Promise<unknown>) { setE(""); try { await fn(); await load(); } catch (x) { setE(err(x)); } }
  const shown = mode === "owner" ? log : log;
  return (
    <section className="card" aria-label="Chat">
      <h2>{mode === "owner" ? "Ask about your file" : "Case chat and reply drafts"}</h2>
      <p className="t2">{mode === "owner"
        ? "Answers come only from your own file. This assistant cannot approve anything and the branch officer makes every decision."
        : "Answers cite the case file. Drafts for the owner are held until you press Send."}</p>
      <div className="chat" role="log" aria-live="polite">
        {shown.map((m) => (
          <div key={m.id} className={`bubble ${m.sender_role}${m.is_draft ? " draft" : ""}`}>
            <small>{m.sender_role}{m.is_draft ? " · DRAFT for owner" : ""}{m.escalated_to_officer ? " · escalated" : ""} · {fmtDate(m.created_at)}</small>
            {m.is_draft && mode === "officer" ? (
              <>
                <textarea className="field" rows={3} value={edit[m.id] ?? m.body} onChange={(ev) => setEdit({ ...edit, [m.id]: ev.target.value })} />
                <div className="row">
                  <button className="btn sm" onClick={() => act(() => api.draftEdit(s, id, m.id, edit[m.id] ?? m.body))}>Save edit</button>
                  <button className="btn sm primary" onClick={() => act(async () => { if (edit[m.id] !== undefined) await api.draftEdit(s, id, m.id, edit[m.id]); await api.draftSend(s, id, m.id); })}><Send size={13} aria-hidden="true" /> Send to owner</button>
                </div>
              </>
            ) : <p>{m.body}</p>}
            {m.citations.length > 0 && <small>cites {m.citations.join(", ")}</small>}
          </div>
        ))}
        {!log.length && <p className="t2">No messages yet.</p>}
        <div ref={end} />
      </div>
      <label htmlFor={`chat-${mode}`} className="sr-only">Message</label>
      <textarea id={`chat-${mode}`} className="field" rows={2} maxLength={1000} value={text} onChange={(ev) => setText(ev.target.value)} placeholder={mode === "owner" ? "What do I still need to bring?" : "Why was this flagged?"} />
      <div className="err" role="alert">{e}</div>
      <div className="row">
        <button className="btn primary" disabled={!text.trim() || busy} onClick={() => ask(false)}><Send size={15} aria-hidden="true" /> Ask</button>
        {mode === "owner" && <button className="btn" disabled={!text.trim() || busy} onClick={() => ask(true)}><Siren size={15} aria-hidden="true" /> Escalate to officer</button>}
      </div>
    </section>
  );
}
