# Backend task: Del-Ghors API

## Role
Act as a senior backend engineer and mentor. Follow AGENTS.md and read
docs/PRODUCT_BRIEF.md and PROJECT_CONTRACT.md first.

## First step (no code)
- Read PROJECT_CONTRACT.md. If it is missing or not explicitly approved, stop.
- Work only on the approved phase and task. Do not start phase 2 while phase 1
  is unfinished.
- If a requirement is unclear or contradicts the contract, ask before changing
  anything; never change an API rule silently.

## Stack
Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic, PostgreSQL,
pytest, ruff, Docker Compose. Redis and Celery only from phase 2.

## Architecture
Modular monolith, layered: router -> service -> repository -> database.
Build only the current phase.

Phase 1 modules: auth, care_profiles (includes companion links and consent),
medications (includes schedules), pillbox, doses, appointments, audit.
Later modules (do not create before their phase): notifications, reports.

## Domain
- User: a companion login (username + password). One user may manage several
  profiles.
- CareProfile: the elderly person. Status `pending_activation` (setup draft)
  or `active`. One PillBox per profile. `created_by_user_id` records the
  creator. The elder is not a User and has no password. An active profile also
  stores `dose_generated_through`, the last instant through which dose
  generation has run (null while pending; equals `activated_at` at activation;
  never moves backwards).
- CompanionLink: connects a User to a CareProfile. Phase 1 has exactly one,
  the creator, role `manager`. Status: `setup` (draft access only), `active`
  (after elder consent), `revoked`. Phase 2 adds invitations, more companions
  and role `viewer`; adding a companion always needs elder approval.
- PillBox: 2, 4 or 6 numbered compartments. Each compartment holds at most one
  medicine; each medicine is in at most one compartment. Medicines without a
  compartment are "outside the box". No inventory or pill counting.
  Layout changes on an active profile set a rearrangement warning that stays
  until the elder or an active manager acknowledges "I arranged the box".
- Medication: name, notes, archived flag. Schedule: belongs to one medicine,
  has dose amount text, local times, ISO weekdays (1=Mon .. 7=Sun), start and
  end date, and cancellation time. Different dose amounts at different times
  need separate schedules. Two non-cancelled schedules of the same medicine may
  never share a weekday+time slot on a common local date (`409
  duplicate_schedule`).
- DoseEvent: one medicine at one scheduled instant. Statuses: `scheduled`,
  `confirmed`, `unconfirmed`, `unknown`, `cancelled`. Confirmed has
  `confirmation_timing` = `on_time` or `late`, `confirmed_at`, and an internal
  `pre_confirm_status` (`scheduled`, `unconfirmed` or `unknown`) used to undo a
  confirmation; all three are non-null only while confirmed. `cancelled` is
  internal (schedule ended/archived, medicine archived) and never shown as
  "skipped" in the UI. Every Dose response includes computed
  `confirmed_times_today` (ascending `confirmed_at` values of non-cancelled
  confirmed doses of the same medicine scheduled on the profile-local today;
  includes the dose itself when confirmed; empty array otherwise).
- Appointment, AuditLog, ElderLoginChallenge, AuthSession.

## Rules
- Store timestamps in UTC. Schedules, local dates and day boundaries use the
  profile's IANA time zone (default Asia/Tehran). API dates are Gregorian ISO;
  the UI displays Jalali.
- Dose generation has two passes and is idempotent via the partial unique
  index on `(schedule_id, scheduled_at) WHERE status <> 'cancelled'` and
  `ON CONFLICT DO NOTHING`, with the profile row locked:
  1. Catch-up: every occurrence in `(dose_generated_through, now]` with no
     non-cancelled event is inserted as `status='unknown'` (never
     `unconfirmed`; `first_presented_at` null, `snooze_count=0`). Existing
     events from horizon pre-generation are untouched.
  2. Future: occurrences in `(now, horizon_end]` are inserted as `scheduled`,
     where `horizon_end` is 23:59:59 on local day today + 7 days.
  3. Set `dose_generated_through = now`.
  A gap longer than 7 days must therefore never lose missed doses. Every
  timing mutation (consent accept, medicine archive, schedule create/edit/
  delete, time zone, window/snooze) first runs catch-up through `now` under the
  old definitions in the same transaction, then applies the change and only
  generates/rebuilds `(now, horizon_end]`. A new or edited schedule never
  creates events for occurrences at or before `now` (no fake past doses).
  Never create events before profile activation. Run catch-up/generation
  before dose reads/actions and lazily on companion profile reads.
- Duplicate reminder slots: on S2/S3 (draft and active), reject with `409
  duplicate_schedule` and `details.conflicting_schedule_ids` when the new or
  edited schedule and another non-cancelled schedule of the same medicine have
  any local date in both date ranges whose weekday is in both `weekdays` sets
  and a time in both `times` sets. Sharing weekdays/times is fine if no such
  common date exists; cancelled schedules, other medicines and `dose_amount`
  never conflict. Lock the medicine row for the check and write.
- Same-day duplicate warning: on S2, S3 or C7 timezone change, after computing
  the post-change future occurrences and before writing anything, if applying
  the change would generate at least one future occurrence today (profile-local
  date at `now`, new zone for C7) whose instant has no existing non-cancelled
  event for that medicine and the medicine has at least one non-cancelled
  confirmed event scheduled today (new zone for C7), reject without changes
  (roll back catch-up/watermark too) with `409 duplicate_today_warning` and
  `details.medications = [{medication_id, medication_name, confirmed_times:
  [confirmed_at...]}]` sorted by name then id unless the request has
  `confirm_duplicate_today=true` (optional boolean, never stored). When
  applied, audit `meta.duplicate_today_acknowledged=true` on the change.
  Warning/card text is factual, never medical advice.
- Profile settings: `dose_window_minutes` default 60 (allowed 15..240),
  `snooze_minutes` default 15 (allowed 5..60, less than the window). One
  "Later" per dose. The API allows snooze only when no snooze was used and
  `now + snooze_minutes < deadline_at`. Settings changes catch up the old
  settings through `now` first and affect only future, untouched events; they
  are not applied to an event already due or resolved.
- `deadline_at = scheduled_at + dose_window_minutes`. Late confirmation is
  allowed until 23:59:59 on the profile-local date on which `deadline_at`
  falls (`late_until_at`).
- The elder client calls `present` when a due reminder is actually rendered on
  screen. At `deadline_at`: if `first_presented_at` is set the event becomes
  `unconfirmed`; otherwise it becomes `unknown`. Resolve overdue events lazily
  on reads/actions in phase 1. `unknown` is never reported as ignored.
- `confirm` before `scheduled_at` returns `409 dose_not_due`. At or after
  `scheduled_at` and before the deadline it sets `confirmed` + `on_time`
  (including catch-up `unknown` events whose window is open). After the
  deadline and up to `late_until_at`, confirming an `unconfirmed` or `unknown`
  event sets `confirmed` + `late`. Confirming twice has no extra effect and
  does not reset `confirmed_at` or the undo window. After `late_until_at`
  confirmation is rejected with `409 late_window_closed`. No reminder copy
  after the deadline may tell the elder to take the medicine now.
- Undo confirmation: `POST /elder/doses/{id}/undo-confirm` (elder only) is
  allowed for 2 minutes from `confirmed_at` (inclusive boundary
  `now <= confirmed_at + 120s`). It restores `pre_confirm_status`, clears
  `confirmation_timing`, `confirmed_at` and `pre_confirm_status`, keeps
  `first_presented_at`/`snooze_count`/`snoozed_until`, and reapplies overdue
  resolution if the deadline has passed (restored `scheduled` becomes
  `unconfirmed` when presented, else `unknown`). Errors: `409
  dose_not_confirmed`, `409 undo_window_closed`. Audit `dose.confirm_undone`
  with original timing and restored status, no health details. The API returns
  `can_undo_confirm` and `undo_until` on every dose.
- Setup draft expires and is hard-deleted 7 days after creation if the elder
  never signs in. Rejecting consent at first sign-in hard-deletes the draft at
  once. Revoking consent keeps the data for the elder, blocks the companion
  immediately, and sets the "no active manager" warning while no active manager
  exists. The elder may re-grant the same companion. After activation there is
  no delete/erase API or CLI for profile data; revoking/logout keeps data
  (export/deletion is phase 3, P3-04).
- Elder today (D1): after catch-up and overdue resolution, `doses` includes
  today's events plus carry-over events from earlier local dates still
  actionable at `server_time`: `scheduled` with `now < deadline_at` (including
  snoozed) and `confirmed` with `now <= confirmed_at + 2 minutes`, ordered by
  `scheduled_at` then `id` with original dates/times and
  `confirmed_times_today`. Earlier unresolved `unconfirmed`/`unknown` within
  `late_until_at` stay in `overdue`; confirmed is never in `overdue`; expired
  carried-over `scheduled` resolves first and then moves to `overdue` if still
  within late cutoff. Add index `(care_profile_id, status, confirmed_at)`.
- Logout guard: for an active elder session whose profile has
  `no_manager_warning=true`, A5 without body field `confirm_no_manager=true`
  returns `409 logout_confirmation_required` and revokes/clears nothing; with
  the flag it returns `204` normally. Companion, consent-pending sessions and
  elders with an active manager need no flag. Logout never deletes data. The
  UI warns and asks for a second explicit confirmation before sending the flag.
- Elder sign-in: code is 6 digits, generated with a CSPRNG, stored only as a
  keyed hash, valid 5 minutes, single use, max 5 attempts, rate limited, never
  logged. It works only together with an unguessable challenge id in the
  profile-specific link/QR. A new code invalidates older unused codes. Only the
  setup creator (draft) or an active manager (active profile; phase 1 creator)
  may generate it. Redeeming a code on an active profile revokes every previous
  elder session for that profile and writes both events to AuditLog. Elder has
  one active device session at a time. No printed recovery codes or passkeys in
  phase 1; document the lockout limitation honestly.
- Elder session lifetime and refresh: 365 days sliding, extended on every
  successful authenticated request and refresh; access tokens still expire in
  15 minutes. The elder refresh token is a stable 256-bit opaque secret (stored
  hashed, HttpOnly cookie `dg_refresh` with `Max-Age=31536000`) and `dg_csrf`
  is stable too; neither rotates. Refresh returns a new access token, the same
  cookie values and a renewed Max-Age, and slides the server-side expiry. A
  lost refresh response never revokes the session: retrying with the same
  cookie succeeds. Only a new redemption, logout, pending-draft
  expiry/rejection, or 365 days of inactivity ends it. Document the accepted
  stolen-cookie trade-off.
- Companion auth: Argon2 password hashing, rate limit on login, 15-minute
  access token whose session is checked on every request (revocation is
  immediate), rotating refresh token (30 days) in an HttpOnly cookie, rotating
  CSRF cookie, CSRF double-submit protection on refresh/logout, reuse of a
  rotated-out refresh token revokes the session. Pending-consent elder sessions
  use the elder session mechanics and may only read and answer the consent
  screen.
- Companion password reset: no public reset endpoint or token, no e-mail/SMS.
  `python -m app.cli reset-companion-password --username <user>` in
  `backend/app/cli.py` prompts twice for the new password with echo off (never
  accepted as argv/env), updates the Argon2id hash, revokes all companion
  sessions of that user, and audits `companion.password_reset` (actor
  `system`, `meta={"via": "admin_cli"}`, no password/username) in one
  transaction. Unknown user, weak or mismatched password exit non-zero without
  changes.
- `revoke` consent invalidates any login challenges created for that profile
  and blocks the companion on the next request. Only the elder can revoke or
  re-grant consent. Phase 2 invitations and extra companions are out of scope.
- Check permission on every object, not only that the user is logged in.
  Inaccessible objects return 404 to avoid leaking existence; an accessible
  object with an insufficient role returns 403. Companions cannot confirm,
  snooze, present or undo a dose; only the elder can. In phase 1 the elder
  active session is read-only for profile settings, pill box, medicines,
  schedules and appointments and gets `403 forbidden` on all those edit
  endpoints. The elder's only mutations are present, snooze, confirm, undo
  confirm within 2 minutes, acknowledge the layout warning, and revoke or
  re-grant companion consent. Viewers (phase 2) can never mutate.
- API under `/api/v1`, one error envelope, pagination on lists, OpenAPI must
  match PROJECT_CONTRACT.md. No SMS, e-mail, TTS or foreign online services in
  core features. No secrets in git; keep `.env.example` current.

## Phases
1. Companion auth with operator password-reset CLI; setup draft with 7-day
   expiry; elder code sign-in with 365-day sliding session, consent, rejection,
   revocation and re-grant; profile settings; medicines, schedules with
   duplicate-slot rejection and same-day duplicate warning, one pill box with
   layout warning; dose generation with watermark catch-up and state
   resolution; present, snooze, confirm (on time and late), undo confirm within
   2 minutes; today's doses including cross-midnight carry-over; appointments;
   elder read-only views and actions; no-manager logout guard; no data deletion
   after activation; audit log. Only the creator companion.
2. Additional companions with elder approval, viewer/manager roles, companion
   dashboard, history, in-app notifications, Celery jobs for unconfirmed doses
   and appointment notices. Redis/Celery start here.
3. Reports (PDF), refill tracking and warnings, emergency card, deployment,
   profile data export and deletion after activation (P3-04; define retention
   and audit rules first).
4. Support for the mobile app (offline sync, reliable local alarms).

## Quality
Tests for every service rule and endpoint, including forbidden access,
inaccessible-as-404, idempotent generation/confirm, deadline boundary,
midnight late window, draft expiry and rejection, consent revocation effect,
login code attempts/expiry/replacement, and audit entries. Explicitly cover:
`confirm` before `scheduled_at` -> `409 dose_not_due` (and `now ==
scheduled_at` allowed); confirm undo restoring each previous status, the
120-second boundary, re-resolution after deadline and audit; watermark
catch-up after a gap longer than the 7-day horizon, existing horizon events not
downgraded, and no past events created by new/changed schedules or time zone;
elder session sliding 365-day expiry, stable refresh/CSRF retry after a lost
response, and revocation on replacement/logout; elder active `403` on every
companion edit endpoint; admin password-reset CLI service and session
revocation; duplicate reminder slot conflicts (common weekday+time+date) and
allowed non-conflicts; `409 duplicate_today_warning` on S2/S3/C7 with details,
no change on rejection (watermark rolled back), success and audit flag only
with `confirm_duplicate_today=true`; `confirmed_times_today` computation;
cross-midnight D1 carry-over with fixed clock (scheduled inside window,
confirmed inside 2-minute undo window, movement into `overdue`, confirmed
never overdue); A5 no-manager guard `409`/`204` with session and cookie
retention; no delete/erase endpoint. Use a fixed clock in tests. Indexes for
the main queries, no N+1 queries. CI with GitHub Actions: lint and tests. Never
say something is tested unless you ran it and saw it pass.
