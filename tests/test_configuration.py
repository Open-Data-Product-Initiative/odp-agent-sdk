"""Public configuration-file operations used by SDK extensions."""

import os

import pytest

from open_data_products import (
    parse_configuration_mapping,
    read_configuration_file,
    write_configuration_file,
)
from open_data_products.integrations.config import ConfigurationError


def test_read_parse_and_write_preserve_existing_configuration(tmp_path):
    path = tmp_path / "connections.yaml"
    path.write_text("version: 1\nconnections: {}\n", encoding="utf-8")
    os.chmod(path, 0o640)
    previous = read_configuration_file(path)
    assert parse_configuration_mapping(previous, "connections")["version"] == 1
    write_configuration_file(path, b"version: 2\n", previous)
    assert path.read_bytes() == b"version: 2\n"
    if os.name != "nt":
        assert path.stat().st_mode & 0o777 == 0o640


def test_write_rejects_changes_after_review(tmp_path):
    path = tmp_path / "connections.yaml"
    path.write_bytes(b"old")
    previous = read_configuration_file(path)
    path.write_bytes(b"other change")
    with pytest.raises(ValueError, match="changed since review"):
        write_configuration_file(path, b"new", previous)
    assert path.read_bytes() == b"other change"


def test_configuration_files_reject_symlinks_and_duplicate_keys(tmp_path):
    target = tmp_path / "target"
    target.write_text("private", encoding="utf-8")
    path = tmp_path / "connections.yaml"
    path.symlink_to(target)
    with pytest.raises(ValueError, match="symbolic links"):
        read_configuration_file(path)
    with pytest.raises(ConfigurationError, match="duplicate"):
        parse_configuration_mapping(b"name: one\nname: two\n", "connections")
    assert target.read_text(encoding="utf-8") == "private"


def test_new_environment_file_is_private(tmp_path):
    path = tmp_path / ".env"
    write_configuration_file(path, b"EXAMPLE=value\n", read_configuration_file(path))
    if os.name != "nt":
        assert path.stat().st_mode & 0o777 == 0o600
