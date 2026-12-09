"""PostgreSQL-backed asynchronous HTTP regression scenarios."""

import json
from typing import TypedDict, cast
from urllib.parse import urlencode
from uuid import uuid4

import httpx
import pytest


class WireObject(TypedDict, total=False):
    """Fields inspected across task, page, history and error JSON responses.

    The contract suite validates complete response schemas; this type describes
    the fields inspected by these behavioral tests without typing JSON as Any.
    """

    id: str
    title: str
    status: str
    revision: int
    notes: list[str]
    sources: list[dict[str, str]]
    priority: str | None
    items: list["WireObject"]
    next_cursor: str | None
    task: "WireObject"
    error: dict[str, str]


class TestHttp:
    """Integration scenarios running FastAPI and asyncpg against real PostgreSQL."""

    @pytest.fixture(autouse=True)
    def configure(self, database_client: httpx.AsyncClient) -> None:
        """Attach the per-test client and its live asynchronous connection pool."""
        self.client = database_client

    async def call(
        self,
        path: str,
        body: object = None,
        method: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[int, WireObject, httpx.Headers]:
        """Issue a real asynchronous API request using the PostgreSQL-backed ASGI client."""
        response = await self.client.request(
            method or ("POST" if body is not None else "GET"),
            path,
            content=json.dumps(body) if body is not None else None,
            headers={
                "Content-Type": "application/json",
                "Idempotency-Key": str(uuid4()),
                **(headers or {}),
            },
        )
        return (response.status_code, cast(WireObject, response.json()), response.headers)

    async def create(self, **fields: object) -> WireObject:
        """Create a uniquely named fixture task and return its persisted representation."""
        status, body, _ = await self.call(
            "/v1/tasks",
            {
                "title": "Test " + str(uuid4()),
                "project_id": "example",
                "description": "Test record",
                "loe": "S",
                **fields,
            },
        )
        assert status == 201
        return body

    async def test_pagination_and_filter_binding(self) -> None:
        """Continue a bounded queue while rejecting cursor reuse with changed filters."""
        title = str(uuid4())
        one = await self.create(title=title)
        two = await self.create(title=title)
        query = urlencode({"q": title, "limit": 1})
        _, page, _ = await self.call("/v1/tasks?" + query)
        assert [t["id"] for t in page["items"]] == [one["id"]]
        assert page["next_cursor"] is not None
        _, second, _ = await self.call(
            "/v1/tasks?" + query + "&" + urlencode({"cursor": page["next_cursor"]})
        )
        assert [t["id"] for t in second["items"]] == [two["id"]]
        assert second["next_cursor"] is None
        status, _, _ = await self.call(
            "/v1/tasks?" + urlencode({"q": "different", "cursor": page["next_cursor"]})
        )
        assert status == 400

    async def test_sql_syntax_is_literal_filter_data(self) -> None:
        """Verify hostile-looking SQL remains bound data and cannot alter the query."""
        title = "sql-" + str(uuid4()) + "' OR 1=1 --"
        task = await self.create(title=title)
        status, page, _ = await self.call("/v1/tasks?" + urlencode({"q": title}))
        assert status == 200
        assert [t["id"] for t in page["items"]] == [task["id"]]
        status, result, _ = await self.call(
            "/v1/tasks",
            {
                "title": "Bad project",
                "project_id": "'; DROP TABLE tasks; --",
                "description": "Check parameter binding",
                "loe": "S",
            },
        )
        assert status == 422
        assert (await self.call("/v1/tasks/" + task["id"]))[0] == 200

    async def test_roundtrip_metadata_and_all_transitions(self) -> None:
        """Preserve metadata across every status transition and resulting history snapshot."""
        task = await self.create(
            notes=["α note"], sources=[{"label": "brief", "href": "./brief.md"}], priority="P2"
        )
        path = "/v1/tasks/" + task["id"]
        for status in ("Now", "Backburner", "Next", "Done", "Now"):
            _, changed, headers = await self.call(
                path,
                {"status": status},
                method="PATCH",
                headers={"If-Match": f'''"{task["revision"]}"'''},
            )
            assert changed["status"] == status
            assert changed["notes"] == ["α note"]
            assert changed["sources"] == [{"label": "brief", "href": "./brief.md"}]
            assert headers["ETag"] == f'''"{changed["revision"]}"'''
            task = changed
        _, history, _ = await self.call(path + "/history")
        assert len(history["items"]) == 6
        assert history["items"][-1]["task"] == task

    async def test_failed_dependency_write_can_retry_same_key(self) -> None:
        """Roll back invalid dependencies and let a corrected request reuse the unconsumed key."""
        task = await self.create()
        path = "/v1/tasks/" + task["id"]
        key = {"If-Match": '"1"', "Idempotency-Key": str(uuid4())}
        for dependency in (task["id"], "MISSING-01"):
            status, _, _ = await self.call(
                path, {"dependencies": [dependency]}, method="PATCH", headers=key
            )
            assert status == 422
            assert (await self.call(path))[1] == task
        status, updated, _ = await self.call(
            path, {"notes": ["retry"]}, method="PATCH", headers=key
        )
        assert status == 200
        assert updated["revision"] == 2
        assert len((await self.call(path + "/history"))[1]["items"]) == 2

    async def test_nul_text_rolls_back(self) -> None:
        """Reject PostgreSQL-incompatible text without advancing the task revision."""
        task = await self.create()
        path = "/v1/tasks/" + task["id"]
        status, _, _ = await self.call(
            path, {"title": "bad\x00title"}, method="PATCH", headers={"If-Match": '"1"'}
        )
        assert status == 422
        assert (await self.call(path))[1] == task

    async def test_missing_resource_is_json(self) -> None:
        """Return a structured not-found error for an absent task."""
        status, body, _ = await self.call("/v1/tasks/MISSING-999")
        assert status == 404
        assert body["error"]["code"] == "not_found"

    async def test_replay_and_noop_history(self) -> None:
        """Replay original responses and reject key reuse while leaving no-op history unchanged."""
        key = {"Idempotency-Key": str(uuid4())}
        body = {
            "title": str(uuid4()),
            "project_id": "example",
            "description": "Details",
            "loe": "S",
        }
        first = await self.call("/v1/tasks", body, headers=key)
        repeated = await self.call("/v1/tasks", body, headers=key)
        assert first[:2] == repeated[:2]
        assert first[2]["etag"] == repeated[2]["etag"]
        conflict = await self.call("/v1/tasks", {**body, "title": "changed"}, headers=key)
        assert conflict[0] == 409
        task = first[1]
        path = "/v1/tasks/" + task["id"]
        patch_key = {"Idempotency-Key": str(uuid4()), "If-Match": '"1"'}
        changed = await self.call(path, {"status": "Now"}, method="PATCH", headers=patch_key)
        replay = await self.call(path, {"status": "Now"}, method="PATCH", headers=patch_key)
        assert changed[:2] == replay[:2]
        stale = await self.call(
            path, {"status": "Done"}, method="PATCH", headers={"If-Match": '"1"'}
        )
        assert stale[0] == 412
        noop = await self.call(path, {"status": "Now"}, method="PATCH", headers={"If-Match": '"2"'})
        assert noop[1]["revision"] == 2
        history = (await self.call(path + "/history?limit=1"))[1]
        assert len(history["items"]) == 1
        remainder = (
            await self.call(path + "/history?" + urlencode({"cursor": history["next_cursor"]}))
        )[1]
        assert len(remainder["items"]) == 1
        assert remainder["next_cursor"] is None

    async def test_project_and_queue_filters(self) -> None:
        """Exercise all enumerated filters and the project detail and not-found routes."""
        task = await self.create(loe="XL", priority="P3", status="Now")
        query = urlencode(
            {
                "project_id": "example",
                "priority": "P3",
                "loe": "XL",
                "status": "Now",
                "q": task["title"],
            }
        )
        assert (await self.call("/v1/tasks?" + query))[1]["items"] == [task]
        assert (await self.call("/v1/projects/example"))[1]["id"] == "example"
        assert (await self.call("/v1/projects?category=Products&limit=1"))[0] == 200
        assert (await self.call("/v1/projects?category=invalid"))[0] == 400
        assert (await self.call("/v1/projects/missing"))[0] == 404
        assert (await self.call("/healthz"))[1] == {"status": "ok"}

    async def test_replay_survives_later_updates(self) -> None:
        """Return the original committed response without overwriting later task revisions."""
        task = await self.create()
        path = "/v1/tasks/" + task["id"]
        key = {"Idempotency-Key": str(uuid4()), "If-Match": '"1"'}
        first = await self.call(path, {"status": "Now"}, method="PATCH", headers=key)
        later = await self.call(
            path, {"status": "Done"}, method="PATCH", headers={"If-Match": '"2"'}
        )
        replay = await self.call(path, {"status": "Now"}, method="PATCH", headers=key)
        assert replay[:2] == first[:2]
        assert replay[2]["etag"] == first[2]["etag"]
        assert (await self.call(path))[1] == later[1]
        history = (await self.call(path + "/history"))[1]["items"]
        assert [item["task"]["revision"] for item in history] == [1, 2, 3]

    async def test_late_failure_rolls_back_task_history_and_replay(self) -> None:
        """A replay insert failure must roll back the earlier task and audit writes."""
        from zt_service.db import connect

        task = await self.create()
        path = "/v1/tasks/" + task["id"]
        key = str(uuid4())
        headers = {"Idempotency-Key": key, "If-Match": '"1"'}
        # Restrict the injected constraint to this unique test key. The database
        # is disposable and this test always removes the fault before retrying.
        async with connect() as db:
            await db.execute(
                "ALTER TABLE idempotency_records ADD CONSTRAINT test_replay_failure "
                f"CHECK (key <> '{key}'::uuid)"
            )
        try:
            failed = await self.call(path, {"notes": ["atomic"]}, method="PATCH", headers=headers)
            assert failed[0] == 422
            assert (await self.call(path))[1] == task
            assert len((await self.call(path + "/history"))[1]["items"]) == 1
            async with connect() as db:
                assert (
                    await db.fetchval(
                        "SELECT count(*) FROM idempotency_records WHERE key = $1", key
                    )
                    == 0
                )
        finally:
            async with connect() as db:
                await db.execute(
                    "ALTER TABLE idempotency_records DROP CONSTRAINT test_replay_failure"
                )
        retry = await self.call(path, {"notes": ["atomic"]}, method="PATCH", headers=headers)
        assert retry[0] == 200
        assert retry[1]["revision"] == 2
        assert len((await self.call(path + "/history"))[1]["items"]) == 2
