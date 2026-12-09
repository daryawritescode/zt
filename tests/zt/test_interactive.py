"""Typer entry points, interactive input, output formatting and client error boundaries."""

import sys
from email.message import Message
from io import BytesIO
from unittest.mock import patch
from urllib.error import HTTPError

import pytest
from typer.testing import CliRunner

from zt import api, cli
from zt.terminal import clean_text, task_table

CATALOG = [
    {"id": "first", "name": "Same", "category": "General"},
    {"id": "second", "name": "Same", "category": "General"},
]


def test_typer_help_and_limit_errors() -> None:
    """Expose command help and reject out-of-range page sizes at the normal entry point."""
    runner = CliRunner()
    assert "Maximum tasks" in runner.invoke(cli.app, ["list", "--help"]).output
    result = runner.invoke(cli.app, ["list", "--limit", "101"])
    assert result.exit_code != 0
    assert "100" in result.output


@pytest.mark.parametrize(
    ("command", "target"),
    [("start", "Now"), ("defer", "Next"), ("hold", "Backburner"), ("done", "Done")],
)
def test_status_command_dispatch(
    monkeypatch: pytest.MonkeyPatch, command: str, target: str
) -> None:
    """Pass each supported status action and match string through Typer."""
    calls: list[tuple[str, str]] = []
    monkeypatch.setattr(api, "move_task", lambda match, status: calls.append((match, status)))
    cli.execute([command, "TASK-01"])
    assert calls == [("TASK-01", target)]


def test_guided_creation_disambiguates_projects(monkeypatch: pytest.MonkeyPatch) -> None:
    """Choose duplicate display names by ID and reprompt for blank or invalid fields."""
    monkeypatch.setattr(api, "projects", lambda: CATALOG)
    answers = iter(["bad", "1", "2", "", "Title", "wrong", "s", "", "Details", "none"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    calls: list[tuple[api.AddOptions, str]] = []
    monkeypatch.setattr(api, "add_task", lambda args, identifier: calls.append((args, identifier)))
    cli.execute(["add"])
    args, identifier = calls[0]
    assert identifier == "second"
    assert (args.text, args.loe, args.description, args.depends) == (
        ["Title"],
        "S",
        "Details",
        "none",
    )


def test_project_choice_and_lookup() -> None:
    """Support exact IDs, unique names, case-insensitive menu labels and empty catalog errors."""
    assert api.resolve_project("first", CATALOG) == "first"
    assert api.resolve_project("Unique", [{"id": "u", "name": "Unique"}]) == "u"
    with pytest.raises(ValueError, match="unique"):
        api.resolve_project("Same", CATALOG)
    with pytest.raises(ValueError, match="no projects"):
        cli.choose_api_project([])
    with patch("builtins.input", return_value="general"):
        assert cli.choose("Category: ", ["General"]) == "General"


def test_interactive_loop_and_command_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Keep the prompt usable after parsing errors and terminate on an explicit exit."""
    answers = iter(['"', "not-a-command", "", "exit"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(answers))
    monkeypatch.setattr(sys, "argv", ["zt"])
    cli.main()
    output = capsys.readouterr().out
    assert "Error:" in output
    assert "No such command" in output


@pytest.mark.parametrize("exception", [EOFError, KeyboardInterrupt])
def test_prompt_ends_on_terminal_signal(
    monkeypatch: pytest.MonkeyPatch, exception: type[BaseException]
) -> None:
    """Return cleanly on EOF or interruption at the interactive prompt."""
    monkeypatch.setattr(sys, "argv", ["zt"])
    with patch("builtins.input", side_effect=exception):
        cli.main()


def test_direct_command_error_sets_exit_status(monkeypatch: pytest.MonkeyPatch) -> None:
    """Translate a direct command failure into a readable nonzero process exit."""
    monkeypatch.setattr(sys, "argv", ["zt", "list"])
    with patch.object(api, "list_tasks", side_effect=ValueError("offline")):
        with pytest.raises(SystemExit, match="offline"):
            cli.main()


def test_task_prefix_and_explicit_options(monkeypatch: pytest.MonkeyPatch) -> None:
    """Preserve task-prefixed listing and all explicit queue filters."""
    calls: list[api.ListOptions] = []
    monkeypatch.setattr(api, "list_tasks", lambda args, sections: calls.append(args))
    cli.execute(["task"])
    cli.execute(["list", "--all", "--limit", "2", "--cursor", "next", "--project-id", "first"])
    assert calls[0].limit == 50
    assert calls[1] == api.ListOptions(True, 2, "next", "first")


def test_invalid_effort_before_creation(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reject an unsupported effort value after resolving the intended project."""
    monkeypatch.setattr(api, "projects", lambda: CATALOG)
    with pytest.raises(ValueError, match="effort"):
        cli.execute(
            ["add", "Title", "--project", "first", "--loe", "wrong", "--description", "Details"]
        )


def test_readable_table_and_terminal_controls() -> None:
    """Align columns, wrap long titles and suppress terminal escape sequences from task data."""
    text = task_table([{"id": "TASK-01", "status": "Now", "title": "word " * 20}], width=50)
    assert text.splitlines()[0] == "ID       STATUS  TITLE"
    assert all(len(line) <= 50 for line in text.splitlines())
    assert "TASK-01" in text
    assert task_table([]) == "No tasks found."
    assert clean_text("\x1b[31mred\x1b[0m\n\ttext\x00") == "red text"


@pytest.mark.parametrize(
    "page",
    [
        [],
        {},
        {"items": [], "next_cursor": 3},
        {"items": [{"id": 4, "title": "Task", "status": "Now"}], "next_cursor": None},
        {"items": [{"id": "TASK-01", "title": "Task", "status": "unknown"}], "next_cursor": None},
    ],
)
def test_invalid_queue_response(monkeypatch: pytest.MonkeyPatch, page: object) -> None:
    """Reject malformed server pages before displaying misleading task results."""
    monkeypatch.setattr(api, "exchange", lambda path: page)
    with pytest.raises(ValueError, match="invalid"):
        api.list_tasks(api.ListOptions(), cli.SECTIONS)


def test_grouped_queue_and_continuation(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Display a clean table and preserve filters in the continuation command."""
    page = {"items": [{"id": "TASK-01", "title": "Task", "status": "Done"}], "next_cursor": "-more"}
    monkeypatch.setattr(api, "exchange", lambda path: page)
    api.list_tasks(api.ListOptions(True, 2, "old", "first"), cli.SECTIONS)
    output = capsys.readouterr().out
    assert "STATUS" in output and "Done" in output
    assert "--all" in output and "--project-id=first" in output and "--cursor=-more" in output


def test_project_picker_follows_pages_and_rejects_repeated_cursor() -> None:
    """Bound each project request and stop a malformed repeating pagination cycle."""
    with patch.object(
        api,
        "exchange",
        side_effect=[
            {"items": CATALOG[:1], "next_cursor": "next"},
            {"items": CATALOG[1:], "next_cursor": None},
        ],
    ):
        assert api.projects() == CATALOG
    with patch.object(api, "exchange", return_value={"items": [], "next_cursor": "same"}):
        with pytest.raises(ValueError, match="repeated"):
            api.projects()


@pytest.mark.parametrize(
    ("status", "body"), [(400, b'{"error":{"message":"invalid"}}'), (502, b"not json")]
)
def test_http_error_messages(monkeypatch: pytest.MonkeyPatch, status: int, body: bytes) -> None:
    """Handle both structured service errors and non-JSON proxy failures."""
    monkeypatch.setenv("ZT_API_ORIGIN", "https://example.invalid")
    error = HTTPError("https://example.invalid", status, "Proxy failure", Message(), BytesIO(body))
    with patch("urllib.request.urlopen", side_effect=error):
        with pytest.raises(api.ApiError) as result:
            api.exchange("/v1/tasks")
    assert result.value.status == status


def test_503_read_is_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    """Report unavailable reads immediately without consuming a write retry."""
    monkeypatch.setenv("ZT_API_ORIGIN", "https://example.invalid")
    with patch(
        "urllib.request.urlopen", side_effect=HTTPError("", 503, "", Message(), BytesIO())
    ) as fetch:
        with pytest.raises(ValueError, match="503"):
            api.exchange("/v1/tasks")
    assert fetch.call_count == 1


def test_unique_phrase_and_missing_exact_id(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fall back from a missing exact ID to a unique phrase and preserve its revision."""
    task = {"id": "TASK-02", "title": "TASK-99 follow-up", "status": "Next", "revision": 4}
    with patch.object(
        api,
        "exchange",
        side_effect=[
            api.ApiError(404, "missing"),
            {"items": [task], "next_cursor": None},
            {**task, "status": "Now"},
        ],
    ) as exchange:
        api.move_task("TASK-99", "Now")
    assert exchange.call_args.kwargs["revision"] == 4
    with pytest.raises(ValueError, match="Supply"):
        api.move_task(" ", "Now")


def test_non_conflict_errors_propagate() -> None:
    """Avoid masking unavailable reads or unrelated patch errors as revision conflicts."""
    with patch.object(api, "exchange", side_effect=api.ApiError(503, "offline")):
        with pytest.raises(api.ApiError):
            api.move_task("TASK-01", "Now")
    task = {"id": "TASK-01", "revision": 1}
    with patch.object(api, "exchange", side_effect=[task, api.ApiError(422, "invalid")]):
        with pytest.raises(api.ApiError):
            api.move_task("TASK-01", "Now")
