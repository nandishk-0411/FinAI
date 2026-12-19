import { useCallback, useEffect, useRef, useState } from "react";
import { FileUp, Play, Plus, Trash2 } from "lucide-react";
import { api, ApiError, OfflineError, type App, type OwnerApp, type Session } from "./api";
import Chat from "./Chat";
import { Status, fmtDate } from "./ui";

const ACCEPT = [".pdf", ".png", ".jpg", ".jpeg", ".json", ".txt"];
const MAX = 4 * 1024 * 1024; // direct upload cap; larger files need the signed-URL flow on a Supabase deployment
const err = (x: unknown) => x instanceof OfflineError ? "Service offline. Start FastAPI and try again." : x instanceof ApiError ? x.message : "Request failed.";
const STATUS: Record<string, string> = { draft: "Draft", in_review: "UNDER_REVIEW", needs_info: "ACTION_NEEDED", decided: "Decided" };

export default function Owner({ s, offline }: { s: Session; offline: boolean }) {
  const [apps, setApps] = useState<App[] | null>(null);
  const [sel, setSel] = useState<string | null>(null);
  const [det, setDet] = useState<OwnerApp | null>(null);
  const [name, setName] = useState("");
  const [journey, setJourney] = useState("full_onboarding");
  const [msg, setMsg] = useState<{ ok: boolean; t: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const pick = useRef<HTMLInputElement>(null);

  const loadList = useCallback(() => api.appList(s).then(setApps).catch((x) => setMsg({ ok: false, t: err(x) })), [s]);
  const loadDet = useCallback((id: string) => api.appOwner(s, id).then(setDet).catch((x) => setMsg({ ok: false, t: err(x) })), [s]);
  useEffect(() => { if (!offline) loadList(); }, [loadList, offline]);
  useEffect(() => { if (sel) loadDet(sel); else setDet(null); }, [sel, loadDet]);

  async function create(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setMsg(null);
    try { const a = await api.appCreate(s, name, journey); setName(""); await loadList(); setSel(a.id); } catch (x) { setMsg({ ok: false, t: err(x) }); } finally { setBusy(false); }
  }
  async function upload(files: File[]) {
    if (!sel) return;
    setMsg(null);
    for (const f of files) {
      const ext = f.name.slice(f.name.lastIndexOf(".")).toLowerCase();
      if (!ACCEPT.includes(ext)) { setMsg({ ok: false, t: `${f.name}: use PDF, PNG, JPG, TXT or JSON.` }); continue; }
      if (f.size > MAX) { setMsg({ ok: false, t: `${f.name} is over 4 MB. Please send a smaller or compressed copy.` }); continue; }
      try { await api.appUpload(s, sel, f); setMsg({ ok: true, t: `${f.name} saved.` }); } catch (x) { setMsg({ ok: false, t: `${f.name}: ${err(x)}` }); }
    }
    await Promise.all([loadDet(sel), loadList()]);
  }
  async function remove(id: string) {
    try { await api.appDeleteDoc(s, id); if (sel) await Promise.all([loadDet(sel), loadList()]); } catch (x) { setMsg({ ok: false, t: err(x) }); }
  }
  async function run() {
    if (!sel) return;
    setBusy(true); setMsg(null);
    try { await api.appAnalyze(s, sel); await Promise.all([loadDet(sel), loadList()]); setMsg({ ok: true, t: "Your documents were checked. See what is still needed below." }); }
    catch (x) { setMsg({ ok: false, t: err(x) }); } finally { setBusy(false); }
  }

  return (
    <div className="stack">
      <section className="card">
        <h2>Start an application</h2>
        <form className="row wrap" onSubmit={create}>
          <div style={{ flex: "2 1 220px" }}><label htmlFor="bn">Business name</label>
            <input id="bn" className="field" value={name} onChange={(e) => setName(e.target.value)} maxLength={120} required /></div>
          <div style={{ flex: "1 1 180px" }}><label htmlFor="jt">Journey</label>
            <select id="jt" className="field" value={journey} onChange={(e) => setJourney(e.target.value)}>
              <option value="full_onboarding">Full onboarding</option><option value="light_loan_review">Light loan review</option></select></div>
          <button className="btn primary" disabled={busy || offline || name.trim().length < 2}><Plus size={15} aria-hidden="true" /> Create</button>
        </form>
        <p className="t2">Use synthetic demo documents only.</p>
      </section>

      <section className="card">
        <h2>My applications</h2>
        <div className="tscroll"><table>
          <thead><tr><th>Business</th><th>Journey</th><th>Files</th><th>Status</th><th>Updated</th><th /></tr></thead>
          <tbody>
            {(apps ?? []).map((a) => (
              <tr key={a.id} className={a.id === sel ? "sel" : ""}>
                <td>{a.business_name}<br /><span className="t3 num">{a.id}</span></td><td>{a.journey_type.replace(/_/g, " ")}</td><td className="num">{a.documents}</td>
                <td><Status v={STATUS[a.status] ?? a.status} /></td><td>{fmtDate(a.updated_at)}</td>
                <td><button className="btn sm" onClick={() => setSel(a.id === sel ? null : a.id)}>{a.id === sel ? "Close" : "Open"}</button></td>
              </tr>))}
            {apps && !apps.length && <tr><td colSpan={6} className="t2">No applications yet. Create one above.</td></tr>}
            {!apps && <tr><td colSpan={6} className="t2">Loading…</td></tr>}
          </tbody>
        </table></div>
      </section>

      {sel && det && (<>
        <section className="card" aria-label="Documents">
          <h2>{det.application.business_name}: documents</h2>
          <div className="row wrap">
            <input ref={pick} type="file" multiple hidden accept={ACCEPT.join(",")} onChange={(e) => { upload(Array.from(e.target.files ?? [])); e.target.value = ""; }} />
            <button className="btn" onClick={() => pick.current?.click()} disabled={det.application.status === "decided"}><FileUp size={15} aria-hidden="true" /> Add files (up to 4 MB each)</button>
            <button className="btn primary" onClick={run} disabled={busy || !det.documents.length}><Play size={15} aria-hidden="true" /> {busy ? "Checking…" : "Check my documents"}</button>
          </div>
          <div className={msg?.ok ? "okmsg" : "err"} role={msg?.ok ? "status" : "alert"}>{msg?.t}</div>
          <ul className="files">
            {det.documents.map((d) => (
              <li key={d.id}><span>{d.original_filename}</span><span className="t3 num">{(d.size_bytes / 1024).toFixed(1)} KB</span>
                <button className="itile" aria-label={`Delete ${d.original_filename}`} onClick={() => remove(d.id)}><Trash2 size={14} /></button></li>))}
            {!det.documents.length && <li className="t2">No documents yet.</li>}
          </ul>
        </section>
        {det.reviewed && (
          <section className="card" aria-label="What is needed">
            <h2>What would help next</h2>
            {det.checklist.length ? <ul className="plain">{det.checklist.map((c) => <li key={c}>{c}</li>)}</ul> : <p className="t2">Nothing further is needed from you right now. The branch team is reviewing.</p>}
          </section>)}
        <Chat s={s} id={sel} mode="owner" />
      </>)}
    </div>
  );
}
