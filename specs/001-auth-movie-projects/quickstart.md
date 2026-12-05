# Quickstart and Acceptance Validation

The authentication and private movie-project foundation is implemented. Run commands from the
repository root unless a subshell changes it. See [validation.md](validation.md) for measured local
results and the live-service and human acceptance gates that remain unverified.

## Docker Compose setup

For the container workflow, follow the [Docker setup guide](../../docker/README.md).
From the repository root, run `make setup`, configure root `.env` and
`docker/credentials/adc.json`, then run `make dev` (or the matching `just` recipes).
Compose starts the UI, API, both workers, private runtime, separate PostgreSQL
databases, and development Mailpit. Open the app at `http://localhost:3000` and
captured email at `http://localhost:8025` with default ports.

Docker UI settings belong in root `.env`; Docker does not load `ui/.env.local`.
Compose supplies internal database/service URLs and initializes missing tables.
It does not upgrade existing schemas. Use `make down-dev` to stop and retain data.
See the Docker guide for `make prod`, HTTPS ingress, and production mail settings.

The setup below describes native processes. Its automated checks require the
host dependencies and separate disposable test databases; Compose does not
provision a test database or run the acceptance suite automatically.

## Native prerequisites

- Python >=3.11, uv, Node 22, Yarn 1.22.22, a running local PostgreSQL 17+ installation (Postgres.app on macOS).
- SMTP test inbox/service; provider test accounts and callback configuration for live sign-in.
- Pre-existing private GCS test bucket, public access prevention, and application-default credentials
  with object create/get/delete/list and bucket metadata access. Never give browsers these credentials.
- A fictional-character JPEG/PNG/static WebP fixture showing characters and setting; 20 MiB boundary,
  corrupt, animated, and large-dimension image fixtures for validation. Do not use personal media.

## Configuration

Merge `.env.example` settings into an existing root `.env` without overwriting agent configuration.
Copy `ui/.env.example` to `ui/.env.local`.
Fill these variables without committing real values:

| Location | Variables |
|---|---|
| Root `.env` | DATABASE_URL (postgresql+psycopg), GCS_BUCKET_NAME (name only), APP_ORIGIN, INTERNAL_API_SECRET, TOKEN_HASH_KEY, OUTBOX_ENCRYPTION_KEY, SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM |
| `ui/.env.local` | NEXTAUTH_URL, NEXTAUTH_SECRET, INTERNAL_API_URL, INTERNAL_API_SECRET, GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GITHUB_CLIENT_ID, GITHUB_CLIENT_SECRET |

Root settings explicitly load root `.env`; Next.js loads `ui/.env.local`. `INTERNAL_API_SECRET` is shared
only between services. None of these use NEXT_PUBLIC_. Use `http://localhost:3000` for APP_ORIGIN
and NEXTAUTH_URL and `http://127.0.0.1:8000` for INTERNAL_API_URL locally. For local OAuth, register
`http://localhost:3000/api/auth/callback/google` and the equivalent `/github` callback. Production
uses HTTPS and its exact origin. GCS auth uses ADC, independently of Google login.

SMTP delivery credentials may be blank only for a local capture service. Generate independent
secrets with the commands in the example files. Set SMTP_STARTTLS=true for external SMTP.
Use a disposable database and isolated bucket/project UUIDs for destructive failure tests.

## Start the implemented services

Start the local server in Postgres.app. The current checkout uses PostgreSQL 17.10 at
`127.0.0.1:5432`, with role `omni`, app database `omni_auth`, and test database `omni_auth_test`.
These have already been created locally; credentials are stored in the uncommitted root `.env`.

For a fresh machine only, create the dedicated role and databases using your local administrator:

```bash
export PATH="/Applications/Postgres.app/Contents/Versions/latest/bin:$PATH"
createuser -h 127.0.0.1 -p 5432 --pwprompt --no-superuser --no-createdb --no-createrole omni
createdb -h 127.0.0.1 -p 5432 --owner=omni omni_auth
createdb -h 127.0.0.1 -p 5432 --owner=omni omni_auth_test
```

Set `DATABASE_URL` and `TEST_DATABASE_URL` to those databases with the password you chose
(URL-encode reserved characters). Existing roles/databases do not need to be recreated on restart.
Then initialize missing tables and start the API:

```bash
uv sync --group dev
uv run python -m omni_filmmaker.infrastructure.persistence.database
uv run fastapi dev
```

In a second terminal:

```bash
uv run python -m omni_filmmaker.workers.maintenance
```

In a third terminal:

```bash
(cd ui && yarn install --frozen-lockfile && yarn dev)
```

The FastAPI entrypoint is `omni_filmmaker.main:app`. The maintenance module polls mail every
five seconds and abandoned uploads every five minutes, with bounded batches and recoverable leases.
Production uses `uv run fastapi run` and a separate supervised maintenance worker. Image validation
subprocesses are invoked by the upload adapter and do not need a manually started service.

## Automated checks

```bash
uv run ruff check src tests
uv run ty check src
uv run --env-file .env pytest tests/unit tests/contract tests/integration -m 'not live'
(cd ui && yarn typecheck && yarn lint && yarn test && yarn build --webpack)
(cd ui && yarn playwright install chromium)
uv run --env-file .env python -m tests.run_e2e
uv run omni-filmmaker --help
```

Use real disposable PostgreSQL for unique constraints, session revocation, rate-limit races, and
upload finalization; fake storage/mail for deterministic fault injection. Never claim SQLite proves
PostgreSQL behavior. Browser tests use real NextAuth credentials sign-in and captured encrypted verification/reset
links. Their separate composition root injects fake storage; production contains no test login provider.

## Manual and live acceptance matrix

| Scenario | Expected evidence | Requirements/outcomes |
|---|---|---|
| Register, verify, then credentials sign-in | Verification gates access; token single-use; refresh keeps account | FR-001–004, SC-001 |
| Google and GitHub first/repeat login | Same provider subject returns same projects; missing verified email rejected | FR-005–006, SC-005 |
| Equal email from another provider | No link, no takeover, actionable original-method instruction | FR-005 |
| Wrong/unknown credential attempts | Same message, fifth failure activates 15-minute pair throttle | FR-006–007 |
| Verification/recovery delivery requests | Fourth request within hour throttled, known/unknown same public shape | FR-007 |
| Logout, browser back, other-tab and account switch | Current session revoked; no previous private views or images | FR-008, FR-013–017 |
| Password reset | Old password and all previous sessions fail; projects unchanged | FR-009, SC-006 |
| Create The Age of Empires | Required settings and image persist; output gs://bucket/UUID/; draft only | FR-010–012, FR-019–024 |
| Repeat for all three types | Exact definitions, duration, language retained; no defaults | SC-009 |
| Duplicate title, concurrent/repeated submission | Distinct deliberate projects; retry has one ID and image | FR-015, SC-008 |
| Invalid/oversized/animated/corrupt image | Field errors, no completed draft | FR-023, SC-010 |
| 40,000,000 pixels and one pixel over; 512 MiB and 10-second worker limits | Within-limit valid fixtures pass; excess dimensions/resource exhaustion returns field-specific 422; worker unavailability returns retryable 503; no rejected object stored | FR-023, SC-010 |
| Revoke active/expired/revoked/unknown/absent token | Service-authenticated revoke returns 204; invalid service token 401; database outage 503; /me still rejects invalid sessions | FR-004, FR-008 |
| Interrupt image write or final DB commit | Explicit pending/error state; retry reconciles one object | FR-024–025 |
| Attempt another owner's detail, preview, upload ID | 404/no disclosure or modification; signed-out 401 | FR-013, FR-026, SC-004 |
| Reopen after application restart | Same stored original image, settings, ID, and bucket | SC-005 |
| Keyboard-only forms and upload errors | Labels, focus, announcements, retry paths work | FR-017, SC-007 |
| CLI and agent imports | Existing supported entry points remain usable; no media import | FR-018 |

Cloud validation: compare the persisted image SHA-256 with original bytes, verify object key is
`<project-id>/reference.<ext>`, and verify anonymous reads fail. Inspect saved generation for retry
and cleanup tests. Test using each provider's real account separately; a fake callback is not live
OAuth proof. Running this guide does not authorize unsolicited real-user email or media generation.

Cleanup test: create an unattached upload in the isolated fixture bucket, age its attempt through
an injected test clock, run `uv run python -m omni_filmmaker.workers.maintenance --once`, and verify
that expired unattached generation is removed while an attached reference remains. The test fixture
controls age; do not mutate production timestamps. Simulate cleanup/finalization races and a worker
restart before deletion and after deletion but before database commit. Advance the injected clock
past the five-minute cleanup lease, reclaim it, and verify an already-missing generation completes
cleanup, stale lease tokens cannot commit, and replacement generations remain untouched.
Verify encrypted outbox payload is erased after delivery/expiry and failures are retried.

Load test: seed 50 test users with isolated sessions. Measure p95 list visibility after accepted
login and draft visibility after confirmed storage (<=2s). Record image-transfer time separately.
Run maximum-size images with a declared request rate and report failed requests, queue depth,
latency, and worker resources; do not silently exclude failures. Observe 10 representative users
for SC-001; at least nine complete the flow unassisted within three active minutes.

## Completion evidence

Record exact dependency lock revisions, commands/results, fixture/live boundary, tested OAuth
callbacks, bucket configuration, and cleanup metrics. A passing build is not proof of live login
or storage. Resolve failed constitutional gates before merge. See [HTTP contracts](contracts/http.md),
[UI contracts](contracts/ui.md), and [data model](data-model.md) for expected wire and state behavior.

## Deployment boundary

Expose Next.js over HTTPS and keep FastAPI private to the BFF and maintenance service. Do not
publish the FastAPI port. Use distinct random NEXTAUTH_SECRET, TOKEN_HASH_KEY and outbox key;
share INTERNAL_API_SECRET only across the two services. Configure OAuth callback URLs exactly.
Use a private GCS bucket with public access prevention and ADC object create/read/delete rights.
The bucket name comes from root GCS_BUCKET_NAME; each project reserves an immutable UUID prefix.

At ingress enforce a 22 MiB multipart envelope and 600-second upload deadline. JSON endpoints
also enforce 64 KiB bodies. Disable request bodies, cookies, authorization headers, email addresses
and query strings in access/trace logging. Set TRUST_INGRESS_CLIENT_IP=true only if ingress
removes and overwrites X-Omni-Client-IP on every request; otherwise throttling uses the shared
`direct` source. Keep `.env` files out of images and source control.

Run the maintenance module under a restart-on-failure supervisor. Monitor `cleanup_failed`,
`maintenance_metrics_unavailable`, `cleanup_deadline_at_risk`, and the numeric orphan/outbox age
metrics. Route error logs to an operational alert receiver; this repository does not provision one.
The cleanup deadline warning begins at 23 hours. Mail failures have bounded retries and erased
terminal payloads. An unavailable worker or cloud service is not successful cleanup.

Initialize a freshly created PostgreSQL database with `uv run python -m omni_filmmaker.infrastructure.persistence.database` before starting application instances. For now, recreate the database whenever the models change;
the initializer creates missing tables and does not upgrade existing tables. Retain encrypted-secret recovery procedures. The original CLI/ADK workflows remain
separate; the web UI creates drafts and does not launch paid generation.

## Explicit live checks

Live tests are skipped by default. Use only an isolated bucket and an explicitly approved test
recipient. After configuring backend settings and ADC, opt in separately:

```bash
OMNI_RUN_LIVE_TESTS=yes LIVE_TEST_GCS_BUCKET=your-isolated-test-bucket \
  uv run pytest tests/integration/test_live_services.py::test_private_gcs_original_roundtrip -q
OMNI_RUN_LIVE_TESTS=yes LIVE_TEST_SMTP_RECIPIENT=your-approved-test-inbox \
  uv run pytest tests/integration/test_live_services.py::test_smtp_to_explicitly_approved_recipient -q
```

The GCS test creates a fresh UUID prefix, checks exact bytes and anonymous denial, and deletes
only that generation. SMTP acceptance confirms delivery to the test inbox manually. Complete real
Google/GitHub consent and repeat-login checks manually using the acceptance matrix above; provider
advertisement and forged-callback rejection do not establish live OAuth success.

## Persistence implementation

The backend uses SQLAlchemy's asyncio API with the Psycopg 3 async dialect. Keep the
`postgresql+psycopg://` database URL; `create_async_engine` selects the asynchronous driver.
All router endpoints are async class-based views using `fastapi-utils`. Database sessions are
owned by individual request or worker transactions and closed with awaited cleanup.
The test suite uses async HTTP clients and isolated PostgreSQL schemas on the asyncio backend.
