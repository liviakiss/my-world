# My World — Track & Finish

A personal tracker for books, manga, TV, movies, anime and games: what you want to start, what you are in the middle of, and what you finished. It follows ongoing series and emails you when the next part comes out.

Built as a portfolio project with a focus on **application security** and **product analytics**.

> Status: backend API complete and tested. Frontend (Next.js PWA) in progress.

## Features

- **Shelf**: add works from public catalogues (Open Library, TMDB, IGDB) or create your own; track status, progress, rating, dates and notes
- **Shelves and tags**: your own collections and free-form tags, with filters, title search and sorting
- **Release tracking**: follow ongoing series; a daily job checks for new releases and sends reminder emails (announced, day before, release day)
- **Spin the wheel**: can't decide? Pick something at random from your "want" list
- **Personal stats**: what you finished over time, by media type, and how you rated it
- **Account**: email verification, password reset, email change, sign out everywhere, data export (GDPR), account deletion
- **Admin analytics**: activation funnel, weekly cohort retention, feature adoption, and a security overview (failed logins, lockouts, credential stuffing sources)

## Security highlights

Full threat model and controls: [docs/security.md](docs/security.md)

- Argon2 password hashing, account lockout, per-IP rate limits, timing-equalised responses against account enumeration
- Short-lived JWT access tokens plus rotating refresh tokens in `httpOnly` cookies, with reuse detection that revokes the whole session family
- Object-level authorization on every query (other users' data returns `404`), strict input schemas (`extra="forbid"`) against mass assignment
- External APIs treated as untrusted input: fixed hosts only (no SSRF), size and time limits, HTML stripped, URLs rebuilt server-side, query-language injection blocked
- Security event log with HMAC-hashed IPs, 90-day retention, admin endpoints hidden from non-admins
- Security headers, strict CORS allowlist, no API docs and no server banner in production, a production config guard that refuses unsafe settings
- CI: tests, gitleaks, Bandit, pip-audit and Dependabot; deploys only after every check passes

## Analytics

Product events are recorded in an `events` table with no personal content (no titles or notes). Dashboards are plain SQL:
CTEs, `generate_series` gap filling, cohort retention, funnels and `FILTER` aggregates. Demo data can be generated with `python -m app.cli.seed_demo`.

## Tech stack

| Layer | Tools |
| --- | --- |
| API | Python 3.14, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic |
| Database | PostgreSQL (Neon) |
| Auth | pwdlib (Argon2), PyJWT |
| Email | Resend |
| Tests | pytest against a real Postgres, external APIs mocked |
| CI/CD | GitHub Actions, Render ([docs/deploy.md](docs/deploy.md)) |
| Frontend | Next.js (planned) |

## Run locally

Requirements: Python 3.14 and a Postgres database (for example a free Neon project with a separate `test` branch).

```powershell
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
copy .env.example .env        # then fill in your own values
alembic upgrade head
uvicorn app.main:app --reload
```

API docs: http://localhost:8000/docs

## Tests

```powershell
cd backend
python -m pytest
```

Tests need `TEST_DATABASE_URL` in `.env` and refuse to run against the development database.

## Project structure

```
backend/
  app/
    auth/        tokens, cookies, password hashing, current user
    catalogue/   Open Library, TMDB and IGDB adapters
    jobs/        daily release check, reminders, cleanup
    models/      SQLAlchemy tables
    routers/     API endpoints
    schemas/     request and response models
    security/    rate limits, headers, client IP
    services/    business logic and analytics queries
  alembic/       database migrations
  tests/
docs/            security and deployment notes
```
