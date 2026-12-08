"""HTTP implementation of the v1 task contract."""

import base64
import json
import re
from uuid import UUID

import psycopg
import yaml
from flask import Flask, jsonify, request
from jsonschema import Draft202012Validator, ValidationError
from psycopg import sql
from psycopg.types.json import Jsonb
from werkzeug.exceptions import BadRequest, RequestEntityTooLarge, UnsupportedMediaType

from .db import RESOURCES, connect

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024
SPEC = yaml.safe_load(RESOURCES.joinpath("openapi.yaml").read_text())
VALIDATOR = Draft202012Validator(SPEC)


class Problem(Exception):
    def __init__(self, status, code, message, **details):
        self.status = status
        self.body = {"error": {"code": code, "message": message, **details}}


@app.errorhandler(Problem)
def problem(error):
    return jsonify(error.body), error.status


@app.errorhandler(psycopg.OperationalError)
def unavailable(error):
    return jsonify(error={"code": "service_unavailable", "message": "Database unavailable"}), 503


@app.errorhandler(psycopg.DataError)
@app.errorhandler(psycopg.IntegrityError)
def integrity(error):
    return jsonify(
        error={"code": "validation_error", "message": "Invalid resource or dependency"}
    ), 422


@app.errorhandler(RequestEntityTooLarge)
def too_large(error):
    return jsonify(error={"code": "invalid_request", "message": "Request body exceeds 1 MiB"}), 413


def invalid(message):
    raise Problem(400, "invalid_request", message)


def task(db, identifier):
    value = db.execute("SELECT * FROM tasks WHERE id = %s", (identifier,)).fetchone()
    if value is None:
        raise Problem(404, "not_found", "Task not found")
    value["sources"] = [
        dict(label=r["label"], href=r["href"])
        for r in db.execute(
            "SELECT label, href FROM task_sources WHERE task_id = %s ORDER BY position",
            (identifier,),
        )
    ]
    value["dependencies"] = [
        r["depends_on"]
        for r in db.execute(
            "SELECT depends_on FROM task_dependencies WHERE task_id = %s ORDER BY depends_on",
            (identifier,),
        )
    ]
    return value


def pagination(allowed):
    params = request.args.to_dict()
    if params.keys() - allowed - {"limit", "cursor"} or any(
        len(v) != 1 for _, v in request.args.lists()
    ):
        invalid("Unknown or repeated filter")
    try:
        limit = int(params.pop("limit", "50"))
        if not 1 <= limit <= 100:
            raise ValueError()
        encoded = params.pop("cursor", None)
        cursor = json.loads(base64.urlsafe_b64decode(encoded).decode()) if encoded else None
        if encoded and (
            not isinstance(cursor, dict) or set(cursor) != {"filters", "path", "after"}
        ):
            raise ValueError()
        if cursor and (cursor["filters"] != params or cursor["path"] != request.path):
            raise ValueError()
    except (ValueError, KeyError, TypeError):
        invalid("Invalid limit or cursor")
    if cursor and not request.path.endswith("/history") and not isinstance(cursor["after"], str):
        invalid("Invalid cursor")
    return params, limit, cursor["after"] if cursor else None


def page(items, limit, filters, key):
    more = len(items) > limit
    items = items[:limit]
    cursor = None
    if more:
        data = {"filters": filters, "path": request.path, "after": items[-1][key]}
        cursor = base64.urlsafe_b64encode(json.dumps(data).encode()).decode()
    return {"items": items, "next_cursor": cursor}


@app.get("/healthz")
def health():
    with connect() as db:
        try:
            row = db.execute(
                "SELECT version FROM schema_migrations WHERE version = '001'"
            ).fetchone()
        except psycopg.errors.UndefinedTable:
            raise Problem(503, "service_unavailable", "Database migrations pending") from None
        if row is None:
            raise Problem(503, "service_unavailable", "Database migrations pending")
    return {"status": "ok"}


@app.get("/v1/openapi.json")
def openapi():
    return SPEC


@app.get("/v1/projects")
def projects():
    filters, limit, after = pagination({"category"})
    if "category" in filters and filters["category"] not in ("General", "Products", "Labs"):
        invalid("Invalid category")
    with connect() as db:
        rows = db.execute(
            "SELECT * FROM projects WHERE (%s::text IS NULL OR category = %s) "
            "AND (%s::text IS NULL OR id > %s) ORDER BY id LIMIT %s",
            (filters.get("category"), filters.get("category"), after, after, limit + 1),
        ).fetchall()
    return page(rows, limit, filters, "id")


@app.get("/v1/projects/<identifier>")
def project(identifier):
    with connect() as db:
        row = db.execute("SELECT * FROM projects WHERE id = %s", (identifier,)).fetchone()
    if row is None:
        raise Problem(404, "not_found", "Project not found")
    return row


@app.get("/v1/tasks")
def tasks():
    filters, limit, after = pagination({"project_id", "status", "priority", "loe", "q"})
    clauses, values = [], []
    for name in ("project_id", "priority", "loe"):
        if name in filters:
            enum = {"priority": ["P1", "P2", "P3"], "loe": ["XS", "S", "M", "L", "XL", "TBD"]}.get(
                name
            )
            if enum and filters[name] not in enum:
                invalid("Invalid " + name)
            clauses.append(sql.SQL("{} = %s").format(sql.Identifier(name)))
            values.append(filters[name])
    if "status" in filters:
        statuses = filters["status"].split(",")
        if any(s not in ("Now", "Next", "Backburner", "Done") for s in statuses):
            invalid("Invalid status")
        clauses.append(sql.SQL("status = ANY(%s)"))
        values.append(statuses)
    if "q" in filters:
        clauses.append(
            sql.SQL("(strpos(lower(id), lower(%s)) > 0 OR strpos(lower(title), lower(%s)) > 0)")
        )
        values.extend([filters["q"]] * 2)
    if after:
        clauses.append(sql.SQL("id > %s"))
        values.append(after)
    where = sql.SQL(" AND ").join(clauses) if clauses else sql.SQL("TRUE")
    with connect() as db:
        # Keep task rows and child records in a consistent read snapshot.
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        ids = db.execute(
            sql.SQL("SELECT id FROM tasks WHERE {} ORDER BY id LIMIT %s").format(where),
            [*values, limit + 1],
        ).fetchall()
        rows = [task(db, r["id"]) for r in ids]
    return page(rows, limit, filters, "id")


@app.get("/v1/tasks/<identifier>")
def get_task(identifier):
    with connect() as db:
        db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ")
        value = task(db, identifier)
    return value, 200, {"ETag": f'"{value["revision"]}"'}


@app.get("/v1/tasks/<identifier>/history")
def history(identifier):
    filters, limit, after = pagination(set())
    if after is not None and (type(after) is not int or not 1 <= after <= 9223372036854775807):
        invalid("Invalid history cursor")
    with connect() as db:
        task(db, identifier)
        rows = db.execute(
            "SELECT revision, at, action, origin, task FROM task_history "
            "WHERE task_id = %s AND revision > %s ORDER BY revision LIMIT %s",
            (identifier, after or 0, limit + 1),
        ).fetchall()
        for row in rows:
            row["at"] = row["at"].isoformat()
    return page(rows, limit, filters, "revision")


def save_task(db, value):
    identifier = value["id"]
    scalar = {k: v for k, v in value.items() if k not in ("sources", "dependencies")}
    columns = list(scalar)
    db.execute(
        sql.SQL("INSERT INTO tasks ({}) VALUES ({}) ON CONFLICT (id) DO UPDATE SET {}").format(
            sql.SQL(",").join(map(sql.Identifier, columns)),
            sql.SQL(",").join(sql.Placeholder() for _ in columns),
            sql.SQL(",").join(
                sql.SQL("{} = EXCLUDED.{}").format(sql.Identifier(c), sql.Identifier(c))
                for c in columns
                if c != "id"
            ),
        ),
        list(scalar.values()),
    )
    db.execute("DELETE FROM task_sources WHERE task_id = %s", (identifier,))
    for position, source in enumerate(value["sources"]):
        db.execute(
            "INSERT INTO task_sources VALUES (%s,%s,%s,%s)",
            (identifier, position, source["label"], source["href"]),
        )
    db.execute("DELETE FROM task_dependencies WHERE task_id = %s", (identifier,))
    for dependency in value["dependencies"]:
        db.execute("INSERT INTO task_dependencies VALUES (%s,%s)", (identifier, dependency))
    cycle = db.execute(
        "WITH RECURSIVE reachable(id) AS (SELECT depends_on FROM task_dependencies WHERE task_id = %s "
        "UNION SELECT d.depends_on FROM task_dependencies d JOIN reachable r ON d.task_id = r.id) "
        "SELECT 1 FROM reachable WHERE id = %s",
        (identifier, identifier),
    ).fetchone()
    if cycle:
        raise Problem(422, "validation_error", "Dependency cycle")


@app.post("/v1/tasks")
@app.patch("/v1/tasks/<identifier>")
def write(identifier=None):
    try:
        key = UUID(request.headers.get("Idempotency-Key", ""))
    except ValueError:
        invalid("Supply an Idempotency-Key UUID")
    revision = None
    if identifier is not None:
        header = request.headers.get("If-Match")
        if header is None:
            raise Problem(428, "precondition_required", "Supply If-Match")
        if len(header) > 21 or not re.fullmatch(r'"[1-9][0-9]*"', header):
            invalid("Invalid If-Match")
        revision = int(header.strip('"'))
        if revision > 9223372036854775807:
            invalid("Invalid If-Match")
    try:
        body = request.get_json()
    except (BadRequest, UnsupportedMediaType):
        invalid("Supply JSON")
    schema = "CreateTask" if identifier is None else "PatchTask"
    try:
        VALIDATOR.evolve(schema=SPEC["components"]["schemas"][schema]).validate(body)
    except ValidationError:
        raise Problem(422, "validation_error", "Invalid task values") from None
    with connect() as db:
        # Serialize writes for graph validation, replay keys and prefix allocation.
        # Reads remain concurrent. This is sufficient for the initial task service.
        db.execute("SELECT pg_advisory_xact_lock(927402)")
        replay = db.execute("SELECT * FROM idempotency_records WHERE key = %s", (key,)).fetchone()
        if replay:
            if (replay["method"], replay["path"], replay["request_body"], replay["if_match"]) != (
                request.method,
                request.path,
                body,
                revision,
            ):
                raise Problem(409, "idempotency_conflict", "Key already used")
            headers = {"ETag": replay["response_etag"]}
            if replay["response_location"]:
                headers["Location"] = replay["response_location"]
            return replay["response_body"], replay["response_status"], headers
        creating = identifier is None
        if creating:
            project = db.execute(
                "SELECT task_prefix FROM projects WHERE id = %s", (body["project_id"],)
            ).fetchone()
            if project is None:
                raise Problem(422, "validation_error", "Unknown project")
            prefix = project["task_prefix"]
            counter = db.execute(
                "UPDATE task_prefixes SET last_suffix = last_suffix + 1 WHERE prefix = %s "
                "RETURNING last_suffix",
                (prefix,),
            ).fetchone()["last_suffix"]
            identifier = f"{prefix}-{counter:02d}"
            value = dict(status="Next", priority=None, notes=[], sources=[], dependencies=[])
            value.update(body)
            value.update(id=identifier, revision=1)
            changed = True
        else:
            value = task(db, identifier)
            if value["revision"] != revision:
                raise Problem(
                    412, "stale_revision", "Task has changed", current_revision=value["revision"]
                )
            changed = any(value[k] != v for k, v in body.items())
            value.update(body)
            if changed:
                value["revision"] += 1
        if changed:
            save_task(db, value)
            db.execute(
                "INSERT INTO task_history (task_id, revision, action, origin, task) VALUES (%s,%s,%s,'api',%s)",
                (identifier, value["revision"], "created" if creating else "updated", Jsonb(value)),
            )
        status = 201 if creating else 200
        etag = f'"{value["revision"]}"'
        location = f"/v1/tasks/{identifier}" if creating else None
        db.execute(
            "INSERT INTO idempotency_records VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                key,
                request.method,
                request.path,
                Jsonb(body),
                revision,
                status,
                Jsonb(value),
                etag,
                location,
            ),
        )
    headers = {"ETag": etag}
    if location:
        headers["Location"] = location
    return value, status, headers
