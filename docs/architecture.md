# Architecture

## Components and layout

The CLI and service are versioned together while remaining separately
installable
and deployable. The service extra adds its dependencies to the shared
distribution;
the CLI installation requires only the client dependencies. Both use Python
3.12+.

| Path | Responsibility |
| --- | --- |
| `src/zt/cli.py` | Typer command definitions and interactive workflow |
| `src/zt/api.py` | HTTP client, revision handling and retry policy |
| `src/zt/terminal.py` | Safe terminal rendering |
| `src/zt_service/app.py` | FastAPI endpoints and transactional task operations |
| `src/zt_service/models.py` | Strict Pydantic request validation |
| `src/zt_service/db.py` | Connections, migrations and administrative commands |
| `tests/zt/` | Client behavior tests |
| `tests/zt_service/` | Service validation and PostgreSQL integration tests |
| `api/` | Canonical OpenAPI contract and synthetic fixture exchanges |
| `schema/` | Ordered, immutable SQL migrations |
| `src/zt_service/resources/` | Verified packaged contract and migrations |
| `scripts/` | Local build, deployment and verification utilities |
| `tools/docs/` | Separately locked documentation tooling |
| `docs/` | Reader-facing documentation |

Small modules currently represent the CLI, API and storage boundaries. Extract
subpackages and a separate core module when their size or reuse requires it.
No machine-specific paths or company configuration belong in these packages.
Local configuration lives in ignored environment files. There is no application
configuration directory or local dataset to version yet.

## Database schema

PostgreSQL supplies transactions, constraints and cross-worker advisory locks.
The canonical DDL is `schema/001_initial.sql`; subsequent SQL files are additive
migrations. Applied migration checksums are immutable.

| Table | Purpose and relationships |
| --- | --- |
| `task_prefixes` | Shared task number counter, referenced by projects |
| `projects` | Project metadata and prefix selection |
| `instance_metadata` | Singleton company, admin contact, instance and primary project
  details |
| `tasks` | Task fields, project foreign key and optimistic revision |
| `task_sources` | Ordered references belonging to tasks |
| `task_dependencies` | Task edges, validated for cycles on writes |
| `task_history` | Immutable revision snapshots belonging to tasks |
| `idempotency_records` | Requests and responses for write replay |
| `schema_migrations` | Applied migration versions and checksums |

All writes acquire a PostgreSQL transaction advisory lock. A task, its child
records, revision snapshot and replay record commit together. A failed write
must leave all of them unchanged. This prioritizes correctness over write
throughput; load and contention testing remain pending.

Clients send UUID idempotency keys. Reuse with a different request conflicts.
Updates also require a strong revision ETag through `If-Match`. Replaying an
already committed request returns its original response, even after later edits.
Read transactions use a consistent snapshot for tasks and their child records.

## HTTP contract

The API is specified in `api/openapi.yaml` and served at `/v1/openapi.json`.
It covers projects, tasks, task history, pagination, structured errors, replay
and concurrency preconditions. `/healthz` reports database readiness.
The fixture checker validates requests and responses against this contract.

Authentication remains a TODO: Google or Microsoft sign-in and revocable API
tokens, with authorization and tests for identity and access boundaries.

## Container builds

`compose.yaml` defines the database, migration job and API service.
`docker/Dockerfile` uses named multi-stage targets to build separate CLI and
service images from a shared toolchain. Every caller selects `cli` or `service`
explicitly. Sharing the Dockerfile does not combine the two runtime containers.

Build dependencies stay in build stages. Runtime images use a non-root user,
locked Python dependencies and pinned base-image digests. The build context
allowlist excludes secrets, local data and Git history. Compose restricts
capabilities and writable paths. CI builds and exercises both images.

Published images currently target Linux amd64; other architectures require
build and runtime verification before support is claimed.
