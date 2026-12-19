"""CLI helpers for the public skills library."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .skill_library import SkillLibrary


def add_skills_parser(subparsers: argparse._SubParsersAction) -> None:
    """Register skills search, installation and update commands."""
    parser = subparsers.add_parser("skills", help="Search, install and update skills")
    actions = parser.add_subparsers(dest="skills_action", required=True)
    search = actions.add_parser("search", help="Search the public skill catalog")
    search.add_argument(
        "query", nargs="?", default="", help="Words in the skill ID, name or purpose"
    )
    search.add_argument("--kind", choices=("skill", "workflow"))
    search.add_argument("--domain")
    search.add_argument("--assistant", choices=("codex", "claude-code"))
    search.add_argument("--json", action="store_true")
    inspect = actions.add_parser("inspect", help="Show one skill and its requirements")
    inspect.add_argument("id")
    inspect.add_argument("--json", action="store_true")
    for action in ("install", "check-updates", "update"):
        command = actions.add_parser(
            action,
            help={
                "install": "Install a selected skill",
                "check-updates": "Check managed skills for updates",
                "update": "Update an unchanged managed skill",
            }[action],
        )
        command.add_argument("id", nargs="?" if action == "check-updates" else None)
        command.add_argument(
            "--target", required=True, choices=("codex", "claude-code")
        )
        command.add_argument("--scope", default="project", choices=("project", "user"))
        command.add_argument(
            "--destination", type=Path, help="Explicit skill discovery directory"
        )
        command.add_argument(
            "--allow-prerelease",
            action="store_true",
            help="Include prerelease versions",
        )
        if action == "update":
            command.add_argument(
                "--accept-requirement-changes",
                action="store_true",
                help="Accept reviewed dependency changes",
            )
        command.add_argument("--json", action="store_true")


def handle_skills_command(args: argparse.Namespace) -> int:
    """Run one skills command and report its result."""
    library = SkillLibrary()
    if args.skills_action == "search":
        results = library.search(args.query, args.kind, args.domain, args.assistant)
        if args.json:
            print(json.dumps({"skills": results}, indent=2))
        else:
            for item in results:
                print(
                    "%s (%s, %s): %s"
                    % (item["id"], item["kind"], item["status"], item["purpose"])
                )
            if not results:
                print("No matching skills found.")
        return 0
    if args.skills_action == "inspect":
        print(json.dumps(library.inspect(args.id), indent=2))
        return 0
    base = Path.cwd() if args.scope == "project" else Path.home()
    destination = (
        args.destination
        or base / (".agents" if args.target == "codex" else ".claude") / "skills"
    )
    if args.skills_action == "install":
        result = library.install(
            args.id, destination, allow_prerelease=args.allow_prerelease
        )
    elif args.skills_action == "update":
        result = library.update(
            args.id,
            destination,
            allow_prerelease=args.allow_prerelease,
            accept_requirement_changes=args.accept_requirement_changes,
        )
    elif args.id:
        result = library.check_update(
            args.id, destination, allow_prerelease=args.allow_prerelease
        )
    else:
        result = {
            "skills": library.check_updates(
                destination, allow_prerelease=args.allow_prerelease
            )
        }
    print(json.dumps(result, indent=2))
    return 0
