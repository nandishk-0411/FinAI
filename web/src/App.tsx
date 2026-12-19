import { Suspense, lazy, useCallback, useEffect, useState } from "react";
import { api, type Role, type Session, type User } from "./api";
import { useOnline } from "./anim";
import Auth from "./Auth";
import Layout, { type View } from "./Layout";
import Owner from "./Owner";
import Officer from "./Officer";
import Manager from "./Manager";
import Profile from "./Profile";

const FrontDoor = lazy(() => import("./FrontDoor"));
const KEY = "pannadesk.token";

export default function App() {
  const online = useOnline();
  const [token, setToken] = useState<string | null>(() => sessionStorage.getItem(KEY));
  const [user, setUser] = useState<User | null>(null);
  const [view, setView] = useState<View>("home");
  const [auth, setAuth] = useState<{ mode: "in" | "up"; role: Role } | null>(null);
  const signOut = useCallback(() => { sessionStorage.removeItem(KEY); setToken(null); setUser(null); setView("home"); setAuth(null); }, []);
  const signIn = (s: Session) => { sessionStorage.setItem(KEY, s.token); setToken(s.token); setUser(s.user); setView("home"); };

  // A refresh keeps the token in sessionStorage; load the user again to prove it is still valid.
  useEffect(() => {
    if (token && !user) api.profile({ token }).then(setUser).catch((x) => { if (x?.status === 401) signOut(); });
  }, [token, user, signOut]);
  useEffect(() => { window.addEventListener("pannadesk:expired", signOut); return () => window.removeEventListener("pannadesk:expired", signOut); }, [signOut]);

  const offline = online === false;
  if (!token) {
    if (auth) return <Auth mode={auth.mode} role={auth.role} onIn={signIn} onBack={() => setAuth(null)} offline={offline} />;
    return <Suspense fallback={<div className="boot" role="status">Opening PannaDesk…</div>}><FrontDoor go={(mode, role) => setAuth({ mode, role })} /></Suspense>;
  }
  if (!user) return <div className="boot" role="status">Loading your account…</div>;
  const s: Session = { token, user };
  return (
    <Layout user={user} view={view} onView={setView} onSignOut={signOut} offline={offline}>
      {view === "home" && (user.role === "owner" ? <Owner s={s} offline={offline} /> : user.role === "manager" ? <Manager s={s} /> : <Officer s={s} offline={offline} />)}
      {view !== "home" && <Profile s={s} section={view === "security" ? "security" : "profile"} onUser={setUser} onSignOut={signOut} />}
    </Layout>
  );
}
