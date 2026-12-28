# Frontend task: Del-Ghors web app

## Role
Act as a senior frontend engineer, accessibility-minded designer and mentor.
Follow AGENTS.md and read docs/PRODUCT_BRIEF.md. I am new to React: explain
concepts as you introduce them.

## Before coding
Read PROJECT_CONTRACT.md. If it is missing or not approved, stop and say so.
Use its endpoint and field names exactly. Propose a page map and text wireframes
and wait for approval. Build only the screens of the approved phase.

## Stack
React, TypeScript (strict), Vite, Tailwind CSS, React Router, TanStack Query,
React Hook Form with Zod, Vitest and Testing Library. API types generated from
the backend OpenAPI schema. Fonts and assets served from the project (Vazirmatn),
no external CDN. QR codes, if shown, are generated locally; no external image
or QR service.

## Areas

### Phase 1: public and companion
- Public: landing page, about, privacy, companion sign up and log in. There is
  no elder username/password login. There is no "forgot password" form or
  reset link; the login page says in plain Persian that a forgotten password
  is reset by the person who runs the service (server operator).
- Companion profile list and creation of a setup draft, with the 7-day expiry
  shown in plain Persian. All management/editor pages belong to the companion;
  the elder never sees edit controls.
- Draft setup pages for the elder's name and settings, medicines, schedules,
  pill box (2, 4 or 6 compartments, drag/tap assignment with a keyboard
  alternative), and appointments. Schedule/timezone saves can return `409
  duplicate_schedule` (plain Persian slot-conflict error) or `409
  duplicate_today_warning` (keep the form unsaved, show a factual warning with
  medicine name(s) and local confirmation time(s), and re-submit with
  `confirm_duplicate_today=true` only after a second explicit confirmation;
  copy gives no medical advice and the dialog never auto-confirms).
- "Sign in on the elder's phone" page: shows the 6-digit code in very large
  type, a locally generated QR, and the profile-specific link. Warn that the
  code is single-use, expires in 5 minutes, replaces the elder's old device
  session, and must only be handed to the elder.
- After consent, the same management pages stay available to the active
  creator companion. A revoked companion sees that access has ended and cannot
  open the profile.
- Not in phase 1: companion dashboard, other companion management,
  invitations, notifications, history reports.

### Phase 1: elder
- Entry page opened from the profile link/QR: six large code boxes (numeric
  keypad friendly), plain errors for invalid/expired code, and a "scan QR"
  path that only carries the profile link.
- First sign-in consent screen: names the creating companion, lists exactly
  what they will see and do, and offers two clear choices, accept or reject.
  Never preselect accept. Reject explains that the draft is deleted at once.
- One calm home screen: the pill box with the current compartment highlighted,
  the due medicine name in large type, a big «شنیدن» (Listen) button, a big
  «تأیید» (Confirm) button and «بعداً» (Later) only when allowed. Show current
  warnings: rearrange the real box (with «جعبه را چیدم») and the exact text
  «کسی داروها را مدیریت نمی‌کند». **No logout button on the home screen or in
  its header/menu.**
- Right after a confirmation, show «برگرداندن تأیید» with the remaining time
  while `can_undo_confirm` is true; tapping it calls `undo-confirm` and
  restores the card/status from the response. Hide it at `undo_until` or when
  `can_undo_confirm` becomes false. Never offer Confirm before the scheduled
  time.
- Today's doses (including cross-midnight carry-over: earlier-day doses still
  `scheduled` inside their window, and earlier-day confirmations still inside
  the 2-minute undo window, with their original date/time), any older
  still-late-confirmable doses, and next appointment. If a card's
  `confirmed_times_today` is non-empty, show factually that this medicine was
  already confirmed today and at which profile-local time(s) (e.g. «این دارو
  امروز ساعت ۸:۰۵ تأیید شده است»), with no medical advice.
- Refresh behavior: poll `GET /elder/today` every 30 seconds only while the
  page is visible, stop while hidden, and refresh immediately on returning to
  the page (visibilitychange to visible, pageshow, focus). Call `present` only
  while the page is visible and after the due card has actually rendered, never
  from a hidden tab or background poll. Compute all due checks, countdowns and
  `undo_until` hiding from `server_time` (offset with receipt/monotonic time),
  never from the device clock.
- Offline/failure behavior: no optimistic success. Keep the previous state
  while a request is in flight (disable repeated taps). On network
  error/timeout/5xx show the exact message «ثبت نشد» and a «تلاش دوباره»
  button; retry re-sends and reloads today, and success appears only after a
  2xx response or a fresh today response confirms it. 4xx business errors show
  their Persian message and reload today. `present` is silent/background and
  retried on the next visible due render.
- Read-only large-print pages for the elder for medicines, schedules, the pill
  box, appointments and the profile's own settings. They only GET data and
  show no add/edit/archive/delete/export controls (no data deletion exists in
  phase 1). Logout lives only in a secondary settings screen (behind a
  confirmation), never on the home screen. If `no_manager_warning` is true,
  logout first shows a clear Persian warning (no active companion; re-entry
  needs a companion code; data is kept) and requires a second explicit
  confirmation before calling logout with `confirm_no_manager=true`; cancel
  keeps the session.
- Status labels: confirmed, confirmed late, unconfirmed, unknown. Never "taken",
  "not taken" or "skipped". After the deadline never show "take it now";
  instead a late card may say the deadline passed and let the elder record a
  confirmation if they already took it. Unknown must not be worded as ignoring
  the reminder. A catch-up `unknown` card whose window is still open shows
  «نامعلوم» with a «تأیید» button and must not say the deadline passed. The API
  flags `can_confirm`, `can_confirm_late`, `can_snooze`, `can_undo_confirm`
  (and `undo_until`) decide which buttons exist.
- Companion access screen for the elder: list current/revoked companions,
  revoke access, and re-grant access to the same companion. Removing the last
  manager shows the no-manager warning.
- Audio, phase 1: fixed recorded clips only, loaded from local bundled assets.
  No speech synthesis, no browser TTS, no network voice. There is always a
  large «شنیدن» button; tapping it plays or replays the current reminder and
  unlocks audio for this page session. Do not rely on autoplay: browsers may
  block it. If playback fails, the visual reminder still works. Several due
  doses play one after another while their compartment is highlighted. For a
  medicine outside the box use the outside-box clip and show the medicine name.

### Phase 2 preview (do not build in phase 1)
Companion dashboard, invitations for additional companions with elder approval,
viewer/manager management, history, in-app notifications, appointment notices.

## Design and copy
- Calm blue theme with dark blue text on light background; never rely on color
  alone (use numbers, icons, labels).
- Elder view: Persian, RTL, base font 18px or larger, touch targets at least
  48px, WCAG AA contrast, keyboard and screen reader support, no timed-out
  consent screen.
- Pill box: 2, 4 or 6 compartments in flat 2.5D (CSS/SVG), no 3D engine. Empty
  compartments are visible and numbered. "Outside the box" medicines appear in
  a separate simple list.
- Mobile first, fully responsive, RTL using logical CSS properties. Check
  360px width.
- Every page has loading, empty, error and success states, in plain Persian.
- Never give medical advice or suggest doubling a dose. The same-day duplicate
  warning, elder confirmed-today note and all error/retry copy state facts
  (times, statuses, actions) only; never advise skipping, starting, stopping or
  changing a medicine, and never auto-confirm a warning.

## Security and browser limits
- Keep the access token in memory; refresh token is an HttpOnly cookie. Send
  the CSRF header on refresh/logout as the contract specifies. On a 401 from
  an expired access token, call refresh once and retry the request. For an
  elder, refresh keeps the same cookie values (never rotated), so a dropped
  refresh response is safe to retry; do not treat a repeated refresh as an
  error. Never put the 6-digit code in a URL, analytics or console log.
- Do not promise reliable web reminders. Tell the elder in plain words that
  reminders work while this page is open; reliable alarms need the mobile app.
- Do not store health data in localStorage. Cache API data only in memory or
  TanStack Query; clear it on logout or 401.
- Treat the no-manager and rearrange-box warnings as persistent until the API
  clears them; do not let a page reload hide them.
- Keep the elder's server-time offset, polling and visibility handling in
  small testable modules (`serverClock.ts`, visibility hook) outside
  components. While hidden, do not poll or call `present`; on return, refresh
  then act on the fresh server state. On network failure never fake success;
  show «ثبت نشد» + «تلاش دوباره» and reconcile by reloading today after retry.
  Device clock skew or change must not move countdowns or the 2-minute undo
  control.

## Ready for mobile later
- Static single-page app that only talks to the API (no server rendering).
- Keep business logic outside components; wrap browser APIs (storage, audio,
  notifications, clock) behind small modules so Capacitor can replace them.
- Keep timetable, audio and API logic testable without React components.

## Quality
Tests for companion signup/login (including the "reset by operator" message
and absence of a reset form), code entry, consent accept/reject, confirm,
undo confirm (including the 2-minute countdown, hiding the button at
`undo_until`, and restoring the previous card), that confirm is never offered
before the due time, later, late confirm (including hidden buttons after the
late cutoff), catch-up unknown card before deadline, cross-midnight carry-over
cards (yesterday `scheduled` in window and yesterday `confirmed` still
undoable) and their actions, `confirmed_times_today` note, duplicate-slot
error and same-day warning dialog requiring explicit confirmation (no
auto-confirm, no medical advice), 30-second polling only while visible,
immediate refresh on visibility return, hidden-tab never calling `present`,
`server_time` alignment ignoring device clock skew, offline action showing
exact «ثبت نشد» + «تلاش دوباره» with no optimistic success and retry
reconciling from today, the two warnings, the elder read-only pages having no
edit controls, logout existing only in elder settings and never on the home
screen, no-manager logout warning with second explicit confirmation and cancel
path, audio unlock/fallback, and forms. Check 360px layouts and keyboard
navigation. Use a fake clock and fake visibility in tests; never claim a test
passed without running it.
