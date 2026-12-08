"""Access the configured zt task service."""

import json
import os
import re
import shlex
from http.client import IncompleteRead
from urllib import request as http
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from uuid import uuid4

from .terminal import checklist_line, styled


def service_origin():
    origin = os.environ.get("ZT_API_ORIGIN", "").strip()
    url = urlsplit(origin)
    if (
        url.scheme not in ("http", "https")
        or not url.hostname
        or url.username is not None
        or url.path not in ("", "/")
        or url.query
        or url.fragment
    ):
        raise ValueError("Set ZT_API_ORIGIN to the private HTTP(S) service origin.")
    return origin.rstrip("/")


class ApiError(ValueError):
    def __init__(self, status, message):
        self.status = status
        super().__init__(f"zt API (HTTP {status}): {message}")


def exchange(path, *, method="GET", body=None, revision=None):
    headers = {"Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers.update({"Content-Type": "application/json", "Idempotency-Key": str(uuid4())})
    if revision is not None:
        headers["If-Match"] = f'"{revision}"'
    request = http.Request(service_origin() + path, data=data, headers=headers, method=method)
    attempts = 2 if data is not None else 1
    for attempt in range(attempts):
        try:
            # service_origin validates the HTTP(S) scheme before constructing this request.
            with http.urlopen(request, timeout=10) as response:  # nosec B310
                return json.load(response)
        except HTTPError as error:
            with error:
                if error.code != 503:
                    try:
                        detail = json.load(error)["error"]["message"]
                    except (ValueError, KeyError, TypeError):
                        detail = error.reason
                    raise ApiError(error.code, detail) from error
                failure = "HTTP 503"
        except (URLError, OSError, IncompleteRead) as error:
            failure = str(error)
        if attempt + 1 == attempts:
            detail = f"zt service unavailable ({failure})"
            if data is not None:
                detail += ". The write outcome is unknown. Check the queue before submitting again."
            raise ValueError(detail)


def list_tasks(args, sections):
    params = {"limit": args.limit}
    if not args.all:
        params["status"] = "Now,Next"
    if args.project_id:
        params["project_id"] = args.project_id
    if args.cursor:
        params["cursor"] = args.cursor

    query = urlencode(params)
    page = exchange(f"/v1/tasks?{query}")

    if (
        not isinstance(page, dict)
        or not isinstance(page.get("items"), list)
        or "next_cursor" not in page
    ):
        raise ValueError("zt API returned an invalid task page")
    groups = {section: [] for section in sections if args.all or section in ("Now", "Next")}
    for task in page["items"]:
        if (
            not isinstance(task, dict)
            or not isinstance(task.get("status"), str)
            or task["status"] not in groups
            or not isinstance(task.get("id"), str)
            or not isinstance(task.get("title"), str)
        ):
            raise ValueError("zt API returned an invalid task")
        groups[task["status"]].append(f"[{task['id']}] {task['title']}")
    cursor = page["next_cursor"]
    if cursor is not None and not isinstance(cursor, str):
        raise ValueError("zt API returned an invalid cursor")

    for section, titles in groups.items():
        print(styled(section, "1;36"))
        for title in titles:
            print(checklist_line(title, section == "Done"))
    if cursor is not None:
        command = ["zt", "task", "list", "--limit", str(args.limit)]
        if args.all:
            command.append("--all")
        if args.project_id:
            command.append(f"--project-id={args.project_id}")
        print("Next page:", shlex.join([*command, f"--cursor={cursor}"]))


def projects():
    """Load the project picker, following bounded pages."""
    result = []
    path = "/v1/projects"
    seen = set()
    while True:
        page = exchange(path)
        result.extend(page["items"])
        cursor = page["next_cursor"]
        if cursor is None:
            return result
        if cursor in seen:
            raise ValueError("zt API repeated a project cursor")
        seen.add(cursor)
        path = "/v1/projects?" + urlencode({"cursor": cursor})


def resolve_project(value, project_list):
    for project in project_list:
        if value == project["id"]:
            return value
    matches = [p for p in project_list if value == p["name"]]
    if len(matches) != 1:
        raise ValueError("Supply a unique project name or project ID from the service.")
    return matches[0]["id"]


def add_task(args, project_id):
    deps = args.depends.strip()
    task = exchange(
        "/v1/tasks",
        method="POST",
        body={
            "title": " ".join(args.text).strip(),
            "project_id": project_id,
            "description": args.description,
            "loe": args.loe,
            "status": "Now" if args.now else "Next",
            "dependencies": [] if deps.casefold() == "none" else re.split(r"[,\s]+", deps),
        },
    )
    print(f"{task['status']}: [{task['id']}] {task['title']}")


def move_task(match, target):
    query = match.strip()
    if not query:
        raise ValueError("Supply a task ID or a unique phrase.")
    task = None
    if re.fullmatch(r"[A-Za-z0-9_]+-[0-9]+", query):
        try:
            task = exchange("/v1/tasks/" + quote(query, safe=""))
        except ApiError as error:
            if error.status != 404:
                raise
    if task is None:
        page = exchange("/v1/tasks?" + urlencode({"q": query, "limit": 2}))
        if len(page["items"]) != 1 or page["next_cursor"] is not None:
            raise ValueError("Supply a task ID or a phrase matching exactly one task.")
        task = page["items"][0]
    path = "/v1/tasks/" + quote(task["id"], safe="")
    try:
        changed = exchange(path, method="PATCH", revision=task["revision"], body={"status": target})
    except ApiError as error:
        if error.status != 412:
            raise
        current = exchange(path)
        raise ValueError(
            f"Task changed: [{current['id']}] {current['title']} is in {current['status']} "
            f"(revision {current['revision']}). Review it before retrying."
        ) from error
    print(f"{changed['status']}: [{changed['id']}] {changed['title']}")
