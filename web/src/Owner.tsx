import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, BadgeCheck, Check, CheckCircle2, FilePlus2, FileText, Folder, Hourglass, Trash2, UploadCloud } from "lucide-react";
import { api, errText, type App, type OwnerApp, type Session } from "./api";
import { JOURNEY, fmtDate, fmtSize, ownerStage } from "./plain";
import { Empty, Hero, Pill, Stat, Stepper } from "./ui";
import Chat from "./Chat";

const STEPS = ["Saved", "Reading", "Checked", "Ready"] as const;
type Item = { key: string; name: string; pct: number; step: number; error?: string };
const OK_EXT = /\.(pdf|png|jpe?g|txt)$/i;

export default function Owner({ s, offline }: { s: Session; offline: boolean }) {
  const [apps, setApps] = useState<App[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [err, setErr] = useState("");
  const load = useCallback(() => api.appList(s).then(setApps).catch((x) => setErr(errText(x))), [s]);
  useEffect(() => { load(); }, [load]);
  if (open) return <Detail s={s} id={open} offline={offline} onBack={() => { setOpen(null); load(); }} />;
  return <Start s={s} apps={apps} err={err} onOpen={setOpen} onCreated={(a) => { setApps((x) => [a, ...(x ?? [])]); setOpen(a.id); }} />;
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
  const pick = useRef<HTMLInputElement>(null);
  const load = useCallback(() => api.appOwner(s, id).then(setD).catch((x) => setErr(errText(x))), [s, id]);
  useEffect(() => { load(); }, [load]);

  const patch = (key: string, p: Partial<Item>) => setItems((xs) => xs.map((i) => (i.key === key ? { ...i, ...p } : i)));
  async function upload(files: FileList | File[]) {
    setErr("");
    const list = Array.from(files);
    const fresh: Item[] = list.map((f, i) => ({ key: `${Date.now()}-${i}-${f.name}`, name: f.name, pct: 0, step: -1 }));
    setItems((x) => [...fresh, ...x]);
    let any = false;
    for (let i = 0; i < list.length; i++) {
      const f = list[i], k = fresh[i].key;
      if (!OK_EXT.test(f.name)) { patch(k, { error: "Please use a PDF, PNG, JPG or text file." }); continue; }
      try {
        await api.appUpload(s, id, f, (pct) => patch(k, { pct }));
        patch(k, { pct: 100, step: 0 }); any = true; await load();
      } catch (x) { patch(k, { error: errText(x) }); }
    }
    if (!any) return;
    // Reading + checking happen on the server in one pass; show honest stages around the real call.
    const ks = fresh.filter((_, i) => OK_EXT.test(list[i].name)).map((i) => i.key);
    ks.forEach((k) => patch(k, { step: 1 }));
    try { await api.appAnalyze(s, id); ks.forEach((k) => patch(k, { step: 2 })); await load(); ks.forEach((k) => patch(k, { step: 3 })); }
    catch (x) { ks.forEach((k) => patch(k, { error: `Saved, but reading failed: ${errText(x)}` })); }
  }
  async function remove(docId: string) {
    setErr("");
    try { await api.appDeleteDoc(s, docId); await load(); await api.appAnalyze(s, id).then(load).catch(() => undefined); } catch (x) { setErr(errText(x)); }
  }
  if (!d) return <div className="stack"><button className="btn" onClick={onBack}><ArrowLeft size={15} /> Back</button><p className="t2" role="status">{err || "Loading…"}</p></div>;
  const a = d.application;
  return (
    <div className="stack">
      <div className="row center wrap">
        <button className="btn sm" onClick={onBack}><ArrowLeft size={14} aria-hidden="true" /> All files</button>
        <h2 style={{ margin: 0 }}>{a.business_name}</h2><span className="t2">{JOURNEY[a.journey_type]}</span><Pill p={ownerStage(a)} />
      </div>
      <div className="grid2">
        <section className="card">
          <h2>Upload your papers</h2>
          <div className={`dropzone ${over ? "over" : ""}`} onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
            onDrop={(e) => { e.preventDefault(); setOver(false); if (e.dataTransfer.files.length) upload(e.dataTransfer.files); }}>
            <UploadCloud size={30} aria-hidden="true" />
            <b>Drag and drop files here</b><span className="t2">PDF, PNG, JPG or text. Up to 10 MB each.</span>
            <button className="btn primary" disabled={offline} onClick={() => pick.current?.click()}>Choose files</button>
            <input ref={pick} type="file" multiple hidden accept=".pdf,.png,.jpg,.jpeg,.txt" aria-label="Choose files to upload" onChange={(e) => { if (e.target.files?.length) upload(e.target.files); e.target.value = ""; }} />
          </div>
          <div className="err" role="alert">{err}</div>
          {items.length > 0 && <ul className="files" aria-label="Upload progress">{items.map((i) => (
            <li key={i.key} style={{ display: "block" }}>
              <div className="row center"><b style={{ flex: 1, overflowWrap: "anywhere" }}>{i.name}</b>{i.step === 3 && <CheckCircle2 size={16} aria-label="Ready" color="#16A34A" />}</div>
              {i.error ? <div className="err" role="alert">{i.error}</div> : (<>
                {i.step < 0 && <div className="bar" role="progressbar" aria-valuenow={i.pct} aria-valuemin={0} aria-valuemax={100} aria-label={`Uploading ${i.name}`}><i style={{ width: `${i.pct}%` }} /></div>}
                <ol className="steps">{STEPS.map((n, k) => <li key={n} className={i.step > k || i.step === 3 ? "done" : i.step === k ? "on" : ""}>{n}</li>)}</ol>
              </>)}
            </li>))}</ul>}
        </section>
        <section className="card">
          <h2>What We Need From You</h2>
          {!d.reviewed ? <p className="t2">Upload your papers and we will tell you here if anything else is needed.</p>
            : d.checklist.length === 0 ? <p className="t2"><CheckCircle2 size={15} aria-hidden="true" /> Nothing else is needed right now. A bank officer will take it from here.</p>
              : <ul className="plain">{d.checklist.map((c) => <li key={c}>{c}</li>)}</ul>}
          <p className="hint">This list is a helpful guide. Only a bank officer can make a decision.</p>
        </section>
      </div>
      <section className="card">
        <h2>My Saved Files</h2>
        {d.documents.length === 0 ? <p className="t2">No files saved yet.</p> : (
          <ul className="files">{d.documents.map((f) => (
            <li key={f.id} className="file-chip"><span className="file-ico"><FileText size={18} aria-hidden="true" /></span><span><b>{f.original_filename}</b><br /><small className="t3">{fmtSize(f.size_bytes)} · saved {fmtDate(f.created_at)}</small></span>
              <button className="btn sm danger" aria-label={`Delete ${f.original_filename}`} onClick={() => { if (confirm(`Delete ${f.original_filename}? This cannot be undone.`)) remove(f.id); }}><Trash2 size={14} aria-hidden="true" /> Delete</button></li>
          ))}</ul>
        )}
      </section>
      <Chat s={s} id={id} mode="owner" offline={offline} />
    </div>
  );
}
