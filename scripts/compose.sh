#!/bin/sh
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
config=${ENV_FILE:-"$root/.env"}
exec docker compose --project-directory "$root" --env-file "$config" -f "$root/compose.yaml" "$@"
