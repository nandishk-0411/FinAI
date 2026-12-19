import { useCallback, useEffect, useState } from "react";
import { Analytics } from "@vercel/analytics/react";
import { api, type Session, type User } from "./api";
import { useOnline } from "./anim";
import Auth from "./Auth";
import Layout, { type View } from "./Layout";
import Client from "./Client";
import Officer from "./Officer";
import Profile from "./Profile";

const KEY = "kycbot.token";

export default function App() {
  const online = useOnline();
  const [token, setToken] = useState<string | null>(() => sessionStorage.getItem(KEY));
  const [user, setUser] = useState<User | null>(null);
  const [view, setView] = useState<View>("home");
  const signOut = useCallback(() => { sessionStorage.removeItem(KEY); setToken(null); setUser(null); setView("home"); }, []);
  const signIn = (s: Session) => { sessionStorage.setItem(KEY, s.token); setToken(s.token); setUser(s.user); };

  // A refresh keeps the token in sessionStorage; re-load the user from the server to prove it is still valid.
  useEffect(() => {
    if (token && !user) api.profile({ token }).then(setUser).catch((x) => { if (x?.status === 401) signOut(); });
  }, [token, user, signOut]);
  useEffect(() => { window.addEventListener("kycbot:expired", signOut); return () => window.removeEventListener("kycbot:expired", signOut); }, [signOut]);

  const offline = online === false;
  if (!token) return (
    <>
      <Auth onIn={signIn} offline={offline} />
      <Analytics />
    </>
  );
  if (!user) return (
    <>
      <div className="boot" role="status">Loading your account…</div>
      <Analytics />
    </>
  );
  const s: Session = { token, user };
  const portal = view === "home" || view === "workbench";
  return (
    <>
      <Layout user={user} view={view} onView={setView} onSignOut={signOut} offline={offline}>
        <div hidden={!portal}>
          {user.role === "client"
            ? <Client s={s} offline={offline} />
            : <Officer s={s} offline={offline} tab={view === "workbench" ? "workbench" : "overview"} setView={setView} />}
        </div>
        {!portal && <Profile s={s} section={view === "security" ? "security" : "profile"} onUser={setUser} />}
      </Layout>
      <Analytics />
    </>
  );
}
