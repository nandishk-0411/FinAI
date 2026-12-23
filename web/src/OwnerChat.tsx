import { useEffect, useRef, useState } from "react";
import { Bot, Send, UserRound } from "lucide-react";
import { api, errText, type Msg, type Session } from "./api";
import { fmtTime } from "./plain";
import { Card, EmptyState, ErrorState, Skeleton, useLoad } from "./ds";

const QUICK = ["What documents are still missing?", "Where is my application right now?", "What happens next?"];
const who = (m: Msg) => (m.sender_role === "owner" ? "You" : m.sender_role === "officer" ? "Your KYC officer" : m.automatic ? "KYCBOT, automatic update" : "KYCBOT, Reply Assistant");

/** Persistent help chat: the full history is loaded from the server every time the page opens. */
export default function OwnerChat({ s, id, offline }: { s: Session; id: string; offline: boolean }) {
  const log = useLoad(() => api.ownerChatLog(s, id), [s, id], () => 15000);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const end = useRef<HTMLDivElement>(null);
  const msgs = (log.data ?? []).filter((m) => !m.is_draft);
  const shown = useRef<number | null>(null); // the saved history must not pull the page down when it opens
  useEffect(() => {
    if (log.data === null) return;
    if (shown.current !== null && msgs.length > shown.current) end.current?.scrollIntoView({ block: "nearest" });
    shown.current = msgs.length;
  }, [log.data, msgs.length]);

  async function ask(q: string) {
    const body = q.trim();
    if (!body || busy) return;
    setBusy(true); setErr("");
    try { await api.ownerChat(s, id, body); setText(""); await log.reload(); }
    catch (x) { setErr(errText(x)); } finally { setBusy(false); }
  }
  return (
    <Card title="Ask for help" sub="The Reply Assistant answers from your own application. It never makes the decision." id="chat">
      <div className="chat2" role="log" aria-live="polite" aria-label="Chat history" tabIndex={0}>
        {log.data === null && !log.error ? <Skeleton lines={3} label="Loading chat" />
          : log.error && !log.data ? <ErrorState message={log.error} onRetry={() => void log.reload()} />
          : msgs.length === 0 ? <EmptyState title="No messages yet">Ask a question below. Your conversation is saved with this application.</EmptyState>
          : msgs.map((m) => (
            <div key={m.id} className={`bubble2 ${m.sender_role === "owner" ? "me" : m.sender_role === "assistant" ? "ai" : ""}`}>
              <small>{m.sender_role === "assistant" ? <Bot size={12} aria-hidden="true" /> : <UserRound size={12} aria-hidden="true" />}{who(m)} · {fmtTime(m.created_at)}</small>
              <p>{m.body}</p>
            </div>))}
        <div ref={end} />
      </div>
      <div className="chip-row" aria-label="Quick questions">{QUICK.map((q) => <button key={q} type="button" className="btn sm" disabled={busy || offline} onClick={() => void ask(q)}>{q}</button>)}</div>
      <label htmlFor="owner-q">Your question</label>
      <textarea id="owner-q" className="field" rows={2} value={text} maxLength={1000} onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void ask(text); } }} placeholder="Type your question. Please do not include ID numbers." />
      <div className="err" role="alert">{err}</div>
      <button className="btn primary" disabled={busy || offline || !text.trim()} onClick={() => void ask(text)}><Send size={15} aria-hidden="true" />{busy ? "Sending…" : "Ask"}</button>
    </Card>
  );
}
