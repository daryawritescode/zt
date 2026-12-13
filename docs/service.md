# Service

Install Docker with Compose, Make and Python 3. Create local configuration, then
build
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
client's `ZT_API_ORIGIN` to the reachable service URL. Application
authentication
is pending, so deploy on a trusted private network. Google or Microsoft sign-in
and revocable API tokens are planned.

Create your first project through the administrative container.

```sh
./scripts/compose.sh run --rm --no-deps migrate \
  python -m zt_service.db project-add example "Example project" \
  --prefix TASK --category General
```

Project categories are General, Products and Labs. An optional `--priority`
accepts P1, P2 or P3. Task numbers share a counter for each prefix.

Set the installation identity once after migration. Supply only the fields you
want to change; omitted fields retain their current values.

```sh
./scripts/compose.sh run --rm --no-deps migrate \
  python -m zt_service.db instance-set \
  --company-name "Zavtra" --admin-email "admin@example.com" \
  --instance-name "Zavtra Ops" --project-name "Operations"
```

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

## Troubleshooting

- A 503 health response means the database is unavailable or its migration
  record is missing. Check `make status`, `make logs`, and
  `./scripts/compose.sh logs migrate`.
- A CLI connection error means the configured origin is unreachable. Verify
  `ZT_API_ORIGIN`, the private bind address, and container networking.
- A 412 response means another edit changed the task. Review the latest task
  before retrying the command.
- A migration checksum mismatch means an applied SQL file changed. Restore the
  original migration and add a new migration for the intended schema change.
- A private GHCR pull failure requires registry login and package read access.
