# Backend task: Del-Ghors API

## Role
Act as a senior backend engineer and mentor. Follow AGENTS.md and read
docs/PRODUCT_BRIEF.md first.

## First step (no code)
1. List ambiguities, contradictions and risks (start with the open questions in
   the brief). Ask me about them.
2. Then write PROJECT_CONTRACT.md: scope per phase, roles and permissions, data
   model with Mermaid ER diagram, every endpoint (method, path, request,
   response, status codes, errors, example), schedule and dose rules, folder
   structure, tasks with acceptance criteria.
3. Stop and wait for my explicit approval. Also create TASK_TRACKER.md.

## Stack
Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2 (async), Alembic, PostgreSQL,
pytest, ruff, Docker Compose. Redis and Celery only from phase 2.

## Architecture
Modular monolith, layered: router -> service -> repository -> database.
Build only the current phase.
Modules: auth, users, care_profiles, medications, pillbox, doses, appointments,
notifications, reports. No microservices, no message broker besides Redis.

## Domain
- User: a login. CareProfile: the elderly person being cared for. One user may
  manage several profiles; a profile may have several companions.
- CompanionLink: invitation, role (viewer or manager), consent, revocation.
- Medication, Schedule (times, weekdays, start, end), PillBox with 2, 4 or 6
  compartments, DoseEvent (scheduled, confirmed, unconfirmed, skipped), Appointment,
  AuditLog.

## Rules
- Store timestamps in UTC; schedules are defined in the profile's time zone
  (default Asia/Tehran). Generating dose events must be idempotent.
- Confirming a dose twice has no extra effect.
- API under /api/v1, one error format, pagination on lists.
- Auth: short-lived access token and rotating refresh token in an httpOnly
  cookie, Argon2 password hashing, rate limit on login, CSRF protection.
- Check permission on every object, not only that the user is logged in.
- No SMS or e-mail in phase 1.

## Phases
1. Auth, care profiles, medications, pill box, today's doses, appointments.
2. Companion invitations, dashboard, in-app notifications, Celery jobs for
   unconfirmed doses.
3. Reports (PDF), refill warnings, emergency card, deployment.
4. Support for the mobile app (offline sync).

## Quality
Tests for every service rule and endpoint, including forbidden access. Indexes
for the main queries, no N+1 queries. OpenAPI docs must match the contract.
CI with GitHub Actions: lint and tests.
