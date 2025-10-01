from __future__ import annotations

import json
import os
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict

ROOT_DIR = Path(__file__).resolve().parent.parent
STATE_PATH = Path(
    os.environ.get("FILE_COPIER_STATE_FILE", str(ROOT_DIR / "sync_state.json"))
)


@dataclass(frozen=True)
class FileMetadata:
    mtime: float
    size: int

    @classmethod
    def from_path(cls, path: Path) -> "FileMetadata":
        stat = path.stat()
        return cls(mtime=stat.st_mtime, size=stat.st_size)


StateMapping = Dict[str, FileMetadata]


def load_state() -> StateMapping:
    if not STATE_PATH.exists():
        return {}

    with STATE_PATH.open("r", encoding="utf-8") as fh:
        raw = json.load(fh)

    return {
        rel_path: FileMetadata(**meta) for rel_path, meta in raw.items()
    }


def save_state(state: StateMapping) -> None:
    serializable = {rel: asdict(meta) for rel, meta in state.items()}
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    with STATE_PATH.open("w", encoding="utf-8") as fh:
        json.dump(serializable, fh, indent=2)


def snapshot_directory(base_dir: Path) -> StateMapping:
    state: StateMapping = {}
    if not base_dir.exists():
        return state

    for item in base_dir.rglob("*"):
        if item.is_file():
            rel_path = str(item.relative_to(base_dir))
            state[rel_path] = FileMetadata.from_path(item)
    return state
