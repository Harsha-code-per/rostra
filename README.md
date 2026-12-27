<p align="center">
  <img src="docs/logo.svg" alt="Rostra" width="84" />
</p>

<h1 align="center">Rostra</h1>

<p align="center">
  <strong>Attendance, leave and payroll for Indian teams, in one workspace.</strong><br/>
  A multi-tenant HR platform: every company gets its own sealed workspace, and HR stops chasing spreadsheets.
</p>

<p align="center">
  <a href="https://github.com/Harsha-code-per/rostra/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/Harsha-code-per/rostra/actions/workflows/ci.yml/badge.svg" /></a>
  <img alt="Backend tests" src="https://img.shields.io/badge/backend%20tests-162%20passing-3b3bf2" />
  <img alt="E2E tests" src="https://img.shields.io/badge/e2e%20%2B%20axe-50%20passing-3b3bf2" />
  <img alt="Accessibility" src="https://img.shields.io/badge/WCAG-2.2%20AA%20checked-10113a" />
  <img alt="License" src="https://img.shields.io/badge/license-proprietary-ff6b3d" />
</p>

---

## Why Rostra

Every HR team has the same Monday: a sheet for attendance, a chat thread for leave, a calculator for payroll. The three never agree, and the month-end close is a scramble.

Rostra puts all three on one record. A check-in, an approved leave day and a payslip all come from the same data, so there is nothing to reconcile.

- **Built for Indian payroll first.** Provident fund with its dated ceiling, ESI, and professional tax by state, worked out from the days actually worked.
- **It shows its working.** Every payslip line says why it is that amount, and every person can see who opened or changed their record.
- **Multi-tenant from day one.** Companies are isolated workspaces with their own admins, HR staff and employees. A platform console provisions and suspends them.
- **AI on the customer's terms.** An optional assistant runs on the company's own AI key, from any provider. Claude and coding agents can connect over MCP. Both see only what the person asking may see.
- **Honest about what it does.** Rostra calculates payroll and exports it. It does not move money.

## What it does

| For | Capabilities |
|---|---|
| **Employees** | One-tap check-in and out with a live timer, attendance history and monthly summary, leave balances and requests, payslips by month with a reason for every line and PDF download, profile, and a list of who opened or changed their record |
| **HR and admins** | Company attendance board for any date with manual corrections for missed check-ins, leave approvals (a request can be decided exactly once), employee directory, onboarding with one-time passwords, import of up to 500 people from a spreadsheet, leave balances with carry-over and corrections, salaries with a start month, payroll checks and month close, register with CSV export, company settings and holidays, change log, analytics |
| **Platform owner** | Create customer workspaces, change their name, plan and employee limit, suspend or reactivate a workspace (everyone in it is locked out immediately), triage website inquiries, see what platform staff changed. Can run on its own address |

## AI, optional and off by default

**Assistant in the app.** An admin enters a key under Settings. Claude is called through Anthropic's library; OpenAI, Gemini, Groq, OpenRouter, Mistral, DeepSeek, xAI and any other OpenAI-compatible address through the chat-completions format. The key is tested before it is saved, stored encrypted and never sent to another address. Changes are only prepared: the person confirms them. Conversations are not stored.

**Claude and coding agents (MCP).** When an admin allows it, people connect their own assistant to `<API address>/mcp`:

```bash
claude mcp add --transport http rostra https://<API address>/mcp
```

Sign-in uses OAuth with PKCE and a consent page that shows where access goes. Connections are read-only unless the person allows changes, tokens last an hour and are stored as hashes, and access ends at once when the person disconnects, changes their password, leaves, or the admin switches it off.

Both use the tools in [`hr_tools.py`](backend/app/services/hr_tools.py), which call the same functions as the screens. Looking at a colleague's payslip is logged with the name of the assistant.

## Architecture

```mermaid
flowchart LR
    U[Browser] -->|HTTPS| W[Next.js 16 web app]
    W -->|REST, JWT| A[FastAPI API]
    A -->|async SQLAlchemy| D[(PostgreSQL)]
    A -.->|optional| E[Brevo SMTP]
    P[Platform owner] --> W
```

| Layer | Choice | Notes |
|---|---|---|
| Web | Next.js 16 (App Router), React 19, Tailwind 4, WebGL film | One typed API client; recharts and jsPDF are lazy-loaded |
| API | FastAPI, async SQLAlchemy 2, Pydantic 2 | Routers under `/api/v1`, services hold business logic |
| Database | PostgreSQL 16+ (Neon in production), Alembic | Migrations are idempotent and verified on a real Postgres in CI |
| Auth | JWT (HS256), bcrypt | Sessions are invalidated on password change |
| Tooling | uv, pnpm, ruff, ESLint, Playwright, axe-core | |

## Security and tenancy

- **Tenant isolation.** Every query is scoped by the caller's company. Isolation is covered by tests that provision two companies and try to cross the boundary.
- **Roles.** `SUPER_ADMIN`, `ADMIN`, `HR`, `EMPLOYEE`. Role creation is a whitelist: nobody can create or promote themselves into `SUPER_ADMIN` through the API.
- **Private details stay private.** Colleagues see a directory entry only. Pay, phone, home address and emergency contact are returned to the person, HR and admins.
- **Leavers are locked out.** Marking someone as terminated ends their open session and blocks sign-in. HR can do this for employees, admins for HR and employees.
- **Workspace kill switch.** Suspending a company rejects its existing tokens and new sign-ins.
- **Passwords.** Hashed with bcrypt off the event loop. Reset links use hashed, single-use, expiring tokens. A one-time password opens nothing but the change-password form and expires after 7 days.
- **Change log.** Changes to people, pay, leave, attendance and settings are saved in the same transaction as the change itself. Opening private details is logged once a day per viewer. There is no API to edit or delete an entry.
- **Closed months.** Closing payroll stores the payslips. Attendance, leave and pay for that month are then refused until an admin reopens it.
- **Bank and tax details.** PAN, UAN and bank account are stored encrypted and shown masked. Only HR can change them, and the person is always told.
- **Two-step sign-in.** Any account can add an authenticator app (TOTP) with eight one-use recovery codes, and a company can require it from everyone. Each code works once; the key is stored encrypted. HR resets it for an employee who lost their phone, an admin for HR, platform staff for an admin, and each reset is in the change log.
- **Abuse protection.** Sign-in, forgot-password, reset and the public inquiry form are rate limited by address. Ten wrong passwords or codes lock one account's sign-in for 15 minutes, from any address, and an unknown email behaves the same way.
- **Safe production defaults.** In production the API refuses to start with a weak `JWT_SECRET_KEY` or a wildcard CORS origin, seeds no demo data, and serves no API docs.
- **Validated input.** Emails, enums, wage ranges, password length and leave length are validated server-side. The client never decides leave duration.

Found a vulnerability? Please report it privately through [GitHub security advisories](https://github.com/Harsha-code-per/rostra/security/advisories/new) rather than a public issue.

The public [`/trust`](frontend/app/trust/page.tsx) page makes these promises to customers. Change the page whenever the behaviour changes.

## Quality

| Check | Result |
|---|---|
| Backend | 162 pytest tests (security regressions, AI assistant and connected apps, tenant isolation, payroll rules, month close, leave, change log, migrations), run in CI on a Postgres database built by the migrations, ruff clean |
| Frontend | ESLint, TypeScript strict and production build all clean |
| End-to-end | 50 Playwright tests against the real API on desktop and mobile: onboarding, forced password reset, check-in, leave approval and cancellation, closing a payroll month, suspension lockout, role guards |
| Accessibility | axe-core (WCAG 2.2 A and AA) runs on every public and signed-in page and fails the build on any violation |
| CI | GitHub Actions runs all of the above, and applies migrations to a Postgres service container |

## Run it locally

Requirements: Python 3.14 with [uv](https://docs.astral.sh/uv/), Node 22 with [pnpm](https://pnpm.io/).

```bash
git clone https://github.com/Harsha-code-per/rostra.git && cd rostra

# API  -> http://localhost:8000  (interactive docs at /docs in development)
cd backend
cp .env.example .env
uv sync
uv run uvicorn app.main:app --reload

# Web  -> http://localhost:3000
cd ../frontend
cp .env.example .env.local
pnpm install
pnpm dev
```

In development the API creates tables and seeds a demo company on startup:

| Role | Email | Password |
|---|---|---|
| Company admin | `admin@demo.example.com` | `password123` |
| HR | `sarah.hr@demo.example.com` | `password123` |
| Employee | `alex.rivera@demo.example.com` | `password123` |
| Platform owner (`/platform-admin/login`) | `owner@demo.example.com` | `RostraPlatform#2026` |

These exist only when `ENVIRONMENT` is not `production`.

### Tests

```bash
cd backend  && uv run ruff check . && uv run pytest -q
cd frontend && pnpm lint && pnpm typecheck && pnpm build
cd frontend && pnpm exec playwright install chromium && pnpm test:e2e   # boots API and web itself
```

## Configuration

Backend variables (see [`backend/.env.example`](backend/.env.example)):

| Variable | Purpose |
|---|---|
| `ENVIRONMENT` | `production` enables the safety checks above |
| `DATABASE_URL` | Postgres URL (Neon and Render style URLs work as pasted), or SQLite for quick tests |
| `JWT_SECRET_KEY` | 32+ random characters; required in production |
| `CORS_ORIGINS`, `APP_BASE_URL` | The web app origin |
| `API_PUBLIC_URL` | The API's own public address, for connected assistants. On Render it is found automatically |
| `SUPER_ADMIN_EMAIL`, `SUPER_ADMIN_PASSWORD` | Creates the first platform owner once, if none exists |
| `SMTP_USER`, `SMTP_PASSWORD`, `EMAIL_FROM` | Optional email delivery over SMTP (Brevo relay by default) for password resets, invitations and new-request alerts |
| `INQUIRY_NOTIFY_TO` | Who is emailed when a workspace is requested |

Frontend: `NEXT_PUBLIC_API_URL` (including `/api/v1`) and `NEXT_PUBLIC_SITE_URL`.

## API at a glance

All routes live under `/api/v1`. Every route except sign-in, password reset and the public inquiry form requires a bearer token.

| Area | Routes |
|---|---|
| Auth | `POST /auth/login`, `/auth/change-password`, `/auth/forgot-password`, `/auth/reset-password`, `/auth/register`, `GET /auth/me` |
| Employees | `GET /employees`, `POST /employees/import`, `GET/PUT /employees/{id}`, `GET /employees/me`, `GET/PUT /employees/{id}/pay-details` |
| Attendance | `POST /attendance/check-in`, `/attendance/check-out`, `GET /attendance/me`, `GET /attendance?date=`, `PUT /attendance/override` |
| Leave | `POST /leaves`, `GET /leaves`, `GET /leaves/me`, `GET/POST /leaves/balances/{employee}`, `PATCH /leaves/{id}/approve`, `/reject`, `/cancel` |
| Payroll | `GET /payroll/me`, `GET /payroll/{id}?month=&year=`, `PUT /payroll/{id}/salary`, `GET /payroll/register?year=&month=`, `POST /payroll/runs`, `DELETE /payroll/runs/{year}/{month}`, `GET /payroll/runs/{year}/{month}/bank-file`, `GET/POST /payroll/one-offs`, `DELETE /payroll/one-offs/{id}` |
| Company | `GET/PUT /company/settings`, `GET /company/export`, `GET/POST /company/holidays`, `DELETE /company/holidays/{day}`, `GET /activity`, `GET /activity/me` |
| Analytics | `GET /analytics/dashboard` |
| Platform | `GET/POST /super-admin/companies`, `PATCH /super-admin/companies/{id}`, `PATCH .../{id}/status`, `DELETE /super-admin/companies/{id}`, `DELETE .../{id}/admin-two-step`, `GET /super-admin/activity`, `GET /super-admin/inquiries` |
| Public | `POST /inquiries`, `GET /health`, `/health/database` |

## Payroll rules

The rules live in [`statutory.py`](backend/app/core/statutory.py) (rates, ceilings and slabs) and [`payroll_service.py`](backend/app/services/payroll_service.py). They were checked against published guidance in December 2026. **Have an accountant confirm them before the first real payroll.**

| Item | Rule |
|---|---|
| Paid days | Calendar days. Weekly offs, holidays and approved paid leave are paid; a working day with no attendance or leave is not. A month with only unpaid days pays nothing, weekends included |
| Earnings | Basic 50% of the wage, HRA 50% of basic, bonus and LTA 8.33% of basic each, standard allowance up to ₹4,167, the rest as fixed allowance. They always add up to the wage |
| Provident fund | 12% of pay without HRA, up to ₹25,000 (₹15,000 before 17 September 2026). The company pays the same plus 1% for insurance and admin |
| ESI | 0.75% and 3.25% of pay without HRA, for people at or below ₹21,000, kept until the April to September or October to March period ends |
| Professional tax | By the state a person works in, normally the company's: AP, AS, GJ, KA, KL, MH, MP, TN, TS and WB. Other states that charge it are flagged and nothing is deducted |
| Income tax | New regime, rates of 2026-27: 0 to 30% in slabs, ₹75,000 standard deduction, no tax up to ₹12 lakh, marginal relief, surcharge and 4% cess. The tax for April to March is spread over the months without an issued payslip. HR can set its own amount, for the old regime or income from an earlier employer |
| One-off amounts | A payment counts for income tax and professional tax, not for provident fund or ESI. A deduction comes off after tax |
| Half-day leave | Each half counts on its own: half a day of leave, and half a day worked or unpaid |

## Deployment

Rostra runs on free tiers today: Vercel for the web app, Render for the API and Neon for Postgres. [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) has the step-by-step setup, the environment variables, and the limits of each free tier you should know before taking customers.

## Roadmap

Status of the product, not a promise of dates.

**Shipped**
- Multi-tenant workspaces, four roles, platform console
- Attendance, leave, payroll with Indian statutory components, payslip PDFs, CSV export
- Spreadsheet import, full data export, half days and carry-over, income tax, one-off amounts, bank payment file
- Security hardening, rate limiting, forgot and reset password
- Accessible, responsive web app with end-to-end and accessibility tests in CI

**Next**
- Billing and plans (the data model already carries a plan and an employee limit)
- Authenticated sending domain (SPF and DKIM), so mail stops landing in spam
- Form 16, the old tax regime, and professional tax for the remaining states
- Shift schedules and approval chains
- Move the web app to a host that permits commercial use on its free tier, and a custom domain

## Repository layout

```
backend/
  app/api         HTTP routes             app/services   business logic
  app/models      SQLAlchemy models       app/core       auth, permissions, rate limits
  alembic         migrations (see alembic heads)  tests          pytest suite
frontend/
  app             pages (App Router)      lib/api.ts     the only module that calls the API
  components      UI and landing film     e2e            Playwright + axe tests
docs/             deployment guide
.github/          CI workflow
```

## Authors

Rostra is designed and built by **Harshavardhan K** and **Cholan Kinnera**.

## License

Proprietary. Copyright (c) 2026 Harshavardhan K and Cholan Kinnera. All rights reserved. See [LICENSE](LICENSE). The source is visible for evaluation; it may not be copied, redistributed or hosted for third parties without written permission.
