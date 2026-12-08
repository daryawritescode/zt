import base64
import json
import unittest
from pathlib import Path
from unittest.mock import patch

import psycopg

from zt_service.app import app
from zt_service.db import RESOURCES

ROOT = Path(__file__).resolve().parents[1]


class ServiceValidationTests(unittest.TestCase):
    def test_packaged_contract_and_schema_match_sources(self):
        self.assertEqual(
            RESOURCES.joinpath("openapi.yaml").read_bytes(),
            (ROOT / "api/openapi.yaml").read_bytes(),
        )
        self.assertEqual(
            RESOURCES.joinpath("001_initial.sql").read_bytes(),
            (ROOT / "schema/001_initial.sql").read_bytes(),
        )

    def test_bad_queries_fail_before_database_access(self):
        client = app.test_client()
        for query in (
            "limit=101",
            "limit=0",
            "status=unknown",
            "q=x&q=y",
            "cursor=e30=",
            "cursor=W10=",
            "unknown=value",
        ):
            with self.subTest(query=query):
                response = client.get("/v1/tasks?" + query)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json["error"]["code"], "invalid_request")

    def test_missing_write_preconditions(self):
        client = app.test_client()
        response = client.patch(
            "/v1/tasks/TASK-01",
            json={"status": "Now"},
            headers={"Idempotency-Key": "00000000-0000-4000-8000-000000000001"},
        )
        self.assertEqual(response.status_code, 428)
        response = client.post("/v1/tasks", json={})
        self.assertEqual(response.status_code, 400)

    def test_invalid_write_bodies(self):
        client = app.test_client()
        headers = {"Idempotency-Key": "00000000-0000-4000-8000-000000000001"}
        valid = {"project_id": "example", "title": "Task", "description": "Details", "loe": "S"}
        bodies = [
            None,
            [],
            {},
            {**valid, "title": "  "},
            {**valid, "title": "line\nline"},
            {**valid, "description": ""},
            {**valid, "status": "Done"},
            {**valid, "revision": 100},
            {**valid, "dependencies": ["TASK-01", "TASK-01"]},
            {**valid, "sources": [{"label": "link", "href": "relative", "extra": True}]},
        ]
        for body in bodies:
            with self.subTest(body=body):
                response = client.post(
                    "/v1/tasks",
                    data=json.dumps(body),
                    content_type="application/json",
                    headers=headers,
                )
                self.assertEqual(response.status_code, 422)
        self.assertEqual(
            client.post(
                "/v1/tasks", data="{", content_type="application/json", headers=headers
            ).status_code,
            400,
        )
        self.assertEqual(
            client.post(
                "/v1/tasks",
                data="x" * (1024 * 1024 + 1),
                content_type="application/json",
                headers=headers,
            ).status_code,
            413,
        )

    def test_invalid_revision_and_history_integer_boundaries(self):
        client = app.test_client()
        for revision in ('W/"1"', '"0"', '"-1"', '"9223372036854775808"', '"' + "1" * 5000 + '"'):
            with self.subTest(revision=revision):
                response = client.patch(
                    "/v1/tasks/TASK-01",
                    json={"status": "Now"},
                    headers={
                        "Idempotency-Key": "00000000-0000-4000-8000-000000000001",
                        "If-Match": revision,
                    },
                )
                self.assertEqual(response.status_code, 400)
        cursor = base64.urlsafe_b64encode(
            json.dumps(
                {"filters": {}, "path": "/v1/tasks/TASK-01/history", "after": 2**64}
            ).encode()
        ).decode()
        self.assertEqual(client.get("/v1/tasks/TASK-01/history?cursor=" + cursor).status_code, 400)

    def test_readiness_requires_migration_record(self):
        with patch("zt_service.app.connect") as connect:
            connect.return_value.__enter__.return_value.execute.return_value.fetchone.return_value = None
            response = app.test_client().get("/healthz")
        self.assertEqual(response.status_code, 503)

    def test_database_failures_do_not_expose_credentials(self):
        with patch(
            "zt_service.app.connect", side_effect=psycopg.OperationalError("password=SECRET")
        ):
            response = app.test_client().get("/healthz")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("SECRET", response.get_data(as_text=True))
