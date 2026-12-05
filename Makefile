.DEFAULT_GOAL := help

COMPOSE := docker compose --env-file .env
DEV_COMPOSE := $(COMPOSE) -p omni-dev -f docker/compose.yaml -f docker/compose.dev.yaml
PROD_COMPOSE := $(COMPOSE) -p omni-prod -f docker/compose.yaml -f docker/compose.prod.yaml

.PHONY: help setup check-env dev prod down-dev down-prod

help:
	@echo "make setup     Create .env without overwriting existing settings"
	@echo "make dev       Build and start development with hot reload"
	@echo "make prod      Build and start production in the background"
	@echo "make down-dev  Stop development, preserving database volumes"
	@echo "make down-prod Stop production, preserving database volumes"

setup:
	@sh docker/setup-env.sh

check-env:
	@test -f .env || { echo "Missing .env. Run 'make setup', then fill in .env before starting." >&2; exit 1; }

dev: check-env
	$(DEV_COMPOSE) up --build --watch

prod: check-env
	$(PROD_COMPOSE) up --build -d

down-dev: check-env
	$(DEV_COMPOSE) down

down-prod: check-env
	$(PROD_COMPOSE) down
