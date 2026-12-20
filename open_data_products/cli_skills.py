"""CLI helpers for the public skills library."""

from __future__ import annotations

import argparse
import getpass
import json
import sys
from pathlib import Path

from .skill_library import SkillLibrary
from .skill_submission import SkillSubmissionClient, prepare_skill_submission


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
    search.add_argument("--plugin", help="Filter by declared plugin ID")
    search.add_argument("--assistant", choices=("codex", "claude-code"))
    search.add_argument("--json", action="store_true")
    inspect = actions.add_parser("inspect", help="Show one skill and its requirements")
    inspect.add_argument("id")
    inspect.add_argument("--json", action="store_true")
    submit = actions.add_parser(
        "submit", help="Submit a community skill through the store"
    )
    submit.add_argument("folder", type=Path)
    submit.add_argument("--email", required=True, help="Store account email")
    submit.add_argument(
        "--domain", action="append", help="Community domain; repeat to select multiple"
    )
    submit.add_argument(
        "--confirm-rights",
        required=True,
        action="store_true",
        help="Confirm contribution rights and public publication",
    )
    submit.add_argument("--json", action="store_true")
    mine = actions.add_parser(
        "my-submissions", help="List your community skill submissions"
    )
    mine.add_argument("--email", required=True, help="Store account email")
    mine.add_argument("--json", action="store_true")
    for name, help_text in (
        ("publish-submission", "Publish an owned community skill"),
        ("unpublish-submission", "Unpublish an owned community skill"),
        ("delete-submission", "Delete an owned community skill"),
    ):
        command = actions.add_parser(name, help=help_text)
        command.add_argument("submission_id")
        command.add_argument("--email", required=True)
        command.add_argument("--json", action="store_true")
        if name == "delete-submission":
            command.add_argument(
                "--confirm-id", required=True, help="Exact skill ID to confirm deletion"
            )
    version = actions.add_parser(
        "submit-version", help="Submit a new community skill version"
    )
    version.add_argument("submission_id")
    version.add_argument("folder", type=Path)
    version.add_argument("--email", required=True)
    version.add_argument("--change-note", required=True)
    version.add_argument("--confirm-rights", required=True, action="store_true")
    version.add_argument("--json", action="store_true")
    cancel = actions.add_parser(
        "cancel-version", help="Cancel an unmerged skill version"
    )
    cancel.add_argument("submission_id")
    cancel.add_argument("version_id")
    cancel.add_argument("--email", required=True)
    cancel.add_argument("--json", action="store_true")
    refresh = actions.add_parser(
        "refresh-version", help="Refresh a community skill version status"
    )
    refresh.add_argument("submission_id")
    refresh.add_argument("version_id")
    refresh.add_argument("--email", required=True)
    refresh.add_argument("--json", action="store_true")
    collections = actions.add_parser(
        "collections", help="Find plugin skill collections"
    )
    collection_actions = collections.add_subparsers(
        dest="collection_action", required=True
    )
    collection_search = collection_actions.add_parser(
        "search", help="Search collections"
    )
    collection_search.add_argument("query", nargs="?", default="")
    collection_search.add_argument("--json", action="store_true")
    collection_inspect = collection_actions.add_parser(
        "inspect", help="Inspect a collection"
    )
    collection_inspect.add_argument("id")
    collection_inspect.add_argument("--json", action="store_true")
    collection_install = collection_actions.add_parser(
        "install", help="Install collection members"
    )
    collection_install.add_argument("id")
    collection_install.add_argument(
        "--skill", action="append", help="Member ID; repeat to select multiple"
    )
    collection_install.add_argument(
        "--target", required=True, choices=("codex", "claude-code")
    )
    collection_install.add_argument(
        "--scope", default="project", choices=("project", "user")
    )
    collection_install.add_argument("--destination", type=Path)
    collection_install.add_argument("--allow-prerelease", action="store_true")
    collection_install.add_argument("--json", action="store_true")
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
    if args.skills_action in (
        "submit",
        "my-submissions",
        "publish-submission",
        "unpublish-submission",
        "delete-submission",
        "submit-version",
        "refresh-version",
        "cancel-version",
    ):
        payload = (
            prepare_skill_submission(
                args.folder, getattr(args, "domain", None), args.confirm_rights
            )
            if args.skills_action in ("submit", "submit-version")
            else None
        )
        client = SkillSubmissionClient()
        if payload is not None and client.submission_info().get("enabled") is not True:
            raise ValueError("Community skill submission is not configured")
        if not sys.stdin.isatty():
            raise ValueError(
                "An interactive terminal is required to enter the email code privately"
            )
        client.request_code(args.email)
        code = getpass.getpass("Store email verification code: ")
        client.verify_code(code)
        try:
            if args.skills_action == "submit":
                result = client.submit(payload)
            elif args.skills_action == "submit-version":
                result = client.submit_version(
                    args.submission_id, payload, args.change_note
                )
            elif args.skills_action == "publish-submission":
                result = client.publish(args.submission_id)
            elif args.skills_action == "unpublish-submission":
                result = client.unpublish(args.submission_id)
            elif args.skills_action == "delete-submission":
                result = client.delete(args.submission_id, args.confirm_id)
            elif args.skills_action == "refresh-version":
                result = client.refresh_version(args.submission_id, args.version_id)
            elif args.skills_action == "cancel-version":
                result = client.cancel_version(args.submission_id, args.version_id)
            else:
                result = client.my_skills()
            if args.skills_action in ("submit", "submit-version"):
                if args.skills_action == "submit":
                    check_result = client.wait_for_checks(result["id"])
                else:
                    check_result = client.wait_for_checks(
                        args.submission_id, result["id"]
                    )
                result["checks"] = check_result
        finally:
            try:
                client.logout()
            except Exception:
                pass
        print(json.dumps(result, indent=2))
        if args.skills_action in ("submit", "submit-version"):
            return 0 if result["checks"].get("state") == "passed" else 1
        return 0
    library = SkillLibrary()
    if args.skills_action == "search":
        results = library.search(
            args.query, args.kind, args.domain, args.assistant, args.plugin
        )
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
    if args.skills_action == "collections" and args.collection_action == "search":
        results = library.search_collections(args.query)
        if args.json:
            print(json.dumps({"collections": results}, indent=2))
        else:
            for item in results:
                print("%s (%s): %s" % (item["id"], item["plugin_id"], item["purpose"]))
            if not results:
                print("No matching collections found.")
        return 0
    if args.skills_action == "collections" and args.collection_action == "inspect":
        print(json.dumps(library.inspect_collection(args.id), indent=2))
        return 0
    base = Path.cwd() if args.scope == "project" else Path.home()
    destination = (
        args.destination
        or base / (".agents" if args.target == "codex" else ".claude") / "skills"
    )
    if args.skills_action == "collections":
        result = library.install_collection(
            args.id, destination, args.skill, args.allow_prerelease
        )
    elif args.skills_action == "install":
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
    return 1 if result.get("status") in ("partial", "failed") else 0
