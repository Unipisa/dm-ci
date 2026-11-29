# dm-ci

A FastAPI service that updates configured Docker Compose projects on demand, with a
React dashboard for operators. API and dashboard requests share one FIFO queue and
one worker.

![Dashboard with example projects](docs/dashboard.png)

Preview uses example data. [Mobile preview](docs/dashboard-mobile.png).

## Production setup

1. Configure API keys and project directories in the `[folders]` section of
   `config.ini`. Each directory must contain a regular `docker-compose.yml` file.
   Relative paths are resolved relative to `app.py`. Configuration is read at startup;
   restart the updater after editing it. Multiple keys for the same resolved directory
   appear under a single project in the dashboard.
2. Copy `.env.example` to `.env` alongside `docker-compose.yml`. Set the username,
   password, a random session secret of at least 32 characters, and the public origin:

   ```dotenv
   DM_CI_UI_USERNAME=operator
   DM_CI_UI_PASSWORD=<strong-password>
   DM_CI_SESSION_SECRET=<random-secret>
   DM_CI_PUBLIC_URL=https://ci.example.org
   DM_CI_COOKIE_SECURE=true
   ```

   Generate a session secret with:

   ```sh
   python -c 'import secrets; print(secrets.token_urlsafe(48))'
   ```

   Compose explicitly passes these values from `.env` into the container. The backend
   reads process environment variables; it does not load `.env` itself. Keep `.env`
   private and out of source control.
3. Run the image behind your HTTPS reverse proxy and open `/`:

   ```sh
   docker compose up -d
   ```

   The supplied Compose file pulls `ghcr.io/unipisa/dm-ci`. To build a checkout locally,
   run `docker build -t ghcr.io/unipisa/dm-ci .` before starting Compose.

`DM_CI_PUBLIC_URL` must be the exact externally accessible origin (scheme, host,
optional port; no path or trailing slash is required). It is used for origin checks
and copied curl commands. When omitted, the request origin is used; explicitly set
it behind a reverse proxy. The dashboard currently runs at the origin root.

The dashboard remains unavailable if its username/password are missing or its session
secret is shorter than 32 characters. The existing key-authenticated update endpoint
continues to work. Secure cookies are the default. Set `DM_CI_COOKIE_SECURE=false`
**only for local development over HTTP**.

### Dashboard

- **Containers:** configured Compose projects, update state and latest request; search
  by name or directory. Open a project for its configured services and image references.
  Service configuration is read with `docker compose config --format json` and cached
  for up to 60 seconds. Environment values and Compose secrets are never returned.
- **Activity:** newest requests first, project/outcome filters, pagination, and job
  details with timestamps, duration, errors and completed image pulls. The main views
  refresh every five seconds; an open project refreshes every ten seconds.
- **API access:** keys remain masked until explicitly revealed. Reveal/copy keys and
  shell-escaped curl commands in project details. Secrets stay in component memory,
  are removed when hidden/closed or signed out, and are never saved to browser storage.
- **Update now:** confirm the production project before queuing an update. Buttons
  are disabled for invalid projects and projects already running/queued. This UI guard
  prevents accidental duplicate clicks; API requests retain their existing independent
  queuing behaviour.

A completed pull may confirm an already-present image. A succeeded update means the
Compose commands finished successfully; it does not indicate container/application
health or prove that an image changed. Services shown are configured services, not a
live Docker health inventory. History starts with this version and does not import
old logs.

### Authentication and history

There is one operator account configured through the environment. Sessions use random,
opaque HttpOnly cookies with SameSite=Strict, an eight-hour absolute lifetime and
server-side revocation on logout. Sessions are held in memory, so a restart also signs
operators out. The session secret keys the stored token digests; changing credentials
or the secret requires restarting the service and invalidates existing sessions.

Authenticated mutations, including key access, require `X-CSRF-Token` and reject
cross-origin requests. Login accepts JSON and checks Origin when supplied. Failed
logins are limited to ten per client IP in five minutes, with an additional global
limit of 100 login attempts per five minutes. Proxy deployments must pass the correct
external origin and configure trusted proxy addresses appropriately. The application
never enables cross-origin API access.

Job metadata is stored in SQLite, by default at `/app/data/history.sqlite3` in Docker
(`data/history.sqlite3` next to `app.py` locally). Override with `DM_CI_HISTORY_PATH`.
The supplied named `history` volume preserves it across container replacement; include
that volume in backups. Keep the database on local storage with SQLite file locking.
Terminal records older than 30 days are pruned. Raw Compose output and API keys are
not stored in the database. Safe error summaries appear in the UI; detailed failures
remain in updater logs. New jobs are rejected if their initial history record cannot
be saved; metadata write failures for already accepted jobs are logged and do not stop
the worker.

The queue itself remains in memory. On startup, unfinished historical records become
**Interrupted** without being replayed. On graceful shutdown, pending jobs become
**Discarded**, while the active job is allowed to finish. Forced termination or
self-updates can interrupt the active job.

## Request an update

Prefer a header so API keys do not appear in URLs:

```sh
curl --fail-with-body -X POST 'http://localhost:8000/update' \
  -H 'X-API-Key: example_key'
```

Existing clients remain compatible:

```sh
curl -X POST 'http://localhost:8000/update?api_key=example_key'
```

A valid request returns **202 Accepted** immediately:

```json
{
  "status": "queued",
  "job_id": "c44c5fb1-0fb1-4ad7-9937-26d891641420",
  "project_dir": "/root/docker/example_service"
}
```

Acceptance does not indicate successful deployment. Use the dashboard or its
session-authenticated job API to follow completion. Project keys authorize update
requests only, not reading dashboard data.

Invalid keys return 401, missing or invalid project configuration returns 500, and a
full queue, unavailable history storage, or shutdown returns 503. Missing keys return 422. Sending different keys
in the header and query parameter returns 400.

### Dashboard API

All responses containing dashboard data use `Cache-Control: no-store`. Project IDs
are stable opaque identifiers derived from resolved directory paths, not API keys.
No route accepts an arbitrary directory to execute.

| Method | Endpoint | Authorization and result |
| --- | --- | --- |
| POST | `/api/login` | JSON `{ "username": "…", "password": "…" }`; sets session cookie and returns username/CSRF token |
| GET | `/api/session` | Session; returns username and CSRF token |
| POST | `/api/logout` | Session + CSRF; revokes cookie, 204 |
| GET | `/api/projects` | Session; projects and queue/failure overview, without keys |
| GET | `/api/projects/{id}` | Session; project plus configured service/image names |
| POST | `/api/projects/{id}/credentials` | Session + CSRF; API keys and curl commands |
| POST | `/api/projects/{id}/updates` | Session + CSRF; queues an update, 202 |
| GET | `/api/jobs` | Session; optional `project_id`, `status`, `limit` (1–100) and `offset`; returns items and `has_more` |
| GET | `/api/jobs/{id}` | Session; one job's status and metadata |

For mutations after login, send `X-CSRF-Token` with the returned token and retain the
session cookie. Job statuses are `queued`, `running`, `succeeded`, `failed`,
`discarded` and `interrupted`.

## Execution and shutdown

- One in-process FIFO queue holds at most 100 pending jobs plus the active job.
  Duplicate API requests are queued independently.
- A single worker runs `docker compose --progress json pull` followed by
  `docker compose up -d` for each project. No two update jobs execute concurrently;
  Compose's internal parallelism is unchanged. Dashboard configuration inspection
  does not run pull/up commands.
- The installed Compose CLI must support `--progress json` and `config --format json`.
  Completed image pulls are read from JSON progress output, not terminal text.
- Each update command has a 600-second timeout. Failed pulls skip the up command.
  Failures are logged and the next job proceeds; there are no automatic retries.
- Run **one Uvicorn worker and one updater instance per Docker host**. Independent
  processes/replicas have independent queues and sessions; do not share the history
  database between active replicas.
- The supplied Compose configuration allows 21 minutes for graceful shutdown,
  covering both command timeouts plus a margin.
- Uvicorn access logging is disabled to avoid logging legacy query-string keys.
  Configure proxy access logs accordingly. The container has access to the Docker
  socket and configured project directories, so dashboard credentials grant
  production deployment access.

## Development

The React/TypeScript client lives in `frontend/`, with separate components for login,
navigation, overview, projects, activity, details, credentials and update confirmation.
Vite builds static assets, served by FastAPI in production. Docker uses a separate
Node build stage; no Node runtime is required in the final image. Backend concerns
are separated into `auth.py`, `dashboard.py`, `history.py`, and the existing updater
in `app.py`.

Use Python 3.12 and Node 22.12+ (or 20.19+):

```sh
python -m pip install -r requirements.txt httpx
npm ci --prefix frontend
npm run build --prefix frontend
```

Set the UI variables in the shell, with `DM_CI_PUBLIC_URL=http://localhost:8000` and
`DM_CI_COOKIE_SECURE=false`, then run `python app.py`. For frontend hot reload, use
`DM_CI_PUBLIC_URL=http://localhost:5173` on the backend and run
`npm run dev --prefix frontend`; Vite proxies `/api` to `localhost:8000`.

## Tests

```sh
npm ci --prefix frontend
npm run format:check --prefix frontend
npm test --prefix frontend
npm run build --prefix frontend
python -m unittest discover -s tests -v
cd frontend
npx playwright install chromium
npm run test:e2e
```

Backend tests mock Docker. Browser tests start `tests/serve_dashboard.py`, an isolated
fixture server with example projects and mocked Compose operations, and exercise the
built React app on desktop and mobile. Neither test suite needs a Docker daemon or
production credentials. Pull requests run these checks in GitHub Actions.

To use an existing compatible Chromium installation, set
`PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` when running the browser tests.
