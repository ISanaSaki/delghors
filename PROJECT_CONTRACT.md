# PROJECT_CONTRACT.md — Del-Ghors

- **Status:** Approved by the developer on 2026-12-28 (after amendment rounds
  1 and 2). Phase 1 implementation has started with `P1-BE-01`.
- **Phase covered in detail:** Phase 1.
- **Companion documents:** `AGENTS.md`, `docs/PRODUCT_BRIEF.md`,
  `docs/BACKEND_PROMPT.md`, `docs/FRONTEND_PROMPT.md`, `TASK_TRACKER.md`.
- **How to change this contract:** propose the change, get explicit approval,
  then update this contract, backend, frontend and tests together. Never change
  the API silently.

## 1. Agreed product decisions

1. A pill-box compartment is for one medicine, not for a meal or a dose time.
   Each compartment has at most one medicine; each medicine is in at most one
   compartment. A medicine may have several daily times and still uses its one
   compartment.
2. Each care profile has exactly one pill box with 2, 4 or 6 compartments.
   Medicines over capacity are "outside the box": they still get reminders and
   confirmations, but no compartment is highlighted.
3. No pill inventory. The app never claims to know whether a compartment
   contains pills. It only maps compartments to medicines.
4. Any layout change on an active profile shows a rearrange warning on the
   elder screen until the elder or an active manager companion taps
   "I arranged the box" (جعبه را چیدم).
5. The elder never uses a password. A 6-digit, single-use, 5-minute code plus
   the profile-specific link/QR signs the elder in. Only the setup creator
   (draft) or an active manager companion can generate codes. In phase 1 the
   creator is the only companion.
6. Companion signup creates a 7-day setup draft. If the elder accepts consent at
   first sign-in the profile becomes active. If the elder rejects, the draft is
   deleted at once. If the draft expires inactive, it is deleted after 7 days.
7. Revoking consent keeps all data for the elder, blocks the companion
   immediately and, if no active manager remains, shows the exact Persian
   warning «کسی داروها را مدیریت نمی‌کند». The elder may re-grant that same
   companion later.
8. Adding any new companion is phase 2 and always requires the elder's approval.
   A companion can never add another companion.
9. Default dose window is 60 minutes and the single allowed "Later" postpones by
   15 minutes. Both are profile settings. `skipped` never appears in the UI.
10. After the deadline the elder is never told "take it now". A dose can still
    be confirmed until the end of the local day on which the deadline falls and
    is recorded as confirmed late.
11. A dose is "unconfirmed" only when the reminder was actually shown on the
    elder's device and the window ended with no response. Otherwise it is
    "unknown", never blamed on the elder.
12. Audio uses owner-recorded fixed Persian clips and a large «شنیدن» (Listen)
    button. No TTS and no external service. The web app is not a reliable
    alarm.
13. In phase 1 the elder has a read-only view of medicines, schedules, pill
    box, appointments and profile settings. The elder's only mutations are:
    present, snooze («بعداً»), confirm, undo a confirmation within 2 minutes,
    acknowledge the layout warning («جعبه را چیدم»), and revoke or re-grant
    companion access. There is no logout button on the elder home screen.
14. `confirm` before `scheduled_at` is forbidden and returns
    `409 dose_not_due`. A confirmation can be undone within 2 minutes, is
    written to `AuditLog`, and restores the pre-confirmation state (overdue
    resolution is then reapplied).
15. When no request arrives for a while, missed doses are not lost: the
    profile stores `dose_generated_through`, the last materialized generation
    point. On the next generation, missed occurrences after that point and up
    to `now` are created directly as `unknown`. A schedule, medicine, box or
    time-zone change first catches up the old state and then affects only the
    future; it never creates fake past doses for the new settings.
16. The elder session is long-lived: 365 days sliding, extended on every
    successful use. Its refresh credential is a stable server-side secret and
    is not rotated, so a lost refresh response after a network drop cannot
    invalidate the session. Logout exists server-side and in a secondary
    settings screen, never on the elder home screen.
17. Companion accounts have no e-mail/SMS/password-reset link. A forgotten
    companion password is reset by a server operator with direct server access
    through a documented CLI command; no public reset endpoint exists.
18. Duplicate reminders are prevented: two non-cancelled schedules of the same
    medicine may not share a weekday+time slot with an intersecting date range
    (`409 duplicate_schedule`). If creating/editing a schedule or changing the
    time zone would generate a new future occurrence today for a medicine that
    already has a confirmed dose scheduled today, the companion first gets a
    warning and must explicitly confirm before anything is saved; the elder's
    card for that medicine factually shows the time(s) it was confirmed today.
    Warning and card copy never give medical advice.
19. `GET /elder/today` works across midnight: an earlier-day dose still
    `scheduled` inside its window, or a confirmation still inside its 2-minute
    undo window, stays in `doses` after midnight.
20. The elder screen refreshes periodically while visible and on returning to
    the page, and uses the server's `server_time` for all time logic. `present`
    is called only while the page is visible. On a network failure an action is
    not shown as saved: the screen shows «ثبت نشد» with «تلاش دوباره», and
    success is shown only after the server confirms it. Logging out an elder
    with no active manager companion requires a warning and a second explicit
    confirmation. After activation there is no data deletion or erase feature;
    this is documented as a phase 1 limitation and is phase 3 work.

### Known security limitations and accepted trade-offs (phase 1)

- A 6-digit code carried by the companion cannot prove that the elder personally
  accepted consent. Consent rests on family trust and possession of the elder's
  phone. The UI and audit log reduce confusion; they cannot prevent a companion
  from entering the code on another device.
- Printed recovery codes, passkeys and an elder-initiated new-device code are
  **not** phase 1. While an active manager companion exists, that companion can
  issue a code for a new device; redeeming it revokes the previous elder device
  session. If the elder has revoked every companion and then loses the trusted
  device, there is no self-service way back in.
- A companion who forgets their password cannot recover it themselves. Recovery
  requires the server operator to run the admin CLI; the operator must verify
  the person's identity out of band before doing so.
- The elder refresh credential is deliberately **not rotated** (see 4.3). A
  stolen elder refresh cookie stays valid until the session is revoked
  (logout, new code on another device, or 365 days of inactivity). This is the
  accepted cost of never invalidating a session because a refresh response was
  lost. Mitigations: 256-bit opaque secret, hashed at rest, HttpOnly/Secure/
  SameSite cookie, CSRF on refresh, 15-minute access tokens checked on every
  request, one active device, rate limits and audit.
- **No data deletion after activation:** phase 1 has no API, CLI or UI to
  delete or erase an active profile, medicines, schedules, pill box, dose
  history, appointments or audit rows. Revoking a companion, logging out or
  forgetting the password keeps all data. Only a pending setup draft is ever
  deleted (expiry or elder rejection). Export and deletion of active-profile
  data need retention/legal rules and are deferred to phase 3 (`P3-04`).
- **Elder logout with no active manager is a one-way lockout in phase 1:** if
  no active manager companion exists, no one can generate a new sign-in code,
  so after logout the elder cannot sign in again. `POST /auth/logout` requires
  `confirm_no_manager=true` in that state and the UI shows a warning plus a
  second explicit confirmation; the data is not deleted either way.

## 2. Scope by phase

### Phase 1 (detailed in this contract)

- Companion account: register, log in, refresh, log out, own profile; admin
  CLI on the server resets a forgotten companion password.
- Setup draft: create care profile, 7-day expiry, edit profile settings, pill
  box, medicines, schedules, appointments; generate elder sign-in codes.
- Elder sign-in with challenge link/QR + 6-digit code; first consent (accept or
  reject); one long-lived, sliding (365-day) elder device session whose stable
  refresh credential does not rotate.
- Consent management after activation: elder lists companions, revokes, and
  re-grants the same companion; no-manager warning.
- Pill box 2/4/6, layout, shrink conflict, rearrange warning and acknowledge.
- Medicines, schedules (duplicate-slot rejection and same-day duplicate
  confirmation warning), future dose-event generation and rebuild, stored
  generation watermark with catch-up of missed doses as `unknown`.
- Dose flow: present, snooze once, confirm on time, confirm late, undo a
  confirmation within 2 minutes; unconfirmed and unknown resolution; today +
  overdue API including cross-midnight carry-over of still-actionable doses.
- Elder screen behavior: periodic refresh while visible and on return,
  server-time-based countdowns, visible-only `present`, no optimistic success,
  clear «ثبت نشد» + «تلاش دوباره» failure state.
- Appointments CRUD by the companion; read-only appointments for the elder.
- Elder read-only views of medicines, schedules, box, appointments and
  settings; elder mutations limited to the actions in decision 13. No logout
  button on the elder home screen; logout lives in secondary settings and has
  a warning plus second confirmation when no active manager exists. No data
  deletion after activation (phase 3).
- Audit log for security-relevant actions, including confirmation undo and
  admin password resets.
- Persian RTL web UI, local Vazirmatn font, bundled audio clips, big «شنیدن»
  button, accessible elder screen.
- Docker Compose for API + PostgreSQL; Alembic; pytest; ruff; CI.

### Phase 2 (not built yet; contract addendum required before coding)

- Invite additional companions; elder approves or denies; roles `viewer` and
  `manager`; remove companions.
- Companion dashboard, history, in-app notifications, appointment notices.
- Celery + Redis jobs for unconfirmed-dose and appointment notices.
- Only phase 2 may use Redis/Celery.

### Phase 3

Reports (PDF), refill tracking and warnings, emergency card, deployment,
profile data export and deletion after activation (retention rules defined then).

### Phase 4

Capacitor mobile app, reliable local alarms, offline sync.

### Explicitly out of scope for phase 1

SMS, e-mail, passwords or PINs for the elder, printed recovery codes, passkeys,
TTS, speech to text, drug interaction checks, prescription scanning, photos,
inventory, multiple boxes, multiple companions, viewer role, companion
dashboard, notifications, reports, PDF, deployment automation, 3D, hardware.

## 3. Roles and permissions

### Actors

- **Guest:** no session.
- **Companion (User):** account with username + password.
  - `setup` link: creator of a pending draft. Phase 1 has only this companion.
  - `active / manager`: after elder consent; full management of the profile.
  - `active / viewer`: phase 2 only; read-only.
  - Revoked or rejected: no access to that profile (404).
- **Elder pending:** authenticated by a code but the profile is still a draft;
  session stage `consent_pending`. May only read and answer the consent screen.
- **Elder active:** authenticated elder session bound to one active profile.
  Phase 1 is read-only for medicines, schedules, pill box, appointments and
  settings. Allowed mutations: present, snooze, confirm, undo confirm within
  2 minutes, acknowledge the layout warning, revoke or re-grant companion
  consent. Logout exists only in the secondary settings screen, never on the
  home screen.
- **System:** lazy expiry/state resolution, catch-up/future dose generation,
  audit. A server operator runs the companion password-reset CLI.

### Permission matrix (phase 1)

| Action | Guest | Setup creator | Active manager | Elder pending | Elder active |
|---|---|---|---|---|---|
| Register/login companion | yes | n/a | n/a | n/a | n/a |
| Create care profile draft | no | n/a | yes (new draft) | no | no |
| List own accessible profiles | no | yes (own drafts/active) | yes | no | no |
| View/edit draft profile, settings, box, meds, schedules, appointments | no | yes | n/a | no | n/a |
| Generate elder sign-in code | no | yes (draft) | yes (active profile) | no | no |
| View active profile, settings, box, meds, schedules, appointments | no | n/a | yes | no | yes |
| View today's dose statuses / history | no | no | **no (phase 2 dashboard)** | no | yes |
| Edit active settings, box, meds, schedules, appointments | no | n/a | yes | no | **no (read-only)** |
| Acknowledge rearrange warning | no | n/a | yes | no | yes |
| Present / snooze / confirm own dose | no | no | **no** | no | yes |
| Undo own confirmation within 2 minutes | no | no | **no** | no | yes |
| Accept/reject first consent | no | no | no | yes | n/a |
| List companions, revoke, re-grant | no | no | **no** | no | yes |
| Read profile settings (read-only) | no | yes (draft) | yes | no | yes |
| Read audit log API | no | no | no (phase 1 has no such endpoint) | no | no |

Rules:

- Access is checked on every object. An object the actor cannot access returns
  `404 not_found` (no existence leak). An accessible object with an
  insufficient role returns `403 forbidden`.
- Only the elder confirms, snoozes, presents or undoes confirmation of a dose.
  A companion can never do it for the elder.
- The elder active session cannot call the edit endpoints for profile settings,
  pill box, medicines, schedules or appointments (`403 forbidden`); those are
  for the setup creator (draft) or active manager (active profile).
- Only the elder changes consent. A companion can never invite, revoke, grant
  or alter a companion link.
- `no_manager_warning` / `has_active_manager` are computed as: profile is active
  AND at least one link with `status=active` and `role=manager` exists. A
  pending draft never shows the warning.

## 4. Domain rules

### 4.1 Companion account and sessions

- Username: lowercase after normalization, pattern `^[a-z0-9][a-z0-9_.-]{2,31}$`,
  unique case-insensitively. Display name 1..80 characters. Password 8..128
  characters, hashed with Argon2id. No e-mail or phone is required or verified.
- Access token lifetime 15 minutes; the token names a server-side session
  (`sid`) and every authenticated request checks that the session is active.
  Revocation therefore takes effect on the next request, not after 15 minutes.
- Companion refresh token: random, stored hashed, in cookie `dg_refresh`
  (`HttpOnly`, `Secure` outside local development, `SameSite=Lax`,
  `Path=/api/v1/auth`, lifetime 30 days, `Max-Age=2592000`). Companion refresh
  rotates the token and `dg_csrf`; reuse of a previous companion refresh token
  revokes the session. CSRF: readable cookie `dg_csrf` plus header
  `X-CSRF-Token` on `refresh` and `logout`. Elder sessions use the different
  rules in 4.3.
- Companion may have several active sessions. A companion session is global to
  the user; losing access to one profile never logs the user out of another
  profile, it only makes that profile fail authorization.
- Login is rate limited (default 5 failures per 15 minutes per IP+username;
  successful login resets the username counter). Register is rate limited per
  IP (default 10 per hour). Limits are configurable in settings.
- **Forgotten companion password (accepted limitation, no public reset):**
  there is no e-mail/SMS, no reset link, no reset token and no public reset
  endpoint. A server operator with direct server access resets it with the
  admin CLI:
  `docker compose exec api python -m app.cli reset-companion-password --username <username>`
  (equivalently `python -m app.cli reset-companion-password --username <username>`
  in the API environment). The command:
  1. normalizes and looks up the username; unknown user exits non-zero;
  2. prompts twice for the new password with echo off and enforces 8..128
     characters; the password is never accepted as a command-line argument or
     environment variable, never printed and never logged;
  3. stores the new Argon2id hash;
  4. revokes every active companion session of that user with
     `revoked_reason='admin_password_reset'`;
  5. writes `companion.password_reset` to `audit_logs` (actor type `system`,
     actor id null, target user id, `meta={ "via": "admin_cli" }`, no
     password or username in `meta`) — or, if the audit write fails, the
     transaction rolls back;
  6. prints a short confirmation; failed attempts (unknown user, weak or
     mismatched password) change nothing and exit non-zero.
  The operator must verify the person's identity out of band before running
  it. The service function is tested directly; the CLI wrapper only handles
  input/output. Companion sessions are revoked; elder sessions and profile
  data are unaffected. There is no way to recover the old password.
  `scripts/` is not needed; the CLI lives in `backend/app/cli.py`.

### 4.2 Setup draft lifecycle

1. `POST /care-profiles` creates a pending profile with the creator's `setup`
   link (`manager`, `is_creator=true`), a pill box of the requested size, and
   `setup_expires_at = created_at + 168 hours` (7 × 24 h, UTC).
2. While pending, the creator may edit the draft and generate sign-in codes.
   No dose events or reminders are generated or returned. No other companion
   can have access.
3. **Expiry:** if the profile is still pending at `now >= setup_expires_at`, it
   is hard-deleted together with its box, medicines, schedules, appointments,
   links, challenges and elder sessions. Audit keeps only `profile_id` and
   action `profile.draft_expired`. A lazy purge runs before any read or action
   on a pending profile or consent (including pending-session `me`/refresh),
   before companion profile list/creation, login-code creation and code
   redemption. An optional cron may run the same service. Draft data must never
   be accessible after expiry.
4. **Accept:** on the elder's first sign-in consent screen, accepting sets the
   creator link `setup -> active`, profile `pending_activation -> active`
   (`activated_at=now`, `setup_expires_at=null`, `dose_generated_through=now`),
   makes the setup layout the activation baseline (no rearrange warning), and
   generates dose events strictly after `now`. Audit: `consent.granted`,
   `profile.activated`.
5. **Reject:** rejecting at first sign-in hard-deletes the draft and all its
   dependent data at once, revokes the pending elder session, clears cookies,
   and audits `profile.setup_rejected` only. No profile remains.
6. A profile cannot be reactivated from `rejected`; there is no such status.

### 4.3 Elder sign-in, session lifetime and replacement

Sign-in code rules:

- Only a `setup` creator (draft) or an active manager (active profile) may call
  `POST /care-profiles/{profile_id}/elder-login-codes`. Each call invalidates
  all earlier unused challenges of that profile.
- The code is exactly 6 decimal digits generated with a CSPRNG (leading zeros
  kept as a string), returned once in the response, stored only as a keyed hash
  (HMAC-SHA-256 with server secret; constant-time compare), never logged or
  put in a URL/audit. TTL 5 minutes, max 5 attempts, then the challenge is
  invalid.
- The response contains an unguessable `challenge_id` and a profile-specific
  link `{FRONTEND_BASE_URL}/elder/enter?c={challenge_id}` (also encoded in QR).
  A bare 6-digit code is never enough to identify a profile.
- `POST /auth/elder/redeem` takes `challenge_id` + `code` from the link page.
  Wrong, expired, used or invalidated challenge/code all return the same
  `401 invalid_or_expired_code`. Rate limit: 10 attempts per 5 minutes per IP.
- On success the challenge is consumed and a new elder session is issued
  (`actor_type=elder`, bound to the profile, `expires_at = now + 365 days`).
  Every earlier elder session for the same profile (including another
  pending-consent session) is revoked immediately. Audit:
  `elder_login.redeemed`, `elder_session.created`, and
  `elder_session.replaced` for each revoked session.
- There is **one active elder device session per profile**. The current code
  is generated by a companion; the elder cannot generate one from their own
  session in phase 1 (accepted limitation).

Elder session mechanics (differs from companion sessions):

- Access token: same 15-minute lifetime, names the server-side session and is
  checked on every request, so revocation is immediate.
- Refresh credential: a 256-bit random opaque value (not a JWT), stored only as
  a hash in `auth_sessions.refresh_token_hash`, sent in cookie `dg_refresh`
  (`HttpOnly`, `Secure` outside local development, `SameSite=Lax`,
  `Path=/api/v1/auth`, `Max-Age=31536000`). It is **stable for the whole
  session and never rotated**. Every successful `POST /auth/refresh` returns
  the same refresh token value in a fresh `Set-Cookie` with a renewed
  `Max-Age=31536000`, plus a new 15-minute access token.
- CSRF: `dg_csrf` is also stable for the life of the elder session (stored
  hashed in the session); `POST /auth/refresh` and `POST /auth/logout` still
  require `X-CSRF-Token` equal to the `dg_csrf` cookie.
- Sliding lifetime: every successful authenticated use — any request carrying
  a valid access token of the session, or a successful refresh — sets
  `last_used_at = now` and `expires_at = now + 365 days`. The session expires
  only after 365 days with no successful use. An expired session returns
  `401 session_revoked` on refresh. Expired sessions may be purged by a lazy
  maintenance step.
- Lost refresh response: if the network drops before the browser receives a
  refresh response, the browser still holds the unchanged, still-valid
  `dg_refresh` cookie. Retrying refresh with the same cookie succeeds; since
  the token never rotates, there is no "reuse of a rotated token" alarm and
  the session is not revoked. A refresh that succeeds on the server but whose
  response is lost only slides the server-side expiry forward; the next retry
  works the same.
- Why this is safe: the token has 256 bits of entropy, is stored only as a
  hash, cannot be read by JavaScript (`HttpOnly`) and is not sent cross-site
  (`SameSite=Lax`, `Secure` in production); refresh and logout require CSRF;
  every request checks server-side revocation; there is one active device per
  profile; a new sign-in code revokes the old session and is audited. The
  accepted cost is that a stolen refresh cookie stays usable until the session
  is revoked or expires after 365 days of inactivity (section 1). This trade-off
  is deliberate to never lose an elder's session because one refresh response
  was dropped.
- Logout (`POST /auth/logout`) revokes only the current session and clears
  both cookies; the profile and data stay (nothing is deleted). In the UI,
  logout is reachable only from the secondary elder settings screen, never from
  the elder home screen.
- **No-manager logout guard:** if the session is an active elder session and
  the profile has `no_manager_warning=true` (no active manager companion), the
  elder cannot enter again after logout in phase 1 because only a manager can
  generate a sign-in code. In that state `POST /auth/logout` without
  `{ "confirm_no_manager": true }` returns `409 logout_confirmation_required`
  and changes nothing (session and cookies stay). With the flag it logs out
  normally. The UI first shows a clear Persian warning (no active companion,
  re-entry needs a companion code, data is kept) and requires a second explicit
  confirmation before sending the flag. With an active manager, logout needs
  no flag.
- A pending draft produces a session with `session_stage=consent_pending`.
  That session can only call `GET/POST /elder/consent`, `GET /auth/me`,
  `POST /auth/refresh` and `POST /auth/logout`. Any other profile-scoped
  endpoint called with a `consent_pending` session returns
  `409 profile_not_active`; companion-only endpoints return `403 forbidden`.
  When the draft expires, is rejected or is accepted, the stage changes or the
  session is revoked.

### 4.4 Consent revocation and re-grant

- `POST /care-profiles/{profile_id}/companions/{link_id}/revoke` (elder active
  only): sets the link to `revoked`, records `consent_revoked_at`, invalidates
  every unused elder login challenge of the profile, and revokes nothing of
  the elder's own data/session. Companion access is denied on its next request
  because the link check fails. Audit `consent.revoked`. Idempotent when the
  link is already revoked.
- `POST /care-profiles/{profile_id}/companions/{link_id}/grant` (elder active
  only): allowed only for an existing `revoked` link of this profile (in phase
  1, the creator). Sets it to `active`, sets `consent_granted_at=now`, clears
  `consent_revoked_at`; role stays `manager`. It does not add any new
  companion. Idempotent when already active. Audit `consent.granted`. The
  elder can only re-grant a companion from `GET /care-profiles/{id}/companions`.
- Phase 2 new-companion invitations and elder approval are not implemented in
  phase 1; no endpoint exists for them.

### 4.5 Pill box, medicines and layout warning

- A profile has exactly one pill box with `size ∈ {2, 4, 6}`. Default on
  creation is 4. Numbers are 1..size.
- A medicine stores `compartment_number` nullable. A partial unique index
  makes `(care_profile_id, compartment_number)` unique for non-null values.
  The service also checks the number against the current box size.
- `PUT /pill-box/layout` replaces the whole active-medicine assignment map
  atomically. Omitted active medicines become outside the box. Archived
  medicines cannot be assigned. Archived medicines always release their
  compartment.
- `PATCH /pill-box` changes size. Shrinking is rejected with
  `409 box_shrink_conflict` and `details.medication_ids` if any active medicine
  is assigned above the new size; the client must move those medicines first.
- **Rearrange warning:** whenever the layout changes on an `active` profile
  (size changed, assignment added/removed/moved/swapped, or a medicine with a
  compartment is archived), set `layout_ack_required=true`,
  `layout_changed_at=now`, and clear the previous acknowledgment. Changes on a
  pending draft never set it. Initial activation is the baseline and never
  sets it.
- `POST /pill-box/acknowledge-layout` (elder active or active manager) clears
  the warning and stores who acknowledged and when. It is idempotent. Every
  layout change after an acknowledgment raises the warning again. No
  inventory is tracked.
- Box size and layout are changed only by the setup creator (draft) or an
  active manager (active profile). The elder active session only reads the box
  and may acknowledge the rearrange warning. Mutations are forbidden for a
  revoked companion, for a companion whose link is not `setup` or `active
  manager`, and for an active elder (`403 forbidden`).

### 4.6 Medicines and schedules

- Medication: `name` 1..120 characters, optional `notes` up to 1000 characters,
  `status=active|archived`. Deleting via API archives; it never hard-deletes a
  medicine that has history. Editing an archived medicine returns `409`.
- Medicines and schedules are created, edited or archived only by the setup
  creator (draft) or an active manager (active profile). The active elder
  session is read-only for medicines and schedules (`403 forbidden` on writes).
- Archiving a medicine: first runs catch-up through `now` under the old state
  (4.7), so missed occurrences of its schedules become `unknown` and are kept;
  then sets `status=archived`, releases its compartment (raising the rearrange
  warning if the profile is active and it had one), sets `cancelled_at=now` on
  all its non-cancelled schedules, cancels its future untouched dose events
  (`scheduled_at > now` and `status=scheduled`), keeps past, already-due and
  catch-up events, audits `medication.archived`. Idempotent if already
  archived. Editing only a medicine's name/notes does not change timing and
  needs no catch-up.
- Schedule: one medicine, `dose_amount` 1..80 characters (for example
  `۱ قرص`), `times` 1..12 unique local `HH:MM` values (stored sorted),
  `weekdays` non-empty unique subset of ISO 1..7 (1=Monday .. 7=Sunday),
  `start_date` and optional `end_date` as local Gregorian `YYYY-MM-DD` with
  `end_date >= start_date`, and `cancelled_at` nullable. All listed times on
  all listed weekdays inside the date range are doses. Different dose amounts
  at different times require separate schedules.
- **No duplicate reminder slots:** among the non-cancelled schedules of one
  medicine (draft or active), no two schedules may produce the same
  occurrence. A conflict exists when there is at least one local calendar date
  `d` that lies within both schedules' `start_date..end_date` ranges (a null
  `end_date` is open-ended), whose ISO weekday is in both `weekdays` sets, and
  a local time `t` in both `times` sets. Sharing `weekdays`/`times` is allowed
  when no such common date exists; different medicines never conflict, a
  cancelled schedule never conflicts, and `dose_amount` does not matter.
  Creating or editing a schedule into a conflict (S2/S3; the edited schedule
  excludes itself) returns `409 duplicate_schedule` with
  `details: { "conflicting_schedule_ids": ["s2-uuid"] }` (sorted by id) and
  changes nothing. Schedule create/edit locks the medicine row so concurrent
  requests cannot both pass the check. Draft schedules are checked too, so
  activation never discovers an overlap.
- **Same-day new occurrence after a confirmed dose:** creating a schedule (S2)
  or editing one (S3), or changing the profile time zone (C7), must not
  silently add another reminder today for a medicine already confirmed today.
  In the same transaction as the change, before writing anything and before
  committing catch-up (profile and affected medicine rows locked):
  - "today" is the profile-local date at `now`; for C7 it is computed in the
    new time zone;
  - the change is *affected* for a medicine when applying it would generate at
    least one future occurrence today (strictly after `now`) whose instant has
    no existing non-cancelled `DoseEvent` for that medicine before the change,
    and that medicine has at least one non-cancelled `confirmed` event whose
    `scheduled_at` falls on today's local date (using the new time zone for
    C7). Only confirmed doses scheduled today count, not a late confirmation
    of an earlier day's dose;
  - if affected and the request does not carry
    `confirm_duplicate_today=true`, nothing is saved (no schedule/settings,
    watermark or event changes; catch-up is rolled back) and the response is
    `409 duplicate_today_warning` with
    `details: { "medications": [ { "medication_id": "m1-uuid",
    "medication_name": "قرص فشار", "confirmed_times": ["2026-12-28T04:35:00Z"] }
    ] }`, sorted by name then id, each `confirmed_times` sorted ascending
    (`confirmed_at` UTC timestamps);
  - with `confirm_duplicate_today=true` the change proceeds normally; the
    audit row for that change records `meta.duplicate_today_acknowledged=true`
    only when the warning actually applied. The flag is never persisted as a
    setting.
  The companion UI shows the factual Persian warning (medicine name and local
  confirmation time(s), and that saving adds another reminder today) and sends
  the flag only after an explicit second confirmation. Warning copy gives no
  medical advice and never tells anyone to skip, double, start or stop a
  medicine. The elder Dose field `confirmed_times_today` lets the card show
  today's confirmation time(s) factually (4.8, 6.3).
- Creating a schedule on an active profile: first runs catch-up through `now`
  under the old definitions and sets `dose_generated_through = now` (4.7);
  the new schedule applies only to instants strictly after `now`. Even if its
  times would also match earlier today, no events are created for occurrences
  at or before `now` (no fake past doses). Then future events are generated in
  `(now, horizon_end]` for all active schedules (existing non-cancelled events
  are left untouched). On a pending draft no events are generated until
  activation.
- Editing a schedule (or deleting via `DELETE`, which sets `cancelled_at=now`)
  on an active profile: first runs catch-up through `now` under the old
  schedule, so missed occurrences of the old definition become `unknown` and
  are kept; then applies the change at `now`; cancels every untouched future
  event of that schedule (`status=scheduled AND scheduled_at > now` ->
  `cancelled`); and generates the horizon from the new definition only for
  instants strictly after `now`, plus fills missing future events of other
  active schedules. Occurrences at or before `now` under the new definition
  are never created. Past, already-due and confirmed events keep their state.
  Archived medicines cannot get new or edited schedules
  (`409 medication_archived`); cancelled schedules cannot be edited
  (`409 schedule_cancelled`). Catch-up applies the old definition in the same
  transaction, so it never applies the new definition to the past.

### 4.7 Dose generation, watermark and catch-up

- Every active profile stores `dose_generated_through` (timestamptz, not null
  for active profiles, null while pending): the last instant through which
  generation has run. At consent acceptance it is set to `activated_at = now`.
  Every generation or catch-up run sets it to `now`; it never moves backwards.
- **Horizon end** = 23:59:59 on local date `profile_today + 7 days` (inclusive)
  in the profile time zone.
- **Generation run** for a profile at instant `now` (one transaction, profile
  row locked):
  1. **Catch-up of missed doses.** For every active medicine and non-cancelled
     schedule, take each occurrence with
     `dose_generated_through < scheduled_at <= now` (matching `weekdays`,
     `times`, date range and the profile time zone). If no non-cancelled event
     exists for `(schedule_id, scheduled_at)`, insert one with
     `status='unknown'`, `first_presented_at=null`, `snooze_count=0`,
     `snoozed_until=null`, `confirmed_at=null`, and snapshot fields
     (`dose_amount`, `window_minutes`, `snooze_minutes`, `deadline_at`,
     `late_until_at`) from the current schedule and profile settings.
     Occurrences that already have an event (for example from horizon
     pre-generation) are left untouched; overdue resolution (4.8) decides their
     state from `first_presented_at`. Catch-up events are `unknown`, never
     `unconfirmed`, because no reminder was ever shown.
  2. **Future generation.** For every active medicine and non-cancelled
     schedule, take each occurrence with `now < scheduled_at <= horizon_end`;
     if no non-cancelled event exists for `(schedule_id, scheduled_at)`, insert
     one with `status='scheduled'` and the same snapshot fields.
  3. Set `dose_generated_through = now`.
- Idempotency: both inserts use the partial unique index
  `(schedule_id, scheduled_at) WHERE status <> 'cancelled'` with
  `ON CONFLICT DO NOTHING`. The profile row lock serializes watermark updates;
  repeated or concurrent runs never duplicate events. The catch-up range
  `<= now` and future range `> now` are disjoint.
- **Why the watermark matters:** horizon pre-generation covers only the next
  7 days. If no request arrives for longer than that, occurrences after the
  last horizon would otherwise be missing. On the next run, catch-up creates
  every missed occurrence in `(dose_generated_through, now]` as `unknown`; none
  are lost and none are blamed on the elder. With a gap shorter than the
  horizon those events already exist as `scheduled` and 4.8 resolves them to
  `unconfirmed` or `unknown`; catch-up fills the part beyond the horizon.
  Catch-up events whose window is still open (`now < deadline_at`) are also
  `unknown` and are confirmable through the normal confirm rules.
- **Mutations never fabricate past doses:**
  - Every mutation that can change which occurrences exist or when they occur
    — accepting consent, archiving a medicine, creating/editing/deleting a
    schedule, changing the time zone, changing window/snooze settings — first
    runs catch-up through `now` under the old definitions in the same
    transaction (missed old occurrences become `unknown`) and sets
    `dose_generated_through = now`. Only then does it apply the change at
    `now`.
  - The new or changed definitions apply only to instants strictly after
    `now`. A new or edited schedule never creates events for occurrences at or
    before `now`, even if its times match earlier today. No fake past event is
    ever created for new settings.
  - After the change, future events are generated only for
    `(now, horizon_end]`: the edited schedule's untouched future events were
    cancelled first and are regenerated from the new definition; other active
    schedules only fill missing future events.
  - The duplicate-slot check and same-day warning check in 4.6 run before the
    change is written. A `409 duplicate_schedule` or `409
    duplicate_today_warning` rolls back the whole transaction (including
    catch-up): `dose_generated_through`, schedules, settings and events stay
    exactly as they were.
- **When generation/catch-up runs:** on consent acceptance; before any read or
  action on dose data (`GET /elder/today`, present, snooze, confirm, undo
  confirm); before and inside the mutations listed above; and lazily on
  companion profile reads (`GET /care-profiles`, `GET /care-profiles/{id}`) so
  a long-idle profile catches up even when only the companion opens the app.
  Repeated runs at the same `now` are idempotent.
- **Occurrence instant calculation:** with the profile IANA time zone. If a
  local time does not exist on a spring-forward day, that occurrence is
  skipped; if it is ambiguous on a fall-back day, the earlier instant
  (`fold=0`) is used. Never use fixed offsets.
- **Late cutoff:** `deadline_at = scheduled_at + window_minutes`.
  `late_until_at` = 23:59:59 on the profile-local calendar date on which
  `deadline_at` falls, converted to UTC. Example: a 23:30 dose with a 60-minute
  window has deadline 00:30 next day and stays late-confirmable until 23:59:59
  next day. A 00:10 dose has deadline 01:10 and late cutoff 23:59:59 the same
  day.
- **Snapshots on an event:** `dose_amount`, `window_minutes`, `snooze_minutes`,
  `deadline_at`, `late_until_at`.
- **Profile changes:**
  - Window/snooze settings: catch-up first through `now` with the old settings
    (those missed events keep the old snapshots); then for existing events with
    `status=scheduled AND scheduled_at > now`, recompute `deadline_at`,
    `late_until_at`, `window_minutes` and `snooze_minutes`. Already-due or
    resolved events keep their snapshots. Future generation runs after that.
  - Time zone: catch-up first in the old zone through `now`; then cancel all
    future untouched `scheduled` events of the profile and generate
    `(now, horizon_end]` from schedules in the new zone. Already-due and
    resolved events keep snapshots; local date labels of cancelled events stay.
    Before committing, the same-day warning check in 4.6 runs in the new zone;
    if it is affected and not confirmed, the request returns `409
    duplicate_today_warning` and nothing changes (catch-up included).
  - Schedule/medicine edits: as in 4.6 — catch-up old state through `now`,
    apply the edit, cancel untouched future events of the edited schedule,
    generate `(now, horizon_end]` from the new definition only.
- Event display uses the medicine's current name and current
  `compartment_number` (null when outside the box or archived), and the
  generated `dose_amount`. Cancelled events are never returned by any phase 1
  list/today endpoint.

### 4.8 Dose state machine, present, snooze, confirm, undo

States: `scheduled`, `confirmed`, `unconfirmed`, `unknown`, `cancelled`.
`confirmation_timing` is `on_time` or `late`, only for `confirmed`.
`pre_confirm_status` is `scheduled`, `unconfirmed` or `unknown`, set on
confirm and cleared on undo (internal, not returned by the API).

**Resolution of overdue events** (lazy in phase 1, before any dose read/action
and before the actions that depend on it):

- If `status=scheduled` and `now >= deadline_at`:
  - `first_presented_at IS NOT NULL` -> `unconfirmed`;
  - otherwise -> `unknown`.
- Resolution never sets `unconfirmed` when the reminder was not rendered on the
  elder's active device session. Unknown is never described as ignored.

**Actions (elder active session only; dose must belong to that profile, else
`404 dose_not_found`; every action locks the dose row and runs catch-up as in
4.7 first):**

- **Present** (`POST /elder/doses/{id}/present`): allowed when, after
  resolution, `status=scheduled`, `scheduled_at <= now < deadline_at`, and
  (`snooze_count=0` or `now >= snoozed_until`). Sets `first_presented_at=now`
  only if null and returns the dose. Idempotent while allowed. Before due:
  `409 dose_not_due`; during snooze: `409 dose_snoozed`; at/after deadline:
  `409 deadline_passed` (resolve first); any other status: `409
  dose_not_scheduled`.
- **Snooze / Later** (`POST /elder/doses/{id}/snooze`): same due/window/snooze
  gates plus `snooze_count=0` and `now + snooze_minutes < deadline_at`. Sets
  `snooze_count=1` and `snoozed_until=now+snooze_minutes`; status stays
  `scheduled`; the due time for presentation becomes `snoozed_until`. No second
  snooze. Errors in precedence order after state resolution: `409
  snooze_already_used`, `409 snooze_too_late`, `409 dose_not_due`, `409
  dose_snoozed`, `409 deadline_passed`, `409 dose_not_scheduled`. Confirm is
  still allowed while snoozed if `now >= scheduled_at` and according to the
  confirm rules below (for example while `now < snoozed_until`).
- **Confirm** (`POST /elder/doses/{id}/confirm`), evaluated in this order:
  1. `status=cancelled` -> `409 dose_cancelled`.
  2. `status=confirmed` -> `200` unchanged (idempotent, even after
     `late_until_at`; does not reset `confirmed_at` or the undo window).
  3. `now < scheduled_at` -> `409 dose_not_due`. A dose can never be confirmed
     before its scheduled time, even on the due day.
  4. If `now >= deadline_at` and status is still `scheduled`, apply overdue
     resolution (`unconfirmed` if `first_presented_at` is set, else `unknown`).
  5. `now < deadline_at` (so `scheduled_at <= now < deadline_at`): status is
     `scheduled`, `unconfirmed` or `unknown` (catch-up events may be `unknown`
     while their window is open) -> `confirmed`,
     `confirmation_timing=on_time`, `confirmed_at=now`, and
     `pre_confirm_status` = the status just before this transition.
  6. `deadline_at <= now <= late_until_at`: status is `unconfirmed` or
     `unknown` -> `confirmed`, `confirmation_timing=late`, `confirmed_at=now`,
     `pre_confirm_status` = `unconfirmed` or `unknown`.
  7. `now > late_until_at`: `409 late_window_closed`.
  Exactly at `deadline_at` the event is already late, not on time. Exactly at
  `scheduled_at` it is due and confirmable.
- **Undo confirm** (`POST /elder/doses/{id}/undo-confirm`): elder only, own
  dose, confirmed doses only, and only within 2 minutes of confirmation:
  - If `status=cancelled` or `status<>confirmed` -> `409 dose_not_confirmed`.
  - If `now > confirmed_at + 2 minutes` -> `409 undo_window_closed`. The
    boundary is inclusive: at exactly `confirmed_at + 120 s`, undo is still
    allowed.
  - Otherwise restore the pre-confirmation state: `status=pre_confirm_status`,
    `confirmation_timing=null`, `confirmed_at=null`, `pre_confirm_status=null`.
    `first_presented_at`, `snooze_count` and `snoozed_until` are unchanged.
    Then, if `now >= deadline_at` and the restored status is `scheduled`,
    reapply overdue resolution: `unconfirmed` if `first_presented_at IS NOT
    NULL`, else `unknown`. A restored `unconfirmed`/`unknown` keeps that
    status. Return the updated dose; `can_undo_confirm=false`.
  - The 2-minute window depends only on `confirmed_at`; undo is still allowed
    if the deadline or `late_until_at` passes during those 2 minutes. After an
    undo the restored `unknown`/`unconfirmed` dose can be confirmed again only
    under the normal confirm rules (for example `late_window_closed` if the
    cutoff has passed).
  - Idempotent confirm does not open a new undo window. A fresh confirm after
    an undo starts a new 2-minute window and stores a new `pre_confirm_status`.
- Client flags on every returned dose (computed with the same `now`):
  - `can_confirm`: `status=scheduled` and `scheduled_at <= now < deadline_at`;
  - `can_confirm_late`: `status ∈ {unconfirmed, unknown}` and
    `now <= late_until_at`;
  - `can_snooze`: `status=scheduled`, `scheduled_at <= now < deadline_at`,
    `snooze_count=0`, and `now + snooze_minutes < deadline_at`;
  - `can_undo_confirm`: `status=confirmed` and
    `now <= confirmed_at + 2 minutes`;
  - `undo_until`: `confirmed_at + 2 minutes` while `status=confirmed`, else
    null.
  A catch-up `unknown` event with `now < deadline_at` has
  `can_confirm_late=true`; confirming it records `on_time` because it is
  before the deadline.
- `confirmed_times_today` on every returned dose: array of UTC `confirmed_at`
  timestamps (ascending, possibly empty) of all non-cancelled confirmed doses
  of the same medicine whose `scheduled_at` falls on the profile-local today at
  `now` (current profile time zone). It includes the dose itself when it is
  confirmed. It is computed, not stored. The elder card shows this factually
  (e.g. «این دارو امروز ساعت ۸:۰۵ تأیید شده است») in profile-local time, with
  no medical advice.
- After the deadline the UI never says "take it now". A late card may say the
  deadline passed and let the elder record a confirmation if they already took
  it. A confirmable `unknown` card before the deadline must not say the
  deadline passed; it shows «نامعلوم» with a «تأیید» button. UI labels:
  `confirmed`+`on_time` = «تأییدشده»; `confirmed`+`late` = «تأییدشده با
  تأخیر»; `unconfirmed` = «تأییدنشده»; `unknown` = «نامعلوم»; `scheduled`
  before deadline = «در انتظار تأیید». Never «خورده‌شده», «نخورده» or
  «skipped». After a confirmation the elder screen shows an undo control
  «برگرداندن تأیید» while `can_undo_confirm` is true and hides it at
  `undo_until`.
- Audit: `dose.snoozed`; `dose.confirmed` with
  `meta={"confirmation_timing": "on_time"|"late"}`; `dose.confirm_undone` with
  `meta={"confirmation_timing": <original timing>, "restored_status": <status
  after resolution>}` (no medicine names, dose amounts or health details); and
  `dose.state_resolved` only when a job (phase 2), not a lazy read,
  materializes it. Phase 1 lazy resolution is not written per read to avoid log
  spam.

### 4.9 Today's view

`GET /elder/today` uses the profile time zone and current instant. Before
building the response it runs catch-up/future generation (4.7), then resolves
overdue events (4.8):

- `doses`: all non-cancelled events with `scheduled_local_date` equal to the
  profile's local today, sorted by `scheduled_at` then `id`, **plus
  carry-over events from earlier local dates that are still actionable at
  `server_time`**:
  - `status=scheduled` and `now < deadline_at` (still inside the window,
    including snoozed events whose `snoozed_until` may fall after midnight); or
  - `status=confirmed` and `now <= confirmed_at + 2 minutes` (undo still
    allowed).
  Carry-over events keep their original `scheduled_at`, `scheduled_local_date`
  and local time, and are mixed in by `scheduled_at` then `id`. Catch-up
  `unknown` events for today appear here as before. Thus a 23:30 dose with a
  60-minute window stays in `doses` after midnight until 00:30, and a
  confirmation at 23:59 stays with its undo control and countdown until 00:01.
  After the undo window a carry-over confirmed event simply leaves `doses`.
- `overdue`: non-cancelled events from earlier local dates with
  `status ∈ {unconfirmed, unknown}` and `now <= late_until_at`, sorted oldest
  first. These are the late-confirmable cards. A carry-over `scheduled` event
  whose deadline passes is resolved to `unconfirmed`/`unknown` and then appears
  in `overdue` if still before `late_until_at`. Confirmed events are never in
  `overdue`; today's events stay in `doses` only (not in `overdue`).
- Each dose is returned after resolution/flag computation, with
  `confirmed_times_today` computed for the current profile-local today.
- `next_appointment`: earliest appointment with `starts_at >= now`, or null.
- `warnings.no_active_manager`: as defined in section 3.
- `box`: current box/layout/warning state for the highlight.
- `server_time` UTC so the client can align countdowns; the elder client uses
  it for all time logic (4.13).

### 4.10 Appointments

- Fields: `doctor_name` 1..120, `specialty` optional up to 120, `location`
  optional up to 200, `starts_at` ISO datetime with offset (stored UTC, must be
  a valid instant), `notes` optional up to 1000. Created, edited and deleted
  only by the setup creator (draft) or an active manager (active profile).
  Readable by the setup creator, active companion and active elder; the elder
  never edits appointments in phase 1 (`403 forbidden`).
- Deleting an appointment is a hard delete of that row and is audited. Phase 1
  sends no appointment reminders. In phase 2 the companion is informed.

### 4.11 Audit log and privacy

- `audit_logs` records action, actor type/id (nullable for system), profile id
  (nullable; retained as a plain UUID after draft hard-delete), target type/id,
  small JSON field `meta` with no health details, names, passwords, tokens or
  codes, and UTC timestamp. For a companion, `actor_id` is the user id; for an
  elder, `actor_id` is the auth session id; for system it is null. The
  `layout_acknowledged_by` actor id follows the same rule.
- Actions in phase 1: `companion.registered`, `companion.login_failed`,
  `profile.draft_created`, `profile.draft_expired`, `profile.setup_rejected`,
  `profile.activated`, `profile.settings_updated`, `consent.granted`,
  `consent.revoked`, `elder_login_code.created`, `elder_login.redeemed`,
  `elder_session.created`, `elder_session.replaced`, `auth.logout`,
  `pill_box.size_changed`, `pill_box.layout_changed`,
  `pill_box.layout_acknowledged`, `medication.created`, `medication.updated`,
  `medication.archived`, `schedule.created`, `schedule.updated`,
  `schedule.cancelled`, `dose.snoozed`, `dose.confirmed`,
  `dose.confirm_undone`, `appointment.created`, `appointment.updated`,
  `appointment.deleted`, `companion.password_reset`.
  Confirmation undo rows carry the original `confirmation_timing` and the
  restored status; password-reset rows carry only `{"via": "admin_cli"}` (the
  user id is the target), never a username or password. Login codes, refresh
  tokens, CSRF tokens and passwords never appear in any audit row.
- No audit-log read endpoint in phase 1. Audit rows are never returned by any
  API.
- On draft expiry or rejection, all profile data is hard-deleted; audit rows
  keep only the UUID and non-sensitive action metadata.

### 4.12 Audio clips and browser playback

- Recorded Persian clips are bundled with the frontend under `public/audio/`.
  No speech synthesis, browser TTS, external voice, CDN or network audio.
- Exact clip list (English file ids, Persian text):
  - `dose_box_1`: «وقت داروی خانهٔ اول است.»
  - `dose_box_2`: «وقت داروی خانهٔ دوم است.»
  - `dose_box_3`: «وقت داروی خانهٔ سوم است.»
  - `dose_box_4`: «وقت داروی خانهٔ چهارم است.»
  - `dose_box_5`: «وقت داروی خانهٔ پنجم است.»
  - `dose_box_6`: «وقت داروی خانهٔ ششم است.»
  - `dose_outside_box`: «وقت داروی خارج از جعبه است.»
  - `later_ack`: «باشد؛ بعداً یادآوری می‌کنم.»
  - `confirm_ack`: «تأیید ثبت شد.»
  - optional `late_confirm_ack`: «تأیید با تأخیر ثبت شد.»
  - optional `window_over`: «مهلت این نوبت تمام شد.»
- Clips never contain medicine names, never mention a snooze duration (the
  duration is configurable) and never say "take it now".
- The elder screen always has a large «شنیدن» (Listen) button. Tapping it plays
  or replays the current due reminder and unlocks audio for the page session.
  Automatic playback on arrival is best-effort only: if the browser blocks it,
  the visual reminder still counts as presented and the Listen button works.
- Several due doses are played one after another, highlighting each matching
  compartment. Outside-box medicines use `dose_outside_box` and show the name on
  screen; optional `window_over` is played only after a reminder was actually
  presented and the window ended with no response.
- `present` is called when the due reminder card actually becomes visible, not
  when audio starts. Browser closed or page in background means no reminder;
  the web app must say so in plain Persian and promise no background alarm.

### 4.13 Elder screen refresh, server time and failure behavior

- **Server time:** every `GET /elder/today` response includes `server_time`.
  The elder client computes an offset using receipt time/monotonic elapsed time
  and uses `server_time`-aligned time for all due checks, countdowns, late/undo
  display and hiding controls at `undo_until`. Skew or changes of the device
  clock never change the countdowns or automatic hiding.
- **Refresh:** while the page is visible, refetch `GET /elder/today` every 30
  seconds (fixed phase 1 constant). Do not poll while hidden. Refetch
  immediately when the page becomes visible again (visibilitychange to
  visible, `pageshow` after bfcache, window focus) if data is older than the
  interval or on every return.
- **`present` only when visible:** call `POST /elder/doses/{id}/present` only
  while the page is actually visible (`document.visibilityState === 'visible'`)
  and after the due reminder card has rendered. Never call `present` from a
  hidden tab, a background poll or before rendering. Hidden time is not
  presented; when the page becomes visible again, refresh first, then call
  `present` if the card is still due.
- **No optimistic success / offline state:** user actions on the elder screen
  (confirm, undo confirm, Later, layout acknowledge, revoke/grant, logout) show
  success only after a 2xx server response or a fresh `GET /elder/today`
  confirms the state. While a request is in flight, repeated taps are disabled
  and the previous state stays visible. On network error, timeout or 5xx, keep
  the previous state unchanged and show the exact Persian message «ثبت نشد»
  together with a «تلاش دوباره» button. Tapping retry re-sends the request and
  then reloads `today`; because a lost response may already have been applied
  (`confirm` is idempotent, `undo`/`snooze` may answer `409`), the reloaded
  server state is shown with its plain Persian message instead of any
  client-assumed success. Business 4xx errors show their Persian message and
  reload `today`. `present` is a background best-effort call with no success
  message; if it fails it is retried on the next visible due render/poll.
- No warning, card note or error text gives medical advice; they state facts
  (times, statuses, actions) only.

## 5. Data model

### 5.1 Mermaid ER diagram

```mermaid
erDiagram
    USERS {
        uuid id PK
        string username
        string display_name
        string password_hash
        timestamptz created_at
        timestamptz updated_at
    }
    CARE_PROFILES {
        uuid id PK
        uuid created_by_user_id FK
        string elder_display_name
        string timezone
        int dose_window_minutes
        int snooze_minutes
        string status
        timestamptz dose_generated_through
        timestamptz setup_expires_at
        timestamptz activated_at
        timestamptz created_at
        timestamptz updated_at
    }
    COMPANION_LINKS {
        uuid id PK
        uuid care_profile_id FK
        uuid user_id FK
        string role
        string status
        bool is_creator
        timestamptz consent_granted_at
        timestamptz consent_revoked_at
        timestamptz created_at
    }
    PILL_BOXES {
        uuid id PK
        uuid care_profile_id FK
        int size
        bool layout_ack_required
        timestamptz layout_changed_at
        timestamptz layout_acknowledged_at
        string layout_acknowledged_by_type
        uuid layout_acknowledged_by_id
    }
    MEDICATIONS {
        uuid id PK
        uuid care_profile_id FK
        string name
        string notes
        int compartment_number
        string status
        timestamptz created_at
        timestamptz updated_at
    }
    SCHEDULES {
        uuid id PK
        uuid medication_id FK
        string dose_amount
        jsonb times
        jsonb weekdays
        date start_date
        date end_date
        timestamptz cancelled_at
        timestamptz created_at
        timestamptz updated_at
    }
    DOSE_EVENTS {
        uuid id PK
        uuid care_profile_id FK
        uuid medication_id FK
        uuid schedule_id FK
        string dose_amount
        timestamptz scheduled_at
        date scheduled_local_date
        time scheduled_local_time
        string status
        string confirmation_timing
        string pre_confirm_status
        int window_minutes
        int snooze_minutes
        timestamptz deadline_at
        timestamptz late_until_at
        timestamptz first_presented_at
        int snooze_count
        timestamptz snoozed_until
        timestamptz confirmed_at
        timestamptz created_at
        timestamptz updated_at
    }
    APPOINTMENTS {
        uuid id PK
        uuid care_profile_id FK
        string doctor_name
        string specialty
        string location
        timestamptz starts_at
        string notes
        timestamptz created_at
        timestamptz updated_at
    }
    AUTH_SESSIONS {
        uuid id PK
        uuid user_id FK
        uuid care_profile_id FK
        string actor_type
        string refresh_token_hash
        string csrf_token_hash
        string device_label
        timestamptz expires_at
        timestamptz revoked_at
        string revoked_reason
        timestamptz last_used_at
        timestamptz created_at
    }
    ELDER_LOGIN_CHALLENGES {
        uuid id PK
        uuid care_profile_id FK
        uuid created_by_user_id FK
        string code_hash
        timestamptz expires_at
        int attempts
        timestamptz consumed_at
        timestamptz invalidated_at
        timestamptz created_at
    }
    AUDIT_LOGS {
        uuid id PK
        string actor_type
        uuid actor_id
        uuid care_profile_id
        string action
        string target_type
        uuid target_id
        jsonb meta
        timestamptz created_at
    }

    USERS ||--o{ COMPANION_LINKS : "has"
    USERS ||--o{ CARE_PROFILES : "creates"
    USERS ||--o{ ELDER_LOGIN_CHALLENGES : "generates"
    USERS |o--o{ AUTH_SESSIONS : "companion sessions"
    CARE_PROFILES ||--o{ COMPANION_LINKS : "has"
    CARE_PROFILES ||--|| PILL_BOXES : "has one"
    CARE_PROFILES ||--o{ MEDICATIONS : "has"
    CARE_PROFILES ||--o{ APPOINTMENTS : "has"
    CARE_PROFILES ||--o{ DOSE_EVENTS : "has"
    CARE_PROFILES ||--o{ ELDER_LOGIN_CHALLENGES : "issues"
    CARE_PROFILES |o--o{ AUTH_SESSIONS : "elder sessions"
    CARE_PROFILES |o--o{ AUDIT_LOGS : "audited, kept after delete"
    MEDICATIONS ||--o{ SCHEDULES : "has"
    MEDICATIONS ||--o{ DOSE_EVENTS : "referenced by"
    SCHEDULES ||--o{ DOSE_EVENTS : "generates"
```

### 5.2 Entity notes and constraints

- **users:** `username` stored lowercase, unique; `password_hash` Argon2id;
  `display_name` 1..80.
- **care_profiles:** `timezone` IANA name, default `Asia/Tehran`; defaults
  `dose_window_minutes=60`, `snooze_minutes=15`. Checks: `status IN
  ('pending_activation','active')`, `dose_window_minutes BETWEEN 15 AND 240`,
  `snooze_minutes BETWEEN 5 AND 60`, `snooze_minutes < dose_window_minutes`,
  `setup_expires_at IS NOT NULL` iff pending. `dose_generated_through` is null
  while pending, equals `activated_at` at activation, is not null while
  active, is `>= activated_at`, and is advanced to `now` by every generation
  or catch-up run (never backwards). `created_by_user_id` is kept for audit and
  is not a FK that blocks user deletion (users are not deleted in phase 1).
  Deleting a pending profile cascades to all draft-owned rows.
- **companion_links:** unique `(care_profile_id, user_id)`;
  `role IN ('manager','viewer')`, `status IN ('setup','active','revoked')`;
  phase 1 has one `manager` row with `is_creator=true` per profile. Index
  `(user_id, status)` and `(care_profile_id, status)`.
- **pill_boxes:** unique `care_profile_id`, `size IN (2,4,6)`. Acknowledgment
  fields are null when no ack is recorded.
- **medications:** unique partial index `(care_profile_id,
  compartment_number) WHERE compartment_number IS NOT NULL`; checks `1 <=
  compartment_number <= 6` and `status IN ('active','archived')`. The service
  enforces `<= pill_boxes.size`. Index `(care_profile_id, status)`.
- **schedules:** `times` JSON array of `HH:MM` strings, `weekdays` JSON array
  of ints 1..7; validated in service/schema. Index `(medication_id,
  cancelled_at)`. The no-duplicate-slot rule (4.6) is a service invariant
  checked under a medicine row lock; no DB exclusion constraint is required
  for it.
- **dose_events:** partial unique index `(schedule_id, scheduled_at) WHERE
  status <> 'cancelled'`; checks `status IN ('scheduled','confirmed',
  'unconfirmed','unknown','cancelled')`; `confirmation_timing IN ('on_time',
  'late')`, `confirmed_at IS NOT NULL` and `pre_confirm_status IN
  ('scheduled','unconfirmed','unknown')` each hold iff `status='confirmed'`;
  `snooze_count BETWEEN 0 AND 1`; `snoozed_until IS NOT NULL` iff
  `snooze_count = 1`. Catch-up rows have `status='unknown'`,
  `first_presented_at IS NULL` and `snooze_count=0`. Indexes:
  `(care_profile_id, scheduled_local_date)`, `(care_profile_id, scheduled_at)`,
  `(care_profile_id, status, deadline_at)`, `(care_profile_id, status,
  late_until_at)`, `(medication_id, scheduled_at)`,
  `(care_profile_id, status, scheduled_at)` for catch-up/lookup, and
  `(care_profile_id, status, confirmed_at)` for cross-midnight undo carry-over
  and same-day confirmed lookup. `confirmed_times_today` is computed, not
  stored.
- **appointments:** index `(care_profile_id, starts_at)`.
- **auth_sessions:** `actor_type IN ('companion','elder')`; companion rows have
  `user_id` set and `care_profile_id` null; elder rows have
  `care_profile_id` set and `user_id` null (DB check constraint). Partial unique
  index on `care_profile_id` for elder rows with `revoked_at IS NULL` could
  enforce one active device, but implementations must also lock on redeem; the
  service invariant is "at most one non-revoked elder session per profile".
  Indexes on `user_id` and `(care_profile_id, revoked_at)`. Elder rows use a
  stable `refresh_token_hash` and `csrf_token_hash` for the whole session and
  a sliding `expires_at = last_used_at + 365 days`; companion rows rotate both
  hashes on each refresh and have a 30-day lifetime. Elder rows for a pending
  draft have `expires_at` set normally and are revoked on expiry/rejection.
  No column stores a plaintext refresh token, CSRF token or password.
- **elder_login_challenges:** index `(care_profile_id, expires_at)`; the code
  hash is HMAC-SHA-256 with a server secret, never plaintext. At most one
  usable challenge per profile at a time (service invariant; previous ones get
  `invalidated_at`).
- **audit_logs:** `meta` is a small JSONB object. Indexes `(care_profile_id,
  created_at)` and `(actor_type, actor_id, created_at)`. No FK to
  care_profiles so rows survive draft purge; `meta` must never contain drug
  names, display names, codes or tokens.

### 5.3 Transaction and race rules

- Redeem code: `SELECT ... FOR UPDATE` on the challenge and profile before
  checking attempts/expiry, revoking old sessions and creating the new session.
- Accept/reject consent: lock the profile and creator link; state must still be
  `pending_activation` and link `setup`, else `409 consent_already_resolved`.
- Confirm/snooze/present/undo confirm: lock the dose event row, resolve
  overdue state, then apply the rule. Concurrent duplicate confirm returns the
  same confirmed row (no new undo window). A second concurrent undo sees
  `status<>confirmed` and returns `409 dose_not_confirmed`. Confirm and undo
  racing are serialized by the row lock.
- Layout update, size change and medicine archive: one transaction; lock the
  pill box (and affected medicine rows) to keep the one-medicine-per-compartment
  invariant.
- Dose generation and catch-up: lock the profile row, run catch-up and future
  generation in the same transaction, update `dose_generated_through = now`,
  and use `ON CONFLICT DO NOTHING` on the dose partial unique index. A timing
  mutation (schedule/medicine archive/time zone/window/snooze) takes the same
  profile lock, runs catch-up through `now` under the old definitions, then
  changes and regenerates only `(now, horizon_end]`; concurrent generation or
  edits must never create duplicate events or apply new rules to the past.
- Schedule create/edit: lock the profile row (active profile) and the medicine
  row, run catch-up only if the change will be applied, check the
  duplicate-slot rule and the same-day warning condition against committed
  non-cancelled schedules/events, then write. A `409 duplicate_schedule` or
  `409 duplicate_today_warning` rolls back everything including catch-up.
  Concurrent creates/edits for the same medicine serialize on the medicine
  lock. Time-zone change (C7) takes the profile lock and runs the same-day
  check in the new zone before committing; a 409 changes nothing.
- Elder logout guard: read `no_manager_warning` and revoke the session in one
  transaction with the profile/links checked; a missing `confirm_no_manager`
  in that state returns `409 logout_confirmation_required` and revokes
  nothing.
- Lazy expiry/purge: lock the profile; a second concurrent request treats it
  as already gone.
- Elder sliding session: concurrent requests update
  `last_used_at`/`expires_at` atomically so expiry never moves backwards
  (`expires_at = GREATEST(expires_at, now + interval '365 days')`).
- Companion password reset CLI: update the password hash, revoke all sessions
  of that user and write the audit row in one transaction.
- Revoke consent: lock the companion link row and update it before invalidating
  unused elder login challenges; a companion request racing with revoke either
  completes under the old link state or fails with 404 on the next check.

## 6. API conventions

### 6.1 Basics

- Base path: `/api/v1`. JSON UTF-8 only (`Content-Type: application/json`).
- IDs are UUIDv4 strings (examples abbreviate them as `m1-uuid`, `s1-uuid`,
  etc.). Timestamps are UTC ISO 8601 with `Z` (for example
  `2026-12-28T04:30:00Z`). Local dates are Gregorian `YYYY-MM-DD`; local times
  are 24-hour `HH:MM`. The UI converts dates to Jalali and shows profile-local
  times.
- Paginated lists use query `limit` (default 20, 1..100) and `offset` (default
  0, >= 0) and return:
  `{ "items": [...], "meta": { "limit": 20, "offset": 0, "total": 42 } }`.
- Protected endpoints require `Authorization: Bearer <access_token>`. Access
  token lifetime 900 seconds. Every request checks server-side session state.
- CSRF applies to cookie-authenticated `POST /auth/refresh` and
  `POST /auth/logout`: send `X-CSRF-Token` equal to the readable `dg_csrf`
  cookie. Login/register/redeem need no CSRF because they use no auth cookie
  for authorization.
- Login/register/redeem set cookies `dg_refresh` (HttpOnly) and `dg_csrf`.
  Refresh cookie lifetime: companion 30 days (`Max-Age=2592000`, rotated on
  refresh); elder 365 days sliding (`Max-Age=31536000`, same value re-sent
  with a renewed Max-Age on each refresh, never rotated; see 4.3). Logout and
  rejected consent clear both. In production cookies are `Secure` and
  frontend/API are same-origin.

### 6.2 Error envelope

Every non-2xx response:

```json
{
  "error": {
    "code": "snooze_already_used",
    "message": "برای این نوبت قبلاً «بعداً» را زده‌اید.",
    "details": null
  }
}
```

- `code` is stable snake_case machine-readable; `message` is safe Persian text;
  `details` is null or an object/array (for validation: array of
  `{ "field": "times", "code": "invalid_time", "message": "..." }`).
- Status codes: `400` malformed JSON/query; `401` unauthenticated, invalid
  credentials/code, expired/revoked session; `403` authenticated but role not
  allowed, or CSRF failure; `404` missing or inaccessible object; `409` state
  or business-rule conflict; `422` semantic validation error; `429` rate limit
  (with `Retry-After` header); `500` unexpected (no internal details leaked).
- Common codes: `validation_error`, `unauthorized`, `invalid_credentials`,
  `invalid_or_expired_code`, `session_revoked`, `csrf_failed`, `forbidden`,
  `not_found`, `rate_limited`, `consent_already_resolved`,
  `profile_not_active`, `profile_not_pending`, `medication_archived`,
  `schedule_cancelled`, `box_shrink_conflict`, `medication_not_found`,
  `layout_invalid`, `duplicate_schedule`, `duplicate_today_warning`,
  `logout_confirmation_required`, `dose_not_found`, `dose_not_due`,
  `dose_snoozed`, `dose_not_scheduled`, `deadline_passed`,
  `snooze_already_used`, `snooze_too_late`, `late_window_closed`,
  `dose_cancelled`, `dose_not_confirmed`, `undo_window_closed`,
  `companion_not_found`, `link_not_revoked`, `username_taken`.

### 6.3 Shared response objects

**SessionResponse** (register, login, redeem, refresh; `me` is a variant):

```json
{
  "access_token": "eyJ...",
  "token_type": "bearer",
  "expires_in": 900,
  "actor_type": "companion",
  "session_stage": "full",
  "user": { "id": "11111111-1111-4111-8111-111111111111", "username": "sara", "display_name": "سارا" },
  "profile": null
}
```

- Companion: `actor_type=companion`, `user` set, `profile=null`,
  `session_stage=full`.
- Elder: `actor_type=elder`, `user=null`, `profile` is
  `{ "id", "elder_display_name", "status" }`; `session_stage` is
  `consent_pending` for a draft or `full` for an active profile.
- `GET /auth/me` returns the same object without `access_token`, `token_type`,
  `expires_in`.

**CareProfile**:

```json
{
  "id": "22222222-2222-4222-8222-222222222222",
  "elder_display_name": "مادر",
  "timezone": "Asia/Tehran",
  "dose_window_minutes": 60,
  "snooze_minutes": 15,
  "status": "pending_activation",
  "setup_expires_at": "2027-01-04T10:00:00Z",
  "activated_at": null,
  "has_active_manager": false,
  "no_manager_warning": false,
  "created_at": "2026-12-28T10:00:00Z",
  "updated_at": "2026-12-28T10:00:00Z"
}
```

`setup_expires_at` is null after activation; `activated_at` is null while
pending. `no_manager_warning` is true only when active and
`has_active_manager=false`.

**ProfileDetail** (`GET /care-profiles/{profile_id}`):

```json
{
  "profile": { "...": "CareProfile" },
  "box": { "...": "PillBox" },
  "access": {
    "actor_type": "companion",
    "role": "manager",
    "link_id": "33333333-3333-4333-8333-333333333333",
    "link_status": "active",
    "is_creator": true
  }
}
```

For an elder caller `access` is
`{ "actor_type": "elder", "role": null, "link_id": null, "link_status": null, "is_creator": false }`.

**PillBox**:

```json
{
  "profile_id": "22222222-2222-4222-8222-222222222222",
  "size": 4,
  "compartments": [
    { "number": 1, "medication": { "id": "m1-uuid", "name": "قرص فشار" } },
    { "number": 2, "medication": null },
    { "number": 3, "medication": { "id": "m2-uuid", "name": "قرص تیروئید" } },
    { "number": 4, "medication": null }
  ],
  "outside_box": [ { "id": "m3-uuid", "name": "قطره" } ],
  "layout_ack_required": false,
  "layout_changed_at": null,
  "layout_acknowledged_at": null,
  "layout_acknowledged_by": null
}
```

`layout_acknowledged_by` is null or
`{ "actor_type": "elder|companion", "id": "uuid" }` (elder: auth session id;
companion: user id). `outside_box` lists all active medicines with no
compartment, ordered by name then id.

**Medication**:

```json
{
  "id": "m1-uuid",
  "care_profile_id": "22222222-2222-4222-8222-222222222222",
  "name": "قرص فشار",
  "notes": "بعد از صبحانه",
  "compartment_number": 1,
  "status": "active",
  "created_at": "2026-12-28T10:05:00Z",
  "updated_at": "2026-12-28T10:05:00Z"
}
```

**Schedule**:

```json
{
  "id": "s1-uuid",
  "medication_id": "m1-uuid",
  "dose_amount": "۱ قرص",
  "times": ["08:00", "20:00"],
  "weekdays": [1, 2, 3, 4, 5, 6, 7],
  "start_date": "2026-12-28",
  "end_date": null,
  "cancelled_at": null,
  "created_at": "2026-12-28T10:06:00Z",
  "updated_at": "2026-12-28T10:06:00Z"
}
```

**Dose**:

```json
{
  "id": "d1-uuid",
  "medication": { "id": "m1-uuid", "name": "قرص فشار" },
  "schedule_id": "s1-uuid",
  "dose_amount": "۱ قرص",
  "compartment_number": 1,
  "scheduled_at": "2026-12-28T04:30:00Z",
  "scheduled_local_date": "2026-12-28",
  "scheduled_local_time": "08:00",
  "status": "scheduled",
  "confirmation_timing": null,
  "confirmed_at": null,
  "first_presented_at": null,
  "deadline_at": "2026-12-28T05:30:00Z",
  "late_until_at": "2026-12-28T20:29:59Z",
  "snooze_count": 0,
  "snoozed_until": null,
  "can_confirm": true,
  "can_confirm_late": false,
  "can_snooze": true,
  "can_undo_confirm": false,
  "undo_until": null,
  "confirmed_times_today": []
}
```

`can_confirm`, `can_confirm_late`, `can_snooze` and `can_undo_confirm` follow
4.8. `undo_until` is `confirmed_at + 2 minutes` while `status=confirmed`, else
null. `confirmed_times_today` is the ascending list of `confirmed_at` UTC
timestamps of non-cancelled confirmed doses of the same medicine scheduled on
the profile-local today (empty array if none; includes this dose when
confirmed); the elder card uses it for a factual same-day confirmed note.
`pre_confirm_status` is internal and not returned. A confirmed dose example:
`"status": "confirmed", "confirmation_timing": "on_time", "confirmed_at":
"...", "can_confirm": false, "can_confirm_late": false, "can_snooze": false,
"can_undo_confirm": true, "undo_until": "...",
"confirmed_times_today": ["..."]`.

**Appointment**:

```json
{
  "id": "a1-uuid",
  "care_profile_id": "22222222-2222-4222-8222-222222222222",
  "doctor_name": "دکتر رضایی",
  "specialty": "قلب",
  "location": "کلینیک مهر",
  "starts_at": "2026-12-30T07:00:00Z",
  "notes": "کارت بیمه همراه باشد",
  "created_at": "2026-12-28T10:10:00Z",
  "updated_at": "2026-12-28T10:10:00Z"
}
```

**CompanionLink (elder view)**:

```json
{
  "id": "33333333-3333-4333-8333-333333333333",
  "care_profile_id": "22222222-2222-4222-8222-222222222222",
  "companion": { "id": "u1-uuid", "username": "sara", "display_name": "سارا" },
  "role": "manager",
  "status": "active",
  "is_creator": true,
  "consent_granted_at": "2026-12-28T10:30:00Z",
  "consent_revoked_at": null,
  "created_at": "2026-12-28T10:00:00Z"
}
```

## 7. Endpoints (phase 1)

Conventions for every endpoint below: `401 unauthorized` for a missing, expired
or revoked access token; `403 forbidden` for an authenticated actor whose role
is insufficient; `404 not_found` for a missing object **or an object the actor
cannot access**; `429 rate_limited` where a limit applies. Only endpoint-specific
requests, responses, statuses and errors are repeated.

### 7.1 Authentication

#### A1. `POST /auth/companion/register`

- Auth: guest.
- Request: `{ "username": "sara", "display_name": "سارا", "password": "..." }`.
- Response `201`: SessionResponse (`actor_type=companion`, `session_stage=full`)
  plus `Set-Cookie: dg_refresh=...; HttpOnly; Secure; SameSite=Lax;
  Path=/api/v1/auth; Max-Age=2592000` and readable `dg_csrf`.
- Errors: `409 username_taken`, `422 validation_error` (username, display name,
  password rules), `429 rate_limited`.
- Example response: same shape as 6.3 SessionResponse.

#### A2. `POST /auth/companion/login`

- Auth: guest.
- Request: `{ "username": "sara", "password": "..." }`.
- Response `200`: SessionResponse and the same cookies as A1.
- Errors: `401 invalid_credentials`, `429 rate_limited`.
- Example: `200` body `{ "access_token": "...", "token_type": "bearer",
  "expires_in": 900, "actor_type": "companion", "session_stage": "full",
  "user": { "id": "u1-uuid", "username": "sara", "display_name": "سارا" },
  "profile": null }`.

#### A3. `POST /auth/elder/redeem`

- Auth: guest; page opened from the profile-specific link/QR.
- Request: `{ "challenge_id": "c1-uuid", "code": "004821" }` (code is a string
  of exactly 6 digits; leading zeros are significant).
- Response `200`: SessionResponse plus cookies. For a pending draft:
  `session_stage=consent_pending`; for an active profile: `session_stage=full`.
  Every previous elder session of the profile is revoked.
  Sets `dg_refresh` with `Max-Age=31536000` and `dg_csrf`; both stay stable for
  this session and are never rotated (4.3). The new session has
  `expires_at = now + 365 days`.
- Errors: `401 invalid_or_expired_code` (same error for unknown, wrong, expired,
  invalidated, consumed or attempts-exceeded challenge), `429 rate_limited`.
- Example response:

```json
{
  "access_token": "eyJ...",
  "token_type": "bearer",
  "expires_in": 900,
  "actor_type": "elder",
  "session_stage": "consent_pending",
  "user": null,
  "profile": { "id": "22222222-2222-4222-8222-222222222222", "elder_display_name": "مادر", "status": "pending_activation" }
}
```

#### A4. `POST /auth/refresh`

- Auth: `dg_refresh` cookie + `X-CSRF-Token` header matching `dg_csrf` cookie.
- Request: no body.
- Response `200`: new SessionResponse with a new 15-minute access token and
  the session's current `session_stage`.
  - **Companion session:** rotates the refresh token and `dg_csrf`; sets new
    cookies (`dg_refresh` `Max-Age=2592000`); new session expiry 30 days.
  - **Elder session:** does **not** rotate the refresh token or `dg_csrf`; sets
    `dg_refresh` again with the same value and renewed `Max-Age=31536000`
    (and the same `dg_csrf`); slides server-side `expires_at` to `now + 365
    days` and `last_used_at=now`. Retrying after a lost response with the same
    cookie succeeds and never revokes the session.
- Errors: `401 unauthorized` (missing or expired refresh token), `401
  session_revoked` (revoked/replaced/expired session; for a companion also
  reuse of a rotated-out token, which revokes the whole session), `403
  csrf_failed`.
- Example: same body shape as A2 with `"access_token": "eyJnew..."`; for an
  elder, `"actor_type": "elder"` and the same stable cookie values.

#### A5. `POST /auth/logout`

- Auth: `dg_refresh` cookie + CSRF header (Bearer optional).
- Request: no body for companion or consent-pending elder sessions. For an
  active elder session optional `{ "confirm_no_manager": true }` (ignored for
  other actors). Required when the profile currently has no active manager
  (`no_manager_warning=true`); see 4.3.
- Response `204` with no body; current session is revoked and both cookies are
  cleared. Idempotent if the session is already gone. For elders this endpoint
  is called only from the secondary settings screen; there is no logout button
  on the elder home screen. With no active manager the UI first shows a clear
  Persian warning and needs a second explicit confirmation before sending
  `confirm_no_manager=true`; without the flag the request is rejected and
  nothing is revoked.
- Errors: `403 csrf_failed`; `409 logout_confirmation_required` for an active
  elder session with no active manager and no `confirm_no_manager=true`
  (session and cookies stay).
- Example: `204 No Content`; guard example `409` with
  `{ "error": { "code": "logout_confirmation_required", "message": "...",
  "details": null } }`.

#### A6. `GET /auth/me`

- Auth: Bearer access token (companion, elder pending or elder active).
- Response `200`: SessionResponse fields without token fields:
  `{ "actor_type", "session_stage", "user", "profile" }`.
- Errors: `401 unauthorized`.
- Example: `{ "actor_type": "elder", "session_stage": "full", "user": null,
  "profile": { "id": "22222222-2222-4222-8222-222222222222",
  "elder_display_name": "مادر", "status": "active" } }`.

### 7.2 Elder consent and companion links

#### C1. `GET /elder/consent`

- Auth: elder session with `session_stage=consent_pending` only.
- Response `200`:

```json
{
  "profile": { "id": "22222222-2222-4222-8222-222222222222", "elder_display_name": "مادر" },
  "companion": { "id": "u1-uuid", "username": "sara", "display_name": "سارا" },
  "requested_role": "manager",
  "permissions": [
    "دیدن و ویرایش داروها، زمان‌ها، جعبه و نوبت‌ها",
    "دیدن مشخصات و تنظیمات پروفایل",
    "ساختن کد ورود برای دستگاه جدید"
  ],
  "notice": "تا وقتی اجازه ندهید، این پروفایل فعال نمی‌شود و یادآوری‌ها شروع نمی‌شوند."
}
```

- Errors: `409 consent_already_resolved` for an active-profile session,
  `401 unauthorized`.
- Example: above.

#### C2. `POST /elder/consent`

- Auth: elder session with `session_stage=consent_pending` only.
- Request: `{ "decision": "accept" }` or `{ "decision": "reject" }`.
- Response `200` accept: `{ "decision": "accept", "profile": { ...CareProfile
  with status=active... } }`; session stage becomes `full`; dose events after
  `now` are generated.
- Response `200` reject: `{ "decision": "reject" }`; draft data is hard-deleted
  and cookies cleared; the session is revoked.
- Errors: `409 consent_already_resolved`, `422 validation_error`.
- Example reject: `{ "decision": "reject" }`.

#### C3. `POST /care-profiles/{profile_id}/elder-login-codes`

- Auth: setup creator of a pending draft, or active manager of an active
  profile. In phase 1 only the creator qualifies.
- Request: no body.
- Response `201`:

```json
{
  "challenge_id": "c1-uuid",
  "code": "004821",
  "expires_at": "2026-12-28T10:35:00Z",
  "login_url": "https://app.example/elder/enter?c=c1-uuid",
  "qr_payload": "https://app.example/elder/enter?c=c1-uuid"
}
```

- Errors: `404 not_found` (including expired draft purged first), `403
  forbidden`, `429 rate_limited` (default 5 per 15 minutes per profile).
- Old unused challenges are invalidated. The code is never returned again.
- Example: above.

#### C4. `GET /care-profiles`

- Auth: companion only. Expired drafts are purged first.
- Query: `limit`, `offset`.
- Response `200`: paginated items of active or setup profiles for this user,
  ordered by `created_at` descending then `id`; revoked links are omitted:

```json
{
  "items": [
    {
      "id": "22222222-2222-4222-8222-222222222222",
      "elder_display_name": "مادر",
      "timezone": "Asia/Tehran",
      "status": "pending_activation",
      "setup_expires_at": "2027-01-04T10:00:00Z",
      "pill_box_size": 4,
      "link_id": "33333333-3333-4333-8333-333333333333",
      "role": "manager",
      "link_status": "setup",
      "is_creator": true,
      "has_active_manager": false,
      "no_manager_warning": false,
      "created_at": "2026-12-28T10:00:00Z"
    }
  ],
  "meta": { "limit": 20, "offset": 0, "total": 1 }
}
```

- Errors: `401 unauthorized`.
- Example: above.

#### C5. `POST /care-profiles`

- Auth: companion only.
- Request: `{ "elder_display_name": "مادر", "timezone": "Asia/Tehran",
  "pill_box_size": 4 }` (`timezone` default `Asia/Tehran`, `pill_box_size`
  default 4, allowed 2/4/6).
- Response `201`: ProfileDetail with pending profile, empty box and creator
  setup link; header/location not required.
- Errors: `422 validation_error`.
- Example: `201` body `{ "profile": { "...": "CareProfile pending" }, "box":
  { "size": 4, "compartments": [...empty...], "outside_box": [],
  "layout_ack_required": false }, "access": { "actor_type": "companion",
  "role": "manager", "link_status": "setup", "is_creator": true } }`.

#### C6. `GET /care-profiles/{profile_id}`

- Auth: setup creator, active companion (manager; viewer in phase 2), or active
  elder of the profile. Pending elder sessions are not allowed here.
- Response `200`: ProfileDetail (section 6.3).
- Errors: `404 not_found` (no access or missing); `409 profile_not_active`
  for a consent-pending elder session.
- Example: `200` `{ "profile": { "id": "2222...", "status": "active",
  "has_active_manager": true, "no_manager_warning": false, "...": "..." },
  "box": { "...": "PillBox" }, "access": { "actor_type": "elder", "role": null,
  "link_id": null, "link_status": null, "is_creator": false } }`.

#### C7. `PATCH /care-profiles/{profile_id}`

- Auth: setup creator (draft) or active manager (active profile). An active
  elder gets `403 forbidden`; the elder reads settings through `C6`.
- Request: any subset of `{ "elder_display_name": "مادر",
  "timezone": "Asia/Tehran", "dose_window_minutes": 60,
  "snooze_minutes": 15 }`, plus optional boolean `confirm_duplicate_today`
  (not stored). Changing `timezone` on an active profile may trigger the
  same-day warning in 4.6; send `confirm_duplicate_today: true` only after the
  companion explicitly confirms the warning.
- Response `200`: updated ProfileDetail. Catch-up and generation/rebuild rules
  in 4.7 apply before the change and for the future only. Audit
  `profile.settings_updated` carries `meta.duplicate_today_acknowledged=true`
  when the warning applied and was confirmed.
- Errors: `403 forbidden`, `404 not_found`, `409 duplicate_today_warning` (with
  medication names and `confirmed_times` details as in 4.6; nothing changes),
  `422 validation_error` (window 15..240, snooze 5..60 and `< window`, valid
  IANA zone).
- Example request: `{ "dose_window_minutes": 90, "snooze_minutes": 20 }`.
- Example response: ProfileDetail with those two fields updated.

#### C8. `GET /care-profiles/{profile_id}/companions`

- Auth: active elder only. A companion calling it gets `403 forbidden`.
- Query: `limit`, `offset`.
- Response `200`: paginated CompanionLink (elder view) list for the active
  profile, ordered by `created_at` ascending then `id`, including revoked links
  so the elder can re-grant. In phase 1 it contains the creator link.
- Errors: `403 forbidden` for a companion; `409 profile_not_active` for a
  consent-pending elder session; `404 not_found` for another profile.
- Example: `{ "items": [ { "...": "CompanionLink", "status": "revoked" } ],
  "meta": { "limit": 20, "offset": 0, "total": 1 } }`.

#### C9. `POST /care-profiles/{profile_id}/companions/{link_id}/revoke`

- Auth: active elder only.
- Request: no body.
- Response `200`: CompanionLink with `status="revoked"` and
  `consent_revoked_at=now`; profile access for that companion ends on its next
  request; unused elder login challenges are invalidated.
- Errors: `404 not_found` (link not in profile), `403 forbidden` (companion).
- Example response: CompanionLink with `"status": "revoked",
  "consent_revoked_at": "2026-12-29T08:00:00Z"`.

#### C10. `POST /care-profiles/{profile_id}/companions/{link_id}/grant`

- Auth: active elder only.
- Request: no body.
- Response `200`: CompanionLink with `status="active"`,
  `consent_granted_at=now`, `consent_revoked_at=null`. Does not create a new
  companion.
- Errors: `404 not_found`; `403 forbidden` (companion); `409 link_not_revoked`
  when the link is `setup` (cannot happen for an active profile) or otherwise
  not revoked and not active.
- Example response: CompanionLink with `"status": "active"`. Idempotent for an
  already-active link.

### 7.3 Pill box

#### B1. `GET /care-profiles/{profile_id}/pill-box`

- Auth: setup creator, active companion, or active elder.
- Response `200`: PillBox (section 6.3).
- Errors: `404 not_found`.
- Example: PillBox in 6.3.

#### B2. `PATCH /care-profiles/{profile_id}/pill-box`

- Auth: setup creator (draft) or active manager (active profile). An active
  elder gets `403 forbidden` (read-only box).
- Request: `{ "size": 6 }` (2, 4 or 6).
- Response `200`: updated PillBox. On an active profile a real size change sets
  the rearrange warning (`layout_ack_required=true`, `layout_changed_at=now`,
  acknowledgment fields null). On a pending draft no warning is set.
- Errors: `409 box_shrink_conflict` with
  `details: { "medication_ids": ["m1-uuid"] }` when active medicines occupy
  compartments above the new size; `422 validation_error`; `403 forbidden`.
- Example: request `{ "size": 6 }`; response PillBox with six compartments and
  `"layout_ack_required": true`.

#### B3. `PUT /care-profiles/{profile_id}/pill-box/layout`

- Auth: setup creator (draft) or active manager (active profile). An active
  elder gets `403 forbidden` (read-only box).
- Request: full assignment map; omitted active medicines become outside the box:

```json
{
  "assignments": [
    { "compartment_number": 1, "medication_id": "m1-uuid" },
    { "compartment_number": 3, "medication_id": "m2-uuid" }
  ]
}
```

- Response `200`: updated PillBox. If the resulting mapping differs from the
  current mapping and the profile is active, set the rearrange warning (clear
  prior acknowledgment, set `layout_changed_at=now`).
- Errors: `422 layout_invalid` for duplicate compartment or medicine, number
  outside `1..size`, or medicine not belonging to this profile; `409
  medication_archived` when assigning an archived medicine; `404 not_found`.
- Example response: PillBox with medicines in compartments 1 and 3,
  `outside_box` containing other active medicines, and
  `"layout_ack_required": true` after an active-profile change.

#### B4. `POST /care-profiles/{profile_id}/pill-box/acknowledge-layout`

- Auth: active elder or active manager. Viewer (phase 2) and setup creator are
  not allowed on an active profile.
- Request: no body.
- Response `200`: PillBox. When a warning is pending it is cleared,
  `layout_acknowledged_at=now`, `layout_acknowledged_by` records the actor, and
  `pill_box.layout_acknowledged` is audited. Idempotent when no warning is
  pending (no new audit row, existing acknowledgment preserved).
- Errors: `403 forbidden`, `404 not_found`.
- Example response: PillBox with `"layout_ack_required": false`, a timestamp
  and `{ "actor_type": "elder", "id": "44444444-4444-4444-8444-444444444444" }`
  (the elder auth session id).

### 7.4 Medicines and schedules

#### M1. `GET /care-profiles/{profile_id}/medications`

- Auth: any actor with profile access (setup or active).
- Query: `status=active|archived|all` (default `active`), `limit`, `offset`.
- Response `200`: paginated Medication objects ordered by name, id.
- Errors: `404 not_found`, `422 validation_error`.
- Example: `{ "items": [ { "id": "m1-uuid", "name": "قرص فشار",
  "compartment_number": 1, "status": "active", "...": "..." } ],
  "meta": { "limit": 20, "offset": 0, "total": 1 } }`.

#### M2. `POST /care-profiles/{profile_id}/medications`

- Auth: setup creator (draft) or active manager (active profile). An active
  elder gets `403 forbidden`.
- Request: `{ "name": "قرص فشار", "notes": "بعد از صبحانه" }` (`notes`
  optional). New medicine starts active, outside the box.
- Response `201`: Medication.
- Errors: `403 forbidden`, `422 validation_error`.
- Example request: above; response `201` Medication with `compartment_number:
  null`, `status: "active"`.

#### M3. `GET /care-profiles/{profile_id}/medications/{medication_id}`

- Auth: any actor with profile access.
- Response `200`: Medication.
- Errors: `404 not_found`.
- Example: Medication in 6.3.

#### M4. `PATCH /care-profiles/{profile_id}/medications/{medication_id}`

- Auth: setup creator (draft) or active manager (active profile). An active
  elder gets `403 forbidden`.
- Request: any subset of `{ "name": "قرص فشار", "notes": "..." }`. Does not
  change compartment.
- Response `200`: Medication.
- Errors: `403 forbidden`, `409 medication_archived`, `422 validation_error`,
  `404 not_found`.
- Example: `{ "notes": "نیم ساعت بعد از صبحانه" }` -> Medication with updated
  `notes` and `updated_at`.

#### M5. `DELETE /care-profiles/{profile_id}/medications/{medication_id}`

- Auth: setup creator (draft) or active manager (active profile). An active
  elder gets `403 forbidden`.
- Request: no body.
- Response `200`: archived Medication (`status="archived"`,
  `compartment_number=null`). Catch-up runs first through `now` (missed
  occurrences become `unknown` and stay); then schedules are cancelled, future
  untouched events are cancelled, past/already-due and catch-up events stay.
  Active profile layout warning is raised only if it had a compartment.
  Idempotent: already archived returns `200` without changes.
- Errors: `403 forbidden`, `404 not_found`.
- Example: Medication with `"status": "archived"`, `"compartment_number": null`.

#### S1. `GET /care-profiles/{profile_id}/schedules`

- Auth: any actor with profile access.
- Query: `medication_id` optional, `include_cancelled=true|false` (default
  false), `limit`, `offset`.
- Response `200`: paginated Schedule objects ordered by medicine name, id,
  created_at. `include_cancelled` default excludes `cancelled_at != null`.
- Errors: `404 medication_not_found` (or profile), `422 validation_error`.
- Example: `{ "items": [ { "id": "s1-uuid", "dose_amount": "۱ قرص",
  "times": ["08:00", "20:00"], "...": "..." } ], "meta": { "limit": 20,
  "offset": 0, "total": 1 } }`.

#### S2. `POST /care-profiles/{profile_id}/medications/{medication_id}/schedules`

- Auth: setup creator (draft) or active manager (active profile). An active
  elder gets `403 forbidden`.
- Request:

```json
{
  "dose_amount": "۱ قرص",
  "times": ["08:00", "20:00"],
  "weekdays": [1, 2, 3, 4, 5, 6, 7],
  "start_date": "2026-12-28",
  "end_date": null,
  "confirm_duplicate_today": false
}
```

  `confirm_duplicate_today` is optional (default false) and never stored.
- Response `201`: Schedule. On an active profile, catch-up runs first through
  `now` under the old definitions and `dose_generated_through` becomes `now`;
  the new schedule generates events only for instants strictly after `now`
  through local today + 7 days, never for past occurrences of today. On a
  draft no events are generated until activation.
- Errors: `403 forbidden`, `404 not_found` (profile/medicine), `409
  duplicate_schedule` (details `conflicting_schedule_ids`; 4.6), `409
  duplicate_today_warning` (details medications with `confirmed_times`; 4.6;
  nothing is saved), `409 medication_archived`, `422 validation_error` (times,
  weekdays, dates, dose amount). A `409` applies no change, including catch-up
  and `dose_generated_through`.
- Example response: Schedule in 6.3 with `id: "s1-uuid"` and timestamps.

#### S3. `PATCH /care-profiles/{profile_id}/schedules/{schedule_id}`

- Auth: setup creator (draft) or active manager (active profile). An active
  elder gets `403 forbidden`.
- Request: any subset of Schedule input fields (`dose_amount`, `times`,
  `weekdays`, `start_date`, `end_date`), plus optional boolean
  `confirm_duplicate_today` (default false, never stored); send it as true
  only after the companion explicitly confirms the same-day warning.
- Response `200`: updated Schedule. On an active profile: catch-up runs first
  through `now` under the old schedule (missed old occurrences become
  `unknown`); then future untouched events (`scheduled_at > now`) of the
  schedule are cancelled and regenerated from the new definition only for
  `(now, horizon_end]`; past events are never recreated from the new
  definition (4.6–4.7). Audit `schedule.updated` carries
  `meta.duplicate_today_acknowledged=true` when the warning applied and was
  confirmed.
- Errors: `403 forbidden`, `404 not_found`, `409 duplicate_schedule` (details
  `conflicting_schedule_ids`; 4.6), `409 duplicate_today_warning` (details as
  in 4.6; nothing changes, including catch-up, watermark and events), `409
  schedule_cancelled`, `409 medication_archived`, `422 validation_error`.
- Example: `{ "times": ["08:00", "21:00"] }` -> Schedule with new times and
  `updated_at`.

#### S4. `DELETE /care-profiles/{profile_id}/schedules/{schedule_id}`

- Auth: setup creator (draft) or active manager (active profile). An active
  elder gets `403 forbidden`.
- Request: no body.
- Response `200`: Schedule with `cancelled_at=now`; on an active profile
  catch-up runs first through `now` under the old schedule (missed occurrences
  become `unknown`), then future untouched events (`scheduled_at > now`) are
  cancelled; past/already-due and catch-up events stay. Idempotent if already
  cancelled.
- Errors: `403 forbidden`, `404 not_found`.
- Example: `{ "id": "s1-uuid", "cancelled_at": "2026-12-29T08:00:00Z",
  "...": "..." }`.

### 7.5 Appointments

#### AP1. `GET /care-profiles/{profile_id}/appointments`

- Auth: any actor with profile access.
- Query: `from` and `to` optional UTC ISO datetimes (`starts_at >= from`,
  `starts_at <= to`), `limit`, `offset`.
- Response `200`: paginated Appointment objects sorted by `starts_at` ascending.
- Errors: `404 not_found`, `422 validation_error`.
- Example: `{ "items": [ { "id": "a1-uuid", "doctor_name": "دکتر رضایی",
  "starts_at": "2026-12-30T07:00:00Z", "...": "..." } ], "meta": { "limit": 20,
  "offset": 0, "total": 1 } }`.

#### AP2. `POST /care-profiles/{profile_id}/appointments`

- Auth: setup creator (draft) or active manager (active profile). An active
  elder gets `403 forbidden`.
- Request: `{ "doctor_name": "دکتر رضایی", "specialty": "قلب",
  "location": "کلینیک مهر", "starts_at": "2026-12-30T07:00:00Z",
  "notes": "کارت بیمه همراه باشد" }` (`specialty`, `location`, `notes`
  optional).
- Response `201`: Appointment.
- Errors: `403 forbidden`, `422 validation_error`, `404 not_found`.
- Example response: Appointment in 6.3.

#### AP3. `PATCH /care-profiles/{profile_id}/appointments/{appointment_id}`

- Auth: setup creator (draft) or active manager (active profile). An active
  elder gets `403 forbidden`.
- Request: any subset of the AP2 fields.
- Response `200`: updated Appointment.
- Errors: `403 forbidden`, `404 not_found`, `422 validation_error`.
- Example: `{ "starts_at": "2026-12-30T08:30:00Z" }` -> Appointment with new
  `starts_at` and `updated_at`.

#### AP4. `DELETE /care-profiles/{profile_id}/appointments/{appointment_id}`

- Auth: setup creator (draft) or active manager (active profile). An active
  elder gets `403 forbidden`.
- Request: no body.
- Response `204`: no body; row is hard-deleted and audited.
- Errors: `403 forbidden`, `404 not_found`.
- Example: `204 No Content`.

### 7.6 Elder today and dose actions

#### D1. `GET /elder/today`

- Auth: elder session with `session_stage=full`; resolved from the session, no
  profile id parameter. Runs catch-up/future generation (4.7) and overdue
  resolution (4.8) before building the response.
- Response `200`:

```json
{
  "server_time": "2026-12-28T04:35:00Z",
  "profile": { "id": "22222222-2222-4222-8222-222222222222", "elder_display_name": "مادر", "timezone": "Asia/Tehran", "local_date": "2026-12-28", "local_time": "08:05:00" },
  "box": { "...": "PillBox" },
  "warnings": { "no_active_manager": false },
  "doses": [
    { "id": "d1-uuid", "medication": { "id": "m1-uuid", "name": "قرص فشار" }, "dose_amount": "۱ قرص", "compartment_number": 1, "scheduled_local_time": "08:00", "status": "scheduled", "can_confirm": true, "can_confirm_late": false, "can_snooze": true, "...": "other Dose fields" }
  ],
  "overdue": [],
  "next_appointment": { "id": "a1-uuid", "doctor_name": "دکتر رضایی", "starts_at": "2026-12-30T07:00:00Z", "specialty": "قلب", "location": "کلینیک مهر" }
}
```

- `doses` = today's events (including catch-up `unknown` events for today)
  **plus carry-over events from earlier local dates** that are still
  actionable at `server_time`: `scheduled` with `now < deadline_at` (still in
  the window, including snoozed), or `confirmed` with `now <= confirmed_at + 2
  minutes` (undo still possible). They keep their original local date/time,
  are ordered with today's events by `scheduled_at` then `id`, and each Dose
  includes `confirmed_times_today`. `overdue` = earlier late-confirmable
  events (`unconfirmed`/`unknown`, `now <= late_until_at`); see 4.9. Upcoming
  doses later today have `can_confirm=false`, `can_snooze=false`.
- Errors: `401 unauthorized`, `409 profile_not_active` (pending consent session).
- Example: above.

#### D2. `POST /elder/doses/{dose_id}/present`

- Auth: elder full session; the dose must belong to the session's profile.
- Request: no body.
- Response `200`: Dose after resolution/flag computation. First valid call sets
  `first_presented_at=now`; later valid calls are idempotent. The client calls
  this only while the page is visible, when the due reminder card is actually
  rendered (4.13); never from a hidden tab or background refresh.
- Errors: `404 dose_not_found`; `409 dose_not_due`, `409 dose_snoozed`,
  `409 deadline_passed`, `409 dose_not_scheduled` (confirmed/unconfirmed/
  unknown/cancelled).
- Example response: Dose with `"first_presented_at":
  "2026-12-28T04:30:05Z"`, `"status": "scheduled"`.

#### D3. `POST /elder/doses/{dose_id}/snooze`

- Auth: elder full session; own dose only.
- Request: no body.
- Response `200`: Dose with `snooze_count=1`, `snoozed_until=now+snooze_minutes`,
  `can_snooze=false`, status still `scheduled`.
- Errors: `404 dose_not_found`; `409 deadline_passed`, `409 dose_snoozed`,
  `409 snooze_already_used`, `409 snooze_too_late`, `409 dose_not_due`,
  `409 dose_not_scheduled`.
- Example response: `"snoozed_until": "2026-12-28T04:50:00Z"`,
  `"snooze_count": 1`.

#### D4. `POST /elder/doses/{dose_id}/confirm`

- Auth: elder full session; own dose only.
- Request: no body.
- Response `200`: Dose with `status="confirmed"`,
  `confirmation_timing="on_time"|"late"`, `confirmed_at=now`,
  `can_confirm=false`, `can_confirm_late=false`, `can_snooze=false`,
  `can_undo_confirm=true`, `undo_until = now + 2 minutes`. Confirming an
  already confirmed dose returns `200` unchanged (no new undo window).
- Errors in evaluation order: `404 dose_not_found`; `409 dose_cancelled`;
  `409 dose_not_due` when `now < scheduled_at` (checked after the cancelled and
  already-confirmed cases); `409 late_window_closed` when `now > late_until_at`
  and the dose is not already confirmed.
- Example before due: `409` with
  `{ "error": { "code": "dose_not_due", "message": "...", "details": null } }`.
- Example late response: `"status": "confirmed"`, `"confirmation_timing":
  "late"`, `"confirmed_at": "2026-12-28T06:10:00Z"`. Example on-time response:
  same fields with `"confirmation_timing": "on_time"`.

#### D5. `POST /elder/doses/{dose_id}/undo-confirm`

- Auth: elder full session; own dose only.
- Request: no body.
- Response `200`: Dose restored to the pre-confirmation state (4.8):
  `status` back to the stored `pre_confirm_status` (resolved again if the
  deadline has passed meanwhile), `confirmation_timing=null`,
  `confirmed_at=null`, `can_undo_confirm=false`, `undo_until=null`; the other
  flags (`can_confirm`, `can_confirm_late`, `can_snooze`) are recomputed.
  Allowed only while `now <= confirmed_at + 2 minutes`.
- Errors: `404 dose_not_found`; `409 dose_not_confirmed` when the dose is
  cancelled, was never confirmed, or was already undone; `409
  undo_window_closed` when `now > confirmed_at + 2 minutes`.
- Example on-time undo before the deadline: response with `"status":
  "scheduled"`, `"confirmation_timing": null`, `"confirmed_at": null`,
  `"can_confirm": true`, `"can_undo_confirm": false`. Example late undo:
  response with `"status": "unknown"`, `"can_confirm_late": true` while
  `now <= late_until_at`. If an on-time `scheduled` confirmation is undone
  after the deadline, the restored status is resolved to `unconfirmed` when
  `first_presented_at` is set, otherwise `unknown`.
- Audit: `dose.confirm_undone` with `meta` containing the original
  `confirmation_timing` and the restored status.

## 8. Folder structure

Create only directories/modules needed for phase 1. Do not scaffold empty phase
2/3 modules.

```text
backend/
  app/
    main.py
    cli.py                admin CLI: `python -m app.cli reset-companion-password --username ...`
    core/                 config.py, security.py, errors.py, clock.py, rate_limit.py
    db/                   base.py, session.py, mixins.py
    api/v1/               deps.py, router.py
    modules/
      auth/               models.py, schemas.py, repository.py, service.py, router.py
      care_profiles/      models.py, schemas.py, repository.py, service.py, router.py
                          consent.py, login_codes.py, expiry.py
      medications/        models.py, schemas.py, repository.py, service.py, router.py
                          schedules.py
      pillbox/            models.py, schemas.py, repository.py, service.py, router.py
      doses/              models.py, schemas.py, generation.py, states.py,
                          repository.py, service.py, router.py
      appointments/       models.py, schemas.py, repository.py, service.py, router.py
      audit/              models.py, service.py
    tests/                unit/, integration/, api/, conftest.py, factories.py
  alembic/                env.py, versions/
  pyproject.toml
  Dockerfile
  .env.example
frontend/
  src/
    main.tsx, App.tsx
    app/                  router.tsx, providers.tsx, guards.tsx
    api/                  client.ts, generated/ (from OpenAPI), queries/
    features/
      auth/
      profiles/
      setup/              medicines, schedules, pill box, appointments, sign-in code
      consent/
      elder/              home, today, dose cards (confirm + undo), carry-over
                          cards, warnings, companions, read-only
                          meds/schedules/box/appointments/settings (logout only
                          here, no-manager warning), polling/visibility hook
      medications/        companion editors only
      pillbox/            companion editor only
      appointments/       companion editor only
    components/           ui/, layout/, PillBox.tsx, ListenButton.tsx
    lib/                  audio.ts, serverClock.ts, jalali.ts, session.ts, qr.ts
    styles/
    tests/                component and flow tests, fake clock helpers
  package.json, tsconfig.json, vite.config.ts, index.html
  public/audio/           recorded clips with stable English file ids
docker-compose.yml
.github/workflows/ci.yml
```

Rules:

- Backend layering is `router -> service -> repository -> database`; routers do
  no business logic and repositories do no authorization.
- Shared domain code goes in the owning module; other modules call its service,
  not its repository. Audit is called through `audit.service`.
- Frontend keeps API calls, route guards, audio/clock/time conversion and QR
  generation outside components. `lib/audio.ts` is the only module touching
  HTMLAudioElement so Capacitor can replace it later.
- `public/audio/` file ids: `dose_box_1` .. `dose_box_6`, `dose_outside_box`,
  `later_ack`, `confirm_ack`, optional `late_confirm_ack`, optional
  `window_over`.
- `.env.example` lists names only, never values: `DATABASE_URL`,
  `FRONTEND_BASE_URL`, `SECRET_KEY`, `LOGIN_CODE_PEPPER`, `COOKIE_SECURE`,
  `ACCESS_TOKEN_TTL_SECONDS`, `REFRESH_TOKEN_TTL_DAYS`,
  `SETUP_DRAFT_TTL_HOURS`, `DOSE_WINDOW_DEFAULT_MINUTES`,
  `SNOOZE_DEFAULT_MINUTES`, rate-limit settings. `.env` is git-ignored.
- Fixed phase 1 constants (not env, not profile settings): elder session
  lifetime 365 days sliding, confirmation undo window 120 seconds, late cutoff
  local end of day, horizon 7 days, elder today polling interval 30 seconds
  while visible. `app/cli.py` contains no HTTP routes and must never print
  passwords or tokens.

## 9. Tasks and acceptance criteria

Statuses live in `TASK_TRACKER.md` (`Pending`, `In Progress`, `Review`,
`Completed`). Every task needs its own feature branch and Conventional Commits.
A task is complete only when its acceptance criteria pass locally and in CI.

### Phase 0 — contract

| ID | Task | Acceptance criteria |
|---|---|---|
| P0-01 | Docs, contract and tracker approval | Contract, tracker, brief and prompts agree on every decision in section 1; user explicitly approves in conversation; no app code exists yet. |

### Phase 1 — backend

| ID | Task | Acceptance criteria |
|---|---|---|
| P1-BE-01 | Project skeleton and quality gates | FastAPI app starts; `GET /health`; settings from env; unified error envelope; ruff and pytest wired; Docker Compose brings up API + PostgreSQL; CI runs lint and tests. |
| P1-BE-02 | Database and Alembic foundation | Phase 1 tables and constraints from section 5 exist in Alembic; UUID PKs; UTC timestamps; partial unique indexes tested (compartment and non-cancelled dose); async session dependency; schema upgrade/downgrade works on empty DB. |
| P1-BE-03 | Companion auth, sessions and password reset CLI | A1, A2, A4-A6 work for companion accounts; Argon2id; rotating refresh cookie and CSRF; session checked on every request; reuse and logout revoke; rate limits; audit rows; admin CLI `reset-companion-password` (prompted password, revokes all companion sessions, audit `companion.password_reset`, non-zero exit on unknown user or weak/mismatched password, password never in argv/env/log); tests for all errors. |
| P1-BE-04 | Profiles, draft setup, expiry and settings | C4-C7 work; creator `setup` link and box created; 7-day expiry purges all draft data (not audit); settings validation, catch-up before changes and future-only recalculation from 4.7; active elder PATCH returns 403; companion profile reads run catch-up; time zone change that would add a new occurrence today for a medicine already confirmed today returns `409 duplicate_today_warning` with no change (catch-up rolled back), proceeds with `confirm_duplicate_today=true` and audits `meta.duplicate_today_acknowledged=true`; access via revoked link returns 404; audit. |
| P1-BE-05 | Elder codes, consent and session replacement | C1-C3, A3 work; challenge link + 6-digit single-use 5-minute code; hashed code, attempts, invalidation and rate limits; accept activates, sets `dose_generated_through=now` and generates events only after now; reject deletes draft; new redemption revokes old elder session; elder session has 365-day sliding expiry extended on every successful use, refresh token and CSRF are stable (never rotated), retry after a lost refresh response succeeds and never revokes, expired session returns `401 session_revoked`; A5 logout for an active elder with no active manager returns `409 logout_confirmation_required` without revoking or clearing cookies unless `confirm_no_manager=true`, and `204` with it; with an active manager or companion/pending session logout needs no flag; all audit rows tested; draft expiry/race tests. |
| P1-BE-06 | Consent revoke, re-grant and warnings | C8-C10 work; only elder can invoke; revoke blocks companion next request and invalidates unused challenges; data retained; no-manager flag correct and drives the A5 no-manager logout guard; re-grant same link works; companion cannot grant/revoke/add. |
| P1-BE-07 | Medicines and schedules | M1-M5 and S1-S4 work; active elder gets 403 on all mutations; archive rules; schedule validation; duplicate reminder slots rejected with `409 duplicate_schedule` (same medicine, non-cancelled, common local date matching shared weekday+time; cancelled/other medicine/disjoint dates allowed; concurrent creates serialized; draft too); schedule create/edit (`409 duplicate_today_warning` with medication names and confirmed times, no change/ catch-up rolled back unless `confirm_duplicate_today=true`, then audited) when a new future occurrence today is added for a medicine already confirmed today; every timing mutation first runs catch-up under the old definitions through now, then applies the change and cancels/regenerates only future untouched events `(now, horizon_end]`; a new or edited schedule never creates events at or before now (no fake past doses); past/due/catch-up events kept; archived/cancelled guards; audit; tests for DST-independent boundaries, weekdays, duplicate-slot and the no-past-events rule. |
| P1-BE-08 | Pill box, layout and warning | B1-B4 work; active elder gets 403 on size/layout changes and may only acknowledge the warning; one box per profile; one medicine per compartment and vice versa; shrink conflict; atomic layout replace; outside-box list; warning set on active layout change and medicine archive with compartment; ack by elder or manager clears it; initial activation and draft edits do not warn; audit; concurrency test for duplicate compartment. |
| P1-BE-09 | Dose generation, catch-up, resolution and actions | Watermark `dose_generated_through` and generation/catch-up rules from 4.7; horizon, idempotency, snapshots and rebuild rules from 4.6-4.8; a gap longer than the horizon materializes every missed occurrence in `(dose_generated_through, now]` as `unknown`; occurrences already in the horizon are not downgraded; catch-up `unknown` events within an open window are confirmable (on_time before deadline); mutations first catch up old state and never apply new definitions to the past; present/snooze/confirm/undo rules with fixed-clock boundary tests at `scheduled_at`, `deadline_at`, `late_until_at` and `confirmed_at + 2 minutes`; `confirm` before `scheduled_at` returns `409 dose_not_due` (test `now < scheduled_at` and `now == scheduled_at` allowed); 23:30 case; unknown vs unconfirmed; snooze once and too-late; late confirm and cutoff; undo within 2 minutes restores each previous status (`scheduled`, `unconfirmed`, `unknown`), re-resolves after deadline, returns `409 undo_window_closed` after 2 minutes and `409 dose_not_confirmed` when not confirmed; idempotent concurrent confirm; concurrent undo; `confirmed_times_today` computed for every Dose response (same medicine scheduled today, ascending `confirmed_at`, includes own confirmation, excludes other medicines and other days); AuditLog for confirm, undo and snooze. |
| P1-BE-10 | Appointments | AP1-AP4 work; UTC validation; filters/pagination/sort; companion CRUD and active elder read-only (403 on POST/PATCH/DELETE); audit on create/update/delete. |
| P1-BE-11 | Elder today and lazy maintenance | D1 runs catch-up and overdue resolution first and returns resolved doses (including today's catch-up `unknown` and carry-over events from earlier local dates that are still `scheduled` inside the window or `confirmed` inside the 2-minute undo window), overdue, box, warnings and next appointment in profile time zone; fixed-clock cross-midnight tests (e.g. 23:30 dose with 60-minute window still in `doses` at 00:05; 23:59 confirmation undoable in `doses` at 00:00:30 and gone at 00:02; expired carry-over resolved into `overdue` while within `late_until_at`; confirmed never in `overdue`); `confirmed_times_today` present; older late-confirmable overdue included; cancelled excluded; lazy expiry/state resolution and settings recalculation covered by tests; D5 undo-confirm works. |
| P1-BE-12 | Permissions, audit and API review | Full permission matrix tested for every endpoint (including 404 vs 403); companion cannot confirm/present/snooze/undo; elder active gets 403 on every settings/box/medication/schedule/appointment mutation (read-only); OpenAPI matches contract (new error codes and Dose fields); A5 logout guard and no data-deletion endpoints in phase 1; list pagination everywhere; no N+1 on main queries; indexes from section 5 present; no secrets/log leakage. |

### Phase 1 — frontend

| ID | Task | Acceptance criteria |
|---|---|---|
| P1-FE-01 | Frontend foundation and design system | Vite + React + TS strict + Tailwind + Router + Query; RTL, local Vazirmatn, blue high-contrast theme; layout primitives; API client/generated types; in-memory access token, refresh/CSRF flow (stable refresh cookie for elder, retry-safe); route guards for companion, elder pending and elder active read-only routes; tests run in CI. |
| P1-FE-02 | Public pages and companion auth | Landing/about/privacy; companion signup/login; plain Persian validation and errors; no self-service password reset link or form — the login page tells the companion that the server operator resets a forgotten password; no external assets; logout; session refresh on reload; component tests. |
| P1-FE-03 | Companion profile list and draft setup | Companion-only editors: profile list with draft countdown/expiry; create draft; edit settings; medicines, schedules, pill box assignment (keyboard alternative), appointments; after consent, same editors work for active profile; duplicate-slot `409 duplicate_schedule` shown as plain Persian error; `409 duplicate_today_warning` opens a factual warning dialog listing medicine names and local confirmation time(s) and only an explicit confirmation re-submits with `confirm_duplicate_today=true` (no medical advice, no auto-retry); same warning flow for time zone changes; revoked state handled; forms/tests cover validation and conflicts. |
| P1-FE-04 | Sign-in code, elder entry and consent | Companion page shows huge 6-digit code, locally generated QR, link, expiry countdown and warnings; elder entry page handles code, invalid/expired errors; consent screen lists companion/permissions, accept/reject, reject explains deletion, no preselected accept, no timeout; tests accept and reject flows. |
| P1-FE-05 | Elder home, audio and dose actions | One calm home with box, highlight, medicine name, big «شنیدن» and «تأیید», Later only when `can_snooze`, present called only while page visible when due card rendered, snooze state, late-confirm card with `can_confirm_late`, catch-up `unknown` card before deadline shows «نامعلوم» + «تأیید» without saying the deadline passed, no "take it now" after deadline; no logout button on the home screen; confirm never offered before due; undo control «برگرداندن تأیید» while `can_undo_confirm` with countdown to `undo_until` and hidden afterwards; cross-midnight carry-over cards stay visible/actionable (yesterday `scheduled` in window, yesterday `confirmed` still undoable) with their original date/time; card with non-empty `confirmed_times_today` shows factually when that medicine was confirmed today; polling every 30s while visible and refresh on visibility/focus return; all time logic uses `server_time` offset (device clock skew ignored); network failure shows exact «ثبت نشد» + «تلاش دوباره», no optimistic success, retry reloads today; status labels exact; sequential clips for multiple due meds/outside box; autoplay-blocked fallback via Listen; fake-clock tests for every state including undo, midnight rollover, hidden-tab no-present, skewed device clock and offline retry. |
| P1-FE-06 | Warnings, companions, read-only views and settings | Rearrange warning on elder screen with «جعبه را چیدم» calling acknowledge; no-manager warning; elder read-only pages for medicines, schedules, pill box, appointments and settings with no edit controls; logout button only in the secondary elder settings screen; when `no_manager_warning` is true logout shows a clear Persian warning (no active companion, re-entry needs a companion code, data is kept) and a second explicit confirmation before sending `confirm_no_manager=true`; companion list with revoke/re-grant and confirmation dialogs; companion profile settings forms; no warnings hidden on reload; tests. |
| P1-FE-07 | Accessibility, 360px and integration | 360px layouts checked; 18px+ elder text, 48px+ targets, WCAG AA, keyboard focus, RTL logical properties, screen-reader labels for pill box/audio/status/undo; loading/empty/error/success/offline-retry states; frontend tests pass; manual run instructions written by developer after implementation. |

### Phase 1 — QA / handoff

| ID | Task | Acceptance criteria |
|---|---|---|
| P1-QA-01 | End-to-end phase 1 smoke and review | On a fresh Docker Compose DB: companion signup -> draft setup -> code -> elder consent -> dose shown/audio/confirm/snooze/undo confirm/late confirm -> confirm before due rejected in API tests -> unknown vs unconfirmed scenarios -> simulated >7-day gap catch-up as `unknown` -> duplicate-slot rejection and same-day duplicate warning with explicit confirm -> simulated midnight with carry-over and undoable confirmation -> offline action shows «ثبت نشد» and retry works -> layout warning -> elder read-only checks (403) and no logout on home -> revoke/regrant/no-manager warning and no-manager logout double confirmation -> appointments -> operator password-reset CLI revokes companion sessions -> elder session persists and slides across refresh. Tested at 360px and desktop; all tests and lint pass; test evidence recorded; user runs the checklist and accepts. |

### Later phases (breakdown refined before each phase starts)

| ID | Phase | Scope summary |
|---|---|---|
| P2-BE-01 | 2 | Companion invitations with elder approval; never companion-initiated addition. |
| P2-BE-02 | 2 | Viewer/manager role permissions and removal; update access tests. |
| P2-BE-03 | 2 | Companion dashboard, history and organization of today's/overdue data. |
| P2-BE-04 | 2 | In-app notifications, appointment notices, Celery/Redis unconfirmed-dose jobs. |
| P2-FE-01 | 2 | Companion dashboard, invitation/approval UI, notifications UI. |
| P3-01 | 3 | PDF reports. |
| P3-02 | 3 | Refill tracking and warnings; define who refills and how often. |
| P3-03 | 3 | Emergency card and deployment. |
| P3-04 | 3 | Profile data export and deletion after activation; define retention/audit rules first. |
| P4-01 | 4 | Capacitor app with reliable local alarms and native audio/session wrappers. |
| P4-02 | 4 | Offline sync and conflict rules for confirmations. |

## 10. Approval

This contract was explicitly approved by the developer on 2026-12-28 after
amendment round 1 (six changes: `409 dose_not_due`, `dose_generated_through`
catch-up with no fake past doses, 365-day sliding stable elder session, elder
read-only with no logout on home, 2-minute confirm undo, companion password
reset by operator CLI) and amendment round 2 (four changes: cross-midnight
carry-over in `GET /elder/today`; duplicate-slot rejection plus same-day
duplicate warning and confirmed-time note; elder screen polling/visibility/
`server_time`/«ثبت نشد» retry behavior; no-manager logout warning + double
confirmation and the no-deletion limitation with `P3-04`). The developer also
approved starting implementation with `P1-BE-01` (backend skeleton). Later
changes follow the rule at the top of this document: propose, get approval,
then update contract, backend, frontend and tests together.

