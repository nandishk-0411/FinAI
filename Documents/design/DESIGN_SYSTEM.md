# KYCBOT Design System

Current tokens for `web/src/index.css` and `door.css`. Behaviour and screens: [../02-design.md](../02-design.md). Wireframes: [wireframes/kycbot-blueprint.html](wireframes/kycbot-blueprint.html). (The older KYCBOT light palette and Glass Iris are retired.)

> **Update (ADR-0018):** the product is **KYCBOT**, and the UI is now light: a soft pastel mesh (peach `#FFE8D6`, lavender `#EDE9FE`, sky `#DBEAFE`, mint `#E6F7EC`) over `#F7F5FF`, ink `#1E2A52`, royal blue `#2563EB`. No dark pages. The signed-in workspace is a desktop-style shell: icon rails left and right, the active tool in a centred window (tab bar, hard offset shadow, pointer tilt), status bar below. Every front-door slide has a turning CSS 3D object (`.prop`), plus the WebGL hero. Where older text below says dark navy, this note wins.

## Colour
| Token | Hex | Use |
|---|---|---|
| Deep Navy | `#0B172A` | Front door background, sidebar, headers |
| Navy 2 / 3 | `#12233F` / `#1B3358` | Surfaces and borders on navy |
| Royal Blue | `#2563EB` | Primary buttons, links, selection |
| Blue dark | `#1D4ED8` | Primary hover |
| Ice Slate | `#EDF2F7` | Workspace canvas |
| White | `#FFFFFF` | Cards |
| Line | `#D9E2EC` | Borders |
| Text 1 / 2 / 3 | `#0B172A` / `#44546A` / `#66768C` | Text on light |
| Checks Out | bg `#DCFCE7` / fg `#14532D` | Pill |
| Worth a Look | bg `#FEF3C7` / fg `#7C4A03` | Pill |
| Blocked, Fix Needed | bg `#FFE4E6` / fg `#9F1239` | Pill |
| Blurry, New Photo | bg `#E0E7FF` / fg `#312E81` | Pill |

## Typography
Headings Plus Jakarta Sans 600/700/800; body Inter 400/500/600 (both via `@fontsource`, bundled). Body 15px; table headers 11.5px uppercase; values and ids in monospace.

## Components
Card (white, 1px line, 12px radius), pill (text + dot), field (44px high, blue focus ring), buttons (primary, plain, danger, small), segmented control, tabs, drawer (right, 460px, Escape closes), table in a horizontal scroll wrapper, chat bubbles (draft = dashed amber), timeline, progress bar and four-step chip row for uploads.

## Motion
Front door only: Lenis smooth scroll, GSAP reveals, 7 degree cursor tilt, hero spin. All disabled under `prefers-reduced-motion`.

## Zero raw PII
Names, ID numbers, phones and emails are masked before storage; the UI shows counts and placeholders (ADR-0012).
