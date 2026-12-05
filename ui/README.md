# Omni Filmmaker UI

The Next.js workspace for Omni Filmmaker provides authentication, film projects,
reference images, screenplay review, and video production timelines.

## Development

From this directory:

```bash
npm ci
cp .env.example .env.local
npm run dev
```

Configure the server settings in `.env.local` to match the backend. Open
http://localhost:3000. See the [project README](../README.md) for backend setup
and the [Docker guide](../docker/README.md) to run the complete stack.

## Structure

- `app/`: pages, layouts, and server API routes.
- `features/`: authentication, projects, and production workflows.
- `components/`: shared UI components.
- `lib/`: shared server and client helpers.
- `theme/`: application theme.
- `tests/`: unit and browser tests.

## Checks

```bash
npm run lint
npm run typecheck
npm test
```

Browser tests use `npm run test:e2e` and require the configured application services.
