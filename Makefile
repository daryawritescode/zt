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
	@echo "install       Install locked development dependencies"
	@echo "install-cli   Install zt with uv tool"
	@echo "install-container Install the Docker CLI launcher"
	@echo "test          Run all quality checks and covered database tests"
	@echo "test-deployment Verify an isolated stack and restart persistence"
	@echo "typecheck     Strict typing for source and tests"
	@echo "test-all/check Run the complete quality gate"
	@echo "coverage      Run covered tests against disposable PostgreSQL"
	@echo "audit         Audit dependencies and source security"
configure:
	./scripts/configure
build: build-cli build-service
build-cli:
	docker build -f docker/Dockerfile --target cli -t "$(CLI_IMAGE)" .
build-service:
	./scripts/compose.sh build api
deploy:
	./scripts/compose.sh up --build -d --wait api
down:
	./scripts/compose.sh down
logs:
	./scripts/compose.sh logs -f api
status:
	./scripts/compose.sh ps -a
migrate:
	./scripts/compose.sh run --rm migrate
install:
	uv sync --locked --all-groups --extra service
install-cli:
	./scripts/install-cli.sh
test: lint security check-contract test-deployment docs package-check
test-unit:
	uv run --locked --extra service pytest -q
check-contract:
	uv run --script scripts/check-contract

install-container:
	install -d "$(BIN_DIR)"
	install -m 755 scripts/zt-container.sh "$(BIN_DIR)/zt"
test-deployment:
	./scripts/test-deployment

.PHONY: lint format security check
lint:
	uv run --locked ruff check .
	uv run --locked ruff format --check .
	$(MAKE) typecheck
	uv run --locked interrogate src -q
format:
	uv run --locked ruff check --fix .
	uv run --locked ruff format .
security:
	uv run --locked --extra service bandit -r src -q
	uv run --locked --extra service pip-audit --skip-editable --cache-dir .cache/pip-audit
check: test

.PHONY: deploy-release
deploy-release:
	./scripts/compose.sh pull db migrate api
	./scripts/compose.sh up --no-build -d --wait api

.PHONY: test-unit

.PHONY: docs package-check
docs:
	./scripts/docs.sh check
package-check:
	uv build

.PHONY: typecheck test-all coverage audit
typecheck:
	uv run --locked --extra service mypy
test-all: test
coverage: test-deployment
audit: security
