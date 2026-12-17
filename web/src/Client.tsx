import { useCallback, useEffect, useRef, useState } from "react";
import { CheckCircle2, ClipboardCheck, Circle, Mic, Paperclip, Send, Upload, Route, ChevronDown, X } from "lucide-react";
import { api, ApiError, OfflineError, type ClientView, type Session } from "./api";
import { GlassOrb } from "./ui";
import Shell from "./Shell";
import { useEntrance } from "./anim";

type Update = { text: string; at: string };
const ACCEPT = ".pdf,.png,.jpg,.jpeg,.json,.txt";
const STATUS_TEXT = { UNDER_REVIEW: "Under review", ACTION_NEEDED: "Action needed", APPROVED: "Approved" } as const;
const ago = (iso: string) => new Date(iso).toLocaleString([], { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
const hello = () => { const h = new Date().getHours(); return h < 12 ? "Good Morning" : h < 17 ? "Good Afternoon" : "Good Evening"; };

export default function Client({ s, offline, onLogout }: { s: Session; offline: boolean; onLogout: () => void }) {
  const ref = useEntrance("client");
  const store = `kycbot.client.${s.label}`;
  const saved = useRef<{ id: string | null; updates: Update[] }>(JSON.parse(localStorage.getItem(store) ?? '{"id":null,"updates":[]}'));
  const [tab, setTab] = useState("assistant");
  const [pid, setPid] = useState<string | null>(saved.current.id);
  const [updates, setUpdates] = useState<Update[]>(saved.current.updates);
  const [view, setView] = useState<ClientView | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [help, setHelp] = useState(false);
  const [all, setAll] = useState(false);
  const pick = useRef<HTMLInputElement>(null);

  const persist = (id: string | null, u: Update[]) => localStorage.setItem(store, JSON.stringify({ id, updates: u }));
  const push = useCallback((text: string, base: Update[]) => {
    const n = [{ text, at: new Date().toISOString() }, ...base];
    setUpdates(n); return n;
  }, []);

  useEffect(() => {
    if (!pid || tab !== "status") return;
    api.clientPacket(s, pid).then((v) => {
      setView(v);
      if (!updates.some((u) => u.text === `Status: ${STATUS_TEXT[v.status]}`)) {
        persist(pid, push(`Status: ${STATUS_TEXT[v.status]}`, updates));
      }
    }).catch((x) => setErr(x instanceof OfflineError ? "Service offline." : "Could not load your status."));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, pid]);

  async function send() {
    setErr(""); setBusy(true);
    try {
      const v = await api.upload(s, files);
      setView(v); setPid(v.packet_id); setFiles([]);
      persist(v.packet_id, push("Automatic checks finished", push(`Documents received (${files.length})`, updates)));
      setTab("status");
    } catch (x) {
      setErr(x instanceof OfflineError ? "Service offline. Start FastAPI and try again." : x instanceof ApiError ? x.message : "Upload failed.");
    } finally { setBusy(false); }
  }

  const shown = all ? updates : updates.slice(0, 4);
  return (
    <Shell entranceRef={ref} view={tab === "assistant" ? "Assistant" : "My Packet Status"} offline={offline}
      tabs={[{ id: "assistant", label: "Assistant Mode" }, { id: "status", label: "My Packet Status" }]} tab={tab} onTab={setTab}
      agents={busy ? 3 : 0} agentLabel="AI Agents Running" initials="MC" onLogout={onLogout}>
      {tab === "assistant" ? (
        <div className="hero">
          <GlassOrb />
          <div className="greet" data-a="fade">{hello()}, {s.label}</div>
          <h1 className="headline" aria-label="What do you need to upload?">
            {"What do you need to upload?".split(" ").map((w, i) => <span className="m" key={i}><span data-a="word">{w}</span></span>)}
          </h1>
          <p className="sub" data-a="settle">Add your business documents and we will check them for you. We will tell you in plain words if anything is missing.</p>

          <div className="hair composer" data-a="settle">
            <label className="sr-only" htmlFor="note">Notes for your upload</label>
            <textarea id="note" rows={2} placeholder="Attach your documents with the + button, then press send." />
            {files.length > 0 && (
              <div className="crow" aria-label="Attached files">
                {files.map((f, i) => (
                  <span key={i} className="chip file">{f.name}
                    <button aria-label={`Remove ${f.name}`} className="itile" style={{ width: 20, height: 20, minWidth: 20, minHeight: 20 }} onClick={() => setFiles(files.filter((_, j) => j !== i))}><X size={12} /></button>
                  </span>
                ))}
              </div>
            )}
            <div className="crow">
              <input ref={pick} type="file" multiple accept={ACCEPT} hidden onChange={(e) => { setFiles([...files, ...Array.from(e.target.files ?? [])]); e.target.value = ""; }} />
              <button className="itile" aria-label="Attach files (.pdf, .png, .jpg, .json, .txt)" title="Attach files" onClick={() => pick.current?.click()}><Paperclip size={16} /></button>
              <button className="chip" onClick={() => setTab("status")}>Status Check <ChevronDown size={12} /></button>
              <button className="chip" aria-expanded={help} onClick={() => setHelp(!help)}>Simple Help <ChevronDown size={12} /></button>
              <button className="itile" disabled title="Voice input is coming soon" aria-label="Voice input (coming soon)"><Mic size={16} /></button>
              <button className="send" aria-label="Send documents" disabled={!files.length || !ack || busy || offline} onClick={send}><Send size={15} /></button>
            </div>
          </div>
          {help && <p className="sub" style={{ marginBottom: 0 }}>Upload PAN, GST, Udyam, shop licence, partnership deed and a utility bill. PDF, photos and text files are fine.</p>}
          <label className="t2" style={{ fontSize: 13, display: "flex", gap: 8, alignItems: "center", marginTop: 12 }}>
            <input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} />
            These are synthetic demo files, not real business or personal documents.
          </label>
          <div className="err" role="alert" style={{ minHeight: 20 }}>{err}</div>

          <div className="cards3">
            {[
              [Upload, "Upload Documents", "Start Onboarding", "#2f6bff", () => pick.current?.click()],
              [ClipboardCheck, "Check Missing Items", "Fix Flagged Docs", "#7c48f0", () => setTab("status")],
              [Route, "Track Application", "Live Stepper", "#4a54f0", () => setTab("status")],
            ].map(([I, t, d, c, fn]) => {
              const Icon = I as typeof Upload;
              return (
                <button key={t as string} className="qcard" data-a="settle" onClick={fn as () => void}>
                  <span className="qicon" style={{ background: `${c}26`, color: "#cfd8ff" }}><Icon size={17} /></span>
                  <h3>{t as string}</h3><p>{d as string}</p>
                </button>
              );
            })}
          </div>

          <section className="tree" data-a="tree" aria-label="Recent updates">
            <h2>Recent Updates</h2>
            {shown.length ? (
              <ol>{shown.map((u, i) => <li key={i}><span>{u.text}</span><time dateTime={u.at}>{ago(u.at)}</time></li>)}</ol>
            ) : <p className="t2" style={{ fontSize: 13, margin: 0 }}>Nothing yet. Updates appear here after your first upload.</p>}
            {updates.length > 4 && !all && <button className="link" onClick={() => setAll(true)}>See More →</button>}
          </section>
        </div>
      ) : (
        <div className="hero" style={{ textAlign: "left", alignItems: "stretch" }}>
          <div className="card" data-a="settle" style={{ marginTop: 8 }}>
            {!view ? <p className="t2" style={{ margin: 0 }}>{err || (pid ? "Loading your status…" : "You have not uploaded anything yet.")}</p> : (
              <>
                <h2 style={{ fontSize: 18 }}>{STATUS_TEXT[view.status]}</h2>
                <p className="t2" style={{ marginTop: 0 }}>{view.message}</p>
                <ol style={{ listStyle: "none", padding: 0, margin: "16px 0" }} aria-label="Progress">
                  {view.tracker.map((t) => (
                    <li key={t.step} style={{ display: "flex", gap: 10, alignItems: "center", padding: "6px 0", color: t.done ? "#fff" : "#8c8c8c" }}>
                      {t.done ? <CheckCircle2 size={18} color="#5b8bff" aria-label="Done" /> : <Circle size={18} aria-label="Pending" />}{t.step}
                    </li>
                  ))}
                </ol>
                {view.actions.length > 0 && (
                  <><h3>What you can do next</h3><ul style={{ margin: 0, paddingLeft: 18, lineHeight: 1.7 }}>{view.actions.map((a) => <li key={a}>{a}</li>)}</ul></>
                )}
              </>
            )}
          </div>
          <button className="btn primary" style={{ marginTop: 14, alignSelf: "flex-start" }} onClick={() => setTab("assistant")}><Upload size={15} /> Upload more documents</button>
        </div>
      )}
    </Shell>
  );
}
