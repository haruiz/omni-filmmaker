# Validation Guide: Project Video Production

The private runtime, durable worker, production routes, review forms, and timeline are implemented. Controlled verification is recorded in validation.md; paid provider/GCS acceptance remains separate. Do not start paid generation as part of routine documentation validation.

## Docker Compose setup

The [Docker setup guide](../../docker/README.md) starts all saved-project services
together. Run `make setup`, configure root `.env` and
`docker/credentials/adc.json`, then use `make dev` for source watching or
`make prod` after production configuration. Equivalent `just` recipes are available.
The images include Python, Node.js, FFmpeg, and FFprobe.

Compose supplies a separate ADK session database and private
`http://runtime:8001` service URL. The runtime binds to `0.0.0.0` inside its
container and is not published on the host; the native localhost health command
below does not apply to Compose. Inspect service health and logs using the Docker
guide. Root `.env` supplies UI settings as well; `ui/.env.local` is not loaded.

Database initialization creates missing tables only. Stop with `make down-dev`
or `make down-prod` to retain volumes. The native instructions and controlled
checks below require their own host dependencies and disposable test databases;
starting Compose does not run those checks or submit video generation.

## Native prerequisites

- Existing Python/uv and Node/Yarn environments; PostgreSQL; FFmpeg and FFprobe on PATH.
- Existing root `.env` and `ui/.env.local` configured from their examples, with matching INTERNAL_API_SECRET and current authentication settings. Existing DATABASE_URL uses `postgresql+psycopg://...`.
- A fresh disposable application test database for the new metadata and a separate fresh runtime session database. Schema changes require explicitly recreating the disposable databases outside these commands; initializer does not alter or drop data. Do not run Alembic or ADK legacy migration commands.
- Private GCS test project prefixes with credentials authorized for read/write, plus a valid original reference image. Production/model credentials are required only for opt-in live validation.
- Configure the validated settings: `PRODUCTION_RUNTIME_URL=http://127.0.0.1:8001`, `ADK_SESSION_DATABASE_URL` with async-capable PostgreSQL URI, a dedicated PRODUCTION_RUNTIME_SERVICE_TOKEN shared only by worker/runtime, and lease/heartbeat/recovery/provider/subprocess deadlines described in the runtime contract. Defaults: 60/15/120 seconds, 30-minute provider timeout, 10-minute media command timeout, 2-hour active attempt deadline.
- Root `.env` is read by application Settings; ProductionSettings also reads the root `.env`; alternatively export settings into each process. Never print or check credentials into documentation/logs.

## Existing dependency and schema setup

From repository root:

```bash
uv sync --group dev
uv run python -m omni_filmmaker.infrastructure.persistence.database
```

In `ui/`:

```bash
yarn install --frozen-lockfile
```

Implementation extends the existing initializer's model imports to production models. A successful initialization is not evidence that old database tables were upgraded.

## Start the runtime

Run separate terminals from repository root:

```bash
uv run fastapi dev
```

```bash
uv run python -m omni_filmmaker.workers.maintenance
```

```bash
uv run python -m omni_filmmaker.runtime.production
```

This entry point composes the private ASGI dispatch wrapper from the runtime contract around ADK 2.3.0, binds to 127.0.0.1:8001, and uses ADK_SESSION_DATABASE_URL. Stock adk api_server alone does not supply the trusted dispatch boundary. Use the isolated runtime DB with async-capable psycopg URI and validate session creation/replay before live generation. ADK manages its own fresh metadata. Default ADK artifact scratch is not final storage: project-aware tools upload all generated media into the application's project prefix using its saved storage identity.

Run the durable production worker in another terminal:

```bash
uv run python -m omni_filmmaker.workers.production
```

In `ui/`:

```bash
yarn dev
```

Expected app: `http://localhost:3000`; app backend: `http://127.0.0.1:8000`; private ADK runtime: `http://127.0.0.1:8001`. Do not simultaneously run `omni-filmmaker run --port 8001`: that command starts the separate ADK Web UI on the same port. Bind the runtime privately; deployed authentication/network configuration is a release prerequisite.

Read-only local runtime discovery:

```bash
curl --fail http://127.0.0.1:8001/health
```

The wrapper exposes a loopback health endpoint returning readiness only. Authenticated runtime fixtures separately verify production_workflow discovery and dispatch; do not expose the stock agent listing publicly. This does not prove agent execution, persistence, or media generation.

## Static and controlled checks

Existing commands from repository root:

```bash
uv run ruff check src tests
uv run ty check src
uv run --env-file .env pytest tests/unit tests/contract tests/integration -m 'not live'
```

From `ui/`:

```bash
yarn typecheck
yarn lint
yarn test
yarn build --webpack
```

Run the controlled production scenarios:

```bash
uv run --env-file .env pytest tests/integration/test_production_runtime.py tests/integration/test_production_jobs.py tests/integration/test_production_media.py -m 'not live'
```

From `ui/`, with local app and fixture test services running:

```bash
cd ..
uv run --env-file .env python tests/run_e2e.py production.spec.ts timeline.spec.ts projects.spec.ts
```

The listed controlled test files are implemented. Test fixtures must use real account/session authorization and distinct test projects; no production auth bypass or demo fallback. Runtime fixtures replace only paid model/provider calls while exercising actual request/interrupt/session interfaces. Local media fixtures should have recognizable segment colors/time markers and audible identifiers to reveal repeats, gaps and order errors.

## Acceptance scenarios

| Scenario | Procedure | Expected evidence |
| --- | --- | --- |
| Saved-input start | Create owned project, click Create video on card | Pending within 1 s; accepted/error within 5 s; recorded exact inputs and original image identity |
| Duplicate submission | Start same project concurrently from two tabs; replay same key | One active attempt/job; same attempt returned; no second provider submission |
| Approval and revision | Review proposal, request revision, try stale approval, approve current version | No chunks before correct approval; feedback preserved across two runtime turns; stale response 409 |
| Browser lifecycle | Close tab during processing, reopen project, sign out/in | Job persists; same state restored; no duplicate run; private content/media unavailable signed out |
| Runtime restart | Pause for approval, restart worker and ADK, submit decision | Persistent session resumes matching interrupt; no initial prompt replay |
| Worker/provider uncertainty | Interrupt stream after simulated remote acceptance before checkpoint confirmation | Reconciliation; bounded failed outcome if unknown; retry disabled while remote execution remains uncertain |
| Reconciliation evidence | Keep provider unavailable, then supply authoritative operation terminal/not-submitted evidence and runtime dispatch exclusion | Failed — outcome unresolved blocks both start and retry; absent files/events and elapsed time never enable retry; complete persisted evidence enables explicit retry, preserves failure and finish time |
| Trusted runtime context | Send missing/forged/mismatched context, expire or replace lease during execution, race lease replacement with checkpoint commit | No unauthorized provider call or checkpoint mutation; old invocation cannot borrow a new lease; valid current context succeeds |
| Unresolved refresh | Open list/detail with failed pending attempt; advance fake timer; resolve evidence, disconnect and reconnect | Poll every 2 s while pending, eligibility visible within 5 s, terminal polling stops on resolution, stale after 6 s without successful fetch, manual refresh retained |
| Fallback persistence | Trigger permitted extension fallback, reload details and sign in again; repeat with later stage failure | Original path, actual path, reason and chunk survive; original reference and approved constraints retained; provider refusal never falls back |
| Attempt timestamps | Observe queued, started, approval waiting, Ready, failure before execution, and unresolved reconciliation | Required created/updated; no invented start/finish; terminal failure has finish time; reconciliation changes updated/version only |
| Project isolation | Run two projects with identical titles, induce one retry | Disjoint UUID/attempt paths; original image unchanged; no mixed chunks or cross-account media |
| Storage/finalization | Fail chunk upload, movie assembly, and duration validation separately | Failed state with stage context; no Ready or timeline; explicit safe retry isolated |
| Timeline | Open a fixture Ready project; select chunk; Play chunk, then Play all and seek | Independent stop at chunk end; full order/audio without extra clicks; global/local time mapping correct |
| Ranges and revocation | Request start/open-ended/suffix ranges, HEAD, stale If-Range, foreign asset | Expected 200/206/416/404; byte-exact bodies; no-store; bounded memory and cleanup |
| Accessibility | Keyboard-only controls; 390 px viewport; switch route during playback | Visible focus, reachable controls, scrollable timeline, stopped audio on navigation |

Compare duration with FFprobe frame rate/timebase and decode outputs; a subprocess success exit is insufficient. Movie/chunk manifests must show every planned segment, no duplicated extension footage, private stored generation identities, and actual duration within one output frame of plan.

## Opt-in live acceptance

Only after controlled checks pass, use an explicitly configured test account, project and short supported duration. Start through the UI, inspect/approve screenplay, observe generation, verify actual GCS objects under that project, and inspect chunk and full-movie playback. Record runtime version, model identifier, configured chunk limits, target/actual duration, relevant timestamps and artifact identities without credentials.

Measure spec SC-001–013: five-second response/progress percentiles, ten-chunk playback startup under the stated network condition, two-tab duplicate protection, four-of-five first-time user task success, and ownership/accessibility failures. Generation latency itself has no fixed completion promise.

Report static checks, fixture behavior, PostgreSQL/restart proof, media inspection, real storage and paid provider results separately. Missing live credentials means live integration remains unverified, not that it passed.
