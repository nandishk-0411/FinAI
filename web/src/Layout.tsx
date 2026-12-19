import { useEffect, useRef, useState } from "react";
import { ChevronDown, FileText, Inbox, KeyRound, LogOut, Menu, ShieldCheck, SlidersHorizontal, User as UserIcon, X } from "lucide-react";
import type { ReactNode } from "react";
import type { User } from "./api";
import { LEVEL, ROLE } from "./plain";

export type View = "home" | "profile" | "security";
const initials = (n: string) => n.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("") || "U";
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

  const home = user.role === "owner" ? ["My Business Files", FileText] as const : user.role === "manager" ? ["Manager Console", SlidersHorizontal] as const : ["Inbox", Inbox] as const;
  const go = (v: View) => { onView(v); setMenu(false); setNav(false); };
  const title = view === "home" ? home[0] : view === "profile" ? "My Profile" : "Security";
  const HomeIcon = home[1];
  const sub = user.role === "officer" && user.staff_level ? LEVEL[user.staff_level] : ROLE[user.role];

  return (
    <div className="app">
      <aside className={`side ${nav ? "open" : ""}`} aria-label="Primary">
        <div className="brand"><span className="logo">PD</span><span>PannaDesk<small>{ROLE[user.role]}</small></span></div>
        <nav style={{ display: "grid", gap: 4 }}>
          <button className="navitem" aria-current={view === "home" ? "page" : undefined} onClick={() => go("home")}><HomeIcon size={17} aria-hidden="true" />{home[0]}</button>
          <button className="navitem" aria-current={view === "profile" ? "page" : undefined} onClick={() => go("profile")}><UserIcon size={17} aria-hidden="true" />My Profile</button>
          <button className="navitem" aria-current={view === "security" ? "page" : undefined} onClick={() => go("security")}><ShieldCheck size={17} aria-hidden="true" />Security</button>
        </nav>
        <p className="side-note">Demo workspace. Please use made-up documents only.</p>
      </aside>
      {nav && <button className="scrim" aria-label="Close menu" onClick={() => setNav(false)} />}
      <div className="body">
        <header className="top">
          <button className="itile menu-btn" aria-label={nav ? "Close menu" : "Open menu"} aria-expanded={nav} onClick={() => setNav(!nav)}>{nav ? <X size={18} /> : <Menu size={18} />}</button>
          <h1 className="page-title">{title}</h1>
          <div className="who" ref={box}>
            <button className="avatar-btn" aria-haspopup="menu" aria-expanded={menu} onClick={() => setMenu(!menu)}>
              <span className="avatar" aria-hidden="true">{initials(user.full_name)}</span>
              <span className="who-t"><b>{user.full_name}</b><small>{sub}</small></span>
              <ChevronDown size={14} aria-hidden="true" />
            </button>
            {menu && (
              <div className="menu" role="menu">
                <div className="menu-h"><b>{user.full_name}</b><small>{user.email}</small></div>
                <button role="menuitem" onClick={() => go("profile")}><UserIcon size={15} aria-hidden="true" />My Profile</button>
                <button role="menuitem" onClick={() => go("security")}><KeyRound size={15} aria-hidden="true" />Security</button>
                <button role="menuitem" className="danger" onClick={onSignOut}><LogOut size={15} aria-hidden="true" />Sign Out</button>
              </div>
            )}
          </div>
        </header>
        {offline && <div className="banner-off" role="alert">PannaDesk cannot be reached right now. This page keeps trying every few seconds.</div>}
        <main className="page">{children}</main>
      </div>
    </div>
  );
}
