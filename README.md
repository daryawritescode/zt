# zt

A CLI for managing tasks, checking Git repositories, and scaffolding new projects from the terminal.

The client supports project selection, bounded queues, revision-checked edits,
and a retry using the same idempotency key after a lost write response.
The server implementation and deployment packaging are pending.

## Development

Use Python 3.12 or newer.

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install -e .
cp .env.example .env
chmod 600 .env
# Edit .env for your installation, then load it in your shell.
set -a
. ./.env
set +a
zt list
zt
```

Configuration comes from environment variables. The application does not
automatically source files. Keep real credentials, hostnames and paths in
the ignored local .env file or a deployment secret store.

Validate the API contract with
`uv run --script scripts/check-contract`.
The fixtures contain synthetic data. The PostgreSQL DDL in
`schema/001_initial.sql` is the proposed initial schema.

PostgreSQL is the initial service database choice for transactional task edits,
change history and concurrent clients. Installation details are supplied by
each deployment.

Authentication with Google or Microsoft and revocable API tokens is planned.
The initial service design requires private network access.

The current implementation provides task commands. Repository checks and
project scaffolding are planned. Licensed under the MIT license.
