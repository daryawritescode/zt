# Development and testing

```sh
make install       # Install locked development dependencies
make build         # Build separate zt-cli and zt-service images
make test          # Full quality and PostgreSQL integration gate
make test-unit     # Fast tests without starting Docker
make typecheck     # Strict Mypy for source and tests
make test-all      # Alias for the full test gate
make coverage      # Covered suite against disposable PostgreSQL
make audit         # Bandit and dependency auditing
make format        # Apply formatting and automatic lint fixes
make test-deployment
make docs          # Markdown, docstrings and strict site build
make package-check # Build source and wheel distributions
```

The deployment test creates an isolated Compose project with a random password
and an ephemeral local port. It runs the 14 API fixture exchanges, concurrent
writes, conflict and dependency rollback checks, the CLI container, and
persistence checks across container recreation. It removes its test resources.

Images pin the Python and PostgreSQL base digests. Python dependencies use
`uv.lock`. The runtime service uses FastAPI, Pydantic v2, asyncpg and Uvicorn.
The CLI uses Typer. Loguru records service lifecycle and sanitized database
failures; request bodies and connection credentials are excluded from logs. The
initial write path serializes
mutations within PostgreSQL to keep ID allocation, dependency validation,
history and replay records atomic across workers.

The canonical contract and schema are in `api/openapi.yaml` and
`schema/001_initial.sql`. Their packaged copies under `src/zt_service/resources`
are checked for consistency. Fixture data is synthetic. Migration
`002_table_documentation.sql` documents each table in PostgreSQL metadata
while preserving the already-applied initial migration checksum.

Licensed under the MIT license.

## Verification scope

CI runs Ruff lint and format checks, Google-style docstrings, 100% docstring
coverage checks, strict Mypy for source and tests, Markdown lint, a strict
documentation build,
Bandit and pip-audit. Pytest and pytest-asyncio exercise the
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

## Review and release gates

`./scripts/ci.sh` runs the complete local gate from a locked environment.
GitHub runs quality/package/docs checks and Docker integration checks in separate
jobs, with both required to pass before container publication.

Coverage measures owned code in `src/zt` and `src/zt_service`, including modules
not imported by a test. Test code, deployment tooling and generated documentation
are outside that denominator. The percentage does not prove behavior or security.

Before a production release, complete authentication and authorization,
restricted database roles, tested backup restoration, and workload/retention
limits. Verify the first registry publication and intended deployment platform.
Independent review is the normal requirement, particularly for migrations,
replay, history and concurrency. The temporary [solo-maintainer review
exception](governance.md) records its scope and compensating controls. Passing
automated checks does not constitute independent review.
