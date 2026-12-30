# TASK_TRACKER.md — Del-Ghors

Current phase: **Phase 1 — frontend foundation in review**. Contract and
tracker were explicitly approved by the developer on 2026-12-28; implementation
started with `P1-BE-01` on its feature branch. Tasks without approval remain
Pending.

Status values: `Pending`, `In Progress`, `Review`, `Completed`.
Rules: one branch per task (`feat/...`, `fix/...`), Conventional Commits, never
commit/push without permission, never force push. A task is `Completed` only
when its acceptance criteria pass and the developer has run/checked it.

## Status board

| ID | Task | Phase | Status | Depends on |
|---|---|---|---|---|
| P0-01 | Docs, contract and tracker approval | 0 | Completed | — |
| P1-BE-01 | Backend skeleton and quality gates | 1 | Completed | P0-01 |
| P1-BE-02 | Database and Alembic foundation | 1 | Completed | P1-BE-01 |
| P1-BE-03 | Companion auth, sessions and password reset CLI | 1 | Review | P1-BE-02 |
| P1-BE-04 | Profiles, draft setup, expiry and settings | 1 | Review | P1-BE-03 |
| P1-BE-05 | Elder codes, consent and session replacement | 1 | Review | P1-BE-04 |
| P1-BE-06 | Consent revoke, re-grant and warnings | 1 | Review | P1-BE-05 |
| P1-BE-07 | Medicines and schedules | 1 | Review | P1-BE-04 |
| P1-BE-08 | Pill box, layout and warning | 1 | Review | P1-BE-04, P1-BE-07 |
| P1-BE-09 | Dose generation, catch-up, state resolution and actions | 1 | Review | P1-BE-07, P1-BE-08 |
| P1-BE-10 | Appointments | 1 | Review | P1-BE-04 |
| P1-BE-11 | Elder today and lazy maintenance | 1 | Review | P1-BE-09, P1-BE-10 |
| P1-BE-12 | Permissions, audit and API review | 1 | Review | P1-BE-03..P1-BE-11 |
| P1-FE-01 | Frontend foundation and design system | 1 | Review | P0-01 |
| P1-FE-02 | Public pages and companion auth | 1 | Pending | P1-FE-01, P1-BE-03 |
| P1-FE-03 | Companion profiles and draft setup | 1 | Pending | P1-FE-02, P1-BE-04, P1-BE-07, P1-BE-08, P1-BE-10 |
| P1-FE-04 | Sign-in code, elder entry and consent | 1 | Pending | P1-FE-02, P1-BE-05 |
| P1-FE-05 | Elder home, audio and dose actions | 1 | Pending | P1-FE-04, P1-BE-09, P1-BE-11 |
| P1-FE-06 | Warnings, companions, read-only views and settings | 1 | Pending | P1-FE-05, P1-BE-06, P1-BE-08 |
| P1-FE-07 | Accessibility, 360px and integration | 1 | Pending | P1-FE-02..P1-FE-06 |
| P1-QA-01 | Phase 1 end-to-end smoke and review | 1 | Pending | P1-BE-12, P1-FE-07 |
| P2-BE-01 | Companion invitations with elder approval | 2 | Pending | Phase 1 accepted |
| P2-BE-02 | Viewer/manager role permissions and removal | 2 | Pending | P2-BE-01 |
| P2-BE-03 | Companion dashboard and history | 2 | Pending | P2-BE-01 |
| P2-BE-04 | Notifications, Celery/Redis jobs | 2 | Pending | P2-BE-01, P2-BE-03 |
| P2-FE-01 | Companion dashboard, invitations, notifications UI | 2 | Pending | P2-BE-01..P2-BE-04 |
| P3-01 | PDF reports | 3 | Pending | Phase 2 accepted |
| P3-02 | Refill tracking and warnings | 3 | Pending | Phase 2 accepted |
| P3-03 | Emergency card and deployment | 3 | Pending | Phase 2 accepted |
| P3-04 | Profile data export and deletion after activation | 3 | Pending | Phase 2 accepted, retention rules approved |
| P4-01 | Capacitor app with reliable local alarms | 4 | Pending | Phase 3 accepted |
| P4-02 | Offline sync and conflict rules | 4 | Pending | P4-01 |

## Phase 0 — contract gate

### P0-01 — Docs, contract and tracker approval (Completed)

Acceptance criteria:
- [x] `PROJECT_CONTRACT.md` covers decisions, phase scope, roles/permissions,
      data model with Mermaid ER, every phase 1 endpoint, schedule/dose rules,
      folder structure and tasks with acceptance criteria.
- [x] `TASK_TRACKER.md` lists phases and statuses.
- [x] `docs/PRODUCT_BRIEF.md`, `docs/BACKEND_PROMPT.md` and
      `docs/FRONTEND_PROMPT.md` reflect the new decisions and phase split.
- [x] Amendment round 1 applied to contract, tracker and docs: confirm before
      `scheduled_at` -> `409 dose_not_due`; stored `dose_generated_through`
      watermark with catch-up as `unknown` and no fake past events; 365-day
      sliding elder session with stable refresh credential and no rotation;
      elder read-only in phase 1 and no logout on home; confirm undo within
      2 minutes with audit; companion password reset by server CLI and
      documented limitation.
- [x] Amendment round 2 applied to contract, tracker and docs:
      cross-midnight carry-over in `GET /elder/today`; duplicate-slot
      rejection (`409 duplicate_schedule`) plus same-day duplicate warning
      (`409 duplicate_today_warning`, explicit `confirm_duplicate_today`) and
      `confirmed_times_today` note; elder screen polling, visible-only
      `present`, `server_time` alignment and «ثبت نشد» + «تلاش دوباره»
      offline behavior; no-manager logout warning/double confirmation and
      no deletion after activation documented as a phase 1 limitation with
      `P3-04`.
- [x] Developer explicitly approves the contract (2026-12-28).
- [x] Developer approves starting the first implementation task (`P1-BE-01`,
      2026-12-28).

## Phase 1 — backend

### P1-BE-01 — Backend skeleton and quality gates (Completed)

Branch: `feat/p1-be-01-backend-skeleton` (commits `05caec0`, `8c9d611`).
Developer approved moving on to `P1-BE-02`; backend tests/lint/compose verified
locally. CI workflow is present but GitHub CI has not run yet.

- [x] FastAPI app starts with `/health` and `/api/v1` router skeleton.
- [x] Pydantic settings from env; `.env.example` lists names only; no secrets.
- [x] Unified error envelope; request validation errors mapped to it.
- [x] Docker Compose starts API + PostgreSQL; healthcheck works (verified
      locally with `docker compose up -d --wait`; API and db both healthy).
- [x] pytest and ruff pass locally (16 tests); `ruff check` and
      `ruff format --check` pass.
- [ ] CI workflow `.github/workflows/ci.yml` added; not yet run on GitHub.
- [x] No phase 2/3 modules or unused services scaffolded.

### P1-BE-02 — Database and Alembic foundation (Completed)

Branch: `feat/p1-be-02-database-alembic` (commit `1d6bac6`).

- [x] Alembic migration creates phase 1 tables from contract section 5,
      including `care_profiles.dose_generated_through` and
      `dose_events.pre_confirm_status`.
- [x] UUID PKs, UTC timestamps, check constraints (including
      `dose_generated_through` null iff pending, `pre_confirm_status`,
      `confirmation_timing` and `confirmed_at` iff confirmed,
      `snoozed_until` iff snoozed) and partial unique indexes (compartment,
      non-cancelled dose) exist and are tested.
- [x] Async SQLAlchemy session/dependency works; test database strategy works.
- [x] `upgrade head` and `downgrade base` verified on an empty database.
- [x] No app behavior yet beyond health and migrations.

Local verification: 28 pytest tests pass; `ruff check` and `ruff format
--check` pass; `alembic upgrade head`, `downgrade base`, `upgrade head` and
`alembic check` pass on PostgreSQL 16 via Compose (db host port 5433 to avoid
clashing with a local PostgreSQL service). Docker image rebuilt and health
check passed.

### P1-BE-03 — Companion auth, sessions and password reset CLI (Review)

Branch: `feat/p1-be-03-companion-auth` (commit `a2973e1`).

- [x] Register, login, refresh, logout, me match contract A1, A2, A4–A6 for
      companion accounts.
- [x] Argon2id hashing; username normalized and unique; password rules enforced.
- [x] 15-minute access token bound to a server-side session checked per request.
- [x] Companion refresh rotates `dg_refresh` (`HttpOnly`, `Secure` outside
      local, `Max-Age=2592000`) and `dg_csrf`; CSRF double-submit on
      refresh/logout; reuse of a rotated-out token revokes the session; 30-day
      expiry.
- [x] Login/register rate limits return `429` with `Retry-After`.
- [x] Audit rows for registration and failed/successful security events as
      defined.
- [x] Admin CLI `python -m app.cli reset-companion-password --username <user>`
      in `backend/app/cli.py`: prompts twice with echo off, enforces 8..128
      characters, never accepts the password in argv/env, exits non-zero
      without changes for unknown user or weak/mismatched password; on success
      updates the Argon2id hash, revokes all companion sessions of that user
      (`admin_password_reset`), writes `companion.password_reset` (actor
      `system`, target user id, `meta={"via": "admin_cli"}`, no username,
      password or token), rolls back if audit fails, and prints no secrets.
- [x] No public password-reset endpoint, reset link or reset token exists.
- [x] Tests cover every success, error and revoked-session path, including CLI
      service success, unknown user, weak password, mismatch and rollback.

Local verification: 71 pytest tests pass (including auth API integration,
security/rate-limit unit tests, and CLI/service rollback tests); `ruff check`
and `ruff format --check` pass; Docker API image rebuilt, `/health` returned
`ok`, the five auth paths appear in `/openapi.json`, and
`docker compose exec -T api python -m app.cli --help` works.

### P1-BE-04 — Profiles, draft setup, expiry and settings (Review)

Branch: `feat/p1-be-04-profiles-draft-setup` (commit `06817da`).

- [x] `POST/GET/PATCH` care profiles and `GET /care-profiles` match C4–C7.
- [x] Active elder `PATCH /care-profiles/{id}` returns `403 forbidden`;
      read via C6 works.
- [x] Creation makes: pending profile, one box (2/4/6, default 4), creator
      `setup` manager link, 7-day `setup_expires_at`.
- [x] Expiry purges all draft data and invalidates codes/sessions; audit keeps
      UUID only; covered by fixed-clock and race tests.
- [x] Draft creator can edit draft; no dose events exist before activation.
- [x] Settings validation, catch-up through `now` before any timing change and
      future-only recalculation rules from contract 4.7 tested.
- [x] Time zone change that would add a new future occurrence today for a
      medicine already confirmed today returns `409 duplicate_today_warning`
      with medication names and `confirmed_times` and leaves profile,
      watermark and events unchanged; with `confirm_duplicate_today=true` it
      applies and audits `meta.duplicate_today_acknowledged=true`.
- [x] Companion profile reads (`GET /care-profiles`, `GET /care-profiles/{id}`)
      run catch-up/generation (4.7).
- [x] Inaccessible/revoked profiles return `404`; companion cannot manage
      another user's draft.
- [x] Audit rows for draft creation and settings changes.

Local verification: 90 pytest tests pass (16 new C4–C7 integration tests plus
time-zone/DST unit tests; all 71 prior tests still pass); `ruff check .` and
`ruff format --check .` pass. Docker API image rebuilt with `tzdata`; container
`/health` returned `ok`, `/openapi.json` lists both care-profile paths, and
`ZoneInfo("Asia/Tehran")` works inside the image.

### P1-BE-05 — Elder codes, consent and session replacement (Review)

Branch: `feat/p1-be-05-elder-codes-consent` (commit `cdc2b80`).

- [x] `POST /care-profiles/{id}/elder-login-codes` (C3) returns code once,
      stored hashed; TTL 5 minutes, single use, max 5 attempts, previous unused
      code invalidated, rate limit, never logged; link/QR challenge id is
      unguessable.
- [x] `POST /auth/elder/redeem` (A3) handles pending and active profiles;
      all invalid cases return one generic `401`; tests for expiry, wrong code,
      attempts, consumed/invalidated/expired draft.
- [x] Accept: creator link active, profile active, `dose_generated_through =
      now`, events generated strictly after now, session becomes full; audit
      rows exist.
- [x] Reject: draft hard-deleted, session revoked, cookies cleared; audit keeps
      only UUID/action.
- [x] Elder session: `expires_at = now + 365 days` at redeem; sliding extension
      on every successful authenticated request and refresh; `last_used_at`
      updated; access token 15 minutes; session expires only after 365 days of
      inactivity; expired session returns `401 session_revoked`.
- [x] Elder refresh sets `dg_refresh` (`Max-Age=31536000`) and `dg_csrf` with
      the same values (no rotation); returns a new access token; after a
      simulated lost refresh response (first response discarded) retrying with
      the same cookie succeeds and never revokes the session; logout, session
      replacement and 365-day expiry still make refresh fail.
- [x] Pending consent session uses the same elder session mechanics.
- [x] Redeeming on an active profile revokes every previous elder session and
      audits replacement; concurrent redeem test.
- [x] Pending session can only access consent/me/refresh/logout; other
      profile-scoped endpoints return `409 profile_not_active`, companion-only
      endpoints return `403 forbidden`.
- [x] A5 no-manager guard: active elder logout when `no_manager_warning` is
      true returns `409 logout_confirmation_required` and keeps session and
      cookies unless `{ "confirm_no_manager": true }` is sent, then returns
      `204`; with an active manager and for companion/pending sessions logout
      works without the flag.

Local verification: 110 pytest tests pass (15 initial P1-BE-05 integration
tests plus 3 added for pending-session draft expiry, backwards-clock sliding
protection and OpenAPI paths, plus 2 security unit tests; all 90 prior tests
still pass). `ruff check .` and `ruff format --check .` pass. New integration
coverage includes code storage/audit/leading zeros, attempt and rate limits,
generic redeem errors, 365-day sliding sessions, stable refresh retry, session
replacement, pending-session scope, consent accept/reject (including strict
`> now` generation), the no-manager logout guard and a concurrent redeem race.
No new migration was needed; elder challenge/session tables and indexes already
existed. Docker image rebuilt; `docker compose run --rm --no-deps api` imported
the app and confirmed the new OpenAPI paths (full container HTTP smoke was not
run because local port 8000 is occupied by another process). Accepted phase 1
limitation documented in README: no recovery codes/passkeys; without an active
companion, logout needs explicit confirmation and re-entry requires a new
companion-generated code.

### P1-BE-06 — Consent revoke, re-grant and warnings (Review)

Branch: `feat/p1-be-06-consent-revoke-regrant` (commit `a06b99d`).

- [x] `GET /companions`, `revoke`, `grant` match C8–C10 and are elder-only.
- [x] Revoke blocks companion next request, invalidates unused challenges,
      keeps elder data/session, and is idempotent.
- [x] `has_active_manager` / `no_manager_warning` correct for pending, active
      with manager, active without manager; it drives the A5 no-manager
      logout guard.
- [x] Grant works only for a revoked existing link; never creates new links;
      companion cannot call revoke/grant.
- [x] Tests prove revoked companion cannot read or mutate anything and gets 404
      on profile endpoints.

Local verification: 117 pytest tests pass (7 new P1-BE-06 integration tests;
all 110 prior tests still pass). `ruff check .` and `ruff format --check .`
pass. New integration coverage includes C8 response/ordering/pagination/access
errors, C9 revocation (companion blocked with 404 on profile endpoints, unused
challenge invalidated, data and elder session kept, audit, idempotent repeat
with original `consent_revoked_at` and no duplicate audit), C10 re-grant (same
link, `consent_granted_at=now`, `consent_revoked_at=null`, audit, idempotent
active call, `409 link_not_revoked` for setup, companion blocked from invoking),
pending-session scope (`409 profile_not_active`), no-manager warning driving
the A5 logout guard until re-grant, and OpenAPI paths. No new migration or
config was needed; repository additions for companion links were added to the
existing `care_profiles` module. Docker API image rebuilt;
`docker compose run --rm --no-deps api` confirmed the C8–C10 OpenAPI paths and
methods (full container HTTP smoke was not run because local port 8000 is
occupied by another process).

### P1-BE-07 — Medicines and schedules

- [x] M1–M5 and S1–S4 match contract, including pagination and sorting.
- [x] Active elder gets `403 forbidden` on M2, M4, M5, S2, S3, S4; M1/M3 and
      S1 reads work for an active elder.
- [x] Archive medicine: catch-up runs first through `now` under the old state
      (missed occurrences become `unknown` and stay), then releases compartment,
      cancels schedules and future untouched events (`scheduled_at > now`),
      keeps past/due/catch-up events, blocks edits, is idempotent.
- [x] Schedule validation: dose amount, times, weekdays, dates; different dose
      amounts use separate schedules.
- [x] Duplicate reminder slots: two non-cancelled schedules of one medicine
      with a shared weekday, shared time and a common local date in both date
      ranges return `409 duplicate_schedule` with
      `conflicting_schedule_ids` (create and edit, draft and active); allowed
      when date ranges do not produce a common weekday date, when weekday/time
      differ, when cancelled, or for another medicine; concurrent create
      serialized on medicine lock.
- [x] Same-day duplicate warning on S2/S3: if creating/editing would generate
      a new future occurrence today for a medicine with a confirmed dose
      scheduled today, returns `409 duplicate_today_warning` with medication
      id/name and `confirmed_times` (no change, catch-up rolled back); with
      `confirm_duplicate_today=true` applies and audits
      `meta.duplicate_today_acknowledged=true`; no warning when no new
      occurrence today or medicine not confirmed today.
- [x] Create schedule: catch-up through `now` first, then only occurrences with
      `scheduled_at > now` are generated; a new schedule whose times already
      passed today creates no event for those times (test).
- [x] Edit/delete schedule: catch-up under the old definition through `now`
      first (missed old occurrences become `unknown`), then cancel only future
      untouched events and regenerate `(now, horizon_end]` from the new
      definition; new times at or before now create no event (test);
      due/past/confirmed/catch-up events unchanged.
- [x] Generates `scheduled` events only for active profiles and only strictly
      after now; horizon through local today + 7 days; a draft generates
      nothing.
- [x] Fixed-clock tests for weekday/date boundaries, time zones and the
      no-past-events rule for new/changed schedules.
- [x] Audit rows for medicine/schedule create, update, archive/cancel.

Local verification: 129 pytest tests pass (12 new P1-BE-07 integration tests,
including concurrent schedule creation and fixed-clock catch-up/warning cases).
`ruff check .` and `ruff format --check .` pass. Docker PostgreSQL 16 was
healthy during testing. Pytest reports one existing Starlette/httpx
deprecation warning.

### P1-BE-08 — Pill box, layout and warning

- [x] B1–B4 match contract; one box per profile; size limited to 2/4/6.
- [x] Active elder gets `403 forbidden` on B2 and B3; elder may call B4.
- [x] One medicine per compartment and one compartment per medicine enforced
      by service and DB partial unique index; concurrent layout tests.
- [x] `PUT layout` replaces the whole map atomically; omitted active medicines
      become outside the box; archived cannot be assigned.
- [x] Shrink conflict returns `409 box_shrink_conflict` with medication ids;
      no partial change.
- [x] Active layout change sets warning and clears prior acknowledgment; draft
      changes and initial activation do not set warning.
- [x] Medicine archive with a compartment raises warning; outside-box archive
      does not.
- [x] Acknowledge allowed to elder or active manager, clears warning, records
      actor/time, idempotent; audit entries.
- [x] Outside-box medicines have no highlight and no capacity limit.

Local verification: 137 pytest tests pass (8 new P1-BE-08 integration tests,
including concurrent full-layout replacements). `ruff check .` and
`ruff format --check .` pass. Docker PostgreSQL 16 was healthy during testing.
Pytest reports one existing Starlette/httpx deprecation warning.

### P1-BE-09 — Dose generation, catch-up, state resolution and actions

- [x] `care_profiles.dose_generated_through`: null while pending, equals
      `activated_at` at activation, advanced to `now` by every generation or
      catch-up run, never moves backwards.
- [x] Catch-up materializes every missed occurrence in
      `(dose_generated_through, now]` as `unknown` with null
      `first_presented_at` and `snooze_count=0`; test a gap longer than 7 days so
      the horizon was exhausted; occurrences already materialized in the
      horizon are not downgraded; catch-up `unknown` events within an open
      window are confirmable and record `on_time` before deadline.
- [x] Timing mutations (consent accept, medicine archive, schedule
      create/edit/delete, time zone, window/snooze) run catch-up under the old
      definitions through `now` first, then apply the change; changed
      definitions never create events at or before `now` (tests: schedule whose
      time already passed today; time zone change after a gap).
- [x] Generation idempotent (`(schedule_id, scheduled_at)` non-cancelled unique)
      under repeated and concurrent calls; profile row lock serializes
      watermark; concurrent generation vs timing mutation test.
- [x] Window/snooze snapshots, timezone rebuild, schedule/medicine rebuild rules
      from 4.6–4.8 tested.
- [x] Overdue resolution: presented -> `unconfirmed`; not presented -> `unknown`;
      exact boundary `now == deadline_at` is late, not on time.
- [x] Late cutoff is end of profile-local date of deadline; 23:30 example and
      00:10 example tested; cutoff inclusive.
- [x] Present gates and `first_presented_at` idempotency tested.
- [x] Snooze once, 15 default, custom, too-late, already-used, during-snooze,
      confirm while snoozed; snoozed reminder becomes due at `snoozed_until`.
- [x] Confirm: `now < scheduled_at` -> `409 dose_not_due` (tests at
      `scheduled_at - 1s` and `now == scheduled_at` allowed); before deadline ->
      `on_time`; after deadline to late cutoff -> `late` for
      unconfirmed/unknown; repeated confirm idempotent (even after cutoff; does
      not reset `confirmed_at` or the undo window); after cutoff ->
      `late_window_closed`; cancelled -> `dose_cancelled`.
- [x] Undo confirm (D5): within 2 minutes restores each previous status
      (`scheduled` before deadline, `unconfirmed`, `unknown`); clears
      `confirmation_timing`, `confirmed_at` and `pre_confirm_status`; keeps
      `first_presented_at`, `snooze_count` and `snoozed_until`; undo after the
      deadline resolves a restored `scheduled` event to `unconfirmed` when
      presented else `unknown`; boundary `now == confirmed_at + 120s` allowed,
      `+121s` -> `409 undo_window_closed`; not confirmed/cancelled/already
      undone -> `409 dose_not_confirmed`; confirm after undo starts a new
      window; concurrent undo test; `dose.confirm_undone` audit carries
      original timing and restored status, no health details.
- [x] `can_confirm`, `can_confirm_late`, `can_snooze`, `can_undo_confirm` and
      `undo_until` match server rules.
- [x] `confirmed_times_today` on every Dose response: ascending `confirmed_at`
      values of non-cancelled confirmed doses of the same medicine scheduled on
      profile-local today; includes the dose itself when confirmed; excludes
      other medicines and other scheduled days; empty array otherwise.
- [x] Only elder session can present/snooze/confirm/undo; companion gets 403
      and cannot touch another profile (404).
- [x] No `skipped` in any response; audit rows for snooze, confirm (timing) and
      undo, no health details.

Local verification: 157 pytest tests pass (20 new P1-BE-09 integration cases,
including long-gap catch-up, concurrent generation/mutation, and fixed-clock
action boundaries). `ruff check .` and `ruff format --check .` pass. Docker
PostgreSQL 16 was healthy during testing. Pytest reports one existing
Starlette/httpx deprecation warning.

### P1-BE-10 — Appointments

- [x] AP1–AP4 work with pagination, UTC validation, from/to filters and sort.
- [x] Setup creator/active manager can create, edit and delete; active elder
      can read AP1 only and gets `403 forbidden` on AP2/AP3/AP4.
- [x] Audit on create/update/delete; 204 on delete; no reminders sent.

Local verification: 162 pytest tests pass (5 new P1-BE-10 integration tests).
`ruff check .` and `ruff format --check .` pass. Docker PostgreSQL 16 was
healthy during testing. Pytest reports one existing Starlette/httpx
deprecation warning.

### P1-BE-11 — Elder today and lazy maintenance

- [x] D1 runs catch-up/generation and overdue resolution first, then returns
      `server_time`, local date/time, box, warnings, today's doses (including
      catch-up `unknown`), overdue late-confirmable list, next future
      appointment.
- [x] Cross-midnight carry-over: `doses` also includes earlier-local-date
      events still `scheduled` with `now < deadline_at` (including snoozed) and
      `confirmed` with `now <= confirmed_at + 2 minutes`, ordered by
      `scheduled_at` then `id`, with original date/time and
      `confirmed_times_today`; fixed-clock tests across 23:59 -> 00:00 (e.g.
      23:30 dose window 60 stays at 00:05; 23:59 confirm undoable at 00:00:30
      and gone at 00:02; expired carry-over moves to `overdue` within
      `late_until_at`; confirmed never in `overdue`).
- [x] Overdue includes only earlier dates with unconfirmed/unknown before
      `late_until_at`; today's late-confirmable events stay in `doses` only.
- [x] Cancelled events never returned; confirmed events not in overdue; a
      carry-over scheduled event past deadline is resolved to
      unconfirmed/unknown before classification.
- [x] Lazy expiry purge and overdue resolution run before reads/actions where
      contract requires; tests cover expired draft, expired challenge, cutoff.
- [x] D5 undo-confirm is wired through the dose actions and covered.
- [x] No N+1 queries in today/profile list endpoints; indexes used.

Local verification: 167 pytest tests pass, including 5 new D1 integration
tests; `ruff check .` and `ruff format --check .` pass. The D1 query-count
test confirms the SQL SELECT count remains constant when the response grows
from 1 to 20 doses. Existing draft-expiry and expired-challenge coverage
remains green. Pytest reports the existing Starlette/httpx deprecation warning;
GitHub CI has not run.

### P1-BE-12 — Permissions, audit and API review

- [x] Every endpoint tested against the full permission matrix (guest,
      companion setup/active/revoked, elder pending/active, other user).
- [x] Elder active gets `403 forbidden` on every companion edit endpoint
      (C7, B2, B3, M2, M4, M5, S2, S3, S4, AP2, AP3, AP4) and reads work.
- [x] Companion cannot present/snooze/confirm/undo, revoke/grant, or read
      companions; 404 vs 403 behavior matches contract; no existence leaks.
- [x] OpenAPI schema matches contract paths, fields, statuses and errors,
      including `duplicate_schedule`, `duplicate_today_warning`,
      `logout_confirmation_required` and `confirmed_times_today`.
- [x] All list endpoints paginated; consistent error envelope.
- [x] No data export/deletion endpoint or CLI exists in phase 1 (P3-04).
- [x] Audit log includes all contract actions (including
      `dose.confirm_undone` and `companion.password_reset`), with
      `duplicate_today_acknowledged` metadata where applicable, without secrets
      or health data.
- [x] Ruff and full backend pytest pass; reviewer walkthrough is ready.
- [ ] GitHub CI pass (not run locally; no push made).

Local verification: 171 backend pytest tests pass; `ruff check backend/app`,
`ruff format --check backend/app`, and `git diff --check` pass. The full suite
reports the existing Starlette/httpx deprecation warning. The profile-list
statement-count test covers active profiles with schedules and remains constant
from one to three profiles. GitHub CI has not run.

## Phase 1 — frontend

### P1-FE-01 — Frontend foundation and design system

- [x] Vite, React, TS strict, Tailwind, Router, TanStack Query, RHF + Zod,
      Vitest, Testing Library; CI runs lint/typecheck/tests.
- [x] Local Vazirmatn, RTL, calm blue/high-contrast tokens, 18px+ base,
      48px targets; layout and form primitives.
- [x] API client with generated types, in-memory access token, refresh/CSRF,
      error envelope display; refresh retries safely (elder refresh cookie is
      stable); route guards for companion, elder pending/active, and elder
      read-only vs companion editor routes.
- [x] No external CDN, TTS, QR or font requests.

Local verification: `npm ci`, `npm run lint`, `npm test` (8 tests),
`npm run typecheck`, and `npm run build` pass. OpenAPI types regenerated
successfully from the local API. The page rendered in the browser with Persian
RTL document settings and locally bundled Vazirmatn. GitHub Actions has not
run for this branch.

### P1-FE-02 — Public pages and companion auth

- [ ] Landing, about, privacy in plain Persian.
- [ ] Signup/login forms with contract validation and Persian errors for
      duplicate username, wrong credentials, rate limit.
- [ ] No self-service password reset link, form or route; the login page shows
      that a forgotten password is reset by the server operator.
- [ ] Logout clears in-memory health data and calls API.
- [ ] Session refresh on reload; expired/revoked session redirects cleanly.
- [ ] Component tests for forms and errors.

### P1-FE-03 — Companion profiles and draft setup

- [ ] Companion-only editors (no elder editing routes).
- [ ] Profile list shows draft countdown/expiry, active and omitted-revoked
      states; create draft works.
- [ ] Settings editor: elder name, timezone, window 15..240, snooze 5..60
      (< window).
- [ ] Medicine list/create/edit/archive; schedule editor with weekdays/times,
      dates, dose amount, validation and conflict errors.
- [ ] Schedule/timezone save showing `409 duplicate_today_warning` keeps the
      form unsaved, shows a factual warning dialog with medicine name(s) and
      local confirmation time(s), and only a second explicit confirmation
      re-submits with `confirm_duplicate_today=true`; copy gives no medical
      advice; `409 duplicate_schedule` shows a plain Persian slot-conflict
      message.
- [ ] Pill box editor: size 2/4/6, assign/move/swap/remove via mouse and
      keyboard, outside-box list, shrink conflict display, layout warning state.
- [ ] Appointment CRUD with Jalali date/time display and UTC API payload.
- [ ] After activation, same pages work for active manager; revoked companion
      sees access-ended state and no data.
- [ ] Tests for validation, conflicts, keyboard layout editing.

### P1-FE-04 — Sign-in code, elder entry and consent

- [ ] Companion code page: huge 6-digit code, local QR, profile link, 5-minute
      countdown, warnings about single use, expiry, device replacement and
      handing only to elder; regenerate invalidates old view.
- [ ] Elder entry page: opens from `?c=challenge_id`; six numeric boxes; handles
      invalid/expired code and rate limit; code never in URL/log/analytics.
- [ ] Consent: names companion, lists permissions, accept/reject buttons, no
      preselect, no timeout; reject copy says draft is deleted at once and
      returns to a clean state.
- [ ] Accept leads to elder home; reject clears session data.
- [ ] Tests cover accept, reject, invalid code, reload during consent.

### P1-FE-05 — Elder home, audio and dose actions

- [ ] Calm one-screen layout: box with highlighted compartment, medicine name
      large, dose amount, big Listen, big Confirm, Later only when
      `can_snooze`; outside-box medicine uses outside clip and no highlight.
- [ ] Present called only while the page is visible (`document.visibilityState`
      visible) and a due reminder card has rendered; never for upcoming or
      overdue cards, hidden tabs or background polls.
- [ ] Snooze shows snoozed state until `snoozed_until`; no second Later; confirm
      still available while snoozed if allowed by API.
- [ ] No logout button on the elder home screen; confirm is never offered
      before `scheduled_at`; catch-up `unknown` card before the deadline shows
      «نامعلوم» with «تأیید» and does not claim the deadline passed.
- [ ] After confirm, an undo control «برگرداندن تأیید» appears while
      `can_undo_confirm` is true with the time left until `undo_until`; tapping
      it calls D5, restores the previous card/status from the response, and the
      control disappears at `undo_until`; errors (`undo_window_closed`,
      `dose_not_confirmed`) are handled in plain Persian.
- [ ] Due time plays sequential clips for multiple due doses, highlighting each
      matching compartment; audio module preloads bundled clips, and any play
      failure falls back to visual with a working Listen button. No TTS.
- [ ] Autoplay blocked: screen shows reminder, Listen button plays current clip;
      no promise of background alerts. Web-limitation notice present in plain
      Persian.
- [ ] After deadline: no "take it now" copy; late card confirms via
      `can_confirm_late`; status labels exact for confirmed, confirmed late,
      unconfirmed, unknown, waiting.
- [ ] Today list and overdue late-confirmable items; next appointment; empty
      and error states.
- [ ] Polling every 30 seconds while visible and immediate refresh when the
      page becomes visible again (visibilitychange/pageshow/focus); no polling
      while hidden; all countdowns, due checks and hiding at `undo_until` use
      `server_time` offset, so device clock skew/change has no effect.
- [ ] Cross-midnight carry-over cards appear in the today list after midnight
      for earlier-date `scheduled` doses still in window and `confirmed` doses
      still undoable, keep original date/time displayed, and support the same
      actions; cards with non-empty `confirmed_times_today` show factually that
      the medicine was already confirmed today at the given profile-local
      time(s), with no medical advice.
- [ ] Offline/network failure: actions show no optimistic success; on failure
      the previous status stays visible with exact «ثبت نشد» and a «تلاش
      دوباره» button; retry re-sends and reloads today to show server truth;
      success appears only after a 2xx response or refreshed today.
- [ ] Fake-clock and component tests for due, snooze, deadline, late cutoff,
      unknown vs unconfirmed display, confirm undo, `undo_until` expiry,
      midnight carry-over, hidden-tab no-present, device clock skew, poll
      refresh and offline retry with «ثبت نشد»/«تلاش دوباره».

### P1-FE-06 — Warnings, companions, read-only views and settings

- [ ] Rearrange warning visible on elder home while `layout_ack_required`;
      tapping «جعبه را چیدم» calls acknowledge and clears it; persists reload.
- [ ] No-manager warning visible while `no_manager_warning`; explains no one
      manages medicines; reload-safe.
- [ ] Elder read-only pages for medicines, schedules, pill box, appointments
      and profile settings: display data and use only GET endpoints; no edit,
      archive, create or delete controls and no links to companion editors.
- [ ] Logout button exists only in the secondary elder settings screen (with a
      confirmation step), never on the home screen.
- [ ] When `no_manager_warning` is true, the elder logout flow shows a clear
      Persian warning (no active companion; after logout no one can create a
      new entry code; data is kept) and requires a second explicit
      confirmation before calling A5 with `confirm_no_manager=true`; cancel
      keeps the session; `409 logout_confirmation_required` is handled.
- [ ] Companion list for elder with status; revoke and re-grant with clear
      confirmation dialogs; no UI to add a companion in phase 1.
- [ ] Companion profile settings forms use contract fields and errors; the
      elder settings page is read-only plus logout.
- [ ] Tests for both warnings, ack, revoke, re-grant, no-manager transition,
      read-only elder pages, logout placement and no-manager logout warning
      with double confirmation and cancel path.

### P1-FE-07 — Accessibility, 360px and integration

- [ ] All phase 1 pages usable at 360px and desktop; no horizontal scroll.
- [ ] Elder text >= 18px, targets >= 48px, WCAG AA contrast, no color-only
      meaning, RTL logical CSS, focus visible, keyboard usable, screen-reader
      labels for box, audio, status and undo control.
- [ ] Every page has loading, empty, error, success states in plain Persian;
      the elder offline state «ثبت نشد» + «تلاش دوباره» is keyboard and screen
      reader accessible and announced.
- [ ] Frontend tests and typecheck pass; manual test steps and fake-clock/
      audio limitation notes documented for the developer.
- [ ] No health data in localStorage; cache cleared on logout/401.

## Phase 1 — QA / handoff

### P1-QA-01 — End-to-end smoke and review

- [ ] Fresh Docker Compose test: companion signup -> draft -> meds/schedules/
      box/appointments -> code -> elder consent -> today's dose -> audio via
      Listen -> confirm -> undo confirm -> confirm again -> later -> late
      confirm -> outside-box medicine -> layout warning/ack -> revoke/regrant ->
      no-manager warning -> no-manager logout warning/cancel/confirm ->
      appointments.
- [ ] API checks in the smoke: confirm before `scheduled_at` returns
      `409 dose_not_due`; overlapping schedule slot returns
      `409 duplicate_schedule`; new occurrence today after confirmed dose
      returns `409 duplicate_today_warning` and saves only with
      `confirm_duplicate_today=true`; elder active gets `403` on every
      companion edit endpoint; companion cannot present/confirm/snooze/undo;
      elder home has no logout button; operator password-reset CLI revokes
      companion sessions; no data deletion endpoint exists.
- [ ] Fixed-clock/manual scenarios: reminder presented and no answer becomes
      unconfirmed; reminder never presented becomes unknown; >7-day gap
      catch-up creates missed occurrences as `unknown`; new/edited schedule
      creates no past events; after cutoff no confirm; undo after 2 minutes
      rejected; snooze too late impossible; elder session survives a dropped
      refresh response and slides with use; cross-midnight carry-over and
      undoable confirmation remain in today; elder screen polls visible-only,
      ignores device clock skew, and offline failure shows «ثبت نشد» with a
      working «تلاش دوباره» and no premature success.
- [ ] 360px and desktop walkthrough; accessibility spot checks pass.
- [ ] All backend/frontend tests, ruff and typecheck pass; evidence recorded.
- [ ] Developer runs the checklist and accepts phase 1; tracker updated.

## Phase 2 — companions (not started; refine contract before coding)

- [ ] **P2-BE-01:** Invite additional companion; elder approves/denies on own
      device; companion cannot invite. Tests for denial/expiry/approval.
- [ ] **P2-BE-02:** Roles viewer/manager, change/remove with elder approval,
      permission matrix update; revoke semantics preserved.
- [ ] **P2-BE-03:** Companion dashboard and history with pagination/indexes;
      consent enforced for every read.
- [ ] **P2-BE-04:** In-app notifications and appointment notices; Celery +
      Redis jobs for unconfirmed doses (never unknown-as-ignored); idempotent.
- [ ] **P2-FE-01:** Companion dashboard, invitation/approval UI, notification
      center; elder approval screens; accessibility and tests.

## Phase 3 — reports, refill, deployment (not started)

- [ ] **P3-01:** PDF reports per approved contract; date/time zone rules.
- [ ] **P3-02:** Refill tracking/warnings after deciding who refills, how
      often, and warning thresholds; no inventory assumptions before that.
- [ ] **P3-03:** Emergency card and deployment; backups and secrets process.
- [ ] **P3-04:** Profile data export and deletion after activation; define
      retention, legal and audit rules before coding; phase 1/2 keep all active
      profile data.

## Phase 4 — mobile (not started)

- [ ] **P4-01:** Capacitor shell, reliable local alarms, native audio/session
      wrappers; alarms work without the web page open; exact alarm permissions
      disclosed.
- [ ] **P4-02:** Offline sync/conflict rules for confirmations and snoozes,
      idempotency and clock/zone handling; contract addendum approved first.
