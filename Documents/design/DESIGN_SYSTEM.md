# KYCBOT Design System (blueprint draft)

> **Superseded for colour and type by Glass Iris** (`../02-design.md`, `docs/adr/0009`). Screen names, component behaviour and the zero-PII rule below still apply; the light navy/emerald palette does not.

Design reference for the future KYCBOT web app (the app now exists in `web/`). Wireframe: [kycbot-blueprint.excalidraw](wireframes/kycbot-blueprint.excalidraw).

## Screen names
Use only these names in the UI, docs and code. Never show internal prototype labels.

1. Packet Queue & Upload
2. Document Inspector & PII Shield
3. Compliance Ledger & TimesFM Range
4. Cited Case Brief & Officer Sign-Off
5. MCP Tools & Audit Governance

## Colour palette
| Token | Hex | Use |
|---|---|---|
| Navy 900 | `#0b1b34` | Sidebar, primary text on light |
| Navy 800 / 700 | `#12264a` / `#1b3562` | Sidebar surfaces, selected state |
| Slate 50 | `#f8fafc` | Page background |
| White | `#ffffff` | Cards |
| Slate 200 | `#e2e8f0` | Borders |
| Emerald 600 | `#059669` | Brand accent, `PASS`, Approve |
| Amber 700 | `#b45309` | `SOFT_FLAG`, forecast highlight |
| Red 600 | `#dc2626` | `HARD_FAIL`, Reject |
| Orange 700 | `#c2410c` | `NEEDS_ATTENTION` |
| Slate 600 | `#475569` | `UNREADABLE_NEEDS_RESCAN`, `NOT_PRESENT` |
| Sky 700 | `#0369a1` | Citations, read-only tools |
| Violet 700 | `#6d28d9` | Human-gated tools |

Status is always shown as text in the badge, never by colour alone.

## Typography
Inter, falling back to system-ui / Segoe UI. Page title 20px semibold; card title 14px semibold; body 14px; table headers 12px uppercase; citations and values in monospace 12px.

## Components
- **Card**: white, 1px slate-200 border, 12px radius, small shadow, optional header row.
- **Badge**: pill, 11px semibold, tinted background with matching ring.
- **Data table**: no zebra, 1px row dividers, hover row highlight, clickable rows where noted.
- **Slide-over drawer**: right-aligned 420px panel over a dimmed backdrop; shows `{source_file, page, line | json_pointer}` and the redacted cited text.
- **Decision buttons**: disabled (grey) until the reason has at least 10 characters.
- **Sidebar**: 288px navy, logo, branch badge, packet switcher, five nav items.

## Zero raw PII
Only counts and masked placeholders are rendered. See ADR-0007 in `../06-decisions.md`.

## Editing the wireframe
**Excalidraw (default):** open `wireframes/kycbot-blueprint.excalidraw` at excalidraw.com (Open) or in VS Code with the Excalidraw extension. Edit, save over the same file, commit.

**Penpot (for hi-fi mockups):** create a file at penpot.app, use the palette above as colour styles, export as `.penpot` into `Documents/design/` and commit. Keep screen names identical to the list above.
