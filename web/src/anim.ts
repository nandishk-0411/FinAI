import { useEffect, useRef, useState } from "react";
import { api } from "./api";

export const reduced = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/** One coordinated Web Animations timeline. Elements opt in with data-a; stages run in order. */
const STAGES: [string, number, Keyframe[], number, number][] = [
  // [data-a value, start ms, keyframes, duration, stagger]
  ["rise", 0, [{ opacity: 0, transform: "translateY(10px)" }, { opacity: 1, transform: "none" }], 450, 35],
  ["orb", 250, [{ opacity: 0, clipPath: "circle(46% at 50% 50%)", transform: "scale(.92)" }, { opacity: 1, clipPath: "circle(75% at 50% 50%)", transform: "scale(1)" }], 700, 0],
  ["fade", 550, [{ opacity: 0 }, { opacity: 1 }], 400, 0],
  ["word", 700, [{ transform: "translateY(105%)" }, { transform: "none" }], 550, 80],
  ["settle", 950, [{ opacity: 0, transform: "translateY(14px) scale(.985)" }, { opacity: 1, transform: "none" }], 500, 90],
  ["tree", 1350, [{ opacity: 0 }, { opacity: 1 }], 600, 0],
];

export function playEntrance(root: HTMLElement) {
  if (reduced()) return;
  for (const [key, start, frames, dur, gap] of STAGES) {
    root.querySelectorAll<HTMLElement>(`[data-a="${key}"]`).forEach((el, i) =>
      el.animate(frames, { duration: dur, delay: start + i * gap, easing: "cubic-bezier(.2,.7,.2,1)", fill: "backwards" }),
    );
  }
}

export function useEntrance(dep: unknown) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (ref.current) playEntrance(ref.current);
  }, [dep]);
  return ref;
}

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
