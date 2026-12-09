"""Typer commands and an interactive prompt for the zt task service."""

import shlex
import sys
from typing import Annotated, Any

import typer

from . import api

SECTIONS = ("Now", "Next", "Backburner", "Done")
app = typer.Typer(add_completion=False, no_args_is_help=True, pretty_exceptions_enable=False)


@app.command("list")
def list_command(
    all_tasks: Annotated[bool, typer.Option("--all", help="Include Backburner and Done.")] = False,
    limit: Annotated[int, typer.Option(min=1, max=100, help="Maximum tasks in this page.")] = 50,
    cursor: Annotated[str | None, typer.Option(help="Continue a previous page.")] = None,
    project_id: Annotated[str | None, typer.Option(help="Filter by project ID.")] = None,
) -> None:
    """Show a bounded queue as an aligned task table."""
    api.list_tasks(api.ListOptions(all_tasks, limit, cursor, project_id), SECTIONS)


@app.command("add")
def add_command(
    text: Annotated[list[str] | None, typer.Argument(help="Task title.")] = None,
    project: Annotated[str | None, typer.Option(help="Project ID or unique name.")] = None,
    loe: Annotated[str | None, typer.Option(help="XS, S, M, L, XL or TBD.")] = None,
    description: Annotated[str | None, typer.Option(help="Task deliverable.")] = None,
    depends: Annotated[str | None, typer.Option(help="Dependency IDs or none.")] = None,
    now: Annotated[bool, typer.Option(help="Create the task in Now.")] = False,
) -> None:
    """Create a task, prompting for required details omitted from command flags."""
    catalog = api.projects()
    project_id = api.resolve_project(project, catalog) if project else choose_api_project(catalog)
    args = api.AddOptions(text or [], project, loe, description, depends, now)
    if not all((args.text, args.loe, args.description)):
        prompt_task_details(args)
    if args.loe not in {"XS", "S", "M", "L", "XL", "TBD"}:
        raise ValueError("Invalid effort")
    api.add_task(args, project_id)


@app.command()
def start(match: str) -> None:
    """Move a matching task to Now."""
    api.move_task(match, "Now")


@app.command()
def defer(match: str) -> None:
    """Move a matching task to Next."""
    api.move_task(match, "Next")


@app.command()
def hold(match: str) -> None:
    """Move a matching task to Backburner."""
    api.move_task(match, "Backburner")


@app.command()
def done(match: str) -> None:
    """Move a matching task to Done."""
    api.move_task(match, "Done")


def execute(argv: list[str]) -> None:
    """Dispatch direct commands while preserving the optional task command prefix."""
    if argv and argv[0] == "task":
        argv = argv[1:] or ["list"]
    app(args=argv, standalone_mode=False)


def main() -> None:
    """Run one command or an interactive session, reporting readable errors."""
    if len(sys.argv) > 1:
        try:
            execute(sys.argv[1:])
        except (OSError, ValueError, typer.TyperException) as error:
            sys.exit(str(error))
        return
    while True:
        try:
            command = shlex.split(input("zt> "))
            if command in (["exit"], ["quit"]):
                return
            if command:
                execute(command)
        except (EOFError, KeyboardInterrupt):
            print()
            return
        except (OSError, ValueError, typer.TyperException) as error:
            print(f"Error: {error}")


def choose(prompt: str, options: list[str]) -> str:
    """Prompt until the user selects a numbered option or an exact label."""
    for i, option in enumerate(options, 1):
        print(f"  {i}. {option}")
    while True:
        value = input(prompt).strip()
        if value.isdigit() and 1 <= int(value) <= len(options):
            return options[int(value) - 1]
        exact = [option for option in options if value.casefold() == option.casefold()]
        if len(exact) == 1:
            return exact[0]
        print(f"Choose 1–{len(options)}, or enter a listed name.")


def choose_api_project(catalog: list[dict[str, Any]]) -> str:
    """Choose a project by category and distinguish duplicate names by ID."""
    categories: dict[str, list[dict[str, Any]]] = {}
    for project in catalog:
        categories.setdefault(project["category"], []).append(project)
    if not categories:
        raise ValueError("The zt API returned no projects.")
    print("\nAdd task · choose a category")
    category = choose("Category number: ", list(categories))
    print(f"\n{category} projects")
    projects = categories[category]
    names = [project["name"] for project in projects]
    labels = (
        names if len(set(names)) == len(names) else [f"{p['name']} [{p['id']}]" for p in projects]
    )
    selected = choose("Project number: ", labels)
    return str(projects[labels.index(selected)]["id"])


def prompt_task_details(args: api.AddOptions) -> None:
    """Collect missing task fields and validate effort before sending a create request."""
    title = " ".join(args.text).strip() or input("Task title: ").strip()
    while not title:
        title = input("Task title (required): ").strip()
    loe = args.loe or input("Effort (XS/S/M/L/XL/TBD): ").strip().upper()
    while loe not in {"XS", "S", "M", "L", "XL", "TBD"}:
        print("Use XS, S, M, L, XL, or TBD.")
        loe = input("Effort: ").strip().upper()
    description = args.description or input("Deliverable (one line): ").strip()
    while not description:
        description = input("Deliverable (required): ").strip()
    depends = args.depends
    if depends is None:
        depends = input("Depends on task IDs (or none): ").strip() or "none"
    args.text = [title]
    args.loe = loe
    args.description = description
    args.depends = depends
