# Frontend Redesign Implementation Plan

**Goal:** Rebuild every page of `frontend/` on one restrained visual system without changing behaviour.
**Architecture:** New tokens in `globals.css`; shared public and dashboard components; each page keeps its data
logic and gets new markup. Executed natively in one session.
**Tech Stack:** Next.js 16, React 19, Tailwind 4, existing Radix/shadcn components. No new dependencies.
**Spec:** `docs/superpowers/specs/2026-12-24-frontend-redesign-design.md`

## Global Constraints
- Every URL, API call and dashboard feature stays. Legal wording unchanged. No backend changes.
- Green = action, amber = needs attention, red = error. No gradients, glows, glass, per-card accents.
- No claims the product does not support; paid plans shown as planned.

## Review Focus
- Signed-out (guest) visitor on every dashboard page: page renders, actions open the sign-in dialog.
- API down: error state with retry, never an endless spinner or a false "empty".
- 390px wide phone: no horizontal scroll. Dark mode: readable everywhere.
- Long titles, emails and notes wrap.

## Tasks
Each ends with lint, type check, build and a browser check of the affected pages.
- [x] 1. Tokens, typeface, base components, `components/dashboard/*`, `components/site/*`, navbar, footer, theme toggle
- [x] 2. Dashboard shell, grouped sidebar, sign-in dialog, Overview
- [x] 3. Tasks, Chat history, Memory, Knowledge, Activity
- [x] 4. WhatsApp, Apps, Alerts
- [x] 5. Home page
- [x] 6. Pricing, About, Security, Contact, Request access, Help, Docs, API reference, Status, News, Careers, Titan
- [x] 7. Legal pages on the shared layout; verify their wording is unchanged by text diff
- [x] 8. Full browser sweep: all routes, light/dark, phone/desktop, guest, signed in with mocked API, API down
