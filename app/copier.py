from __future__ import annotations

import shutil
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, List, Literal

from .config import AppConfig
from .state import FileMetadata, load_state, save_state, snapshot_directory

FileStatus = Literal["copied", "skipped", "failed"]


@dataclass
class FileOperation:
    relative_path: str
    status: FileStatus
    message: str | None = None
    bytes_copied: int = 0

    def to_dict(self) -> dict[str, object]:
        return {
            "relative_path": self.relative_path,
            "status": self.status,
            "message": self.message,
            "bytes_copied": self.bytes_copied,
        }


@dataclass
class CopySummary:
    total_files: int
    copied: List[FileOperation]
    skipped: List[FileOperation]
    failed: List[FileOperation]
    elapsed_seconds: float
    total_bytes_copied: int

    def to_dict(self) -> dict[str, object]:
        return {
            "total_files": self.total_files,
            "copied": [item.to_dict() for item in self.copied],
            "skipped": [item.to_dict() for item in self.skipped],
            "failed": [item.to_dict() for item in self.failed],
            "elapsed_seconds": self.elapsed_seconds,
            "total_bytes_copied": self.total_bytes_copied,
        }


@dataclass
class ModifiedFile:
    relative_path: str
    size: int
    mtime: float
    reason: str

    def to_dict(self) -> dict[str, object]:
        return {
            "relative_path": self.relative_path,
            "size": self.size,
            "mtime": self.mtime,
            "reason": self.reason,
        }


def _validate_paths(config: AppConfig) -> tuple[Path, Path]:
    if not config.source_dir:
        raise ValueError("Source directory is not configured")
    if not config.destination_dir:
        raise ValueError("Destination directory is not configured")

    source = config.source_path
    destination = config.destination_path

    if not source.exists() or not source.is_dir():
        raise ValueError(f"Source directory does not exist: {source}")
    if source == destination:
        raise ValueError("Source and destination directories must be different")

    destination.mkdir(parents=True, exist_ok=True)
    return source, destination


def _collect_files(source: Path) -> list[Path]:
    return [path for path in source.rglob("*") if path.is_file()]


def _copy_paths(
    paths: Iterable[Path],
    source_root: Path,
    destination_root: Path,
    max_workers: int,
    allow_overwrite: bool,
) -> CopySummary:
    start = time.perf_counter()
    copied: list[FileOperation] = []
    skipped: list[FileOperation] = []
    failed: list[FileOperation] = []
    total_bytes = 0

    state = load_state()
    updated_state = dict(state)

    paths = list(paths)
    if not paths:
        # prune state entries for files that no longer exist in the source
        for rel in list(updated_state.keys()):
            if not (source_root / rel).exists():
                updated_state.pop(rel, None)
        save_state(updated_state)
        return CopySummary(0, copied, skipped, failed, 0.0, 0)

    def worker(file_path: Path) -> tuple[FileOperation, FileMetadata | None]:
        relative_path = str(file_path.relative_to(source_root))
        destination_path = destination_root / relative_path
        destination_path.parent.mkdir(parents=True, exist_ok=True)

        if destination_path.exists() and not allow_overwrite:
            return (
                FileOperation(
                    relative_path=relative_path,
                    status="skipped",
                    message="Destination file exists",
                ),
                None,
            )

        try:
            shutil.copy2(file_path, destination_path)
            metadata = FileMetadata.from_path(file_path)
            return (
                FileOperation(
                    relative_path=relative_path,
                    status="copied",
                    bytes_copied=metadata.size,
                ),
                metadata,
            )
        except Exception as exc:  # pragma: no cover - defensive
            return (
                FileOperation(
                    relative_path=relative_path,
                    status="failed",
                    message=str(exc),
                ),
                None,
            )

    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        future_map = {executor.submit(worker, path): path for path in paths}
        for future in as_completed(future_map):
            operation, metadata = future.result()
            if operation.status == "copied":
                copied.append(operation)
                total_bytes += operation.bytes_copied
                if metadata is not None:
                    updated_state[operation.relative_path] = metadata
            elif operation.status == "skipped":
                skipped.append(operation)
            else:
                failed.append(operation)

    for rel in list(updated_state.keys()):
        if not (source_root / rel).exists():
            updated_state.pop(rel, None)

    save_state(updated_state)

    elapsed = time.perf_counter() - start
    return CopySummary(
        total_files=len(paths),
        copied=copied,
        skipped=skipped,
        failed=failed,
        elapsed_seconds=elapsed,
        total_bytes_copied=total_bytes,
    )


def copy_all(config: AppConfig, overwrite: bool | None = None) -> CopySummary:
    source, destination = _validate_paths(config)
    allow_overwrite = config.overwrite_by_default if overwrite is None else overwrite
    files = _collect_files(source)
    return _copy_paths(files, source, destination, config.max_workers, allow_overwrite)


def get_modified_files(config: AppConfig) -> list[ModifiedFile]:
    source, destination = _validate_paths(config)

    recorded_state = load_state()
    current_snapshot = snapshot_directory(source)

    modified: list[ModifiedFile] = []

    for relative_path, metadata in current_snapshot.items():
        source_file = source / relative_path
        dest_file = destination / relative_path

        reason: str | None = None
        if not dest_file.exists():
            reason = "missing_at_destination"
        else:
            try:
                dest_meta = FileMetadata.from_path(dest_file)
            except FileNotFoundError:
                reason = "missing_at_destination"
            else:
                mtime_delta = metadata.mtime - dest_meta.mtime
                if abs(mtime_delta) > 1e-6 or metadata.size != dest_meta.size:
                    reason = "source_newer_than_destination"

        if reason is None:
            recorded = recorded_state.get(relative_path)
            if (
                recorded is None
                or abs(metadata.mtime - recorded.mtime) > 1e-6
                or metadata.size != recorded.size
            ):
                reason = "changed_since_last_sync"

        if reason:
            modified.append(
                ModifiedFile(
                    relative_path=relative_path,
                    size=metadata.size,
                    mtime=metadata.mtime,
                    reason=reason,
                )
            )

    modified.sort(key=lambda item: item.relative_path.lower())
    return modified


def copy_modified(config: AppConfig) -> CopySummary:
    modified_files = get_modified_files(config)
    if not modified_files:
        return CopySummary(0, [], [], [], 0.0, 0)

    source, destination = _validate_paths(config)
    paths = [source / file.relative_path for file in modified_files]
    return _copy_paths(paths, source, destination, config.max_workers, allow_overwrite=True)
