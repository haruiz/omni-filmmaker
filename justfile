compose := "docker compose --env-file .env"
dev_compose := compose + " -p omni-dev -f docker/compose.yaml -f docker/compose.dev.yaml"
prod_compose := compose + " -p omni-prod -f docker/compose.yaml -f docker/compose.prod.yaml"

default:
    @just --list

# Create .env without overwriting existing settings.
setup:
    @sh docker/setup-env.sh

_check-env:
    @test -f .env || { echo "Missing .env. Run 'just setup', then fill in .env before starting." >&2; exit 1; }

# Build and start development with hot reload.
dev: _check-env
    {{dev_compose}} up --build --watch

# Build and start production in the background.
prod: _check-env
    {{prod_compose}} up --build -d

# Stop development, preserving database volumes.
down-dev: _check-env
    {{dev_compose}} down

# Stop production, preserving database volumes.
down-prod: _check-env
    {{prod_compose}} down
