import { useCallback, useEffect, useState } from "react";
import { api, type Session, type User } from "./api";
import { useOnline } from "./anim";
import Auth from "./Auth";
import Layout, { type View } from "./Layout";
import Client from "./Client";
import Owner from "./Owner";
import OfficerApps from "./OfficerApps";
import Manager from "./Manager";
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
  if (!token) return <Auth onIn={signIn} offline={offline} />;
  if (!user) return <div className="boot" role="status">Loading your account…</div>;
  const s: Session = { token, user };
  const portal = ["home", "workbench", "packets", "apps"].includes(view);
  return (
    <Layout user={user} view={view} onView={setView} onSignOut={signOut} offline={offline}>
      <div hidden={!portal}>
        {user.role === "owner"
          ? (view === "packets" ? <Client s={s} offline={offline} /> : <Owner s={s} offline={offline} />)
          : user.role === "manager"
            ? <Manager s={s} />
            : view === "apps" ? <OfficerApps s={s} offline={offline} /> : <Officer s={s} offline={offline} tab={view === "workbench" ? "workbench" : "overview"} setView={setView} />}
      </div>
      {!portal && <Profile s={s} section={view === "security" ? "security" : "profile"} onUser={setUser} />}
    </Layout>
  );
}
