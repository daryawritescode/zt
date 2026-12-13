# zt

**In development.** The API, database schema and CLI may change between
releases.
Authentication, automated backup/restore and migration from existing registers
are pending. Use a trusted private environment for evaluation.

A CLI for managing tasks, checking Git repositories, and scaffolding new
projects from the terminal.

zt has two runtime components. The service stores projects, tasks and change
history in PostgreSQL and serves the v1 OpenAPI API. The CLI connects to that
service from any machine. Task commands are implemented. Repository checks and
project scaffolding are planned.

## Getting started

```sh
make configure
make deploy
make install-cli
export ZT_API_ORIGIN=http://localhost:8000
zt
```

Each service database has one `instance_metadata` row for the operating
company, administrative contact, instance label and primary project. Set it
once per installation with `instance-set` after deployment.

Read the [documentation](docs/index.md) for project setup, configuration,
CLI usage, API and schema details, testing and releases.
Build the documentation locally with `make docs`, or preview it with
`./scripts/docs.sh serve`. A hosted documentation site is not yet published.

Run `make test` for the full quality and deployment gate; Docker is required.
Use `make test-unit` for quick feedback and `make format` to format Python.

Licensed under the MIT license.
