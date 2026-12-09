"""Task client behavior verified at its public command entry points."""

import json
import os
import unittest
from contextlib import redirect_stdout
from email.message import Message
from io import BytesIO, StringIO
from unittest.mock import patch
from urllib.error import HTTPError, URLError

from zt import api
from zt.cli import execute


class ClientTests(unittest.TestCase):
    """HTTP client retry, lookup and revision-conflict regression checks."""

    def setUp(self) -> None:
        """Configure an isolated synthetic service origin for each test."""
        env = patch.dict(os.environ, ZT_API_ORIGIN="https://example.invalid")
        env.start()
        self.addCleanup(env.stop)

    def test_create_retries_original_key_and_payload(self) -> None:
        """Retry an uncertain create with the original key and byte-identical payload."""
        project = {"id": "example", "name": "Example", "category": "General"}
        result = {"id": "TASK-01", "title": "Review", "status": "Next"}
        with patch("urllib.request.urlopen") as fetch, redirect_stdout(StringIO()):
            fetch.side_effect = [
                BytesIO(json.dumps({"items": [project], "next_cursor": None}).encode()),
                URLError("lost response"),
                BytesIO(json.dumps(result).encode()),
            ]
            execute(
                [
                    "task",
                    "add",
                    "Review",
                    "--project",
                    "example",
                    "--loe",
                    "S",
                    "--description",
                    "Review results",
                ]
            )
        first, retry = [call.args[0] for call in fetch.call_args_list[1:]]
        self.assertEqual(first.get_method(), "POST")
        self.assertTrue(first.get_header("Idempotency-key"))
        self.assertEqual(first.headers, retry.headers)
        self.assertEqual(first.data, retry.data)
        self.assertEqual(json.loads(first.data)["project_id"], "example")

    def test_conflict_reads_current_task_without_second_write(self) -> None:
        """Read the current revision after conflict without silently retrying the edit."""
        initial = {"id": "TASK-01", "title": "Review", "status": "Next", "revision": 1}
        current = dict(initial, status="Now", revision=2)
        conflict = HTTPError(
            "https://example.invalid",
            412,
            "Conflict",
            Message(),
            BytesIO(b'{"error":{"message":"stale"}}'),
        )
        with patch("urllib.request.urlopen") as fetch:
            fetch.side_effect = [
                BytesIO(json.dumps(initial).encode()),
                conflict,
                BytesIO(json.dumps(current).encode()),
            ]
            with self.assertRaisesRegex(ValueError, "revision 2"):
                execute(["done", "TASK-01"])
        self.assertEqual(
            [call.args[0].get_method() for call in fetch.call_args_list], ["GET", "PATCH", "GET"]
        )

    def test_next_page_command_is_accepted_by_parser(self) -> None:
        """Ensure the emitted next-page command can be passed back through the public parser."""
        with patch("urllib.request.urlopen") as fetch, redirect_stdout(StringIO()) as output:
            fetch.return_value = BytesIO(b'{"items":[],"next_cursor":"next"}')
            execute(["list"])
        command = output.getvalue().split("Next page: ")[1].strip().split()
        with patch(
            "urllib.request.urlopen", return_value=BytesIO(b'{"items":[],"next_cursor":null}')
        ):
            execute(command[1:])

    def test_rejects_non_http_origins_and_embedded_credentials(self) -> None:
        """Reject file URLs and origins that embed secrets or paths."""
        for origin in (
            "file:///etc/passwd",
            "https://user:secret@example.invalid",
            "https://example.invalid/v1",
        ):
            with self.subTest(origin=origin), patch.dict(os.environ, ZT_API_ORIGIN=origin):
                with self.assertRaisesRegex(ValueError, "service origin"):
                    execute(["list"])

    def test_ambiguous_phrase_performs_no_write(self) -> None:
        """Stop before mutation when a phrase resolves to multiple tasks."""
        with patch(
            "urllib.request.urlopen",
            return_value=BytesIO(
                b'{"items":[{"id":"TASK-01"},{"id":"TASK-02"}],"next_cursor":null}'
            ),
        ) as fetch:
            with self.assertRaisesRegex(ValueError, "exactly one"):
                execute(["done", "Task"])
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(fetch.call_args.args[0].get_method(), "GET")

    def test_unavailable_write_stops_after_one_retry(self) -> None:
        """Bound retries and explain when the outcome remains unknown."""
        with patch("urllib.request.urlopen", side_effect=URLError("offline")) as fetch:
            with self.assertRaisesRegex(ValueError, "outcome is unknown"):
                api.exchange("/v1/tasks", method="POST", body={"title": "Task"})
        self.assertEqual(fetch.call_count, 2)
