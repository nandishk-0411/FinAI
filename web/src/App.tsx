import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, tokenStore, type Role, type Session, type User, type AuthStep } from "./api";
import { useOnline } from "./anim";
import Layout, { type View } from "./Layout";
import { HOME, caseId, portalOf, useRoute } from "./route";

// Load only the portal the current user needs; the public door must not download
// officer workbenches, charting, manager tools or profile screens on first paint.
const FrontDoor = lazy(() => import("./FrontDoor"));
const Auth = lazy(() => import("./Auth"));
const Owner = lazy(() => import("./Owner"));
const Officer = lazy(() => import("./Officer"));
const Manager = lazy(() => import("./Manager"));
const Profile = lazy(() => import("./Profile"));
const Pricing = lazy(() => import("./Pricing"));

type Phase = "boot" | "anon" | "authed" | "error";
const authRoute = /^\/(signin|signup)\/(owner|officer|manager)$/;

export default function App() {
  const online = useOnline();
  const [path, go] = useRoute();
  const [phase, setPhase] = useState<Phase>("boot");
  const [user, setUser] = useState<User | null>(null);
  const [bootError, setBootError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [notice, setNotice] = useState("");
  const timer = useRef<number>(0);
  const chan = useRef<BroadcastChannel | null>(null);

  // The session object keeps its identity while the short-lived access token rotates, so effects
  // that depend on it do not refetch every time a token is refreshed.
  const s = useMemo<Session | null>(() => (user ? { get token() { return tokenStore.get() ?? ""; }, user } : null), [user]);

  const schedule = useCallback((expiresIn: number) => {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => { void api.refresh(); }, Math.max(30, expiresIn * 0.75) * 1000);
  }, []);
  const clearLocal = useCallback(() => {
    window.clearTimeout(timer.current); tokenStore.set(null); setUser(null); setPhase("anon"); setNotice(""); go("/", true);
  }, [go]);
  const signOut = useCallback(async () => {
    const cur = s; // revoke server-side first, then forget locally; other tabs follow
    clearLocal(); chan.current?.postMessage("logout");
    await api.logout(cur);
  }, [s, clearLocal]);
  const signIn = (r: Extract<AuthStep, { step: "ok" }>) => {
    tokenStore.set(r.token); setUser(r.user); setPhase("authed"); schedule(r.expires_in); go(HOME[r.user.role], true);
  };

  // Boot: the refresh cookie (HttpOnly, never readable here) proves the session is still valid.
  useEffect(() => {
    let live = true;
    setPhase("boot"); setBootError("");
    api.refresh().then((r) => {
      if (!live) return;
      if (r.ok) { setUser(r.data.user); setPhase("authed"); schedule(r.data.expires_in); }
      else if (r.reason === "expired") setPhase("anon");
      else { setBootError("KYCBOT could not confirm your session. Your sign-in is kept: check your connection and try again."); setPhase("error"); }
    });
    return () => { live = false; };
  }, [attempt, schedule]);

  useEffect(() => {
    const onRefreshed = (e: Event) => schedule(Number((e as CustomEvent).detail) || 900);
    // A 401 from an earlier session must never sign out whoever is signed in now.
    const onExpired = (e: Event) => { if ((e as CustomEvent).detail === tokenStore.get()) clearLocal(); };
    window.addEventListener("kycbot:refreshed", onRefreshed); window.addEventListener("kycbot:expired", onExpired);
    return () => { window.removeEventListener("kycbot:refreshed", onRefreshed); window.removeEventListener("kycbot:expired", onExpired); };
  }, [schedule, clearLocal]);
  useEffect(() => {
    if (typeof BroadcastChannel === "undefined") return;
    const c = new BroadcastChannel("kycbot-auth"); chan.current = c;
    c.onmessage = (e) => { if (e.data === "logout") { window.clearTimeout(timer.current); tokenStore.set(null); setUser(null); setPhase("anon"); go("/", true); } };
    return () => { c.close(); chan.current = null; };
  }, [go]);

  // Route guard: only the signed-in role's pages, never the front door, while signed in.
  useEffect(() => {
    if (path === "/pricing") return; // a public marketing page, open to signed-in and anonymous visitors alike
    if (phase === "anon" && !(path === "/" || authRoute.test(path))) go("/", true);
    if (phase !== "authed" || !user) return;
    const home = HOME[user.role], p = portalOf(path);
    if (p && p !== user.role) { setNotice("That page is not available for your account."); go(home, true); }
    else if (!p && path !== "/profile" && path !== "/security") { go(home, true); }
  }, [phase, path, user, go]);
  useEffect(() => { if (notice) { const t = window.setTimeout(() => setNotice(""), 6000); return () => window.clearTimeout(t); } }, [notice]);

  const offline = online === false;
  // Public marketing page: shown as soon as the route matches, independent of whether the
  // session boot check (which needs the API) has finished, failed or found nobody signed in.
  if (path === "/pricing") {
    return <Suspense fallback={<div className="boot" role="status">Opening pricing…</div>}><Pricing go={(dest) => go(dest === "home" ? "/" : "/signin/manager")} /></Suspense>;
  }
  if (phase === "boot") return <div className="boot" role="status">Opening KYCBOT…</div>;
  if (phase === "error") return (
    <div className="boot">
      <section className="card" style={{ maxWidth: 420, margin: 16 }}>
        <h2>Unable to reach your account</h2>
        <p role="alert">{bootError}</p>
        <div className="row wrap"><button className="btn primary" onClick={() => setAttempt((n) => n + 1)}>Try again</button></div>
      </section>
    </div>
  );
  if (phase === "anon" || !s || !user) {
    const m = authRoute.exec(path);
    if (m) return <Suspense fallback={<div className="boot" role="status">Opening sign in…</div>}><Auth key={path} mode={m[1] === "signin" ? "in" : "up"} role={m[2] as Role} onIn={signIn} onBack={() => go("/")} offline={offline} /></Suspense>;
    return <Suspense fallback={<div className="boot" role="status">Opening KYCBOT…</div>}><FrontDoor go={(mode, role) => go(`/${mode === "in" ? "signin" : "signup"}/${role}`)} onPricing={() => go("/pricing")} /></Suspense>;
  }
  const view: View = path === "/profile" ? "profile" : path === "/security" ? "security" : "home";
  const onView = (v: View) => go(v === "home" ? HOME[user.role] : `/${v}`);
  const id = caseId(path);
  const open = (next: string | null) => go(next ? `${HOME[user.role]}/${next}` : HOME[user.role]);
  return (
    <Layout s={s} view={view} onView={onView} onSignOut={signOut} onOpenCase={(cid) => open(cid)} offline={offline} focus={user.role === "officer" && view === "home" && !!id}>
      {notice && <div className="banner-warn" role="status">{notice}</div>}
      <Suspense fallback={<div className="boot" role="status">Opening your workspace…</div>}>
        {view === "home" && (user.role === "owner" ? <Owner key={s.user.id} s={s} offline={offline} id={id} open={open} /> : user.role === "manager" ? <Manager s={s} offline={offline} /> : <Officer key={s.user.id} s={s} offline={offline} id={id} open={open} />)}
        {view !== "home" && <Profile s={s} section={view === "security" ? "security" : "profile"} onUser={setUser} onSignOut={signOut} />}
      </Suspense>
    </Layout>
  );
}
