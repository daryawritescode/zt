# zt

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
make test          # Unit tests and contract validation
make test-deployment
```

The deployment test creates an isolated Compose project with a random password
and an ephemeral local port. It runs the 14 API fixture exchanges, concurrent
writes, conflict and dependency rollback checks, the CLI container, and
persistence checks across container recreation. It removes its test resources.

Images pin the Python and PostgreSQL base digests. Python dependencies use
`uv.lock`. The runtime service uses Gunicorn. The initial write path serializes
mutations within PostgreSQL to keep ID allocation, dependency validation,
history and replay records atomic across workers.

The canonical contract and schema are in `api/openapi.yaml` and
`schema/001_initial.sql`. Their packaged copies under `src/zt_service/resources`
are checked for consistency. Fixture data is synthetic.

Licensed under the MIT license.
