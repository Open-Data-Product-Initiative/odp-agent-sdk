"""Run semantics operations from the SDK command bridge."""

import json
import os
import sys
from functools import partial
from pathlib import Path
from urllib.parse import quote

import yaml
import jsonschema

from .core import analyze_payload, export_semantics, load_json, search_concepts
from open_data_products.integrations.config import (
    IntegrationError,
    load_integration_config,
)

API_VERSION = 1


def _write(path, text):
    with open(path, "x", encoding="utf-8") as handle:
        handle.write(text)


def run(args):
    """Execute one semantics operation and return a process status."""
    try:
        if args.semantics_action in ("search", "analyze"):
            profile = load_integration_config(args.config).select(args.connection)
            if profile.platform != "semantics":
                raise ValueError("Selected connection is not a semantics connection")
            endpoint = profile.base_url
            if args.semantics_action == "search":
                result = search_concepts(
                    args.term, endpoint, profile=profile, match_method=args.match_method
                )
            else:
                result = analyze_payload(
                    load_json(args.input),
                    endpoint,
                    search=partial(
                        search_concepts, profile=profile, match_method=args.match_method
                    ),
                )
            output = json.dumps(result, indent=2, ensure_ascii=False) + "\n"
            if args.output:
                _write(args.output, output)
            if args.json or not args.output:
                print(output, end="")
            return 1 if result.get("partial") else 0
        report = load_json(args.report)
        decisions = load_json(args.decisions)
        artifact = Path(args.artifact).resolve()
        snippet = Path(args.snippet).resolve()
        if (
            artifact == snippet
            or artifact in (Path(args.report).resolve(), Path(args.decisions).resolve())
            or snippet in (Path(args.report).resolve(), Path(args.decisions).resolve())
        ):
            raise ValueError(
                "Output paths must be distinct from each other and the input files"
            )
        ref = os.path.relpath(artifact, snippet.parent).replace(os.sep, "/")
        ref = "/".join(quote(part, safe="-._~") for part in ref.split("/"))
        document, odps = export_semantics(report, decisions, ref)
        # Reserve both paths before writing to prevent accidental overwrite.
        with open(artifact, "x", encoding="utf-8") as artifact_file:
            try:
                with open(snippet, "x", encoding="utf-8") as snippet_file:
                    try:
                        artifact_file.write(
                            json.dumps(document, indent=2, ensure_ascii=False) + "\n"
                        )
                        snippet_file.write(
                            yaml.safe_dump(odps, sort_keys=False, allow_unicode=True)
                        )
                    except Exception:
                        snippet.unlink(missing_ok=True)
                        raise
            except Exception:
                artifact.unlink(missing_ok=True)
                raise
        print(
            "Created semantic document and ODPS 4.3 development snippet; review before use."
        )
        return 0
    except jsonschema.ValidationError:
        print(
            "semantics: Generated artifact or ODPS development snippet is invalid",
            file=sys.stderr,
        )
        return 1
    except (ValueError, OSError, KeyError, TypeError, IntegrationError) as exc:
        print("semantics: " + str(exc), file=sys.stderr)
        return 1
