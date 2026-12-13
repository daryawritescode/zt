# zt

[![Checks](https://github.com/daryawritescode/zt/actions/workflows/ci.yml/badge.svg)](https://github.com/daryawritescode/zt/actions/workflows/ci.yml)

**In development.** zt is a self-hosted task register with a PostgreSQL-backed
HTTP service and a command-line client. The service is the source of truth; the
CLI can run on another machine and connect over a private network.

> The API, schema and CLI may change between releases. Authentication, automated
> backups and restore verification are not implemented. Use only on a trusted
> private network until those release requirements are complete.

## Features

- Manage projects and tasks through a versioned OpenAPI 3.1 API.
- Create tasks, browse filtered/paginated queues, and move tasks between Now,
  Next, Backburner and Done.
- Preserve task history and dependencies in PostgreSQL.
- Protect updates with revision checks; make retried writes idempotent.
- Run the API and database with Docker Compose; use the CLI natively or in its
  own container.

Repository checks and project scaffolding are planned; task commands are
implemented.

## Quick start

Requirements: Docker Engine with Compose v2, Make, Python 3.12 or newer, and
[uv](https://docs.astral.sh/uv/).

```sh
make configure       # Create a private local .env with a random DB password
make deploy          # Build images, migrate PostgreSQL and start the API
```

Create at least one project before adding tasks. The administrative command
runs inside the migration image after the service is healthy:

```sh
./scripts/compose.sh run --rm --no-deps migrate \
  python -m zt_service.db project-add example "Example project" \
  --prefix TASK --category General
```

Install the native CLI, set its service URL for this shell, and start it:

```sh
make install-cli
export ZT_API_ORIGIN=http://localhost:8000
zt
```

In the interactive prompt, enter `add`, `list`, `start`, `defer`, `hold`, or
`done`. You can also use direct commands:

```sh
zt list
zt add "Review results" --project example --loe S \
  --description "Record findings"
zt start TASK-01
zt done TASK-01
```

See [Service setup](docs/service.md) and [CLI usage](docs/cli.md) for complete
instructions. Build the docs site with `make docs` and preview it with
`./scripts/docs.sh serve`.

Each service database has one `instance_metadata` row for the operating
company, administrative contact, instance label and primary project. Set it
once per installation with `instance-set` after deployment.

## Configuration

`make configure` creates `.env` with mode `0600`; secrets and machine-specific
settings stay in that ignored file. Copy `.env.example` only when you need to
prepare configuration manually. `ENV_FILE=/path/to/settings.env` selects a
different Compose environment file.

| Setting | Default | Purpose |
| --- | --- | --- |
| `POSTGRES_USER` | `zt` | Initial PostgreSQL role |
| `POSTGRES_DB` | `zt` | Initial database name |
| `POSTGRES_PASSWORD` | generated | Database password |
| `ZT_BIND_ADDRESS` | `127.0.0.1` | Host interface for the API |
| `ZT_PORT` | `8000` | Host port for the API |
| `ZT_API_ORIGIN` | unset | Service URL used by CLI clients |

The database name and role initialize a new volume. Changing them later requires
migrating the existing PostgreSQL role/database. Rotating the password also
requires changing it in the existing database. Keep the Compose project name
stable to reuse its named data volume. Back up data before upgrades.

## API and database

The API contract is maintained in [`api/openapi.yaml`](api/openapi.yaml) and
served at `GET /v1/openapi.json`. Readiness is `GET /healthz`. PostgreSQL schema
is defined by ordered, checksum-verified SQL migrations in `schema/`; see the
[architecture guide](docs/architecture.md) for table descriptions and write
invariants. Do not edit an applied migration; add a new numbered migration.

Only the API publishes a host port. PostgreSQL is on an internal Compose
network, and the application containers run as a non-root user with reduced
capabilities. Authentication has not been implemented, so do not expose this
service to an untrusted network.

## Development

```sh
make install          # Sync locked application and development dependencies
make test-unit        # Fast tests; database-backed cases are skipped
make typecheck        # Strict Mypy across source and tests
make lint             # Ruff lint/format, types and docstring checks
make audit            # Bandit and dependency audit
make docs             # Markdown, docstrings and strict site build
make test-deployment  # Isolated Docker/PostgreSQL integration run
make test             # All checks, integration tests and package build
make check            # Alias for make test
make format           # Apply Ruff formatting and safe lint fixes
```

The full test gate requires Docker and Compose. It uses an isolated project and
temporary database, exercises OpenAPI fixtures through Uvicorn, checks
concurrent writes and persistence across container recreation, then removes its
test resources. It does not touch the normal service volume.

CI runs quality and deployment jobs on pull requests. Checks include Ruff,
strict Mypy for source and tests, 100% implementation docstring coverage,
Bandit, pip-audit, OpenAPI fixtures, tests, Markdown lint, a strict Zensical
build, and distributable builds. The latest full run passed 98 tests at 98.47%
line/branch coverage; coverage is evidence, not a correctness guarantee.

Read [development and verification details](docs/development.md) before
contributing. Follow the MIT license in [`LICENSE`](LICENSE).

## Container images and releases

A published GitHub release builds separate service and CLI images from named
targets in [`docker/Dockerfile`](docker/Dockerfile). Images are tagged with the
release version and commit, and include an SBOM and build provenance. Use image
digests from the workflow summary for deployment. GHCR visibility must follow
repository visibility: private for private repositories, public for public
repositories. Verify package visibility after first publication.

No release images have been published yet. Linux amd64 is the only intended
initial platform; other platforms need verification. See the
[release guide](docs/releases.md).

## Project status

Authentication and authorization, restricted application database roles,
automated backup and tested restore, load/retention testing, first GHCR
publication verification, and additional platform verification remain before
production release. See [development and verification](docs/development.md) and
the [merge policy](docs/governance.md).

## License

zt is available under the MIT License. Copyright © 2026 Darya Lebedeva
<daryawritescode@gmail.com>. See [`LICENSE`](LICENSE) for the full text.
