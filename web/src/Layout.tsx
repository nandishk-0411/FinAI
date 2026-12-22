import { useEffect, useRef, useState } from "react";
import { BookOpen, ChevronDown, FileText, Inbox, KeyRound, LifeBuoy, LogOut, Lock, ShieldCheck, SlidersHorizontal, TestTube2, User as UserIcon, X } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import type { Role, User } from "./api";
import { LEVEL, ROLE } from "./plain";

export type View = "home" | "profile" | "security";
type Panel = "guide" | "privacy" | "demo" | "help" | null;

const initials = (n: string) => n.split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("") || "U";
type Props = { user: User; view: View; onView: (v: View) => void; onSignOut: () => void; offline: boolean; children: ReactNode };

const GUIDE: Record<Role, string[]> = {
  owner: ["Pick Full Business Onboarding or Light-Paperwork Loan Review and give your business a name.", "Drag your papers in. Each file shows Saved, Reading, Checking, Ready, and the progress stays saved if you leave.", "Open the file any time to see what is still needed.", "Use Help Chat for questions, or Ask a Bank Officer for a person."],
  officer: ["Open a case from the Inbox.", "Paper Review shows what the Reader saw. Fix a doubtful spot with Settle Doubt & Re-Run.", "Numbers & Rules is the Smart Checker, which uses no AI.", "Story & Agreements and History help you ask better questions.", "Only you sign off a decision. Safety & Activity shows every blocked action."],
  manager: ["Officer Login Codes: create an expiring code for each new officer.", "Staff: suspend or restore access.", "Assign Files: give a case to an officer.", "System & AI: choose Sample or Live AI, or pause AI chat.", "Oversight Log: read who did what."],
};

const PANELS: Record<Exclude<Panel, "guide" | null>, { title: string; body: string[] }> = {
  privacy: { title: "Privacy Promise", body: ["Names, ID numbers, phones and emails are hidden before anything is saved.", "AI helpers only see the hidden copy, and every request passes two safety checkpoints.", "Software never approves a file. A person always decides."] },
  demo: { title: "Demo Data", body: ["This is a demo workspace. Please use made-up documents only.", "Do not upload real personal or business papers."] },
  help: { title: "Need Help?", body: ["Owners: use Help Chat on your file, then Ask a Bank Officer.", "Officers: ask your branch manager for access changes.", "Managers: the Oversight Log records every change."] },
};

type RailItem = { id: string; label: string; Icon: LucideIcon; onClick: () => void; current?: boolean };

function Rail({ items, side, label }: { items: RailItem[]; side: "left" | "right"; label: string }) {
  return (
    <nav className={`rail ${side}`} aria-label={label}>
      {items.map(({ id, label: l, Icon, onClick, current }) => (
        <button key={id} className="rail-btn" aria-current={current ? "page" : undefined} onClick={onClick}>
          <span className="rail-ico"><Icon size={20} aria-hidden="true" /></span>
          <span className="rail-lab">{l}</span>
        </button>
      ))}
    </nav>
  );
}

export default function Layout({ user, view, onView, onSignOut, offline, children }: Props) {
  const [menu, setMenu] = useState(false);
  const [panel, setPanel] = useState<Panel>(null);
  const box = useRef<HTMLDivElement>(null);
  const stage = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!menu) return;
    const off = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setMenu(false); };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setMenu(false);
    document.addEventListener("mousedown", off); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", off); document.removeEventListener("keydown", esc); };
  }, [menu]);

  useEffect(() => {
    if (!panel) return;
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setPanel(null);
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [panel]);

  // Gentle 3D tilt of the centre window toward the pointer. Skipped for touch and reduced motion.
  useEffect(() => {
    const el = stage.current;
    if (!el || window.matchMedia("(prefers-reduced-motion: reduce), (pointer: coarse)").matches) return;
    let raf = 0;
    const move = (e: MouseEvent) => {
      cancelAnimationFrame(raf);
      raf = requestAnimationFrame(() => {
        const r = el.getBoundingClientRect();
        const x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;
        el.style.setProperty("--ry", `${(x * 3).toFixed(2)}deg`);
        el.style.setProperty("--rx", `${(-y * 2.4).toFixed(2)}deg`);
        el.style.setProperty("--px", `${(x * -14).toFixed(1)}px`);
        el.style.setProperty("--py", `${(y * -10).toFixed(1)}px`);
      });
    };
    const leave = () => { ["--rx", "--ry", "--px", "--py"].forEach((k) => el.style.removeProperty(k)); };
    el.addEventListener("mousemove", move); el.addEventListener("mouseleave", leave);
    return () => { cancelAnimationFrame(raf); el.removeEventListener("mousemove", move); el.removeEventListener("mouseleave", leave); };
  }, []);

  const home = user.role === "owner" ? ["My Business Files", FileText] as const : user.role === "manager" ? ["Manager Console", SlidersHorizontal] as const : ["Inbox", Inbox] as const;
  const go = (v: View) => { onView(v); setMenu(false); };
  const title = view === "home" ? home[0] : view === "profile" ? "My Profile" : "Security";
  const sub = user.role === "officer" && user.staff_level ? LEVEL[user.staff_level] : ROLE[user.role];
  const path = view === "home" ? (user.role === "owner" ? "files" : user.role === "manager" ? "console" : "inbox") : view;

  const left: RailItem[] = [
    { id: "home", label: user.role === "owner" ? "Files" : user.role === "manager" ? "Console" : "Inbox", Icon: home[1], onClick: () => go("home"), current: view === "home" },
    { id: "profile", label: "Profile", Icon: UserIcon, onClick: () => go("profile"), current: view === "profile" },
    { id: "security", label: "Security", Icon: ShieldCheck, onClick: () => go("security"), current: view === "security" },
    { id: "out", label: "Sign Out", Icon: LogOut, onClick: onSignOut },
  ];
  const right: RailItem[] = [
    { id: "guide", label: "Quick Guide", Icon: BookOpen, onClick: () => setPanel("guide") },
    { id: "privacy", label: "Privacy", Icon: Lock, onClick: () => setPanel("privacy") },
    { id: "demo", label: "Demo Data", Icon: TestTube2, onClick: () => setPanel("demo") },
    { id: "help", label: "Help", Icon: LifeBuoy, onClick: () => setPanel("help") },
  ];

  return (
    <div className="os">
      <div className="os-panel">
      <div className="os-head">
      <header className="os-top">
        <div className="os-brand">
          <span className="cube" aria-hidden="true"><i>K</i><i>Y</i><i>C</i><i>B</i><i /><i /></span>
          <span className="os-name">KYCBOT</span>
          <span className="os-slash">/ workspace</span>
        </div>
        <span className="os-role">{ROLE[user.role]}</span>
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
      {offline && <div className="banner-off" role="alert">KYCBOT cannot be reached right now. This page keeps trying every few seconds.</div>}
      </div>
      <div className="os-main">
        <Rail items={left} side="left" label="Workspace" />
        <div className="stage" ref={stage}>
          <div className="sheets" aria-hidden="true"><i /><i /><i /><i /><i /></div>
          <section className="window" aria-label={title}>
            <div className="win-bar">
              <div className="win-tab"><span>{title}</span></div>
              <div className="win-actions">
                <button className="win-btn" aria-label="Open quick guide" onClick={() => setPanel("guide")}><BookOpen size={16} aria-hidden="true" /></button>
              </div>
            </div>
            <main className="page">{children}</main>
          </section>
        </div>
        <Rail items={right} side="right" label="Help and information" />
      </div>
      <footer className="os-status">
        <span>~/{path}</span>
        <span className="os-live"><i aria-hidden="true" />Demo workspace: made-up documents only</span>
      </footer>
      </div>

      {panel && <button className="scrim" aria-label="Close panel" onClick={() => setPanel(null)} />}
      {panel && (
        <aside className="drawer" role="dialog" aria-modal="true" aria-label={panel === "guide" ? "Quick Guide" : PANELS[panel].title}>
          <div className="drawer-h"><h2>{panel === "guide" ? `Quick Guide: ${ROLE[user.role]}` : PANELS[panel].title}</h2><button className="itile" aria-label="Close" onClick={() => setPanel(null)}><X size={16} /></button></div>
          {panel === "guide"
            ? <ol className="plain">{GUIDE[user.role].map((t) => <li key={t}>{t}</li>)}</ol>
            : <ul className="plain">{PANELS[panel].body.map((t) => <li key={t}>{t}</li>)}</ul>}
        </aside>
      )}
    </div>
  );
}
