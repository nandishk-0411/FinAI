import { Suspense, lazy, useCallback, useEffect, useState } from "react";
import { api, errText, type Role, type Session, type User } from "./api";
import { useOnline } from "./anim";
import Layout, { type View } from "./Layout";

// Load only the portal the current user needs; the public door must not download
// officer workbenches, charting, manager tools or profile screens on first paint.
const FrontDoor = lazy(() => import("./FrontDoor"));
const Auth = lazy(() => import("./Auth"));
const Owner = lazy(() => import("./Owner"));
const Officer = lazy(() => import("./Officer"));
const Manager = lazy(() => import("./Manager"));
const Profile = lazy(() => import("./Profile"));
const KEY = "kycbot.token";

export default function App() {
  const online = useOnline();
  const [token, setToken] = useState<string | null>(() => sessionStorage.getItem(KEY));
  const [user, setUser] = useState<User | null>(null);
  const [profileError, setProfileError] = useState("");
  const [profileAttempt, setProfileAttempt] = useState(0);
  const [view, setView] = useState<View>("home");
  const [auth, setAuth] = useState<{ mode: "in" | "up"; role: Role } | null>(null);
  const signOut = useCallback(() => { sessionStorage.removeItem(KEY); setToken(null); setUser(null); setView("home"); setAuth(null); setProfileError(""); }, []);
  const signIn = (s: Session) => { sessionStorage.setItem(KEY, s.token); setToken(s.token); setUser(s.user); setView("home"); setProfileError(""); };

  // A refresh keeps the token in sessionStorage; load the user again to prove it is still valid.
  useEffect(() => {
    if (!token || user) return;
    let active = true;
    setProfileError("");
    api.profile({ token }).then((value) => {
      if (active) setUser(value);
    }).catch((x) => {
      if (!active) return;
      if (x?.status === 401) signOut();
      else setProfileError(errText(x));
    });
    return () => { active = false; };
  }, [token, user, signOut, profileAttempt]);
  useEffect(() => { window.addEventListener("kycbot:expired", signOut); return () => window.removeEventListener("kycbot:expired", signOut); }, [signOut]);

  const offline = online === false;
  if (!token) {
    if (auth) return <Suspense fallback={<div className="boot" role="status">Opening sign in…</div>}><Auth mode={auth.mode} role={auth.role} onIn={signIn} onBack={() => setAuth(null)} offline={offline} /></Suspense>;
    return <Suspense fallback={<div className="boot" role="status">Opening KYCBOT…</div>}><FrontDoor go={(mode, role) => setAuth({ mode, role })} /></Suspense>;
  }
  if (!user && profileError) return (
    <div className="boot">
      <section className="card" style={{ maxWidth: 420, margin: 16 }}>
        <h2>Unable to load your account</h2>
        <p role="alert">{profileError}</p>
        <div className="row wrap">
          <button className="btn primary" onClick={() => setProfileAttempt((n) => n + 1)}>Try again</button>
          <button className="btn" onClick={signOut}>Sign out</button>
        </div>
      </section>
    </div>
  );
  if (!user) return <div className="boot" role="status">Loading your account…</div>;
  const s: Session = { token, user };
  return (
    <Layout user={user} view={view} onView={setView} onSignOut={signOut} offline={offline}>
      <Suspense fallback={<div className="boot" role="status">Opening your workspace…</div>}>
      {view === "home" && (user.role === "owner" ? <Owner s={s} offline={offline} /> : user.role === "manager" ? <Manager s={s} /> : <Officer s={s} offline={offline} />)}
      {view !== "home" && <Profile s={s} section={view === "security" ? "security" : "profile"} onUser={setUser} onSignOut={signOut} />}
      </Suspense>
    </Layout>
  );
}
