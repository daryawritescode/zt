# zt

**In development.** The API, database schema and CLI may change between releases.
Authentication, automated backup/restore and migration from existing registers
are pending. Use a trusted private environment for evaluation.

A CLI for managing tasks, checking Git repositories, and scaffolding new projects from the terminal.

zt has two runtime components. The service stores projects, tasks and change
history in PostgreSQL and serves the v1 OpenAPI API. The CLI connects to that
service from any machine. Task commands are implemented. Repository checks and
project scaffolding are planned.

## Service

Install Docker with Compose, Make and Python 3. Create local configuration, then build
and start the service.

```sh
make configure
# Review .env for this installation.
make deploy
make status
```

Configuration creates a mode-600 `.env` with a random database password.
Set `POSTGRES_USER` and `POSTGRES_DB` in the environment file to choose the
database role and database name. Both default to `zt`. The API, migration job
and database health check use the same values. These settings initialize a new
database volume. For an existing volume, rename the role or database in
PostgreSQL before updating the corresponding setting.

Existing configuration is preserved. `ENV_FILE=/path/to/settings.env` selects
a different local configuration file. Docker builds exclude environment files,
Git metadata and local data. Application images run as an unprivileged user.

The API binds to `127.0.0.1:8000` by default. For remote clients, configure
`ZT_BIND_ADDRESS` with the server's private interface address and set each
client's `ZT_API_ORIGIN` to the reachable service URL. Application authentication
is pending, so deploy on a trusted private network. Google or Microsoft sign-in
and revocable API tokens are planned.

Create your first project through the administrative container.

```sh
./scripts/compose run --rm --no-deps migrate   python -m zt_service.db project-add example "Example project" --prefix TASK --category General
```

Project categories are General, Products and Labs. An optional `--priority`
accepts P1, P2 or P3. Task numbers share a counter for each prefix.

`make deploy` builds the service image, waits for PostgreSQL, runs migrations,
and waits for API health. Migrations record their checksum and safely skip
already-applied versions. The database lives in a named volume on an internal
network. Only the API publishes a port.

```sh
make logs          # Follow API logs
make migrate       # Apply database migrations
make down          # Stop the stack and retain database storage
make deploy        # Start again with the stored data
```

Keep the deployment's Compose project name stable to reuse its database volume.
Changing a password in `.env` after initialization also requires rotating the
existing database role's password. Backup and restore automation is pending.
Use `GET /healthz` for readiness and `GET /v1/openapi.json` for the contract.

## CLI

Install Python 3.12 or newer and uv. The installation is isolated from other
Python applications.

```sh
make install-cli
export ZT_API_ORIGIN=http://localhost:8000
zt
zt list
zt add "Review results" --project example --loe S --description "Record findings"
zt start TASK-01
zt done TASK-01
```

Run `uv tool update-shell` if the installation directory is missing from PATH.
Use `zt task <command>` for the same commands with the explicit task prefix.
The queue is printed as a plain table, for example,

```text
ID       STATUS  TITLE
-------  ------  ----------------------------------------
TASK-01  Now     Review results
TASK-02  Next    Document findings
```

Lists support `--all`, `--project-id`, `--limit` and `--cursor`. When more
results exist, the CLI prints the next-page command.

For a container-only client, build its separate image and install the launcher.

```sh
make build-cli
make install-container
export ZT_API_ORIGIN=http://private-service-address:8000
zt list
```

`BIN_DIR` controls the launcher installation directory. The default is
`~/.local/bin`. The launcher preserves terminal interactivity and forwards
only CLI configuration. `ZT_CLI_IMAGE` selects its image, and
`ZT_DOCKER_NETWORK` selects its Docker network. A service bound only to the
host loopback is accessible through the native CLI. To use the container CLI
on Linux with that service, set `ZT_DOCKER_NETWORK=host`. For remote services,
the default bridge network works with a reachable private address.

Store real hostnames, paths and credentials in ignored local environment files
or a deployment secret store. The CLI reads its environment. Load trusted local
files explicitly when desired.

```sh
set -a
. ./.env
set +a
```

Status changes send the observed revision. After a conflict, the CLI displays
the latest task for review. A lost write response gets one retry with the same
idempotency key. If both attempts fail, inspect the queue before resubmitting.

## Build and verify

```sh
make build         # Build separate zt-cli and zt-service images
make test          # Full quality checks and covered PostgreSQL integration suite
make test-unit     # Fast tests without starting Docker
make format        # Apply formatting and automatic lint fixes
make test-deployment
```

The deployment test creates an isolated Compose project with a random password
and an ephemeral local port. It runs the 14 API fixture exchanges, concurrent
writes, conflict and dependency rollback checks, the CLI container, and
persistence checks across container recreation. It removes its test resources.

Images pin the Python and PostgreSQL base digests. Python dependencies use
`uv.lock`. The runtime service uses FastAPI, Pydantic v2, asyncpg and Uvicorn.
The CLI uses Typer. Loguru records service lifecycle and sanitized database
failures; request bodies and connection credentials are excluded from logs. The initial write path serializes
mutations within PostgreSQL to keep ID allocation, dependency validation,
history and replay records atomic across workers.

The canonical contract and schema are in `api/openapi.yaml` and
`schema/001_initial.sql`. Their packaged copies under `src/zt_service/resources`
are checked for consistency. Fixture data is synthetic. Migration
`002_table_documentation.sql` documents each table in PostgreSQL metadata
while preserving the already-applied initial migration checksum.

Licensed under the MIT license.

## Verification scope

CI runs Ruff lint and format checks, Mypy type checks, 100% docstring
coverage checks, Bandit and pip-audit. Pytest and pytest-asyncio exercise the
CLI, validation boundaries and asynchronous service. Pytest-cov measures line
and branch coverage across unit tests and in-process FastAPI requests backed
by the disposable PostgreSQL database. The combined coverage gate is 95%.

The deployment suite also runs the frozen contract fixtures through Uvicorn,
tests simultaneous client writes, and recreates the containers to verify
persistence. Regression cases cover pagination, status transitions, metadata,
conflicts, idempotent retry, failed migration rollback, migration checksum
validation, dependency cycles, literal SQL-like inputs, bounded JSON bodies,
integer boundaries, terminal control characters and redacted errors.

`make test` runs the full gate and requires Docker, Compose, Python and uv.
`make test-unit` provides fast feedback and skips cases requiring the disposable
database. `make check` is an alias for `make test`. Coverage artifacts from
the full suite are saved by CI.

Load testing, authorization testing, external penetration testing and additional
runtime platforms remain pending. Authentication and authorization require
their own tests when implemented.
The current Compose setup shares the PostgreSQL bootstrap role with the API
and migration job. Separating a restricted application role from the migration
role is also pending before production hardening.

## Releases and deployment

Publishing a GitHub release triggers the container publication workflow.
The tag must be `v<version>` matching `pyproject.toml`, and its commit must
belong to `main`. The workflow reruns quality and deployment checks before
publishing separate `ghcr.io/<owner>/<repository>-service` and
`ghcr.io/<owner>/<repository>-cli` images. Each gets a version tag and a
commit-SHA tag, source metadata, a software bill of materials and build
provenance. Currently published builds target Linux amd64.

The publish job uses GitHub's temporary token with package-write permission.
GHCR images follow repository visibility. Keep images private for a private
repository. For a public repository, make the images public and verify an
anonymous pull. GHCR initially creates private packages even for public
repositories, so verify package visibility after first publication and whenever
the repository visibility changes.

Use the digest references recorded in the workflow summary to select a release
in the deployment's local environment file.

```dotenv
ZT_SERVICE_IMAGE=ghcr.io/<owner>/<repository>-service@sha256:<digest>
ZT_CLI_IMAGE=ghcr.io/<owner>/<repository>-cli@sha256:<digest>
```

`make deploy-release` pulls and starts the selected service image, runs its
migration job, and waits for readiness. On clients, export `ZT_CLI_IMAGE`
before running the container launcher. Credentials for private registry pulls
belong in the host's credential store.

Before an upgrade, retain the previous digest and take a database backup.
Rollback uses the previous digest only when the database schema is compatible;
otherwise restore a verified backup to a separate database before switching.
Automated restore verification is still pending. Publication and deployment
are separate steps, so a GitHub release alone does not change a running host.

## Troubleshooting

- A 503 health response means the database is unavailable or its migration
  record is missing. Check `make status`, `make logs`, and
  `./scripts/compose logs migrate`.
- A CLI connection error means the configured origin is unreachable. Verify
  `ZT_API_ORIGIN`, the private bind address, and container networking.
- A 412 response means another edit changed the task. Review the latest task
  before retrying the command.
- A migration checksum mismatch means an applied SQL file changed. Restore the
  original migration and add a new migration for the intended schema change.
- A private GHCR pull failure requires registry login and package read access.
