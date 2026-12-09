"""Administrative operations and immutable migration behavior against PostgreSQL."""

import argparse
import sys
from pathlib import Path
from unittest.mock import AsyncMock
from uuid import uuid4

import asyncpg
import httpx
import pytest

from zt_service import db


async def test_migrations_and_comments(database_client: httpx.AsyncClient) -> None:
    """Reapply migrations safely and expose table descriptions through PostgreSQL metadata."""
    await db.migrate()
    async with db.connect() as connection:
        count = await connection.fetchval("SELECT count(*) FROM schema_migrations")
        description = await connection.fetchval("SELECT obj_description('tasks'::regclass)")
    assert count == 2
    assert "revision" in description


async def test_changed_migration_rejected(
    database_client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Reject an edited applied migration and preserve the committed schema metadata."""
    for path in db.RESOURCES.iterdir():
        if path.name.endswith(".sql"):
            (tmp_path / path.name).write_text(path.read_text())
    with (tmp_path / "001_initial.sql").open("a") as file:
        file.write("\n-- changed after application\n")
    monkeypatch.setattr(db, "RESOURCES", tmp_path)
    with pytest.raises(ValueError, match="checksum"):
        await db.migrate()
    async with db.connect() as connection:
        assert await connection.fetchval("SELECT count(*) FROM schema_migrations") == 2


async def test_failed_migration_rolls_back(
    database_client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Rollback both schema changes and migration records when a new SQL file fails."""
    for path in db.RESOURCES.iterdir():
        if path.name.endswith(".sql"):
            (tmp_path / path.name).write_text(path.read_text())
    (tmp_path / "003_failure.sql").write_text(
        "CREATE TABLE should_rollback (id integer); SELECT missing_column;"
    )
    monkeypatch.setattr(db, "RESOURCES", tmp_path)
    with pytest.raises(asyncpg.UndefinedColumnError):
        await db.migrate()
    async with db.connect() as connection:
        assert await connection.fetchval("SELECT to_regclass('should_rollback')") is None
        assert await connection.fetchval("SELECT count(*) FROM schema_migrations") == 2


async def test_admin_project_creation(database_client: httpx.AsyncClient) -> None:
    """Create a project through administration and confirm the API can retrieve its values."""
    identifier = "project-" + uuid4().hex
    await db.add_project(
        argparse.Namespace(
            id=identifier, name="New project", prefix="NEW", category="General", priority="P2"
        )
    )
    response = await database_client.get("/v1/projects/" + identifier)
    assert response.json()["priority"] == "P2"
    with pytest.raises(asyncpg.UniqueViolationError):
        await db.add_project(
            argparse.Namespace(
                id=identifier, name="Duplicate", prefix="DUP", category="General", priority=None
            )
        )
    async with db.connect() as connection:
        assert (
            await connection.fetchval("SELECT prefix FROM task_prefixes WHERE prefix='DUP'") is None
        )


def test_admin_command_dispatch(monkeypatch: pytest.MonkeyPatch) -> None:
    """Dispatch migration and project commands through the administration entry point."""
    migrate = AsyncMock()
    add = AsyncMock()
    monkeypatch.setattr(db, "migrate", migrate)
    monkeypatch.setattr(db, "add_project", add)
    monkeypatch.setattr(sys, "argv", ["zt-admin", "migrate"])
    db.main()
    migrate.assert_awaited_once()
    monkeypatch.setattr(
        sys, "argv", ["zt-admin", "project-add", "example", "Example", "--prefix", "TASK"]
    )
    db.main()
    assert add.await_args is not None
    assert add.await_args is not None
    assert add.await_args.args[0].prefix == "TASK"
