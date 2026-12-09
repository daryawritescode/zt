# zt

zt provides a shared task register for people working across repositories and
machines. A PostgreSQL-backed HTTP service owns tasks and history; the portable
CLI provides queue, creation and status commands. The API has a versioned
OpenAPI contract.

**In development.** Evaluate on a trusted private network. Authentication,
backup/restore automation and migration from existing registers are pending.

- [Set up and operate the service](service.md).
- [Install and use the CLI](cli.md).
- [Build, test and contribute](development.md).
- [Understand the architecture and schema](architecture.md).
- [Publish and deploy releases](releases.md).
