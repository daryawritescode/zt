SHELL := /bin/sh
.DEFAULT_GOAL := help
BIN_DIR ?= $(HOME)/.local/bin
CLI_IMAGE ?= zt-cli:0.1.0

.PHONY: help configure build build-cli build-service deploy deploy-release down logs status migrate
.PHONY: install install-cli install-container test test-unit test-all test-deployment check
.PHONY: check-contract lint format typecheck security audit coverage docs package-check

help:
	@printf '%s\n' \
	  'Local setup and service:' \
	  '  make configure         Create a private .env with a random database password' \
	  '  make build             Build the CLI and service images' \
	  '  make deploy            Build and start PostgreSQL, migrations, and API' \
	  '  make down              Stop services and keep database data' \
	  '  make status            Show container status' \
	  '  make logs              Follow API logs' \
	  '  make migrate           Apply pending database migrations' \
	  '  make deploy-release    Pull and start configured release image digests' \
	  '' \
	  'CLI installation:' \
	  '  make install-cli       Install the native zt command with uv' \
	  '  make install-container Install the Docker-based CLI launcher' \
	  '' \
	  'Development and checks:' \
	  '  make install           Install locked development dependencies' \
	  '  make format            Apply Ruff formatting and safe lint fixes' \
	  '  make lint              Check Ruff, formatting, types, and docstrings' \
	  '  make typecheck         Run strict Mypy on source and tests' \
	  '  make test-unit         Run quick tests without Docker' \
	  '  make test-deployment   Run isolated PostgreSQL and Docker integration tests' \
	  '  make test              Run all required checks and build distributions' \
	  '  make check             Alias for make test' \
	  '  make docs              Lint Markdown, check docstrings, build docs' \
	  '  make audit             Run Bandit and pip-audit' \
	  '  make coverage          Run PostgreSQL integration tests with coverage' \
	  '  make package-check     Build source and wheel distributions'

configure:
	./scripts/configure

build: build-cli build-service
build-cli:
	docker build -f docker/Dockerfile --target cli -t "$(CLI_IMAGE)" .
build-service:
	./scripts/compose.sh build api

deploy:
	./scripts/compose.sh up --build -d --wait api
deploy-release:
	./scripts/compose.sh pull db migrate api
	./scripts/compose.sh up --no-build -d --wait api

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
install-container:
	install -d "$(BIN_DIR)"
	install -m 755 scripts/zt-container.sh "$(BIN_DIR)/zt"

test: lint security check-contract test-deployment docs package-check
check: test
test-all: test
test-unit:
	uv run --locked --extra service pytest -q
test-deployment:
	./scripts/test-deployment
check-contract:
	uv run --script scripts/check-contract

lint:
	uv run --locked ruff check .
	uv run --locked ruff format --check .
	$(MAKE) typecheck
	uv run --locked interrogate src -q
format:
	uv run --locked ruff check --fix .
	uv run --locked ruff format .
typecheck:
	uv run --locked --extra service mypy
security:
	uv run --locked --extra service bandit -r src -q
	uv run --locked --extra service pip-audit --skip-editable --cache-dir .cache/pip-audit
audit: security
coverage: test-deployment
docs:
	./scripts/docs.sh check
package-check:
	uv build
