import { useEffect, useRef, useState } from "react";
import { ChevronDown, FileText, Gavel, KeyRound, LayoutList, LogOut, Menu, ShieldCheck, User as UserIcon, X } from "lucide-react";
import type { ReactNode } from "react";
import type { User } from "./api";

export type View = "home" | "packets" | "apps" | "workbench" | "profile" | "security";
const initials = (n: string) => n.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("") || "U";
export const roleLabel = (r: string) => ({ owner: "MSME Owner", officer: "Bank Officer", manager: "Branch Manager" } as Record<string, string>)[r] ?? r;

type Props = { user: User; view: View; onView: (v: View) => void; onSignOut: () => void; offline: boolean; children: ReactNode };

export default function Layout({ user, view, onView, onSignOut, offline, children }: Props) {
  const [menu, setMenu] = useState(false);
  const [nav, setNav] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!menu) return;
    const off = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setMenu(false); };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setMenu(false);
    document.addEventListener("mousedown", off); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", off); document.removeEventListener("keydown", esc); };
  }, [menu]);

  const items: [View, string, typeof FileText][] = user.role === "owner"
    ? [["home", "My Applications", FileText], ["packets", "Quick packet check", LayoutList]]
    : user.role === "manager"
      ? [["home", "Manager Console", Gavel]]
      : [["home", "Packet queue", LayoutList], ["apps", "Applications", FileText], ["workbench", "Workbench", Gavel]];
  const go = (v: View) => { onView(v); setMenu(false); setNav(false); };
  const title = { home: user.role === "owner" ? "My Applications" : user.role === "manager" ? "Manager Console" : "Packet queue", packets: "Quick packet check", apps: "Applications", workbench: "Workbench", profile: "User Profile", security: "Security & 2FA" }[view];

  return (
    <div className="app">
      <aside className={`side ${nav ? "open" : ""}`} aria-label="Primary">
        <div className="brand"><span className="logo">KB</span><span>PannaDesk<small>KYB onboarding checks</small></span></div>
        <nav>
          {items.map(([v, l, Icon]) => (
            <button key={v} className="navitem" aria-current={view === v ? "page" : undefined} onClick={() => go(v)}><Icon size={17} aria-hidden="true" />{l}</button>
          ))}
          <button className="navitem" aria-current={view === "profile" ? "page" : undefined} onClick={() => go("profile")}><UserIcon size={17} aria-hidden="true" />User Profile</button>
          <button className="navitem" aria-current={view === "security" ? "page" : undefined} onClick={() => go("security")}><ShieldCheck size={17} aria-hidden="true" />Security &amp; 2FA</button>
        </nav>
        <p className="side-note">Demo environment. Synthetic documents only.</p>
      </aside>
      {nav && <button className="scrim" aria-label="Close menu" onClick={() => setNav(false)} />}
      <div className="body">
        <header className="top">
          <button className="itile menu-btn" aria-label={nav ? "Close menu" : "Open menu"} aria-expanded={nav} onClick={() => setNav(!nav)}>{nav ? <X size={18} /> : <Menu size={18} />}</button>
          <h1 className="page-title">{title}</h1>
          <div className="who" ref={box}>
            <button className="avatar-btn" aria-haspopup="menu" aria-expanded={menu} onClick={() => setMenu(!menu)}>
              <span className="avatar" aria-hidden="true">{initials(user.full_name)}</span>
              <span className="who-t"><b>{user.full_name}</b><small>{roleLabel(user.role)}</small></span>
              <ChevronDown size={14} aria-hidden="true" />
            </button>
            {menu && (
              <div className="menu" role="menu">
                <div className="menu-h"><b>{user.full_name}</b><small>{user.email}</small></div>
                <button role="menuitem" onClick={() => go("profile")}><UserIcon size={15} aria-hidden="true" />User Profile</button>
                <button role="menuitem" onClick={() => go("security")}><KeyRound size={15} aria-hidden="true" />Security &amp; 2FA</button>
                <button role="menuitem" className="danger" onClick={onSignOut}><LogOut size={15} aria-hidden="true" />Sign Out</button>
              </div>
            )}
          </div>
        </header>
        {offline && <div className="banner-off" role="alert">KYCBOT service is offline. Start FastAPI (<code>uvicorn finai.api.app:default_app --factory</code>); this page retries every 5 seconds.</div>}
        <main className="page">{children}</main>
      </div>
    </div>
  );
}
