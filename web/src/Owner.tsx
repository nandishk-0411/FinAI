import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, BadgeCheck, Check, CheckCircle2, FilePlus2, Download, FileText, Folder, Hourglass, RefreshCw, Trash2, UploadCloud } from "lucide-react";
import { api, errText, isAbort, type App, type OwnerApp, type Session } from "./api";
import { JOURNEY, STAGE, STAGE_STEPS, fmtDate, fmtSize, fmtTime, ownerStage } from "./plain";
import { Empty, Hero, Pill, Stat, Stepper } from "./ui";
import Chat from "./Chat";
import { OwnerProcessing } from "./AiPanels";

type Item = { key: string; name: string; pct: number; error?: string };
const OK_EXT = /\.(pdf|png|jpe?g|txt)$/i;

export default function Owner({ s, offline, id, open }: { s: Session; offline: boolean; id: string | null; open: (id: string | null) => void }) {
  const [apps, setApps] = useState<App[] | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => api.appList(s).then(setApps).catch((x) => { if (!isAbort(x)) setErr(errText(x)); }), [s]);
  useEffect(() => { void load(); }, [load]);
  if (id) return <Detail s={s} id={id} offline={offline} onBack={() => { open(null); void load(); }} />;
  return <Start s={s} apps={apps} err={err} onOpen={open} onCreated={(a) => { setApps((x) => [a, ...(x ?? [])]); open(a.id); }} />;
}

function Start({ s, apps, err, onOpen, onCreated }: { s: Session; apps: App[] | null; err: string; onOpen: (id: string) => void; onCreated: (a: App) => void }) {
  const [name, setName] = useState(s.user.organization);
  const [journey, setJourney] = useState("full_onboarding");
  const [e, setE] = useState(""); const [busy, setBusy] = useState(false);
  async function create(ev: React.FormEvent) {
    ev.preventDefault(); setE(""); setBusy(true);
    try { onCreated(await api.appCreate(s, name.trim(), journey)); } catch (x) { setE(errText(x)); } finally { setBusy(false); }
  }
  const first = s.user.full_name.split(/\s+/)[0] || "there";
  const total = apps?.length ?? 0, papers = (apps ?? []).reduce((n, a) => n + a.documents, 0);
  const withBank = (apps ?? []).filter((a) => a.status === "in_review").length, decided = (apps ?? []).filter((a) => a.status === "decided").length;
  const J = [
    { id: "full_onboarding", tag: "Journey 1", t: "Full Business Onboarding", d: "Open a new relationship with the bank. Share your registration, licence, address and agreement papers." },
    { id: "light_loan_review", tag: "Journey 2", t: "Light-Paperwork Loan Review", d: "A quick loan look for existing customers. Share only what is needed: a recent bill, a statement or a licence." },
  ];
  return (
    <div className="stack">
      <Hero eyebrow="Business Owner" title={`Welcome, ${first}.`} sub="Share your papers once. We read them fairly, tell you what is missing in plain words, and a real bank officer makes the decision." kind="peach" />
      <div className="stat-row">
        <Stat Icon={Folder} n={total} label="Business files" tone="blue" />
        <Stat Icon={FileText} n={papers} label="Papers saved" tone="lilac" />
        <Stat Icon={Hourglass} n={withBank} label="With the bank team" tone="sun" />
        <Stat Icon={BadgeCheck} n={decided} label="Decision made" tone="mint" />
      </div>
      <form className="card" onSubmit={create}>
        <h2>Start something new</h2>
        <div className="jchoice" role="group" aria-label="What would you like to do">
          {J.map((j) => (
            <button type="button" key={j.id} className="jcard" aria-pressed={journey === j.id} onClick={() => setJourney(j.id)}>
              <span className="jcheck"><Check size={15} aria-hidden="true" /></span>
              <span className="jtag">{j.tag}</span><h3>{j.t}</h3><p>{j.d}</p>
            </button>
          ))}
        </div>
        <div className="row wrap" style={{ marginTop: 6 }}>
          <div className="grow"><label htmlFor="bn">Business name</label><input id="bn" className="field" value={name} onChange={(x) => setName(x.target.value)} required /></div>
          <button className="btn primary" disabled={busy || !name.trim()}><FilePlus2 size={16} aria-hidden="true" /> {busy ? "Starting…" : "Start"}</button>
        </div>
        <div className="err" role="alert">{e}</div>
      </form>
      <section className="card">
        <h2>My Business Files</h2>
        <div className="err" role="alert">{err}</div>
        {apps === null ? <p className="t2">Loading…</p> : apps.length === 0 ? <Empty title="Nothing here yet">Start above and your files will stay saved.</Empty> : (
          <div className="case-grid">{apps.map((a) => {
            const at = a.status === "decided" ? 4 : a.status === "in_review" ? 3 : a.documents ? 1 : 0;
            return (
              <article key={a.id} className="case-card">
                <header><div><span className="case-id">{JOURNEY[a.journey_type] ?? a.journey_type}</span><h3>{a.business_name}</h3></div><Pill p={ownerStage(a)} /></header>
                <Stepper at={at} labels={["Started", "Saved", "Checked", "Bank team"]} />
                <div className="case-meta"><span>{a.documents} paper{a.documents === 1 ? "" : "s"} saved</span><span>Started {fmtDate(a.created_at)}</span></div>
                <footer><span /><button className="btn sm primary" onClick={() => onOpen(a.id)}>Open <ArrowRight size={14} aria-hidden="true" /></button></footer>
              </article>
            );
          })}</div>
        )}
      </section>
    </div>
  );
}


function Detail({ s, id, offline, onBack }: { s: Session; id: string; offline: boolean; onBack: () => void }) {
  const [d, setD] = useState<OwnerApp | null>(null);
  const [items, setItems] = useState<Item[]>([]);
  const [over, setOver] = useState(false);
  const [err, setErr] = useState("");
  const [loadErr, setLoadErr] = useState("");
  const [analyzing, setAnalyzing] = useState(false);
  const pick = useRef<HTMLInputElement>(null);
  const ctl = useRef<AbortController | null>(null);
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; ctl.current?.abort(); }; }, []);

  // Newest request wins: an older response can never overwrite a newer one, and leaving the page aborts it.
  const load = useCallback(async () => {
    ctl.current?.abort();
    const c = new AbortController(); ctl.current = c;
    try { const v = await api.appOwner(s, id, c.signal); if (alive.current && ctl.current === c) { setD(v); setLoadErr(""); } }
    catch (x) { if (!isAbort(x) && alive.current) setLoadErr(errText(x)); }
  }, [s, id]);
  useEffect(() => { void load(); }, [load]);

  // Poll the server's own progress while anything is moving; stop as soon as it settles.
  const moving = analyzing || items.some((i) => !i.error && i.pct < 100) || d?.job.state === "running";
  useEffect(() => {
    if (!moving || offline) return;
    const t = window.setInterval(() => { void load(); }, 2000);
    return () => window.clearInterval(t);
  }, [moving, offline, load]);

  const patch = (key: string, p: Partial<Item>) => setItems((xs) => xs.map((i) => (i.key === key ? { ...i, ...p } : i)));
  const check = useCallback(async () => {
    setErr(""); setAnalyzing(true);
    try { await api.appAnalyze(s, id); }
    catch (x) { if (alive.current) setErr(errText(x)); }
    finally { if (alive.current) setAnalyzing(false); await load(); }
  }, [s, id, load]);

  async function upload(files: FileList | File[]) {
    setErr("");
    const list = Array.from(files);
    const fresh: Item[] = list.map((f, i) => ({ key: `${Date.now()}-${i}-${f.name}`, name: f.name, pct: 0 }));
    setItems((x) => [...fresh, ...x]);
    let saved = 0;
    for (let i = 0; i < list.length; i++) {
      const f = list[i], k = fresh[i].key;
      if (!OK_EXT.test(f.name)) { patch(k, { error: "Please use a PDF, PNG, JPG or text file." }); continue; }
      try { await api.appUpload(s, id, f, (pct) => patch(k, { pct })); saved++; setItems((xs) => xs.filter((x) => x.key !== k)); await load(); } // the saved file now lives on the server
      catch (x) { patch(k, { error: errText(x) }); }
    }
    if (saved) await check();
  }
  async function download(docId: string, name: string) {
    setErr("");
    try {
      const blob = await api.ownDocFile(s, id, docId);
      const href = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = href; a.download = name; document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(href), 10000);
    } catch (x) { setErr(errText(x)); }
  }
  async function remove(docId: string) {
    setErr("");
    try { await api.appDeleteDoc(s, docId); await load(); } catch (x) { setErr(errText(x)); }
  }
  if (!d) return <div className="stack"><button className="btn" onClick={onBack}><ArrowLeft size={15} /> Back</button><p className="t2" role="status">{loadErr || "Loading…"}</p>{loadErr && <button className="btn" onClick={() => void load()}>Try again</button>}</div>;
  const a = d.application;
  const needsCheck = d.documents.length > 0 && !analyzing && d.job.state !== "running" && (d.documents.some((f) => f.stage === "saved" || f.stage === "read_failed"));
  return (
    <div className="stack">
      <div className="row center wrap">
        <button className="btn sm" onClick={onBack}><ArrowLeft size={14} aria-hidden="true" /> All files</button>
        <h2 style={{ margin: 0 }}>{a.business_name}</h2><span className="t2">{JOURNEY[a.journey_type]}</span><Pill p={ownerStage(a)} />
      </div>
      {loadErr && <div className="err" role="alert">{loadErr} <button className="link" onClick={() => void load()}>Retry</button></div>}
      {d.decision && (
        <section className="card decision-note" role="status" aria-label="Decision">
          <h2><BadgeCheck size={18} aria-hidden="true" /> {d.decision.message}</h2>
          <p className="t2">Recorded {fmtTime(d.decision.recorded_at)} by a bank officer. A person made this decision, not the software.</p>
        </section>
      )}
      <div className="grid2">
        <section className="card">
          <h2>Upload your papers</h2>
          <div className={`dropzone ${over ? "over" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
            onDrop={(e) => { e.preventDefault(); setOver(false); if (e.dataTransfer.files.length) void upload(e.dataTransfer.files); }}>
            <UploadCloud size={30} aria-hidden="true" />
            <b>Drag and drop files here</b><span className="t2">PDF, PNG, JPG or text. Up to 10 MB each.</span>
            <button className="btn primary" disabled={offline || a.status === "decided"} onClick={() => pick.current?.click()}>Choose files</button>
            <input ref={pick} type="file" multiple hidden accept=".pdf,.png,.jpg,.jpeg,.txt" aria-label="Choose files to upload" onChange={(e) => { if (e.target.files?.length) void upload(e.target.files); e.target.value = ""; }} />
          </div>
          <div className="err" role="alert">{err}</div>
          {items.length > 0 && <ul className="files" aria-label="Files being sent">{items.map((i) => (
            <li key={i.key} style={{ display: "block" }}>
              <div className="row center"><b style={{ flex: 1, overflowWrap: "anywhere" }}>{i.name}</b>
                {i.error && <button className="btn sm" onClick={() => setItems((xs) => xs.filter((x) => x.key !== i.key))}>Dismiss</button>}</div>
              {i.error ? <div className="err" role="alert">Not saved: {i.error}</div>
                : <div className="bar" role="progressbar" aria-valuenow={i.pct} aria-valuemin={0} aria-valuemax={100} aria-label={`Sending ${i.name}`}><i style={{ width: `${i.pct}%` }} /></div>}
            </li>))}</ul>}
        </section>
        <section className="card">
          <h2>What We Need From You</h2>
          {d.decision?.outcome === "REQUEST_RESCAN" ? <p className="t2">Your reviewer asked for clearer or additional papers. Upload them above and read their message in the Help Chat.</p>
            : !d.reviewed ? <p className="t2">Upload your papers and we will tell you here if anything else is needed.</p>
            : d.checklist.length === 0 ? <p className="t2"><CheckCircle2 size={15} aria-hidden="true" /> Nothing else is needed right now. A bank officer will take it from here.</p>
              : <ul className="plain">{d.checklist.map((c) => <li key={c}>{c}</li>)}</ul>}
          <p className="hint">This list is a helpful guide. Only a bank officer can make a decision.</p>
        </section>
      </div>
      <section className="card">
        <div className="row center wrap"><h2 style={{ margin: 0 }}>My Saved Files</h2><span style={{ flex: 1 }} />
          {needsCheck && <button className="btn sm primary" disabled={offline} onClick={() => void check()}><RefreshCw size={14} aria-hidden="true" /> {d.job.state === "failed" || d.documents.some((f) => f.stage === "read_failed") ? "Retry checking" : "Check my files"}</button>}
          {(analyzing || d.job.state === "running") && <span className="t2" role="status"><Hourglass size={14} aria-hidden="true" /> Working on your files…</span>}</div>
        {d.documents.length === 0 ? <p className="t2">No files saved yet.</p> : (
          <ul className="files" aria-label="Your files and their progress">{d.documents.map((f) => {
            const st = STAGE[f.stage] ?? STAGE.saved;
            return (
              <li key={f.id} className="file-chip" style={{ display: "block" }}>
                <div className="row center wrap">
                  <span className="file-ico"><FileText size={18} aria-hidden="true" /></span>
                  <span style={{ flex: 1, minWidth: 0 }}><b>{f.original_filename}</b><br /><small className="t3">{fmtSize(f.size_bytes)} · saved {fmtDate(f.created_at)}</small></span>
                  <Pill p={{ label: st.label, tone: st.tone }} />
                  <button className="btn sm" aria-label={`Download ${f.original_filename}`} onClick={() => void download(f.id, f.original_filename)}><Download size={14} aria-hidden="true" /> Download</button>
                  <button className="btn sm danger" aria-label={`Delete ${f.original_filename}`} onClick={() => { if (confirm(`Delete ${f.original_filename}? Earlier checks will be cleared.`)) void remove(f.id); }}><Trash2 size={14} aria-hidden="true" /> Delete</button>
                </div>
                <ol className="steps" aria-label={`Progress for ${f.original_filename}`}>{STAGE_STEPS.map((n, k) => <li key={n} className={st.step > k || st.step === 4 ? "done" : st.step === k ? "on" : ""}>{n}</li>)}</ol>
                {f.stage_detail && <small className="t3">{f.stage_detail}{f.stage_at ? ` · ${fmtTime(f.stage_at)}` : ""}</small>}
                {f.stage === "read_failed" && <div><button className="btn sm" disabled={offline || analyzing} onClick={() => void check()}>Try reading again</button></div>}
              </li>);
          })}</ul>
        )}
      </section>
      <section className="card">
        <h2>Case timeline</h2>
        {d.timeline.length === 0 ? <p className="t2">Nothing has happened yet.</p> : (
          <ol className="timeline" aria-label="Case timeline">{[...d.timeline].reverse().filter((e) => e.detail).map((e, i) => (
            <li key={i}><time dateTime={e.at}>{fmtTime(e.at)}</time><span>{e.detail}</span></li>))}</ol>
        )}
      </section>
      <OwnerProcessing s={s} id={id} refresh={() => void load()} />
      <Chat s={s} id={id} mode="owner" offline={offline} />
    </div>
  );
}
