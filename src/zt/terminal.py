"""Plain, aligned terminal output that treats task text as data."""

import re
import shutil
import textwrap
from typing import Any


def clean_text(value: str) -> str:
    """Remove terminal control sequences and collapse whitespace for one-line fields."""
    value = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", value)
    return " ".join("".join(c for c in value if c.isprintable() or c.isspace()).split())


def task_table(tasks: list[dict[str, Any]], width: int | None = None) -> str:
    """Render IDs, statuses and wrapped titles as a readable table with no ANSI escapes."""
    if not tasks:
        return "No tasks found."
    width = width or shutil.get_terminal_size(fallback=(100, 24)).columns
    identifiers = [clean_text(task["id"]) for task in tasks]
    id_width = max(2, *(len(identifier) for identifier in identifiers))
    status_width = max(6, *(len(task["status"]) for task in tasks))
    title_width = max(20, width - id_width - status_width - 4)
    lines = [
        f"{'ID':<{id_width}}  {'STATUS':<{status_width}}  TITLE",
        f"{'-' * id_width}  {'-' * status_width}  {'-' * min(title_width, 40)}",
    ]
    for identifier, task in zip(identifiers, tasks, strict=True):
        title = textwrap.wrap(clean_text(task["title"]), width=title_width) or [""]
        lines.append(f"{identifier:<{id_width}}  {task['status']:<{status_width}}  {title[0]}")
        indent = " " * (id_width + status_width + 4)
        lines.extend(indent + line for line in title[1:])
    return "\n".join(lines)
