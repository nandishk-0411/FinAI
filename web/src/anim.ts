import { useEffect, useRef, useState } from "react";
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

/** One motion language: CSS uses the same curve (--ease). Durations stay short so banking tasks never wait on an animation. */
export const EASE = [0.22, 1, 0.36, 1] as const;
export const DUR = { fast: 0.16, base: 0.28, chart: 0.9 } as const;

/** Counts 0 -> n once when a figure first appears. Only for numbers already confirmed by the server; later changes jump straight to the new value. */
export function useCountUp(n: number, ms = 700) {
  const [v, setV] = useState(() => (reduced() ? n : 0));
  const played = useRef(reduced());
  useEffect(() => {
    if (played.current) { setV(n); return; }
    played.current = true;
    let raf = 0, t0 = 0;
    const tick = (t: number) => { t0 ||= t; const k = Math.min(1, (t - t0) / ms); setV(Math.round(n * (1 - (1 - k) ** 3))); if (k < 1) raf = requestAnimationFrame(tick); };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [n, ms]);
  return v;
}
