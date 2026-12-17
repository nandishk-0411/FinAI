import { ArrowLeft, ArrowRight, Bell, FileText, Home, LayoutGrid, LogOut, Search, Settings, ShieldCheck, User } from "lucide-react";
import type { ReactNode } from "react";

type Props = {
  view: string;
  tabs?: { id: string; label: string }[];
  tab?: string;
  onTab?: (id: string) => void;
  agents: number;
  agentLabel: string;
  initials?: string;
  onLogout?: () => void;
  offline: boolean;
  children: ReactNode;
  entranceRef: React.Ref<HTMLDivElement>;
};

export default function Shell(p: Props) {
  return (
    <div className="shell" ref={p.entranceRef}>
      <div className="glow" aria-hidden="true" />
      <nav className="rail" aria-label="Primary">
        <div className="logo" data-a="rise" title="KYCBOT">KB</div>
        {[[Home, "Home"], [LayoutGrid, "Packets"], [FileText, "Documents"], [ShieldCheck, "Checks"]].map(([I, l], i) => {
          const Icon = I as typeof Home;
          return (
            <button key={l as string} className="itile" data-a="rise" aria-label={l as string} aria-current={i === 0 ? "page" : undefined} title={l as string}>
              <Icon size={16} />
            </button>
          );
        })}
        <div className="grow" />
        <button className="itile" data-a="rise" aria-label="Sign out" title="Sign out" onClick={p.onLogout} disabled={!p.onLogout}><LogOut size={16} /></button>
        <button className="itile" data-a="rise" aria-label="Account" title="Account"><User size={16} /></button>
        <button className="itile" data-a="rise" aria-label="Settings" title="Settings"><Settings size={16} /></button>
      </nav>
      <div className="main">
        {p.offline && (
          <div className="banner-off" role="alert">
            KYCBOT service is offline. Start FastAPI on 127.0.0.1:8000 (<code>uvicorn finai.api.app:default_app --factory</code>); this page retries every 5 seconds.
          </div>
        )}
        <header className="topbar">
          <div className="crumbs" data-a="rise">
            <button className="itile" aria-label="Back" style={{ width: 28, height: 28 }}><ArrowLeft size={14} /></button>
            <button className="itile" aria-label="Forward" style={{ width: 28, height: 28 }}><ArrowRight size={14} /></button>
            <span>Home</span><span aria-hidden="true">›</span><b>{p.view}</b>
          </div>
          <label className="search" data-a="rise">
            <Search size={14} aria-hidden="true" />
            <input type="search" placeholder="Search Anything..." aria-label="Search" />
          </label>
          <button className="itile" data-a="rise" aria-label="Notifications"><Bell size={16} /></button>
          <div className="avatar" data-a="rise" aria-hidden="true">{p.initials ?? "KB"}</div>
        </header>
        <div className="subbar">
          <div className="seg" role="group" aria-label="View" data-a="rise">
            {(p.tabs ?? []).map((t) => (
              <button key={t.id} aria-pressed={p.tab === t.id} onClick={() => p.onTab?.(t.id)}>{t.label}</button>
            ))}
          </div>
          <div className="pill" data-a="rise" role="status">
            <span className="live-dot" aria-hidden="true" />{p.agentLabel}
            <span className="badge" aria-label={`${p.agents} agents`}>{p.agents}</span>
          </div>
        </div>
        <main className="stage">{p.children}</main>
      </div>
    </div>
  );
}
