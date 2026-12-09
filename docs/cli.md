# CLI

Install Python 3.12 or newer and uv. The installation is isolated from other
Python applications.

```sh
make install-cli
export ZT_API_ORIGIN=http://localhost:8000
zt
zt list
zt add "Review results" --project example --loe S --description "Record
findings"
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
