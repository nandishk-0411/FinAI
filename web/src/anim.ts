import { useEffect, useState } from "react";
import { api } from "./api";

export const reduced = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Polls FastAPI so the UI can show an offline banner. */
export function useOnline() {
  const [online, setOnline] = useState<boolean | null>(null);
  useEffect(() => {
    let alive = true;
    const tick = () => api.ping().then(() => alive && setOnline(true), () => alive && setOnline(false));
    tick();
    const t = setInterval(tick, 5000);
    return () => { alive = false; clearInterval(t); };
  }, []);
  return online;
}
