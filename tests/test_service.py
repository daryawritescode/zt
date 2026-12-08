from pathlib import Path
import unittest

from zt_service.app import app
from zt_service.db import RESOURCES

ROOT = Path(__file__).resolve().parents[1]


class ServiceValidationTests(unittest.TestCase):
    def test_packaged_contract_and_schema_match_sources(self):
        self.assertEqual(RESOURCES.joinpath("openapi.yaml").read_bytes(),
                         (ROOT / "api/openapi.yaml").read_bytes())
        self.assertEqual(RESOURCES.joinpath("001_initial.sql").read_bytes(),
                         (ROOT / "schema/001_initial.sql").read_bytes())

    def test_bad_queries_fail_before_database_access(self):
        client = app.test_client()
        for query in ("limit=101", "limit=0", "status=unknown", "q=x&q=y",
                      "cursor=e30=", "cursor=W10=", "unknown=value"):
            with self.subTest(query=query):
                response = client.get("/v1/tasks?" + query)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json["error"]["code"], "invalid_request")

    def test_missing_write_preconditions(self):
        client = app.test_client()
        response = client.patch("/v1/tasks/TASK-01", json={"status": "Now"},
                                headers={"Idempotency-Key": "00000000-0000-4000-8000-000000000001"})
        self.assertEqual(response.status_code, 428)
        response = client.post("/v1/tasks", json={})
        self.assertEqual(response.status_code, 400)
