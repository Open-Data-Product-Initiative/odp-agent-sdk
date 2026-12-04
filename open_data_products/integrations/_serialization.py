"""Shared serialization helpers for catalog integrations."""

from datetime import date, datetime
import hashlib
import json


def _json_value(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    raise TypeError("Unsupported ODPS value")


def _check_json_keys(value):
    if isinstance(value, dict):
        if any(not isinstance(key, str) for key in value):
            raise ValueError("Non-string ODPS object key")
        for child in value.values():
            _check_json_keys(child)
    elif isinstance(value, list):
        for child in value:
            _check_json_keys(child)
    elif isinstance(value, tuple):
        raise ValueError("Unsupported ODPS array type")


def _fingerprint(value):
    return hashlib.sha256(
        json.dumps(
            value,
            sort_keys=True,
            ensure_ascii=False,
            default=str,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
