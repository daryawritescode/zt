"""Command-line interface for the zt service."""

import argparse
import shlex
import sys

from . import api

SECTIONS = ("Now", "Next", "Backburner", "Done")
MOVE_TARGETS = {"start": "Now", "defer": "Next", "hold": "Backburner", "done": "Done"}


def execute(argv):
    if argv and argv[0] == "task":
        argv = argv[1:] or ["list"]
    parser = argparse.ArgumentParser(prog="zt")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add")
    add.add_argument("text", nargs="*")
    add.add_argument("--now", action="store_true")
    for name in ("project", "loe", "description", "depends"):
        add.add_argument("--" + name)
    listing = commands.add_parser("list")
    listing.add_argument("--all", action="store_true")
    listing.add_argument("--limit", type=int, default=50)
    listing.add_argument("--cursor")
    listing.add_argument("--project-id")
    for name in MOVE_TARGETS:
        commands.add_parser(name).add_argument("match")
    args = parser.parse_args(argv)
    if args.command == "list":
        if not 1 <= args.limit <= 100:
            parser.error("--limit must be between 1 and 100")
        api.list_tasks(args, SECTIONS)
    elif args.command == "add":
        catalog = api.projects()
        project_id = (
            api.resolve_project(args.project, catalog)
            if args.project
            else choose_api_project(catalog)
        )
        if not all((args.text, args.loe, args.description)):
            prompt_task_details(args)
        if args.loe not in {"XS", "S", "M", "L", "XL", "TBD"}:
            raise ValueError("Invalid effort")
        args.depends = args.depends or "none"
        api.add_task(args, project_id)
    else:
        api.move_task(args.match, MOVE_TARGETS[args.command])


def main():
    if len(sys.argv) > 1:
        try:
            execute(sys.argv[1:])
        except (OSError, ValueError) as error:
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
        except (OSError, ValueError, SystemExit) as error:
            print(error)


def choose(prompt, options):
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


def choose_api_project(catalog):
    categories = {}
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
    return projects[labels.index(selected)]["id"]


def prompt_task_details(args):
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
