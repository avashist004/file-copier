from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, field_validator

ROOT_DIR = Path(__file__).resolve().parent.parent
CONFIG_PATH = Path(
    os.environ.get("FILE_COPIER_CONFIG_FILE", str(ROOT_DIR / "config.json"))
)


class AppConfig(BaseModel):
    """Application level configuration persisted to disk."""

    source_dir: str = Field("", description="Absolute path to the source directory")
    destination_dir: str = Field("", description="Absolute path to the destination directory")
    overwrite_by_default: bool = Field(
        False, description="Default behavior when copying existing files"
    )
    max_workers: int = Field(
        default_factory=lambda: max(2, (os.cpu_count() or 2)),
        description="Maximum concurrent workers for file operations",
    )

    @field_validator("source_dir", "destination_dir", mode="before")
    @classmethod
    def normalize_path(cls, value: str) -> str:
        if not value:
            return value
        return str(Path(value).expanduser().resolve())

    @field_validator("max_workers")
    @classmethod
    def ensure_positive_workers(cls, value: int) -> int:
        if value < 1:
            raise ValueError("max_workers must be at least 1")
        return value

    @property
    def source_path(self) -> Path:
        return Path(self.source_dir) if self.source_dir else Path()

    @property
    def destination_path(self) -> Path:
        return Path(self.destination_dir) if self.destination_dir else Path()

    def dict_for_storage(self) -> dict[str, Any]:
        return {
            "source_dir": self.source_dir,
            "destination_dir": self.destination_dir,
            "overwrite_by_default": self.overwrite_by_default,
            "max_workers": self.max_workers,
        }


def load_config() -> AppConfig:
    if not CONFIG_PATH.exists():
        config = AppConfig()
        save_config(config)
        return config

    with CONFIG_PATH.open("r", encoding="utf-8") as fh:
        data = json.load(fh)

    return AppConfig(**data)


def save_config(config: AppConfig) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    with CONFIG_PATH.open("w", encoding="utf-8") as fh:
        json.dump(config.dict_for_storage(), fh, indent=2)
