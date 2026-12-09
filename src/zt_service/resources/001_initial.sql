-- Proposed v1 baseline. Apply to an empty PostgreSQL database.
BEGIN;

CREATE DOMAIN zt_priority AS text CHECK (VALUE IN ('P1', 'P2', 'P3'));

CREATE TABLE task_prefixes (
    prefix text PRIMARY KEY CHECK (btrim(prefix) <> ''),
    last_suffix bigint NOT NULL DEFAULT 0 CHECK (last_suffix >= 0)
);

CREATE TABLE projects (
    id text COLLATE "C" PRIMARY KEY,
    name text NOT NULL CHECK (btrim(name) <> ''),
    category text NOT NULL CHECK (category IN ('General', 'Products', 'Labs')),
    priority zt_priority,
    task_prefix text NOT NULL REFERENCES task_prefixes(prefix)
);

CREATE TABLE tasks (
    id text COLLATE "C" PRIMARY KEY,
    project_id text COLLATE "C" NOT NULL REFERENCES projects(id),
    title text NOT NULL CHECK (title ~ '[^[:space:]]' AND title !~ E'[\r\n]'),
    description text NOT NULL CHECK (description ~ '[^[:space:]]'),
    loe text NOT NULL CHECK (loe IN ('XS', 'S', 'M', 'L', 'XL', 'TBD')),
    status text NOT NULL DEFAULT 'Next' CHECK (status IN ('Now', 'Next', 'Backburner', 'Done')),
    priority zt_priority,
    revision bigint NOT NULL DEFAULT 1 CHECK (revision > 0),
    notes text[] NOT NULL DEFAULT '{}'
);

CREATE INDEX tasks_project_id_id ON tasks (project_id, id);
CREATE INDEX tasks_status_id ON tasks (status, id);

CREATE TABLE task_sources (
    task_id text COLLATE "C" NOT NULL REFERENCES tasks(id),
    position integer NOT NULL CHECK (position >= 0),
    label text NOT NULL,
    href text NOT NULL,
    PRIMARY KEY (task_id, position)
);

CREATE TABLE task_dependencies (
    task_id text COLLATE "C" NOT NULL REFERENCES tasks(id),
    depends_on text COLLATE "C" NOT NULL REFERENCES tasks(id),
    PRIMARY KEY (task_id, depends_on),
    CHECK (task_id <> depends_on)
);

CREATE TABLE task_history (
    task_id text COLLATE "C" NOT NULL REFERENCES tasks(id),
    revision bigint NOT NULL CHECK (revision > 0),
    at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    action text NOT NULL CHECK (action IN ('created', 'updated', 'imported')),
    origin text NOT NULL,
    task jsonb NOT NULL CHECK (jsonb_typeof(task) = 'object'),
    PRIMARY KEY (task_id, revision)
);

CREATE TABLE idempotency_records (
    key uuid PRIMARY KEY,
    method text NOT NULL CHECK (method IN ('POST', 'PATCH')),
    path text NOT NULL,
    request_body jsonb NOT NULL,
    if_match bigint CHECK (if_match > 0),
    response_status integer NOT NULL,
    response_body jsonb NOT NULL,
    response_etag text NOT NULL,
    response_location text,
    CHECK ((method = 'POST' AND if_match IS NULL AND response_status = 201 AND response_location IS NOT NULL)
        OR (method = 'PATCH' AND if_match IS NOT NULL AND response_status = 200 AND response_location IS NULL))
);

COMMIT;
