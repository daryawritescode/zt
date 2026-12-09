# Releases and deployment

Publishing a GitHub release triggers the container publication workflow.
The tag must be `v<version>` matching `pyproject.toml`, and its commit must
belong to `main`. The workflow reruns quality and deployment checks before
publishing separate `ghcr.io/<owner>/<repository>-service` and
`ghcr.io/<owner>/<repository>-cli` images. Each gets a version tag and a
commit-SHA tag, source metadata, a software bill of materials and build
provenance. Currently published builds target Linux amd64.

The publish job uses GitHub's temporary token with package-write permission.
GHCR images follow repository visibility. Keep images private for a private
repository. For a public repository, make the images public and verify an
anonymous pull. GHCR initially creates private packages even for public
repositories, so verify package visibility after first publication and whenever
the repository visibility changes.

Use the digest references recorded in the workflow summary to select a release
in the deployment's local environment file.

```dotenv
ZT_SERVICE_IMAGE=ghcr.io/<owner>/<repository>-service@sha256:<digest>
ZT_CLI_IMAGE=ghcr.io/<owner>/<repository>-cli@sha256:<digest>
```

`make deploy-release` pulls and starts the selected service image, runs its
migration job, and waits for readiness. On clients, export `ZT_CLI_IMAGE`
before running the container launcher. Credentials for private registry pulls
belong in the host's credential store.

Before an upgrade, retain the previous digest and take a database backup.
Rollback uses the previous digest only when the database schema is compatible;
otherwise restore a verified backup to a separate database before switching.
Automated restore verification is still pending. Publication and deployment
are separate steps, so a GitHub release alone does not change a running host.
