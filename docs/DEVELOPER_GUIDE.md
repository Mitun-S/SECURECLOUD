# SecureCloud: Developer Guide

Technical reference for people working on SecureCloud's code: how it is built, secured, configured, tested and deployed. For an overview of the project, see the [README](../README.md). For a plain-language guide for stakeholders, see [SecureCloud_Project_Overview_Guide.docx](SecureCloud_Project_Overview_Guide.docx).

## Contents
- [Architecture](#architecture)
- [Security model](#security-model)
- [Quick start (local)](#quick-start-local)
- [Deploying to Vercel (free) and CI](#deploying-to-vercel-free-and-ci)
- [Configuration](#configuration)
- [Testing](#testing)
- [Honest capability matrix](#honest-capability-matrix)
- [Project layout](#project-layout)
- [Final things to do](#final-things-to-do)

## Architecture

```
                 Browser  ──  React 19 SPA (Vite 8, Tailwind 4 compiled at build time)
                    │  same-origin REST + session JWT / short-lived signed file links
                    ▼
            FastAPI (single container, serves SPA + /api)
   ┌───────────┬──────────────┬───────────────┬──────────────────┐
   ▼           ▼              ▼               ▼                  ▼
 Auth &     Postgres or    S3 / R2 or      Scanner pipeline    SOC engines
 sessions   SQLite         local disk      magic bytes →       risk, correlation,
 (bcrypt,   (SQLAlchemy)   (presigned      ClamAV (optional) → policies, audit
 TOTP)                     redirects)      heuristics → LightGBM
```

Content is never served straight from the database's file path. Every byte that leaves the API goes through `backend/app/services/content_delivery.py`. That module adds a sandbox CSP to active content (HTML/SVG/XML/JS), sets RFC 5987 filenames, redirects S3 objects through presigned URLs, and returns 404 when bytes are missing instead of making up content.

## Security model

| Control | Implementation |
|---|---|
| **Sessions** | Every access token carries a `sid` bound to a `user_sessions` row. Logout, password reset, role change and SOC "terminate session" revoke it immediately. |
| **Roles** | `USER`, `SECURITY_ANALYST`, `ADMIN`, enforced server-side. The Admin portal can register `ADMIN` accounts (`ALLOW_ADMIN_SELF_REGISTRATION`, optionally gated by `ADMIN_REGISTRATION_CODE`), and every admin sign-up is logged as a HIGH-severity `ADMIN_SELF_REGISTERED` event. Admins can also promote users via `PUT /api/soc/users/{id}/role`. Supabase tokens only gain roles from `app_metadata`, never the user-editable `user_metadata`. |
| **2FA** | One-time codes are stored as keyed hashes, expire after 10 min, and are single-use. The 2FA-pending token cannot call the API. TOTP enrolment via `/api/auth/2fa/totp/*`. |
| **File access** | Owner or admin only. Browser elements use 15-minute signed links (`/api/files/{id}/link`) bound to file + purpose, so the session token never appears in URLs. |
| **Shares** | Passwords are verified server-side. Protected content requires the short-lived token `/verify` issues. Quarantined, confidential or deleted files are never served. |
| **Scanner integrity** | The verified-clean trust registry matches exact SHA-256 only (matching by filename was a scanner bypass). |
| **Vault** | AES-256-GCM per file. Every PIN-checking endpoint shares the lockout. "Saved" PINs are sealed with a server key (protects against DB-only leaks; this is not zero-knowledge). |
| **Abuse limits** | Login lockout (5 failures / 5 min per IP and per account), rate limits on registration, reset and share-password checks, upload size limit. |
| **HTTP hardening** | Strict CSP on the SPA, HSTS in production, `nosniff`, frame and referrer policies, `Permissions-Policy`, request IDs, path-traversal-safe static serving. |

## Quick start (local)

Prerequisites: Python 3.11+ and Node.js 20+.

```bash
pip install -r requirements-dev.txt
npm --prefix frontend ci
npm --prefix frontend run build      # builds the SPA that FastAPI serves
python backend/run.py                # http://127.0.0.1:8000  (auto-reload)
```

For frontend hot-reload, run `npm --prefix frontend run dev` and open http://localhost:5173. Vite proxies `/api` to the backend.

Demo accounts are seeded automatically (configurable, see below). These are the **local** defaults; the live deployment uses its own admin password.

| Portal | Email | Password |
|---|---|---|
| User | `analyst@securecloud.com` | `UserPass123!` |
| Admin SOC | `admin@securecloud.com` | `AdminPass123!` |

## Deploying to Vercel (free) and CI

The live address is at the top of the [README](../README.md). Vercel builds the [`Dockerfile`](../Dockerfile) from `main` and runs it as one container. [`vercel.json`](../vercel.json) picks the container preset and the region, next to the database.

### Delivery pipeline

```
 pull request ──► Backend tests (SQLite + Postgres) ──┐
                  Dependency check                    ├─► Docker image boot + smoke test ──► mergeable
                  Frontend build ─────────────────────┘
 push to main ──► same checks, while Vercel builds and publishes the same commit
                  then wait until /health reports that commit ──► live smoke test
 daily 06:17 UTC ► live smoke test (Live health workflow)
```

- Vercel publishes `main` as soon as its own build succeeds. It does not wait for the GitHub checks, so merge through a pull request when a change is risky.
- [`ci.yml`](../.github/workflows/ci.yml) runs every check. On `main` it then waits for the live `/health` to report the pushed commit and runs [`scripts/smoke_live.py`](../scripts/smoke_live.py): health, the web app, security headers, assets and sign-in boundaries.
- [`live-health.yml`](../.github/workflows/live-health.yml) tests the live site daily. A failure emails the repository owner.
- [`dependabot.yml`](../.github/dependabot.yml) opens weekly update pull requests. They go through the same checks and are not published by Vercel.
- The smoke test needs no password and writes no data.

### One-time setup

1. In Vercel: **Add New → Project**, import this repository, and keep the **Container** preset.
2. Add these environment variables for **Production**:

   | Name | Value |
   |---|---|
   | `PORT` | `8000` (Vercel sends traffic to this port) |
   | `DATABASE_URL` | Supabase → Connect → **Session pooler** address (port 5432) |
   | `JWT_SECRET` | a long random value |
   | `VAULT_SEALING_KEY` | another long random value |
   | `METRICS_TOKEN` | another long random value |
   | `DEMO_ADMIN_PASSWORD` | your own password. The default is public |
   | `DEMO_USER_PASSWORD` | your own password, or leave it out for the public demo login |

   Make a random value with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
3. Deploy, then open `/health` on the new address.
4. In GitHub: **Settings → Secrets and variables → Actions → Variables**, add `LIVE_URL` with the new address. This turns on the live tests.

**Moving an existing copy from another host:** use the same `DATABASE_URL`, `JWT_SECRET` and `VAULT_SEALING_KEY` as before. With a different `VAULT_SEALING_KEY`, saved vault PINs can no longer be read.

### Limits of the free plan

- **Uploads: 4 MB per file.** Vercel refuses any request over 4.5 MB before it reaches the app, so the app lowers its own limit there and says so clearly. Other hosts use `MAX_UPLOAD_SIZE_MB`.
- **Cold start.** The container stops after about 5 minutes without visitors. The next visit starts it again.
- **Monthly allowance.** 4 hours of active processor time and 360 GB-hours of memory. Past that the site pauses. It does not cost money.
- **Nothing is kept on the container's disk.** Records and file contents live in Postgres (`stored_objects` table). Without `DATABASE_URL` the app uses SQLite, which is lost on every restart.
- **Several copies can run at once.** The login limiter and the telemetry counters live in memory, so each copy counts on its own. Each copy keeps at most 4 database connections, because Supabase's free pooler allows 15 in all.
- **Supabase** pauses a free project after 7 days without use. The daily live test keeps it awake. The free database holds 500 MB in all, files included.

The same image also runs on Render, Fly.io, Koyeb, Railway or plain `docker run -p 8000:8000 -e JWT_SECRET=... securecloud`.

## Configuration

All settings come from environment variables. See [`.env.example`](../.env.example) for the full annotated list. The important ones:

| Variable | Default | Purpose |
|---|---|---|
| `ENVIRONMENT` | auto | `production` on Vercel/Render/Fly/Koyeb/Railway, otherwise `development` |
| `JWT_SECRET` | generated into `DATA_DIR/.jwt_secret` | Signs session and link tokens. **Set it in production.** |
| `DATABASE_URL` | SQLite in `DATA_DIR` | Postgres URL for durable state (on Supabase: the Session pooler URL) |
| `STORAGE_BACKEND` | `auto` | Where file bytes live: `s3`, `database` (Postgres table `stored_objects`), or `local`. `auto` = S3 if configured, else database when `DATABASE_URL` is Postgres, else local |
| `S3_ENDPOINT` / `S3_ACCESS_KEY` / `S3_SECRET_KEY` / `S3_BUCKET` | unset | Optional S3-compatible object storage; takes precedence over database storage |
| `SMTP_HOST` … | unset | Email delivery for 2FA and reset codes |
| `DEMO_INLINE_CODES` | `true` without SMTP | Show codes on screen (labelled demo mode) |
| `SEED_DEMO_ACCOUNTS` | `true` | Create the demo admin and user |
| `ALLOW_ADMIN_SELF_REGISTRATION` | `true` | Lets the Admin portal's Register tab create ADMIN accounts; `false` disables it |
| `ADMIN_REGISTRATION_CODE` | unset | When set, admin sign-up requires this code (user sign-up is unaffected) |
| `MAX_UPLOAD_SIZE_MB` | `100` | Per-file upload limit (never above 4 on Vercel) |
| `METRICS_TOKEN` | unset | Bearer token required on `/metrics` when set |

## Testing

```bash
python -m pytest            # 233 tests, about 2 minutes (SQLite)
# The same suite against Postgres + database file storage, like production:
TEST_DATABASE_URL=postgresql://user:pass@localhost:5432/securecloud_test python -m pytest
```

The suite (`tests/`) runs against a throwaway data directory and never touches your `securecloud.db`. It covers:

- **Auth:** registration rules, portal separation, brute-force lockout, session revocation, the 2FA flow and its single-use codes, TOTP enrolment, password reset/change, role management, the Supabase metadata trust boundary
- **Files:** scanning verdicts, signed links, cross-user isolation, quarantine blocking, trust-registry bypass, active-content sandboxing, missing-byte honesty, versions, recycle bin
- **Shares:** server-side passwords, token binding, rate limiting, expiry, revocation, quarantine propagation
- **Vault:** encryption round-trip, sealed saved PINs, lockout on every PIN endpoint
- **Route sweep:** every admin route refuses anonymous callers (401) and users (403); every user route refuses anonymous callers; every admin GET returns without a 5xx; new unauthenticated routes fail the build until whitelisted
- **Platform:** health, headers, SPA fallback, metrics token, env parsing, host detection, the Vercel upload limit

GitHub Actions runs the suite, an undeclared-dependency check, the frontend build, and a Docker boot test with the live smoke script on every PR. See [the delivery pipeline](#delivery-pipeline). To run the live smoke test yourself:

```bash
python scripts/smoke_live.py https://<your-site>
```

## Honest capability matrix

| Capability | Status | Notes |
|---|---|---|
| Static scanning rules | Implemented | The score comes from these rules |
| Trained LightGBM model | Not in use yet | It is in the repository but not part of the score: it marked ordinary files as suspicious |
| ClamAV signatures | Environment dependent | Used when a `clamd` daemon is reachable; otherwise reported as unavailable, never faked |
| S3-compatible storage | Environment dependent | Local disk fallback is for development and demos |
| Email delivery of codes | Environment dependent | SMTP; demo mode shows codes on screen and says so |
| Supabase Auth | Optional | Tokens are accepted alongside native sessions |
| Distributed rate limiting | Future work | In-memory and single-instance today (Redis for horizontal scale) |
| Dynamic sandbox / EDR | Out of scope | SecureCloud does static analysis; it is not an antivirus, sandbox, EDR or SIEM |

## Project layout

```
backend/app/
  api/            REST routers (auth, files, shares, confidential, recycle_bin, soc, ml, reports, telemetry)
  security/       JWT/session handling, IP guard + rate limits, vault cryptography
  services/       storage, content delivery, scanning glue, risk/threat engines, audit, events
  models/ schemas/ config.py database.py main.py
scanner/          ClamAV client, PE analyser, unified scanner
ml/               feature engineering, training, registry, trained models
frontend/         React 19 SPA (Vite 8 + Tailwind 4)
docs/             plain-language project overview guide (.docx)
tests/            pytest regression suite
scripts/          live smoke test, dataset/model generators, SOC guide PDF generators, demo-fixture generator
.github/          CI/CD + daily live-health workflows, Dependabot
vercel.json       Vercel settings       Dockerfile  production image
```

## Final things to do

The app is feature-complete for its demo scope. These are the remaining steps, in priority order, to run it as a durable service.

**Owner actions (dashboard settings, no code changes):**
- [ ] **Set a private `DEMO_ADMIN_PASSWORD`** (and `DEMO_USER_PASSWORD`) in the host's environment settings. The defaults in this guide are public.
- [ ] **Add the `LIVE_URL` GitHub variable** so CI tests the live site after every push.
- [ ] **Enable "Allow auto-merge"** (Settings → General) and a branch protection rule on `main` requiring the CI / CD checks, so Dependabot PRs merge themselves once green.
- [x] **Durable data:** Supabase Postgres (`DATABASE_URL`) holds both records and file bytes.
- [ ] **Real email:** set `SMTP_*` and `DEMO_INLINE_CODES=false`, so 2FA and reset codes are emailed instead of shown on screen.
- [ ] **Purge history:** the old SQLite DB and sample uploads (including `.exe` test files) are untracked but still in git history. Scrub them with `git filter-repo` if the repository should be clean.

**Engineering follow-ups:**
- [x] The regression suite runs against Postgres 17 in CI (`Backend tests on Postgres`) as well as SQLite.
- [ ] Run a ClamAV sidecar (for example `clamav/clamav` in Docker Compose) so signature scanning shows `AVAILABLE`.
- [ ] Move rate limiting and counters to Postgres or Redis, so all running copies share them.
- [ ] Add Alembic migrations in place of `create_all` + the SQLite column patcher.
- [ ] Split `backend/app/api/soc.py` (~2,000 lines) into focused routers, and add frontend unit tests (Vitest) for the auth, upload and share flows.
- [ ] Add a settings page for TOTP enrolment (the `/api/auth/2fa/totp/*` API exists; the UI doesn't yet).
