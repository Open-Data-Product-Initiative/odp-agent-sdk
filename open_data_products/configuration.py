"""Shared configuration-file operations for the SDK and extensions."""

import hashlib
import os
from pathlib import Path
import tempfile
from typing import Dict, Union

import yaml

from .integrations.config import _UniqueLoader


def read_configuration_file(path: Union[str, Path]) -> bytes:
    """Read a bounded regular configuration file without following symlinks."""
    path = Path(path)
    if path.is_symlink():
        raise ValueError("Configuration paths cannot be symbolic links")
    if not path.exists():
        return b""
    if not path.is_file() or path.stat().st_size > 1024 * 1024:
        raise ValueError("Configuration must be a regular file at most 1 MiB")
    return path.read_bytes()


def parse_configuration_mapping(data: bytes, label: str) -> Dict[str, object]:
    """Parse a YAML mapping while rejecting duplicate and invalid keys."""
    if not data:
        return {}
    try:
        result = yaml.load(data.decode("utf-8"), Loader=_UniqueLoader)
    except (UnicodeError, yaml.YAMLError):
        raise ValueError("Cannot parse " + label) from None
    if not isinstance(result, dict):
        raise ValueError(label + " must be a YAML mapping")
    return result


def write_configuration_file(
    path: Union[str, Path], data: bytes, previous: bytes
) -> None:
    """Replace a configuration file if its contents still match the reviewed bytes."""
    path = Path(path)
    if (
        hashlib.sha256(read_configuration_file(path)).digest()
        != hashlib.sha256(previous).digest()
    ):
        raise ValueError(str(path) + " changed since review; no further files written")
    fd, name = tempfile.mkstemp(prefix=".odp-config-", dir=str(path.parent))
    try:
        mode = (
            0o600
            if path.name == ".env"
            else (path.stat().st_mode & 0o777 if path.exists() else 0o644)
        )
        with os.fdopen(fd, "wb") as out:
            if hasattr(os, "fchmod"):
                os.fchmod(out.fileno(), mode)
            else:
                os.chmod(name, mode)
            out.write(data)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)
