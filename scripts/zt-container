#!/bin/sh
set -eu
# Only CLI configuration is forwarded. Load local environment settings before running.
: "${ZT_API_ORIGIN:?Set ZT_API_ORIGIN to the service URL}"
set -- docker run --rm -i --network "${ZT_DOCKER_NETWORK:-bridge}" --read-only --tmpfs /tmp --cap-drop ALL \
    --security-opt no-new-privileges:true \
    --add-host host.docker.internal:host-gateway \
    -e ZT_API_ORIGIN "${ZT_CLI_IMAGE:-zt-cli:0.1.0}" "$@"
# Insert terminal options immediately after docker run.
if [ -t 0 ] && [ -t 1 ]; then
    shift 2
    set -- docker run -t "$@"
fi
exec "$@"
