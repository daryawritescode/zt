"""Database setup and administrative commands."""

import argparse
import hashlib
import os
from importlib.resources import files

import psycopg
from psycopg.rows import dict_row

RESOURCES = files("zt_service").joinpath("resources")


def connect():
    url = os.environ.get("DATABASE_URL")
    if url:
        return psycopg.connect(url, row_factory=dict_row, connect_timeout=5)
    return psycopg.connect(row_factory=dict_row, connect_timeout=5)


def migrate():
    script = RESOURCES.joinpath("001_initial.sql").read_text()
    checksum = hashlib.sha256(script.encode()).hexdigest()
    with connect() as db:
        db.execute("SELECT pg_advisory_xact_lock(927401)")
        db.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (version text PRIMARY KEY, checksum text NOT NULL)"
        )
        row = db.execute("SELECT checksum FROM schema_migrations WHERE version = '001'").fetchone()
        if row:
            if row["checksum"] != checksum:
                raise ValueError("Migration 001 checksum differs from the applied migration")
            return
        db.execute(script.replace("BEGIN;", "").replace("COMMIT;", ""))
        db.execute("INSERT INTO schema_migrations VALUES ('001', %s)", (checksum,))


def main():
    parser = argparse.ArgumentParser(prog="zt-admin")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("migrate")
    project = sub.add_parser("project-add")
    project.add_argument("id")
    project.add_argument("name")
    project.add_argument("--prefix", required=True)
    project.add_argument("--category", choices=["General", "Products", "Labs"], default="General")
    project.add_argument("--priority", choices=["P1", "P2", "P3"])
    args = parser.parse_args()
    if args.command == "migrate":
        migrate()
    else:
        with connect() as db:
            db.execute(
                "INSERT INTO task_prefixes (prefix) VALUES (%s) ON CONFLICT DO NOTHING",
                (args.prefix,),
            )
            db.execute(
                "INSERT INTO projects (id, name, category, task_prefix, priority) VALUES (%s,%s,%s,%s,%s)",
                (args.id, args.name, args.category, args.prefix, args.priority),
            )


if __name__ == "__main__":
    main()
