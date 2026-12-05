# Docker development and production

Requires Docker Engine/Desktop with Docker Compose **2.32+** (development uses
Compose Watch with initial synchronization). Run the commands below from the
repository root. Both modes use the shared `compose.yaml` plus one mode file.

After configuration, use either the root `Makefile` or `justfile`:

| Action | Make | Just |
| --- | --- | --- |
| Start development with hot reload | `make dev` | `just dev` |
| Start production in the background | `make prod` | `just prod` |
| Stop development, retain databases | `make down-dev` | `just down-dev` |
| Stop production, retain databases | `make down-prod` | `just down-prod` |

Both runners use `.env` and build images before starting. Install either
Make or Just to use its shortcuts; the direct Compose commands below also work.
Python, Node.js, PostgreSQL, and FFmpeg are supplied by the images and do not
need to be installed on the host for this workflow.

## Configure

```bash
make setup
# Or: just setup
```

Fill every blank in `.env` that applies to your deployment. All secrets,
database passwords, bucket name, and OAuth settings are required. Use separate
random secrets, and URL-safe database passwords (hex works). The runtime token
must differ from `INTERNAL_API_SECRET`. The UI currently requires both OAuth
providers' settings even when signing in with email/password.

For an existing root `.env`, add the Docker database passwords and UI settings
listed at the end of `.env.example`. Compose sets container database and service
URLs automatically, so local URLs in root `.env` can stay as they are. Development
overrides the maintenance worker's SMTP settings to use Mailpit.

Setup creates the file with owner-only permissions and preserves an existing
file. Both modes read the repository-root `.env`; startup shortcuts report a
setup instruction if it is missing. No environment file is created in `docker/`.

Place Google application-default credentials at `docker/credentials/adc.json`.
This ignored directory is mounted read-only into Python containers. The file must
be readable by UID 10001. Credentials need the bucket permissions/scopes described
in the root README, including GCS file registration for video creation. On a
managed host, provision this file through your deployment's credential mechanism.
Set `GOOGLE_API_KEY` for Gemini generation. Credentials and local `.env` files are
excluded from image builds. Compose reads root `.env` and passes the configured
variables to each service; the file is not mounted or copied into containers.
`ui/.env.local` is not loaded by Docker: put its OAuth settings and
`NEXTAUTH_SECRET` in root `.env` as well.

## Development with hot reload

```bash
docker compose --env-file .env -p omni-dev \
  -f docker/compose.yaml -f docker/compose.dev.yaml up --build --watch
```

- UI: http://localhost:3000 — Next.js development server with Fast Refresh.
- API docs: http://localhost:8000/docs.
- Captured mail: http://localhost:8025 — Mailpit; no external delivery.

These URLs use the default ports. Override `UI_PORT`, `API_PORT`, or
`MAILPIT_PORT` in root `.env` if needed. When changing the UI port, also update
`APP_ORIGIN` and the registered OAuth callback URLs. Both modes default to UI
port 3000; stop the other stack first or assign different UI ports.

Python source edits sync and restart the API, runtime, and both workers. UI
source edits sync to Next.js. Python/JavaScript manifest or lockfile changes
rebuild the affected images. No host virtualenv, node_modules, or Next.js cache
is mounted. Save changes with `--watch` running; plain `up` does not enable sync.
Worker/runtime restarts can interrupt active generation; avoid editing them
during paid runs. Persisted attempts retain the application's recovery behavior.
Environment changes require rerunning `up`; schema changes require an explicit
schema upgrade procedure. Compose Watch does not upgrade database tables.

## Production

Use deployment-specific values in `.env`: set `APP_ORIGIN` to the public
HTTPS origin, configure real SMTP delivery with TLS, and supply production OAuth
callback URLs and credentials. Mailpit is development-only.

```bash
docker compose --env-file .env -p omni-prod \
  -f docker/compose.yaml -f docker/compose.prod.yaml up --build -d
```

The UI uses `next build --webpack` and `next start`; Python runs without reload.
Only `127.0.0.1:3000` is published. Configure your host HTTPS reverse proxy to
forward to it. API, runtime and databases remain unpublished on the Compose
network. If using a containerized ingress, attach it to the Compose network and
forward to `ui:3000`. Enable `TRUST_INGRESS_CLIENT_IP` only when ingress overwrites
that header. No HTTPS proxy, certificate provisioning, or backups are bundled.

## Configuration and credential changes

After editing root `.env`, rerun `make dev` or `make prod` (or the equivalent
direct `up` command) to recreate services whose configuration changed.
`docker compose restart` alone does not load changed environment variables.

If GCS reports `Image storage is not configured.`, check that
`docker/credentials/adc.json` exists and is readable by container UID 10001.
Host ADC login does not automatically update this separate file. After refreshing
host credentials, replace the mounted file with the refreshed ADC JSON and
restart the Python services to reload credentials:

```bash
docker compose --env-file .env -p omni-dev \
  -f docker/compose.yaml -f docker/compose.dev.yaml \
  restart api runtime production-worker maintenance-worker
```

For production, substitute `omni-prod` and `compose.prod.yaml`. For registration
scope errors, follow the [GCS authentication instructions](../README.md#gcs-registration-insufficient-authentication-scopes)
before replacing the file. Successful health checks do not verify bucket access
or Gemini registration.

## Build troubleshooting

If Compose only reports that `uv sync` exited, expose the underlying error with:

```bash
docker build --progress=plain -f docker/Dockerfile.backend --target production .
```

For `no space left on device`, inspect `docker system df`. Reclaim unused build
cache with `docker builder prune -f`, then retry `make prod` (or `make dev`).
This removes unused build cache, so later builds may take longer; it preserves
containers, images, and database volumes. Do not use volume pruning to fix a
build-cache problem.

Nested `.adk/` directories contain local sessions and generated media and are
excluded from the build context. Keep this exclusion when changing `.dockerignore`.

## Services and persistence

| Service | Responsibility |
| --- | --- |
| `ui` | Next.js frontend and authenticated backend-for-frontend |
| `api` | FastAPI accounts, projects and production endpoints |
| `runtime` | Authenticated private ADK execution on port 8001 |
| `production-worker` | Durable production queue, heartbeats and reconciliation |
| `maintenance-worker` | Encrypted mail outbox and abandoned-upload cleanup |
| `db` | Application PostgreSQL database |
| `runtime-db` | Separate PostgreSQL database for ADK sessions |
| `db-init` | One-shot creation of missing application tables |
| `mailpit` | Development SMTP capture |

Database health checks gate initialization; API/workers wait for initialization,
and the production worker waits for runtime health. The UI waits for API health.
The API health probe checks HTTP startup, not live GCS/provider availability.

`db-init` creates missing tables only; it does **not** migrate existing tables.
Use fresh volumes for the initial setup; plan explicit schema upgrades for later
releases. ADK initializes its own session metadata. Database passwords in the env
file initialize new volumes; changing them does not rotate existing database roles.

Named database volumes persist across `down` and are separate for `omni-dev`
and `omni-prod`. Final media resides in GCS; local media workspaces are temporary.
The standalone `omni-filmmaker run` ADK Web UI is a separate tool and is not part
of this authenticated saved-project stack.

```bash
# Inspect configuration without printing interpolated secrets.
docker compose --env-file .env -p omni-dev \
  -f docker/compose.yaml -f docker/compose.dev.yaml config --quiet

# Inspect status or logs (substitute omni-prod and compose.prod.yaml for production).
docker compose --env-file .env -p omni-dev \
  -f docker/compose.yaml -f docker/compose.dev.yaml ps

docker compose --env-file .env -p omni-dev \
  -f docker/compose.yaml -f docker/compose.dev.yaml logs -f api runtime production-worker

# Stop development while retaining database volumes.
docker compose --env-file .env -p omni-dev \
  -f docker/compose.yaml -f docker/compose.dev.yaml down
```

Do not add `down -v` unless you intend to delete the stack's databases. Rebuild
images after dependency updates. The shared backend includes the full locked
project dependencies (including ML libraries), so its initial build can be large.

Watch behavior follows the [Compose Watch documentation](https://docs.docker.com/compose/how-tos/file-watch/).
