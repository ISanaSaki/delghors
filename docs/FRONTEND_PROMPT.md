# Frontend task: Del-Ghors web app

## Role
Act as a senior frontend engineer, accessibility-minded designer and mentor.
Follow AGENTS.md and read docs/PRODUCT_BRIEF.md. I am new to React: explain concepts as you introduce them.

## Before coding
Read PROJECT_CONTRACT.md. If it is missing or not approved, stop and say so.
Use its endpoint and field names exactly. Propose a page map and text wireframes
and wait for approval.

## Stack
React, TypeScript (strict), Vite, Tailwind CSS, React Router, TanStack Query,
React Hook Form with Zod, Vitest and Testing Library. API types generated from
the backend OpenAPI schema. Fonts and assets served from the project (Vazirmatn),
no external CDN.

## Areas
Build only the screens of the current phase in PROJECT_CONTRACT.md.
- Public: landing page, about, privacy, sign up, log in.
- Elder view: one screen with the next dose, the highlighted compartment, a big
  "confirm" button, "later", today's list, next appointment, call companion.
- Companion view: dashboard, profiles, medications, schedules, pill box setup,
  appointments, history, invitations, settings.

## Design
- Calm blue theme with dark blue text on light background; never rely on color
  alone (use numbers, icons, labels).
- Base font 18px or larger in the elder view, touch targets at least 48px,
  WCAG AA contrast, keyboard and screen reader support.
- Pill box: 2, 4 or 6 compartments in flat 2.5D (CSS/SVG), no 3D engine.
- Mobile first, fully responsive, RTL using logical CSS properties.
- Every page has loading, empty, error and success states, in plain Persian.

## Ready for mobile later
- Static single-page app that only talks to the API (no server rendering).
- Keep business logic outside components; wrap browser APIs (storage, audio,
  notifications) behind small modules so Capacitor can replace them.
- Play recorded audio files for reminders (I will record them; give me the list
  of sentences). Do not promise reliable alarms on the
  web; tell the user that reminders need the mobile app.

## Quality
Tests for the confirm-dose flow and forms; check layouts at 360px width.
