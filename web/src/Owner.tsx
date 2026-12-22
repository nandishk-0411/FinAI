import { Suspense, lazy, useState } from "react";
import { ArrowRight, FilePlus2, FileText } from "lucide-react";
import { api, errText, type OwnerListItem, type Session } from "./api";
import { fmtDate, stageTone } from "./plain";
import { Card, Chip, EmptyState, ErrorState, Skeleton, useLoad } from "./ds";

const OwnerCase = lazy(() => import("./OwnerCase"));

export default function Owner({ s, offline, id, open }: { s: Session; offline: boolean; id: string | null; open: (id: string | null) => void }) {
  if (id) return <Suspense fallback={<Skeleton lines={6} label="Opening application" />}><OwnerCase key={id} s={s} id={id} offline={offline} onBack={() => open(null)} /></Suspense>;
  return <OwnerHome s={s} offline={offline} open={open} />;
}

function OwnerHome({ s, offline, open }: { s: Session; offline: boolean; open: (id: string) => void }) {
  const list = useLoad((signal) => api.ownerList(s, signal), [s], (d) => (d?.some((a) => ["queued", "reading", "checking", "investigation"].includes(a.stage_slug)) ? 4000 : null));
  const [name, setName] = useState(s.user.organization);
  const [entity, setEntity] = useState("proprietorship");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  async function create(ev: React.FormEvent) {
    ev.preventDefault(); setErr(""); setBusy(true);
    try { const a = await api.appCreate(s, name.trim(), entity); open(a.id); }
    catch (x) { setErr(errText(x)); } finally { setBusy(false); }
  }
  const apps = list.data ?? [];
  const needs = apps.filter((a) => a.outstanding_requirements > 0 && a.stage_slug !== "completed").sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  return (
    <div className="k-stack" style={{ gap: 30 }}>
      <div className="hello"><h1>Your applications</h1><p>Send your business papers once. You will see what was read, what is still missing, and what a KYC officer decided.</p></div>
      {list.error && !list.data ? <ErrorState message={list.error} onRetry={() => void list.reload()} />
        : list.data === null ? <Skeleton lines={5} label="Loading your applications" />
        : apps.length === 0 ? <EmptyState title="No applications yet">Start one below. It stays saved if you leave.</EmptyState>
        : (
          <>
            {needs.length > 0 ? (
              <section className="attn" aria-label="Needs your attention"><div><h2>{needs[0].business_name} needs something from you</h2><p>{needs[0].outstanding_requirements} item{needs[0].outstanding_requirements === 1 ? "" : "s"} to send or replace.{needs.length > 1 ? ` ${needs.length - 1} other application${needs.length > 2 ? "s" : ""} also need${needs.length > 2 ? "" : "s"} you.` : ""}</p></div>
                <button className="btn primary" onClick={() => open(needs[0].application_id)}>See what is needed <ArrowRight size={16} aria-hidden="true" /></button></section>
            ) : <section className="attn calm" aria-label="Nothing needed"><div><h2>Nothing is waiting on you</h2><p>We will notify you when an application moves or a file needs another copy.</p></div></section>}
            <ul className="files" aria-label="Your applications">{apps.map((a) => <Folder key={a.application_id} a={a} onOpen={() => open(a.application_id)} />)}</ul>
          </>
        )}
      {list.error && list.data && <ErrorState message={`Could not refresh: ${list.error}`} onRetry={() => void list.reload()} />}
      <Card title="Start a new application" sub="Two answers now. You add the documents on the next screen, in any order.">
        <form className="start" onSubmit={create}>
          <div>
            <label htmlFor="bn">Business name</label><input id="bn" className="field" value={name} onChange={(e) => setName(e.target.value)} required maxLength={120} />
            <fieldset className="kinds"><legend>What kind of business is it?</legend>
              {KINDS.map((k) => <label key={k.id}><input type="radio" name="kind" value={k.id} checked={entity === k.id} onChange={() => setEntity(k.id)} />{k.label}</label>)}</fieldset>
            <button className="btn primary" disabled={busy || offline || !name.trim()}><FilePlus2 size={16} aria-hidden="true" />{busy ? "Starting…" : "Start application"}</button>
            <div className="err" role="alert">{err}</div>
          </div>
          <div className="bring" aria-live="polite"><h3>Keep these ready</h3><ul>{KINDS.find((k) => k.id === entity)!.docs.map((x) => <li key={x}><FileText size={16} aria-hidden="true" />{x}</li>)}</ul>
            <p className="fine">PDF, PNG, JPG or text, up to 10 MB each. Clear phone photos are fine. This is a demo: use made-up papers only.</p></div>
        </form>
      </Card>
    </div>
  );
}

const BASE_DOCS = ["PAN card", "GST registration certificate", "Bank statement"];
const KINDS = [
  { id: "proprietorship", label: "Sole proprietorship", docs: BASE_DOCS },
  { id: "partnership", label: "Partnership", docs: [...BASE_DOCS, "Partnership deed"] },
  { id: "private_limited", label: "Private limited company", docs: [...BASE_DOCS, "Certificate of incorporation"] },
];

function Folder({ a, onOpen }: { a: OwnerListItem; onOpen: () => void }) {
  return (
    <li className="casef">
      <div><h3>{a.business_name}</h3><code className="muted">{a.application_id}</code>
        <div className="chip-row"><Chip tone={stageTone(a.stage_slug)}>{a.stage}</Chip>{a.outstanding_requirements > 0 && <Chip tone="warn">{a.outstanding_requirements} need{a.outstanding_requirements === 1 ? "s" : ""} you</Chip>}</div></div>
      <div className="casef-f">
        <div className="muted"><span>{a.documents} document{a.documents === 1 ? "" : "s"}</span><span>{a.assigned_officer ?? "Officer being assigned"}</span><span>Updated {fmtDate(a.updated_at)}</span></div>
        <button className="btn sm" onClick={onOpen} aria-label={`Open application ${a.application_id}`}>Open <ArrowRight size={14} aria-hidden="true" /></button></div>
    </li>
  );
}
