-- One row of operator-managed identity for this zt installation.
BEGIN;

CREATE TABLE instance_metadata (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    company_name text,
    admin_email text,
    instance_name text,
    project_name text,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO instance_metadata DEFAULT VALUES;

COMMENT ON TABLE instance_metadata IS
    'Operator-managed identity and contact details for this zt service instance.';
COMMENT ON COLUMN instance_metadata.singleton IS
    'Always true; enforces one metadata row per service instance.';
COMMENT ON COLUMN instance_metadata.company_name IS 'Company or organization operating this instance.';
COMMENT ON COLUMN instance_metadata.admin_email IS 'Administrative contact email for this instance.';
COMMENT ON COLUMN instance_metadata.instance_name IS 'Human-readable label distinguishing service instances.';
COMMENT ON COLUMN instance_metadata.project_name IS 'Default or primary project name for this instance.';
COMMENT ON COLUMN instance_metadata.updated_at IS 'Time the instance metadata was last changed.';

COMMIT;
