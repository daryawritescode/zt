SHELL := /bin/sh
.DEFAULT_GOAL := help
BIN_DIR ?= $(HOME)/.local/bin
CLI_IMAGE ?= zt-cli:0.1.0

.PHONY: help configure build build-cli build-service deploy down logs status migrate install install-cli test check-contract test-deployment install-container
help:
	@echo "configure     Create private .env settings"
	@echo "build         Build service and CLI Docker images"
	@echo "deploy        Build and start database, migrations and API"
	@echo "down          Stop containers, retaining database storage"
	@echo "logs/status   Inspect the service stack"
	@echo "migrate       Apply pending database migrations"
	@echo "install-cli   Install zt with uv tool"
	@echo "install-container Install the Docker CLI launcher"
	@echo "test          Run all quality checks and covered database tests"
	@echo "test-deployment Verify an isolated stack and restart persistence"
configure:
	./scripts/configure
build: build-cli build-service
build-cli:
	docker build -f docker/Dockerfile --target cli -t "$(CLI_IMAGE)" .
build-service:
	./scripts/compose build api
deploy:
	./scripts/compose up --build -d --wait api
down:
	./scripts/compose down
logs:
	./scripts/compose logs -f api
status:
	./scripts/compose ps -a
migrate:
	./scripts/compose run --rm migrate
install: install-cli
install-cli:
	./scripts/install-cli
test: lint security check-contract test-deployment
test-unit:
	uv run --locked --extra service pytest -q
check-contract:
	uv run --script scripts/check-contract

install-container:
	install -d "$(BIN_DIR)"
	install -m 755 scripts/zt-container "$(BIN_DIR)/zt"
test-deployment:
	./scripts/test-deployment

.PHONY: lint format security check
lint:
	uv run --locked ruff check .
	uv run --locked ruff format --check .
	uv run --locked --extra service mypy
	uv run --locked interrogate src tests -q
format:
	uv run --locked ruff check --fix .
	uv run --locked ruff format .
security:
	uv run --locked --extra service bandit -r src -q
	uv run --locked --extra service pip-audit --skip-editable --cache-dir .cache/pip-audit
check: test

.PHONY: deploy-release
deploy-release:
	./scripts/compose pull db migrate api
	./scripts/compose up --no-build -d --wait api

.PHONY: test-unit
