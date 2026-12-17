import { useState } from "react";
import type { Session } from "./api";
import { useOnline } from "./anim";
import Login from "./Login";
import Client from "./Client";
import Officer from "./Officer";

const KEY = "kycbot.session";

export default function App() {
  const online = useOnline();
  const [s, setS] = useState<Session | null>(() => {
    try { return JSON.parse(sessionStorage.getItem(KEY) ?? "null"); } catch { return null; }
  });
  const set = (n: Session | null) => {
    n ? sessionStorage.setItem(KEY, JSON.stringify(n)) : sessionStorage.removeItem(KEY);
    setS(n);
  };
  const offline = online === false;
  if (!s) return <Login onIn={set} offline={offline} />;
  const out = () => set(null);
  return s.role === "client" ? <Client s={s} offline={offline} onLogout={out} /> : <Officer s={s} offline={offline} onLogout={out} />;
}
