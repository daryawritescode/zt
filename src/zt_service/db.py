"""Async PostgreSQL connections, transactional migrations and project administration."""

import argparse
import asyncio
import hashlib
import json
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.resources import files
from typing import Any

import asyncpg

RESOURCES = files("zt_service").joinpath("resources")


async def configure_connection(connection: asyncpg.Connection) -> None:
    """Decode JSON columns into Python values and encode replay/history documents."""
    for name in ("json", "jsonb"):
        await connection.set_type_codec(
            name, encoder=json.dumps, decoder=json.loads, schema="pg_catalog"
        )


def connection_options() -> dict[str, Any]:
    """Read a DSN or standard PostgreSQL environment variables without logging secrets."""
    return {"dsn": os.environ.get("DATABASE_URL"), "timeout": 5, "command_timeout": 30}


@asynccontextmanager
async def connect() -> AsyncIterator[asyncpg.Connection]:
    """Open an administrative connection and close it on success or failure."""
    connection = await asyncpg.connect(**connection_options())
    try:
        await configure_connection(connection)
        yield connection
    finally:
        await connection.close()


async def migrate() -> None:
    """Apply ordered SQL files once, atomically, and reject changed applied migrations."""
    scripts = sorted(
        (path for path in RESOURCES.iterdir() if path.name.endswith(".sql")),
        key=lambda path: path.name,
    )
    async with connect() as db, db.transaction():
        await db.execute("SELECT pg_advisory_xact_lock(927401)")
        await db.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (version text PRIMARY KEY, checksum "
            "text NOT NULL)"
        )
        for path in scripts:
            version = path.name.split("_", 1)[0]
            script = path.read_text()
            checksum = hashlib.sha256(script.encode()).hexdigest()
            row = await db.fetchrow(
                "SELECT checksum FROM schema_migrations WHERE version = $1", version
            )
            if row:
                if row["checksum"] != checksum:
                    raise ValueError(
                        f"Migration {version} checksum differs from the applied migration"
                    )
                continue
            await db.execute(script.replace("BEGIN;", "").replace("COMMIT;", ""))
            await db.execute("INSERT INTO schema_migrations VALUES ($1, $2)", version, checksum)


async def add_project(args: argparse.Namespace) -> None:
    """Create a project and its shared prefix counter in one transaction."""
    async with connect() as db, db.transaction():
        await db.execute(
            "INSERT INTO task_prefixes (prefix) VALUES ($1) ON CONFLICT DO NOTHING", args.prefix
        )
        await db.execute(
            "INSERT INTO projects (id, name, category, task_prefix, priority) "
            "VALUES ($1,$2,$3,$4,$5)",
            args.id,
            args.name,
            args.category,
            args.prefix,
            args.priority,
        )


async def set_instance_metadata(args: argparse.Namespace) -> None:
    """Update supplied operator-managed identity fields for this service instance."""
    fields = {
        "company_name": args.company_name,
        "admin_email": args.admin_email,
        "instance_name": args.instance_name,
        "project_name": args.project_name,
    }
    supplied = {name: value.strip() for name, value in fields.items() if value is not None}
    if not supplied or any(not value for value in supplied.values()):
        raise ValueError("Supply one or more nonempty instance metadata values")
    async with connect() as db, db.transaction():
        await db.execute(
            "UPDATE instance_metadata SET "
            "company_name = COALESCE($1, company_name), "
            "admin_email = COALESCE($2, admin_email), "
            "instance_name = COALESCE($3, instance_name), "
            "project_name = COALESCE($4, project_name), "
            "updated_at = CURRENT_TIMESTAMP WHERE singleton",
            supplied.get("company_name"),
            supplied.get("admin_email"),
            supplied.get("instance_name"),
            supplied.get("project_name"),
        )


def main() -> None:
    """Parse administrative commands and run the requested asynchronous operation."""
    parser = argparse.ArgumentParser(prog="python -m zt_service.db")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate")
    project = sub.add_parser("project-add")
    project.add_argument("id")
    project.add_argument("name")
    project.add_argument("--prefix", required=True)
    project.add_argument("--category", choices=["General", "Products", "Labs"], default="General")
    project.add_argument("--priority", choices=["P1", "P2", "P3"])
    metadata = sub.add_parser("instance-set")
    metadata.add_argument("--company-name")
    metadata.add_argument("--admin-email")
    metadata.add_argument("--instance-name")
    metadata.add_argument("--project-name")
    args = parser.parse_args()
    if args.command == "migrate":
        operation = migrate()
    elif args.command == "project-add":
        operation = add_project(args)
    else:
        operation = set_instance_metadata(args)
    asyncio.run(operation)


if __name__ == "__main__":
    main()
