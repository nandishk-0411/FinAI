import { useCallback, useEffect, useRef, useState } from "react";
import { Download, FileUp, Paperclip, X } from "lucide-react";
import { api, ApiError, OfflineError, type ClientView, type Session } from "./api";
import { Status, fmtDate } from "./ui";

const ACCEPT = [".pdf", ".png", ".jpg", ".jpeg", ".json", ".txt"];
const MAX = 10 * 1024 * 1024;
const err = (x: unknown) => x instanceof OfflineError ? "Service offline. Start FastAPI and try again." : x instanceof ApiError ? x.message : "Upload failed.";

export default function Client({ s, offline }: { s: Session; offline: boolean }) {
  const [list, setList] = useState<ClientView[] | null>(null);
  const [sel, setSel] = useState<string | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [over, setOver] = useState(false);
  const pick = useRef<HTMLInputElement>(null);

  const load = useCallback(() => api.myPackets(s).then(setList).catch((x) => setMsg({ ok: false, text: err(x) })), [s]);
  useEffect(() => { if (!offline) load(); }, [load, offline]);

  function add(incoming: File[]) {
    const bad = incoming.filter((f) => !ACCEPT.includes(f.name.slice(f.name.lastIndexOf(".")).toLowerCase()) || f.size > MAX);
    if (bad.length) setMsg({ ok: false, text: `Not added: ${bad.map((f) => f.name).join(", ")}. Use PDF, PNG, JPG, TXT or JSON up to 10 MB.` });
    else setMsg(null);
    setFiles((cur) => [...cur, ...incoming.filter((f) => !bad.includes(f))]);
  }
  async function send() {
    setBusy(true); setMsg(null);
    try {
      const v = await api.upload(s, files);
      setFiles([]); setSel(v.packet_id); await load();
      setMsg({ ok: true, text: `Uploaded ${v.files.length} file(s). Automatic checks are finished and your packet is in the officer queue.` });
    } catch (x) { setMsg({ ok: false, text: err(x) }); } finally { setBusy(false); }
  }
  async function dl(id: string, name: string) {
    try {
      const url = URL.createObjectURL(await api.download(s, id, name));
      const a = Object.assign(document.createElement("a"), { href: url, download: name }); a.click(); URL.revokeObjectURL(url);
    } catch (x) { setMsg({ ok: false, text: err(x) }); }
  }
  const cur = list?.find((p) => p.packet_id === sel);

  return (
    <div className="stack">
      <section className="card">
        <h2>Upload documents</h2>
        <p className="t2">PAN, GST, Udyam, shop licence, partnership deed and a utility bill. PDF, PNG, JPG, TXT or JSON, up to 10 MB each.</p>
        <div className={`dropzone ${over ? "over" : ""}`}
          onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
          onDrop={(e) => { e.preventDefault(); setOver(false); add(Array.from(e.dataTransfer.files)); }}>
          <FileUp size={22} aria-hidden="true" />
          <p>Drop files here, or</p>
          <input ref={pick} type="file" multiple hidden accept={ACCEPT.join(",")} onChange={(e) => { add(Array.from(e.target.files ?? [])); e.target.value = ""; }} />
          <button className="btn" onClick={() => pick.current?.click()}><Paperclip size={15} aria-hidden="true" /> Choose files</button>
        </div>
        {files.length > 0 && (
          <ul className="files" aria-label="Files to upload">
            {files.map((f, i) => (
              <li key={i}><span>{f.name}</span><span className="t3 num">{(f.size / 1024).toFixed(1)} KB</span>
                <button className="itile" aria-label={`Remove ${f.name}`} onClick={() => setFiles(files.filter((_, j) => j !== i))}><X size={14} /></button></li>
            ))}
          </ul>
        )}
        <label className="check"><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} /> These are synthetic demo files, not real business or personal documents.</label>
        <div className={msg?.ok ? "okmsg" : "err"} role={msg?.ok ? "status" : "alert"}>{msg?.text}</div>
        <button className="btn primary" disabled={!files.length || !ack || busy || offline} onClick={send}>{busy ? "Uploading and checking…" : `Upload ${files.length || ""} file${files.length === 1 ? "" : "s"}`.trim()}</button>
      </section>

      <section className="card">
        <h2>My packets</h2>
        <div className="tscroll"><table>
          <thead><tr><th>Packet</th><th>Uploaded</th><th>Files</th><th>Status</th><th /></tr></thead>
          <tbody>
            {(list ?? []).map((p) => (
              <tr key={p.packet_id} className={p.packet_id === sel ? "sel" : ""}>
                <td className="num">{p.packet_id}</td><td>{fmtDate(p.created_at)}</td><td className="num">{p.files.length}</td><td><Status v={p.status} /></td>
                <td><button className="btn sm" onClick={() => setSel(p.packet_id === sel ? null : p.packet_id)}>{p.packet_id === sel ? "Hide" : "Details"}</button></td>
              </tr>
            ))}
            {list && !list.length && <tr><td colSpan={5} className="t2">No packets yet. Upload your first documents above.</td></tr>}
            {!list && <tr><td colSpan={5} className="t2">Loading…</td></tr>}
          </tbody>
        </table></div>
      </section>

      {cur && (
        <section className="card" aria-label={`Details for ${cur.packet_id}`}>
          <h2>Packet {cur.packet_id}</h2>
          <p className="t2">{cur.message}</p>
          <ol className="tracker" aria-label="Progress">{cur.tracker.map((t) => <li key={t.step} className={t.done ? "done" : ""}>{t.step}<span className="sr-only">{t.done ? " (done)" : " (pending)"}</span></li>)}</ol>
          {cur.actions.length > 0 && <><h3>What you can do next</h3><ul className="plain">{cur.actions.map((a) => <li key={a}>{a}</li>)}</ul></>}
          <h3>Your files</h3>
          <ul className="files">{cur.files.map((n) => <li key={n}><span>{n}</span><button className="btn sm" onClick={() => dl(cur.packet_id, n)}><Download size={14} aria-hidden="true" /> Download</button></li>)}</ul>
        </section>
      )}
    </div>
  );
}
