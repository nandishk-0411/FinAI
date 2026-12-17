# 02 · Design: Glass Iris

Source of truth for the web UI in `web/`. Decision record: `docs/adr/0009-glass-iris-web-ui.md`.

## Scale and type
- Unit `--u = clamp(0.62px, min(100vw/1440, 100dvh/1008), 1.15px)`; 0.92px on phones. Body text never drops below 12–14px (`max()` floors).
- Inter Tight 400/500/600, bundled offline. Greeting 17u `#8C8C8C`; headline 30u uppercase white, weight 500.
## Colour
- Canvas `#0E0E0E`, tiles `#151515`/`#1D1D1D`, text `#FFF`, `#8C8C8C` (body secondary), `#6E6E6E` (disabled/placeholder dashes only, below 4.5:1).
- Glow: blue `rgba(64,110,255,.78)` centre, violet `rgba(124,72,240,.42)` right, cyan `rgba(60,190,230,.16)` left. Accent `#2F6BFF → #5A4CF5`.
- Verdict pills only: PASS emerald, SOFT_FLAG amber, HARD_FAIL rose, UNREADABLE_NEEDS_RESCAN slate. No other warm/red decoration.
## Screens
1. **Login Gate**: orb, "Welcome to KYCBOT", "VERIFY WITH CONFIDENCE", gradient-hairline card with role toggle, Login ID, demo chips, demo badge.
2. **Client Portal**: Assistant Mode (708u hero, 114u composer, three quick-action cards, recent-updates tree) and My Packet Status (plain-English stepper).
3. **Officer Portal**: Overview (KPIs, drop zone, filterable queue) and Workbench (PII Shield, Document Inspector with citation drawer, Compliance Ledger + sales-range chart slot, cited Case Brief, decision panel).
## Motion
One Web Animations timeline (`anim.ts`): rail/top bar rise → orb clip-path 0.92→1 → greeting fade → headline words rise from masks → sub, composer, cards settle → history tree fades. Skipped entirely under reduced motion.
## Responsive
Tablet: cards and splits stack. Phone: top bar wraps to two rows, cards full width, timestamps under titles.
## Accessibility
Global `:focus-visible` ring, semantic buttons/labels, drawer closes on Escape and returns focus, 30–34px minimum targets.
