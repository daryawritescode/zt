-- Document the existing schema without changing the checksum of migration 001.
-- Prefixes provide one sequence shared by every project using that prefix.
COMMENT ON TABLE task_prefixes IS 'Per-prefix task number allocation, updated transactionally during creation.';
-- Projects group tasks and determine their ID prefix and default priority.
COMMENT ON TABLE projects IS 'Canonical project names, categories, priorities and task ID prefixes.';
-- Tasks hold the current revision; child collections and history change atomically.
COMMENT ON TABLE tasks IS 'Current task content and optimistic-concurrency revision.';
-- Source positions preserve the order of links supplied by the client.
COMMENT ON TABLE task_sources IS 'Ordered labels and links attached to a task.';
-- The service validates the dependency graph while holding its write lock.
COMMENT ON TABLE task_dependencies IS 'Directed dependency edges; foreign keys reject missing tasks and the service rejects cycles.';
-- History stores the full resulting representation for each effective change.
COMMENT ON TABLE task_history IS 'Append-only task snapshots with revision, timestamp, action and provenance.';
-- Replay records make committed creates and updates safe to retry after lost responses.
COMMENT ON TABLE idempotency_records IS 'Successful write request identities and exact replay responses.';
-- Migration checksums detect edits to already-applied SQL.
COMMENT ON TABLE schema_migrations IS 'Applied schema versions and immutable migration checksums.';
