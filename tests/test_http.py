"""Live HTTP checks against the disposable deployment created by test-deployment."""

import json
import os
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from uuid import uuid4


@unittest.skipUnless(os.environ.get("ZT_TEST_ORIGIN"), "requires disposable deployment")
class HttpTests(unittest.TestCase):
    def call(self, path, body=None, method=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        request = Request(
            os.environ["ZT_TEST_ORIGIN"] + path,
            data=data,
            method=method or ("POST" if body is not None else "GET"),
            headers={
                "Content-Type": "application/json",
                "Idempotency-Key": str(uuid4()),
                **(headers or {}),
            },
        )
        try:
            response = urlopen(request, timeout=10)
        except HTTPError as error:
            response = error
        with response:
            return response.status, json.load(response), response.headers

    def create(self, **fields):
        status, body, _ = self.call(
            "/v1/tasks",
            {
                "title": "Test " + str(uuid4()),
                "project_id": "example",
                "description": "Test record",
                "loe": "S",
                **fields,
            },
        )
        self.assertEqual(status, 201, body)
        return body

    def test_pagination_and_filter_binding(self):
        title = str(uuid4())
        one = self.create(title=title)
        two = self.create(title=title)
        query = urlencode({"q": title, "limit": 1})
        _, page, _ = self.call("/v1/tasks?" + query)
        self.assertEqual([t["id"] for t in page["items"]], [one["id"]])
        self.assertIsNotNone(page["next_cursor"])
        _, second, _ = self.call(
            "/v1/tasks?" + query + "&" + urlencode({"cursor": page["next_cursor"]})
        )
        self.assertEqual([t["id"] for t in second["items"]], [two["id"]])
        self.assertIsNone(second["next_cursor"])
        status, _, _ = self.call(
            "/v1/tasks?" + urlencode({"q": "different", "cursor": page["next_cursor"]})
        )
        self.assertEqual(status, 400)

    def test_sql_syntax_is_literal_filter_data(self):
        title = "sql-" + str(uuid4()) + "' OR 1=1 --"
        task = self.create(title=title)
        status, page, _ = self.call("/v1/tasks?" + urlencode({"q": title}))
        self.assertEqual(status, 200)
        self.assertEqual([t["id"] for t in page["items"]], [task["id"]])
        status, result, _ = self.call(
            "/v1/tasks",
            {
                "title": "Bad project",
                "project_id": "'; DROP TABLE tasks; --",
                "description": "Check parameter binding",
                "loe": "S",
            },
        )
        self.assertEqual(status, 422, result)
        self.assertEqual(self.call("/v1/tasks/" + task["id"])[0], 200)

    def test_roundtrip_metadata_and_all_transitions(self):
        task = self.create(
            notes=["α note"], sources=[{"label": "brief", "href": "./brief.md"}], priority="P2"
        )
        path = "/v1/tasks/" + task["id"]
        for status in ("Now", "Backburner", "Next", "Done", "Now"):
            _, changed, headers = self.call(
                path,
                {"status": status},
                method="PATCH",
                headers={"If-Match": f'"{task["revision"]}"'},
            )
            self.assertEqual(changed["status"], status)
            self.assertEqual(changed["notes"], ["α note"])
            self.assertEqual(changed["sources"], [{"label": "brief", "href": "./brief.md"}])
            self.assertEqual(headers["ETag"], f'"{changed["revision"]}"')
            task = changed
        _, history, _ = self.call(path + "/history")
        self.assertEqual(len(history["items"]), 6)
        self.assertEqual(history["items"][-1]["task"], task)

    def test_failed_dependency_write_can_retry_same_key(self):
        task = self.create()
        path = "/v1/tasks/" + task["id"]
        key = {"If-Match": '"1"', "Idempotency-Key": str(uuid4())}
        for dependency in (task["id"], "MISSING-01"):
            status, _, _ = self.call(
                path, {"dependencies": [dependency]}, method="PATCH", headers=key
            )
            self.assertEqual(status, 422)
            self.assertEqual(self.call(path)[1], task)
        status, updated, _ = self.call(path, {"notes": ["retry"]}, method="PATCH", headers=key)
        self.assertEqual(status, 200)
        self.assertEqual(updated["revision"], 2)
        self.assertEqual(len(self.call(path + "/history")[1]["items"]), 2)

    def test_nul_text_rolls_back(self):
        task = self.create()
        path = "/v1/tasks/" + task["id"]
        status, _, _ = self.call(
            path, {"title": "bad\u0000title"}, method="PATCH", headers={"If-Match": '"1"'}
        )
        self.assertEqual(status, 422)
        self.assertEqual(self.call(path)[1], task)

    def test_missing_resource_is_json(self):
        status, body, _ = self.call("/v1/tasks/MISSING-999")
        self.assertEqual(status, 404)
        self.assertEqual(body["error"]["code"], "not_found")
