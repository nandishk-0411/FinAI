import { Suspense, lazy, useState } from "react";
import { ArrowRight, FilePlus2 } from "lucide-react";
import { api, errText, type OwnerListItem, type Session } from "./api";
import { fmtDate, stageTone } from "./plain";
import { Card, Chip, EmptyState, ErrorState, PageHead, Skeleton, Metric, useLoad } from "./ds";

const OwnerCase = lazy(() => import("./OwnerCase"));

export default function Owner({ s, offline, id, open }: { s: Session; offline: boolean; id: string | null; open: (id: string | null) => void }) {
  if (id) return <Suspense fallback={<Skeleton lines={6} label="Opening application" />}><OwnerCase s={s} id={id} offline={offline} onBack={() => open(null)} /></Suspense>;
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
  const active = apps.filter((a) => a.stage_slug !== "completed").length;
  const waiting = apps.reduce((n, a) => n + a.outstanding_requirements, 0);
  return (
    <div className="k-stack">
      <PageHead title="Your applications" sub="Share your business documents once. We read them, tell you exactly what is missing, and a KYC officer makes the decision." />
      {list.data && (
        <div className="metrics" aria-label="Summary">
          <Metric label="Applications" value={apps.length} />
          <Metric label="In progress" value={active} />
          <Metric label="Items needing you" value={waiting} tone={waiting ? "warn" : undefined} />
          <Metric label="Completed" value={apps.length - active} tone={apps.length - active ? "ok" : undefined} />
        </div>
      )}
      <Card title="Start a new application" sub="Full business onboarding. You can add documents on the next screen.">
        <form className="inline-form" onSubmit={create}>
          <div className="grow"><label htmlFor="bn">Business name</label><input id="bn" className="field" value={name} onChange={(e) => setName(e.target.value)} required maxLength={120} /></div>
          <div><label htmlFor="et">Business type</label>
            <select id="et" className="field" value={entity} onChange={(e) => setEntity(e.target.value)}>
              <option value="proprietorship">Sole proprietorship</option><option value="partnership">Partnership</option><option value="private_limited">Private limited company</option>
            </select></div>
          <button className="btn primary" disabled={busy || offline || !name.trim()}><FilePlus2 size={16} aria-hidden="true" />{busy ? "Starting…" : "Start application"}</button>
        </form>
        <div className="err" role="alert">{err}</div>
      </Card>
      <Card title="Applications">
        {list.error && !list.data ? <ErrorState message={list.error} onRetry={() => void list.reload()} />
          : list.data === null ? <Skeleton lines={4} label="Loading your applications" />
          : apps.length === 0 ? <EmptyState title="No applications yet">Start one above. It stays saved if you leave.</EmptyState>
          : (
            <ul className="app-list" aria-label="Your applications">{apps.map((a) => <AppRow key={a.application_id} a={a} onOpen={() => open(a.application_id)} />)}</ul>
          )}
        {list.error && list.data && <ErrorState message={`Could not refresh: ${list.error}`} onRetry={() => void list.reload()} />}
      </Card>
    </div>
  );
}

function AppRow({ a, onOpen }: { a: OwnerListItem; onOpen: () => void }) {
  return (
    <li className="app-row">
      <div className="app-main">
        <h3>{a.business_name}</h3>
        <code className="muted">{a.application_id}</code>
      </div>
      <div className="app-meta">
        <Chip tone={stageTone(a.stage_slug)}>{a.stage}</Chip>
        <span className="muted">{a.documents} document{a.documents === 1 ? "" : "s"}{a.outstanding_requirements ? ` · ${a.outstanding_requirements} need${a.outstanding_requirements === 1 ? "s" : ""} you` : ""}</span>
        <span className="muted">Officer: {a.assigned_officer ?? "Being assigned"}</span>
        <span className="muted">Updated {fmtDate(a.updated_at)}</span>
      </div>
      <button className="btn primary sm" onClick={onOpen} aria-label={`Open application ${a.application_id}`}>Open <ArrowRight size={14} aria-hidden="true" /></button>
    </li>
  );
}
