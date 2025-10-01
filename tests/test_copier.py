from __future__ import annotations

import os
import time
from pathlib import Path

from app.config import AppConfig
from app.copier import copy_all, copy_modified, get_modified_files


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


def test_copy_all_overwrite(tmp_path, monkeypatch):
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    state_file = tmp_path / "state.json"

    monkeypatch.setenv("FILE_COPIER_STATE_FILE", str(state_file))

    source.mkdir()
    destination.mkdir()

    _write(source / "a.txt", "source file")
    _write(destination / "a.txt", "old content")

    config = AppConfig(
        source_dir=str(source),
        destination_dir=str(destination),
        overwrite_by_default=False,
        max_workers=2,
    )

    summary = copy_all(config, overwrite=True)

    assert len(summary.copied) == 1
    assert len(summary.skipped) == 0
    assert len(summary.failed) == 0
    assert (destination / "a.txt").read_text(encoding="utf-8") == "source file"

    modified = get_modified_files(config)
    assert modified == []


def test_copy_all_skip_existing(tmp_path, monkeypatch):
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    state_file = tmp_path / "state.json"

    monkeypatch.setenv("FILE_COPIER_STATE_FILE", str(state_file))

    source.mkdir()
    destination.mkdir()

    _write(source / "a.txt", "source file")
    _write(destination / "a.txt", "existing")

    config = AppConfig(
        source_dir=str(source),
        destination_dir=str(destination),
        overwrite_by_default=False,
        max_workers=2,
    )

    summary = copy_all(config, overwrite=False)

    assert len(summary.copied) == 0
    assert len(summary.skipped) == 1
    assert (destination / "a.txt").read_text(encoding="utf-8") == "existing"

    modified = get_modified_files(config)
    assert len(modified) == 1
    assert modified[0].relative_path == "a.txt"
    assert modified[0].reason == "source_newer_than_destination"


def test_copy_modified_updates_destination(tmp_path, monkeypatch):
    source = tmp_path / "source"
    destination = tmp_path / "destination"
    state_file = tmp_path / "state.json"

    monkeypatch.setenv("FILE_COPIER_STATE_FILE", str(state_file))

    source.mkdir()
    destination.mkdir()

    _write(source / "a.txt", "v1")
    config = AppConfig(
        source_dir=str(source),
        destination_dir=str(destination),
        overwrite_by_default=True,
        max_workers=2,
    )

    # Initial copy to seed state
    copy_all(config, overwrite=True)

    time.sleep(1.1)
    _write(source / "a.txt", "v2")

    modified_before = get_modified_files(config)
    assert len(modified_before) == 1
    assert modified_before[0].relative_path == "a.txt"

    summary = copy_modified(config)
    assert len(summary.copied) == 1
    assert (destination / "a.txt").read_text(encoding="utf-8") == "v2"

    modified_after = get_modified_files(config)
    assert modified_after == []
