# Deploying Rostra on free tiers

| Part | Service | Notes |
|---|---|---|
| Database | **Neon** (free) | Permanent free Postgres. Scales to zero, so the first query after idle is slower. |
| API | **Render** (free web service, Docker) | Sleeps after ~15 min idle; the first request then takes ~50 s. |
| Web | **Vercel** (Hobby) | See the licence warning below. |

## 1. Database (Neon)

1. Create a project in the region closest to your Render region.
2. Copy the connection string (`postgresql://...?sslmode=require`). Paste it as is; the API handles the Neon-specific options.
3. Apply the schema once from your machine:
   ```bash
   cd backend
   DATABASE_URL='<neon url>' uv run alembic upgrade head
   ```
   The Docker image also runs `alembic upgrade head` on every start, so later deploys migrate themselves. If the database is switched off at that moment, the API starts anyway and migrates once it is back.

## 2. API (Render)

New **Web Service**, Docker, root directory `backend`. Environment variables:

| Variable | Value |
|---|---|
| `ENVIRONMENT` | `production` |
| `DATABASE_URL` | the Neon string |
| `JWT_SECRET_KEY` | 32+ random characters (`python -c "import secrets;print(secrets.token_urlsafe(48))"`). The API refuses to start without a strong one. |
| `DATA_ENCRYPTION_KEY` | Optional. Encrypts AI keys, two-step secrets and everyone's bank and tax details in the database. Set it before the first real customer, keep a copy in a safe place, and never change it: bank and tax details would have to be entered again. When empty it follows `JWT_SECRET_KEY`. Changing either one makes the stored secrets unreadable: people set up two-step sign-in again and admins re-enter their AI key. |
| `CORS_ORIGINS` | exactly your web origin, e.g. `https://rostra-web.vercel.app` (no `*`). With a separate console address, both, separated by a comma. |
| `APP_BASE_URL` | the same web origin (used in emails, and for the page where people approve an assistant) |
| `API_PUBLIC_URL` | Only with a custom domain for the API, e.g. `https://api.example.com`. Otherwise Render's own address is used. Assistants connect to it with `/mcp` at the end, so changing it means people connect them again. |
| `SUPER_ADMIN_EMAIL`, `SUPER_ADMIN_PASSWORD` | your platform-owner login. Created once on first start; change the password in the app afterwards, then remove these two variables. |
| `BREVO_API_KEY`, `EMAIL_FROM` | Email through [Brevo](https://www.brevo.com) (free, 300 a day) over HTTPS. Create the key under SMTP & API > API Keys; `EMAIL_FROM` is a sender you verified. **Use this on Render free: it blocks outbound SMTP ports 25, 465 and 587 (and 2525 times out), so SMTP cannot connect there.** |
| `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_HOST`, `SMTP_PORT` | Fallback for hosts that allow SMTP. Ignored when `BREVO_API_KEY` is set. |
| `API_DOCS_ENABLED` | `true` exposes interactive docs at `/docs` in production. Off by default because it publishes every endpoint. |
| `INQUIRY_NOTIFY_TO` | Address that is emailed when someone requests a workspace on the website. |

Health check path: `/health`. It does not touch the database on purpose: Render calls it every few seconds, and a query each time would keep Neon awake and use up its free compute hours before the month ends. To test the database, open `/health/database` by hand (503 if it is unreachable); never point a monitor at it. API docs are disabled in production.

**Keeping it awake:** point a free monitor (UptimeRobot, 5-minute interval) at `/health`. This keeps only the API awake, not the database. The web app also retries once when the API is waking up.

## 3. Web (Vercel)

Import the repo, root directory `frontend`. Environment variables:

| Variable | Value |
|---|---|
| `NEXT_PUBLIC_API_URL` | `https://<your-service>.onrender.com/api/v1` |
| `NEXT_PUBLIC_SITE_URL` | your public web URL |
| `NEXT_PUBLIC_ADMIN_URL` | Optional address of the platform console, see below |

### The platform console on its own address

Without a setting, the console is at `/platform-admin` on the website. To give it its own address:

1. In the Vercel project, **Settings > Domains**, add the address: `rostra-admin.vercel.app` (free, if nobody has it) or later `admin.<your domain>`.
2. Set `NEXT_PUBLIC_ADMIN_URL` to it, with `https://`, and redeploy.
3. On Render, add it to `CORS_ORIGINS` after a comma.

The console then answers only there, customer pages only on the website, and each has its own session.

## Before the first paying customer

- **Vercel Hobby is for non-commercial use.** Charging customers breaks its terms. The web app is fully client-rendered, so it can move to Cloudflare Pages (free, commercial use allowed) or Vercel Pro with no code changes.
- **The landing page film uses bandwidth.** It is static and served from the CDN, so traffic never reaches the API or the database, and repeat visits download nothing. A first visit that watches to the end costs 10 to 15 MB on a desktop and 8 to 10 MB on a phone. Vercel Hobby includes 100 GB a month, roughly 7,000 to 10,000 such visits. For a big launch, serve `public/film` from a host without bandwidth charges (Cloudflare Pages or R2).
- Render free web services and Neon free projects have no SLA. Move up a tier when uptime becomes a contractual promise.
- Get a custom domain, authenticate it in Brevo (SPF and DKIM) so mail stops landing in spam, and run a trademark search for the name.
- Fill in and have a lawyer review the [privacy policy and terms](legal/README.md), then publish them on the website.
- Have an accountant confirm the payroll rules in the README against the customer's own registrations.
- Set the customer's state, working week, leave days and holidays in Settings before their first payroll.
- Neon free keeps only a short point-in-time history. Export `pg_dump` regularly until you are on a paid plan.

## Operating notes

- Turn on two-step sign-in for the platform owner right after the first sign-in (bottom of the console). If the platform owner loses both the phone and the recovery codes, clear it in the database: `UPDATE profiles SET totp_enabled = false, totp_secret = NULL, recovery_codes = NULL WHERE role = 'SUPER_ADMIN'`.
- Create customer workspaces from `/platform-admin` (sign in as the platform owner). Suspending a workspace locks everyone in it out immediately.
- **Staying inside Neon's free hours.** 100 compute hours a month are about 400 hours awake at the smallest size (0.25 CU), and Neon sleeps after 5 idle minutes. Rostra makes no database calls on its own, so only use by people counts. In Neon, set the compute's maximum size to 0.25 CU: a larger size uses the hours faster. Look at the usage page once a week.
- If the hours do run out, the API keeps running and answers `/health`, but sign-in fails until the database is back. It then recovers and migrates by itself. A paid Neon plan brings it back at once.
- Rate limits are per process (in memory). If you run more than one API instance, move them to Redis.
