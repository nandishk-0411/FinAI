# Glass Iris web UI: self-contained orb, semantic verdict colours only

> **Partly superseded (22 December 2026):** the redesign on `main` (`2416791`) replaced the Glass Iris look with an espresso and amber one and dropped Tailwind and Inter Tight; the portals use `web/src/ds.css`. The rules on verdict colours, reduced motion and the closed client payload still stand.

The demo front end (`web/`, React 18 + Vite + TypeScript + Tailwind + Lucide + Recharts) uses the **Glass Iris** visual system: `#0E0E0E` canvas, `#151515`–`#1D1D1D` glass tiles, Inter Tight (bundled via `@fontsource`, no font CDN), a top ambient glow (blue, violet and faint cyan lobes) and a blue→violet accent. Layout is scaled by one unit `--u = clamp(0.62px, min(100vw/1440, 100dvh/1008), 1.15px)` against a 1440×1008 artboard, so the stage fills any viewport without letterboxing.

- **Orb:** `GlassOrb` is pure CSS plus Web Animations (conic core, pulsing inner sphere, specular sheen, radial mask melting into the canvas). No video or CDN asset. Under `prefers-reduced-motion: reduce` it stays a still plate and the entrance timeline is skipped.
- **Colour exception:** chrome, glows, buttons and navigation stay blue/violet/neutral. Warm or red colour is allowed only on the four verification verdict pills: `PASS` emerald, `SOFT_FLAG` amber, `HARD_FAIL` rose, `UNREADABLE_NEEDS_RESCAN` slate. Every other status (FOUND, NOT_PRESENT, SUSPECTED_INJECTION, UNVERIFIED_TIMEOUT) is a neutral violet pill, so colour always means "a compliance verdict".
- **Two portals, one shell:** the Login Gate routes `client` and `officer` to separate screens. The client screen renders only the closed `ClientView` payload (status, tracker, message, actions); rule ids, officer notes and raw identifiers never reach it.

## Consequences

The glow trips `impeccable detect`'s `radial-halo` rule; this is deliberate and accepted. The demo auth caveat of ADR-0008 still applies. The API gained CORS limited to `127.0.0.1`/`localhost` on ports 5173 and 4173.
