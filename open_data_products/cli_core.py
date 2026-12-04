"""Shared helpers for the unified CLI."""

from __future__ import annotations

import json
import os
import sys
from typing import Dict, List, Optional


def color_status(text: str, status: str, *, stream=None) -> str:
    """Color a human status only when its output stream is an enabled terminal."""
    stream = stream if stream is not None else sys.stdout
    colors = {"passed": "32", "warning": "33", "skipped": "33", "failed": "31"}
    if (
        status not in colors
        or not stream.isatty()
        or os.environ.get("NO_COLOR")
        or os.environ.get("TERM") == "dumb"
    ):
        return text
    try:
        from ._cli_settings import pretty_enabled

        if not pretty_enabled():
            return text
    except (OSError, ValueError):
        return text
    return "\x1b[{}m{}\x1b[0m".format(colors[status], text)


def split_csv(value: Optional[str]) -> List[str]:
    """Return non-empty comma-separated values with surrounding whitespace removed."""
    if not value:
        return []
    return [item.strip() for item in value.split(",") if item.strip()]


def print_error_payload(
    error: object,
    *,
    as_json: bool,
    spec: str = "cli",
    kind: str = "Error",
    details: Optional[Dict[str, object]] = None,
) -> None:
    """Print an error in JSON or stderr form."""
    message = str(error)
    if as_json:
        payload = dict(details or {})
        payload.update(spec=spec, kind=kind, valid=False, error=message)
        print(json.dumps(payload, indent=2))
        return
    print(color_status(message, "failed", stream=sys.stderr), file=sys.stderr)
