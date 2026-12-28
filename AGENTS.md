# Del-Ghors (delghors)

Persian web app (دل‌قرص) that helps elderly people and their family companions
manage medicines, pill boxes and doctor appointments. A mobile app comes later.

## Developer
Solo developer. Strong in Python, FastAPI, SQL, Docker and Git; knows HTML/CSS;
new to React, TypeScript and mobile. Talk to me in Persian, briefly; write code,
identifiers, comments and commit messages in English.

## Read first
- docs/PRODUCT_BRIEF.md: what we are building and why.
- PROJECT_CONTRACT.md: single source of truth (once I approve it).
- TASK_TRACKER.md: current status.
- Backend work: read docs/BACKEND_PROMPT.md.
- Frontend work: read docs/FRONTEND_PROMPT.md.

## Layout
    backend/   FastAPI service
    frontend/  React web app
    docs/      brief, prompts, decisions

## Workflow
- No app code until I explicitly approve PROJECT_CONTRACT.md.
- Ask when a requirement is unclear; never invent business rules.
- Plan each task, wait for approval, then implement one small feature.
- After each task, tell me how to run and check it myself.
- One branch per feature (feat/..., fix/...), Conventional Commits.
- Never commit or push without my permission. Never force push.
- Never say something is tested unless you ran the test and saw it pass.
- A task is done only when its acceptance criteria and tests pass.
- Do not change the API contract silently: propose, get approval, then update
  PROJECT_CONTRACT.md, backend and frontend together.
- Keep TASK_TRACKER.md up to date (Pending, In Progress, Review, Completed).

## Product rules
- UI is Persian, RTL, Jalali calendar, large text, large targets, high contrast.
- A dose is shown as "confirmed" or "unconfirmed", never "taken" or "not taken".
- Never give medical advice or suggest doubling a dose.
- Health data: a companion sees it only with the elder's consent, revocable.
- Core features must not depend on foreign online services.
- No secrets in git; keep .env.example up to date.
