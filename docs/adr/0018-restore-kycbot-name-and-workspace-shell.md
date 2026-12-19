# ADR-0018: Restore the KYCBOT name; desktop-style workspace shell

Status: accepted. Supersedes the naming in ADR-0014 (its Smart Checker vs four AI agents split stands).

## Context
ADR-0014 renamed the product to PannaDesk. The team's product name is KYCBOT, so the rename was a mistake. The workspace also used a conventional top bar plus sidebar, which hid the roles' tools behind a long page.

## Decision
- The product is **KYCBOT** everywhere users see it: titles, logo ("KB"), emails (`*@kycbot.test` for seeded demo accounts), docs, wireframes.
- Infrastructure identifiers are not renamed: the Supabase Storage bucket stays `pannadesk-documents` (it exists in the live project), and migration files keep their order.
- The signed-in workspace becomes a desktop-style shell: a slim icon rail on the left (role destinations), a quick-links rail on the right, and the active tool in a centred window with a tab bar and a status bar. Inspired by the Surya Raj Jadeja workspace and PostHog about page; the look is our own (navy and royal blue).

## Consequences
Seeded demo emails change from `@pannadesk.test` to `@kycbot.test`. Old local databases keep the old emails until re-seeded.
