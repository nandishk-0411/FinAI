import { Component, useCallback, useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Bell, ChevronDown, FileText, Inbox, KeyRound, LogOut, Menu, ShieldCheck, SlidersHorizontal, User as UserIcon, X } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { api, errText, type Notice, type Session } from "./api";
import { ROLE, ago } from "./plain";

export type View = "home" | "profile" | "security";
const initials = (n: string) => n.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("") || "U";

type Props = { s: Session; view: View; onView: (v: View) => void; onSignOut: () => void; onOpenCase: (id: string) => void; offline: boolean; focus?: boolean; children: ReactNode };

const HOME_NAV = {
  owner: { label: "Applications", Icon: FileText },
  officer: { label: "Cases", Icon: Inbox },
  manager: { label: "Operations", Icon: SlidersHorizontal },
} as const;

function Bell2({ s, onOpenCase }: { s: Session; onOpenCase: (id: string) => void }) {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<Notice[] | null>(null);
  const [unread, setUnread] = useState(0);
  const [err, setErr] = useState("");
  const box = useRef<HTMLDivElement>(null);
  const load = useCallback(async () => {
    try { const r = await api.notices(s); setItems(r.notifications); setUnread(r.unread); setErr(""); } catch (x) { setErr(errText(x)); }
  }, [s]);
  useEffect(() => { void load(); const t = window.setInterval(() => { void load(); }, 20000); return () => window.clearInterval(t); }, [load]);
  useEffect(() => {
    if (!open) return;
    const off = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", off); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", off); document.removeEventListener("keydown", esc); };
  }, [open]);
  async function pick(n: Notice) {
    try { if (!n.read_at) await api.noticeRead(s, n.id); } catch { /* the badge refreshes below */ }
    setOpen(false); void load();
    if (n.application_id) onOpenCase(n.application_id);
  }
  return (
    <div className="pop-wrap" ref={box}>
      <button className="icon-btn" aria-label={`Notifications${unread ? `, ${unread} unread` : ""}`} aria-haspopup="dialog" aria-expanded={open} onClick={() => { setOpen(!open); void load(); }}>
        <Bell size={18} aria-hidden="true" />{unread > 0 && <span className="badge-n" aria-hidden="true">{unread > 9 ? "9+" : unread}</span>}
      </button>
      {open && (
        <div className="pop" role="dialog" aria-label="Notifications">
          <div className="pop-h"><b>Notifications</b>{unread > 0 && <span className="muted">{unread} unread</span>}</div>
          {err && <p className="err" role="alert">{err}</p>}
          {items === null && !err ? <p className="muted pad">Loading…</p> : items && items.length === 0 ? <p className="muted pad">Nothing new. Updates about your applications appear here.</p> : (
            <ul className="notes">{items?.map((n) => (
              <li key={n.id} className={n.read_at ? "" : "unread"}>
                <button onClick={() => void pick(n)}><span>{n.body}</span><small>{n.application_id ? `${n.application_id} · ` : ""}{ago(n.created_at)}</small></button>
              </li>))}</ul>
          )}
        </div>
      )}
    </div>
  );
}

/** A screen that fails to render shows a message and a way back instead of a blank page. */
class Boundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  render() {
    return this.state.failed
      ? <div className="error-s" role="alert"><span>This screen could not be shown. Your data is safe.</span><button className="btn sm" onClick={() => window.location.reload()}>Reload</button></div>
      : this.props.children;
  }
}

export default function Layout({ s, view, onView, onSignOut, onOpenCase, offline, focus, children }: Props) {
  const user = s.user;
  const [menu, setMenu] = useState(false);
  const [nav, setNav] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const home = HOME_NAV[user.role];

  useEffect(() => {
    if (!menu) return;
    const off = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setMenu(false); };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setMenu(false);
    document.addEventListener("mousedown", off); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", off); document.removeEventListener("keydown", esc); };
  }, [menu]);
  useEffect(() => {
    if (!nav) return;
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setNav(false);
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [nav]);

  const go = (v: View) => { onView(v); setMenu(false); setNav(false); };
  const items: { id: View; label: string; Icon: LucideIcon }[] = [
    { id: "home", label: home.label, Icon: home.Icon },
    { id: "profile", label: "Profile", Icon: UserIcon },
    { id: "security", label: "Security", Icon: ShieldCheck },
  ];
  const navList = (
    <>
      <ul>{items.map(({ id, label, Icon }) => (
        <li key={id}><button className="nav-i" aria-current={view === id ? "page" : undefined} title={label} onClick={() => go(id)}><Icon size={18} aria-hidden="true" /><span className="nav-t">{label}</span></button></li>))}</ul>
      <button className="nav-i out" title="Sign Out" onClick={onSignOut}><LogOut size={18} aria-hidden="true" /><span className="nav-t">Sign Out</span></button>
    </>
  );
  const title = view === "home" ? home.label : view === "profile" ? "Profile" : "Security";

  return (
    <div className={`k-shell ${user.role === "owner" ? "" : "desk"} ${user.role === "officer" ? "wide-main" : ""} ${focus ? "k-rail" : ""}`}>
      <a className="skip" href="#main">Skip to content</a>
      <aside className="sidebar" aria-label="Workspace">
        <div className="sb-brand"><span className="mark" aria-hidden="true">K</span><div><b>KYCBOT</b><small>{ROLE[user.role]} portal</small></div></div>
        <nav aria-label="Workspace navigation" className="sb-nav">{navList}</nav>
        <p className="sb-foot">Demo workspace. Use made-up documents only.</p>
      </aside>
      <div className="k-col">
        <header className="topbar">
          <button className="icon-btn only-narrow" aria-label="Open menu" aria-expanded={nav} onClick={() => setNav(true)}><Menu size={20} aria-hidden="true" /></button>
          <div className="tb-title"><span className="only-narrow brand-s">KYCBOT</span><span className="only-wide crumb">{ROLE[user.role]} <i>/</i> {title}</span></div>
          <span className="role-chip" aria-label={`Signed in as ${ROLE[user.role]}`}>{ROLE[user.role]}</span>
          {user.role !== "manager" && <Bell2 s={s} onOpenCase={onOpenCase} />}
          <div className="pop-wrap" ref={box}>
            <button className="who-btn" aria-haspopup="menu" aria-expanded={menu} onClick={() => setMenu(!menu)}>
              <span className="avatar" aria-hidden="true">{initials(user.full_name)}</span>
              <span className="who-t only-wide"><b>{user.full_name}</b><small>{user.email}</small></span>
              <ChevronDown size={14} aria-hidden="true" className="only-wide" /><span className="sr-only">Account menu</span>
            </button>
            {menu && (
              <div className="pop menu" role="menu">
                <div className="pop-h"><b>{user.full_name}</b><span className="muted">{user.email}</span></div>
                <button role="menuitem" onClick={() => go("profile")}><UserIcon size={15} aria-hidden="true" />Profile</button>
                <button role="menuitem" onClick={() => go("security")}><KeyRound size={15} aria-hidden="true" />Security</button>
                <button role="menuitem" className="danger" onClick={onSignOut}><LogOut size={15} aria-hidden="true" />Sign Out</button>
              </div>
            )}
          </div>
        </header>
        {offline && <div className="banner-warn" role="alert">KYCBOT cannot be reached right now. This page keeps trying every few seconds.</div>}
        <main id="main" className="k-main" tabIndex={-1}><Boundary>{children}</Boundary></main>
      </div>
      {nav && (
        <>
          <button className="scrim2" aria-label="Close menu" onClick={() => setNav(false)} />
          <aside className="drawer2" role="dialog" aria-modal="true" aria-label="Menu">
            <div className="sb-brand"><span className="mark" aria-hidden="true">K</span><div><b>KYCBOT</b><small>{ROLE[user.role]} portal</small></div>
              <button className="icon-btn" aria-label="Close menu" onClick={() => setNav(false)}><X size={18} aria-hidden="true" /></button></div>
            <nav aria-label="Mobile navigation" className="sb-nav">{navList}</nav>
          </aside>
        </>
      )}
    </div>
  );
}
