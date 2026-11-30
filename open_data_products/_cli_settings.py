"""Workspace-local settings for human-readable CLI output."""

from pathlib import Path

import yaml

from .integrations.config import ConfigurationError, _UniqueLoader

SETTINGS = Path(".open-data-products/settings.yaml")


def _read_settings():
    if SETTINGS.parent.is_symlink() or SETTINGS.is_symlink():
        raise ValueError("CLI settings cannot use symbolic links")
    if not SETTINGS.exists():
        return {}, b""
    if not SETTINGS.is_file() or SETTINGS.stat().st_size > 65536:
        raise ValueError("CLI settings must be a regular file at most 64 KiB")
    try:
        original = SETTINGS.read_bytes()
        data = yaml.load(original, Loader=_UniqueLoader)
    except (OSError, UnicodeError, yaml.YAMLError, ConfigurationError):
        raise ValueError("Cannot read CLI settings") from None
    if not isinstance(data, dict) or (
        "pretty" in data and type(data["pretty"]) is not bool
    ):
        raise ValueError("CLI setting pretty must be true or false")
    return data, original


def pretty_enabled():
    """Return the configured color preference, defaulting to true."""
    settings, _ = _read_settings()
    return settings.get("pretty", True)


def set_pretty(enabled):
    """Save a workspace-local pretty preference without changing other settings."""
    from ._config_setup import _write

    settings, original = _read_settings()
    settings["pretty"] = enabled
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    _write(
        SETTINGS, yaml.safe_dump(settings, sort_keys=False).encode("utf-8"), original
    )
