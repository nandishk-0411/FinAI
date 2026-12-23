import { useLayoutEffect, useRef } from "react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import { reduced } from "./anim";

gsap.registerPlugin(ScrollTrigger);

/** Scenes fall back to a plain readable page for reduced motion and for a phone held sideways. A laptop at
 * 150% scaling leaves a browser page only 550 to 590 pixels tall, so the limit must stay well below that. */
export const isStill = () => reduced() || window.innerHeight < 450;
export const small = () => window.innerWidth < 900;

/** Runs a scene's scroll choreography inside one gsap context, so leaving the page cleans it all up. */
export function useScene(build: (el: HTMLElement) => void) {
  const ref = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    if (!ref.current || isStill()) return;
    const el = ref.current, ctx = gsap.context(() => build(el), el);
    return () => ctx.revert();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return ref;
}
/** Progress 0 to 1 while the scene's sticky stage is held on screen. */
export const held = (el: HTMLElement, more: ScrollTrigger.Vars = {}): ScrollTrigger.Vars => ({ trigger: el, start: "top top", end: "bottom bottom", scrub: 0.6, invalidateOnRefresh: true, ...more });
