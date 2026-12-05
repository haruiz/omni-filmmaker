# Omni Filmmaker

Omni Filmmaker is a multi-agent short-film production studio built with
Google ADK and Gemini Omni. It turns a reference image, a story prompt, and a
target duration into an approved screenplay, a non-overlapping 9-second
storyboard plan, generated video chunks, and a combined final movie.

## Web application

For containerized development with hot reload or production deployment, see the
[Docker setup guide](docker/README.md). Each application component runs as its own
Compose service, with separate application and ADK session databases.

### Start with Docker Compose

Install Docker Engine/Desktop with Compose 2.32+ and run from the repository root:

```bash
make setup
# Configure root .env and docker/credentials/adc.json before starting.
make dev
```

Follow the [Docker configuration instructions](docker/README.md#configure) for
database passwords, application secrets, OAuth providers, the Gemini API key,
and GCS credentials. Docker reads the root `.env`; `ui/.env.local` is for native
development. Setup preserves any existing `.env`.

Open [the app](http://localhost:3000), [API docs](http://localhost:8000/docs), or
[Mailpit](http://localhost:8025) for captured development email. `make dev` builds
images and watches source changes. Host Python, Node.js, PostgreSQL, and FFmpeg
installations are not needed for this container workflow.

For production, configure HTTPS ingress, OAuth callbacks, and real SMTP using
the [production guide](docker/README.md#production), then run `make prod`.
Stop with `make down-dev` or `make down-prod`; database volumes are retained.
Equivalent `just` recipes and direct Compose commands are in the Docker guide.
Both modes use the same default UI port, so stop one before starting the other.
For build failures or a full Docker disk, see [Docker build troubleshooting](docker/README.md#build-troubleshooting).

The `ui/` Next.js app now uses [NextAuth.js v4](https://next-auth.js.org/) for email/password,
Google and GitHub sign-in. FastAPI and PostgreSQL manage verified accounts, password recovery,
revocable sessions and private movie projects. Each draft includes a title, description, duration,
language, video type and original reference image stored under a generated UUID in the configured
Google Cloud Storage bucket. Web drafts do not start video generation.

Follow the [setup and run guide](specs/001-auth-movie-projects/quickstart.md) and review
[validation evidence and remaining release gates](specs/001-auth-movie-projects/validation.md).
Local browser/database tests pass; real OAuth consent, SMTP delivery and private GCS operations
still require deployment configuration and live validation.

## Movies Gallery

| From the Age of Dinosaurs to the Age of AI | The GemmaVerse |
| --- | --- |
| [![From the Age of Dinosaurs to the Age of AI](https://img.youtube.com/vi/RcOCD-f3ABs/hqdefault.jpg)](https://www.youtube.com/watch?v=RcOCD-f3ABs) | [![The GemmaVerse](https://img.youtube.com/vi/qR7Uc3X_Nbs/hqdefault.jpg)](https://youtu.be/qR7Uc3X_Nbs) |
| [Watch on YouTube](https://www.youtube.com/watch?v=RcOCD-f3ABs) | [Watch on YouTube](https://youtu.be/qR7Uc3X_Nbs) |

| The Three Fruity Friends | The Five Kingdoms |
| --- | --- |
| [![The Three Fruity Friends](https://img.youtube.com/vi/U5EdwSYrGn0/hqdefault.jpg)](https://www.youtube.com/watch?v=U5EdwSYrGn0) | [![The Five Kingdoms](https://img.youtube.com/vi/LsCAYYgKdvA/hqdefault.jpg)](https://www.youtube.com/watch?v=LsCAYYgKdvA) |
| [Watch on YouTube](https://www.youtube.com/watch?v=U5EdwSYrGn0) | [Watch on YouTube](https://www.youtube.com/watch?v=LsCAYYgKdvA) |

## What It Does

- Extracts character names, visual identity, roles, and story function from the
  reference image and prompt.
- Writes a complete short-film script with a beginning, middle, and ending
  inside the requested duration.
- Converts the script into structured JSON chunks capped at 9 seconds, matching
  the current Gemini Omni video-generation limit.
- Reviews the chunk plan with a Creative Director loop and stops when the score
  is 4 or higher.
- Generates one video per chunk with Gemini Omni Flash.
- Uses the original reference image for character consistency and the previous
  chunk's final frame for smoother transitions.
- Combines generated chunks into a single `combined_movie.mp4`.

## Architecture

```mermaid
flowchart TD
    U["User\nReference image + prompt + duration"] --> O["Orchestrator\nSequentialAgent"]

    O --> P["Pre-Production\nLoopAgent, max 5 iterations"]

    P --> S["Screenwriter\nCreates screenplay"]
    S --> B["Storyboard\nCreates structured 9-second chunks"]
    B --> D["Director\nScores plan from 1 to 5"]
    D --> C{"Score >= 4?"}
    C -- "No" --> S
    C -- "Yes" --> V["Cinematography"]

    O --> V
    V --> T["generate_videos_from_session tool\nReads approved chunks from ADK state"]
    T --> G1["Chunk 1\nimage_to_video"]
    G1 --> G2["Chunk 2..N\nreference_to_video"]
    G2 --> F["Final-frame extraction\ncontinuity reference"]
    F --> G2
    G2 --> M["combine_generated_videos\ncombined_movie.mp4"]
```

## Agent Team

| Agent | Role |
| --- | --- |
| `orchestrator` | Top-level sequential workflow. Runs pre-production, then video generation. |
| `pre_production` | Loop workflow that revises screenplay and chunks until the director approves. |
| `screenwriter` | Creates the screenplay, character reference, duration plan, and timed scenes. |
| `storyboard` | Converts the screenplay into structured non-overlapping 9-second chunks. |
| `director` | Evaluates the screenplay and chunk plan, scores each chunk, and controls loop completion. |
| `cinematography` | Generates chunk videos with Gemini Omni and combines the final movie. |

## Requirements

- Python 3.11+
- [uv](https://docs.astral.sh/uv/)
- `ffmpeg` available on your `PATH`
- Google ADK and Gemini credentials

For local Gemini API usage, set a key in `.env`:

```bash
GOOGLE_API_KEY=your_api_key_here
```

If you use Google Cloud or Vertex AI authentication instead, configure your
environment according to your Google ADK setup.

## Installation

```bash
git clone <your-repo-url>
cd omni-filmmaker
uv sync
```

Check that the CLI is available:

```bash
uv run omni-filmmaker --help
```

## Run The ADK Web UI

Start the ADK web app against the agents folder:

```bash
uv run omni-filmmaker run
```

Optional port:

```bash
uv run omni-filmmaker run --port 8000
```

Forward extra ADK web flags after `--`:

```bash
uv run omni-filmmaker run -- --session_service_uri memory://
```

The wrapper runs:

```bash
adk web src/omni_filmmaker/agents
```

Open the displayed local URL, choose
`orchestrator`, upload a reference image, and provide a
prompt that includes the target duration and story delivery mode. You may also
specify the spoken/script language.

Story delivery mode can be:

- `narrative`: narrator voiceover tells the story.
- `dialogue`: characters speak in conversation.
- `mixed`: narrator voiceover and character dialogue are both used.

Example prompt:

```text
Create a 45-second cinematic short from this image in Spanish. Use mixed story
delivery. Tell the story of the characters discovering an ancient signal and
working together to restore it.
Keep the same character names, designs, colors, and roles from the reference
image.
```

## Outputs

Generated files are written to:

```text
output_videos/
```

Each chunk is saved as:

```text
chunk_001.mp4
chunk_002.mp4
...
```

The final combined movie is saved as:

```text
output_videos/combined_movie.mp4
```

## Video Generation Flow

The cinematography tool uses two Gemini Omni tasks:

- `image_to_video` for the first chunk, grounded by the initial reference image.
- `reference_to_video` for every later chunk, grounded by the initial reference
  image plus the previous chunk's extracted final frame.

This keeps named characters visually aligned with the original image while
making transitions smoother from one generated segment to the next.

## Repository Layout

```text
src/omni_filmmaker/       # Python package (distribution/CLI: omni-filmmaker)
  cli.py                 # Standalone ADK Web entry point
  main.py                # FastAPI application
  agents/                # Film production agents and workflows
  api/                   # HTTP routes and schemas
  application/           # Use cases and ports
  domain/                # Domain models and rules
  infrastructure/        # Persistence, providers, artifacts, and mail
  runtime/               # Private production runtime
  workers/               # Production, maintenance, and image validation
ui/                      # Next.js workspace (omni-filmmaker-ui)
docker/                  # Container definitions and deployment guide
specs/                   # Feature specifications and contracts
tests/                   # Backend unit, integration, and contract tests
scripts/                 # Cloud setup helpers
examples/                # Sample film prompts and reference images
assets/                  # Project assets
```

## Contributions

Contributions are welcome. Ideas that would make the project stronger include
new production agents, better transition scoring, richer prompt templates,
additional example films, improved video post-processing, and deployment
recipes for hosted ADK workflows.

## Saved-project video creation

The authenticated workspace includes project navigation, Zod-validated forms,
**Create video**, versioned screenplay approval/revision, persistent progress,
**Retry creation**, and a **Video timeline**. The timeline plays individual
chunks or the assembled movie through private byte-range routes.

Docker Compose starts the API, private runtime, production worker, maintenance
worker, UI, and databases together. For native operation, video creation requires
these three backend processes alongside the UI and maintenance worker from the
[authentication setup guide](specs/001-auth-movie-projects/quickstart.md):

```bash
uv run uvicorn omni_filmmaker.main:create_app --factory --host 127.0.0.1 --port 8000
uv run python -m omni_filmmaker.runtime.production
uv run python -m omni_filmmaker.workers.production
```

Copy the production settings from `.env.example` into root `.env`, including a separate
`ADK_SESSION_DATABASE_URL` and a dedicated `PRODUCTION_RUNTIME_SERVICE_TOKEN`.
The private runtime binds to `127.0.0.1:8001`; keep it behind private networking.
The existing `omni-filmmaker run` command remains the standalone ADK Web UI.
It does not run the saved-project queue.

Use fresh application metadata and a separate fresh ADK session database.
The initializer creates missing tables but **does not upgrade existing tables**.
Existing databases need an explicitly approved schema setup; no command here
resets data or applies migrations. See the [production quickstart](specs/002-create-project-videos/quickstart.md)
for the setup and controlled tests.

Each attempt snapshots the original project settings and reference generation.
Outputs are stored under the existing project prefix in
`productions/<attempt-id>/`, with individual chunks and `manifest.json`.
`movie.mp4` is created only when the user selects **Combine videos**.
Screenplay approval is required before video submission.
Fallback notices remain in project details even if a later stage fails.

An ambiguous provider outcome displays **Failed — outcome unresolved**.
Read-only reconciliation continues in the worker; list/detail views refresh
pending status every two seconds. Missing IDs, timeouts, and cancellation requests
never enable retry. Only complete persisted termination evidence allows an
explicit new attempt. SDK submission retries are disabled to avoid hidden
non-idempotent replays.

Controlled PostgreSQL, ADK restart, FFmpeg, and authenticated browser results are
recorded in [validation.md](specs/002-create-project-videos/validation.md).
Paid provider/GCS generation and the five-person usability gate remain separate
acceptance checks.

### Edit project inputs and generate reference images

Open a project and select **Edit video inputs** to change its description, exact duration,
or reference image. Saving changed inputs prepares a new production and screenplay review;
previous attempts, completed chunks, movies, and reference objects remain stored. Editing is
blocked while an attempt is queued, processing, awaiting review, or has an unresolved outcome.
Stale saves from another browser window are rejected so they cannot overwrite newer edits.

Both the create and edit forms accept uploads or a text prompt through **Generate image**.
Review the preview and select **Use this image**, then save the project. Generating a preview
does not start a video. The backend uses the Gemini Interactions image API with
`IMAGE_GENERATION_MODEL=gemini-3.1-flash-image` by default and the server-side `GOOGLE_API_KEY`.
Generation requests have a bounded deadline and no automatic paid-request retries. Rejected
prompts or missing image output display an actionable error; generated bytes undergo the same
format, size, and pixel validation as uploaded references.

No database migration is required for these editing endpoints. Restart the backend after
updating configuration. Preview images are temporary in the browser until selected and saved.

Movie creation and editing also offer **Generate description**: enter a rough idea,
review the Gemini Flash draft, then select **Use this description** to fill the editable
description field. Draft generation never saves the project or starts production.
The server uses `GOOGLE_API_KEY` and `DESCRIPTION_GENERATION_MODEL`
(default `gemini-flash-latest`). Failed requests retain the current description;
generation calls are not automatically retried.

For a failed production whose provider outcome cannot be confirmed, **Review retry
options** offers an explicit duplicate-generation/charge acknowledgement. **Start new
attempt** creates one idempotent successor from the saved inputs after the previous
execution is fenced. The recovery decision is recorded in the audit history; it does
not prove that Google cancelled or rejected the original request. Previous chunks
and checkpoints remain stored. The new attempt regenerates the entire video and
requires a new screenplay review; it does not resume at the failed chunk.

**Clear retry and delete videos** deletes the selected resolved failed attempt's
recorded output files (chunks, movie, and manifest) from cloud storage, then
returns to **Create video**. It keeps project inputs and the original reference
image. If cleanup fails, the reset is not completed; retry clearing to finish.
It does not cancel or delete an unknown in-flight Google generation.

Production waits for each interaction to complete, then downloads, validates,
and saves that clip before passing its previous_interaction_id to the next request.
If download, validation, upload, or the final database checkpoint fails, no later
chunk is submitted. Previously saved clips and submitted interaction IDs remain
recorded; the app does not automatically regenerate the failed output.
Longer movies are split into chains of at most three generation turns. Each new
chain starts from the saved reference image instead of extending the previous
chain; visual and audio continuity across these boundaries is not guaranteed.
With provider turns capped at ten seconds, an extension input contains at most
twenty seconds. This avoids the reported rejection of extension inputs longer
than thirty seconds. Continuations still use the remote interaction ID; saved
videos are not uploaded back to Gemini. Each output is trimmed when needed,
validated, and saved as a separate clip. Starting a fresh chain is handled as image-to-video, so its first clip is
not incorrectly treated as a cumulative extension.
If generation fails mid-sequence, submitted interaction IDs remain in the journal;
the app does not automatically regenerate them.

Once ready, the **Video timeline** lets you preview and download each saved clip.
Select **Combine videos** whenever you want one movie in timeline order. This joins
the existing clips using FFmpeg and makes **Play full movie** and **Download combined
movie** available. It does not call Gemini or regenerate media, and the separate
clips remain available. Repeating the command returns the existing combined movie.
The original generation manifest remains unchanged; the combined movie is recorded
as a separate verified production asset. Restart the API, production runtime,
worker, and Next.js UI after updating to this version. No database migration is required.

The reference image is registered directly from its saved GCS object through the
Files API without downloading its bytes. Registration uses application-default
credentials. The Gemini API service agent must have Storage Object Viewer access
to the reference bucket; see [Google's GCS registration instructions](https://ai.google.dev/gemini-api/docs/file-input-methods#register-google-cloud-storage-files).
The app does not change bucket permissions. Changed object generations are rejected.

### GCS registration: insufficient authentication scopes

If reference registration fails with `403 PERMISSION_DENIED`,
`Request had insufficient authentication scopes`, and
`ACCESS_TOKEN_SCOPE_INSUFFICIENT`, the ADC access token lacks the OAuth scopes
required by the registration API. Credentials can refresh successfully and the
service agent can have bucket access while this scope error still occurs.
No video request is submitted when reference registration fails.

From the repository root, run:

```bash
./scripts/setup-gemini-gcs-access.sh --login
```

The script reads `GOOGLE_CLOUD_PROJECT` and `GCS_BUCKET_NAME` from `.env`
(exported environment variables take precedence). The project must own your
Gemini API key. It enables the Gemini API, creates its service identity, grants
the service agent `roles/storage.objectViewer` on the configured bucket, and
opens an interactive ADC sign-in requesting both scopes:

- `https://www.googleapis.com/auth/cloud-platform`
- `https://www.googleapis.com/auth/devstorage.read_only`

Complete the browser sign-in. The script also sets the ADC quota project to the
configured project. Adding scopes in Python alone does not grant new consent
to existing user credentials; reauthentication is required.

For Docker, replace `docker/credentials/adc.json` with the refreshed ADC file,
then follow the [container credential refresh steps](docker/README.md#configuration-and-credential-changes).
For native operation, stop and restart the production runtime and worker in
their respective terminals:

```bash
uv run python -m omni_filmmaker.runtime.production
uv run python -m omni_filmmaker.workers.production
```

Then retry video creation. If registration still fails, inspect the underlying
exception above `NotSubmitted`; other 403 errors may have a different cause.
