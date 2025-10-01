from __future__ import annotations

from pathlib import Path
import os
import string
from typing import List, Dict

from fastapi import FastAPI, HTTPException, Request, Query
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from .config import AppConfig, load_config, save_config
from .copier import CopySummary, copy_all, copy_modified, get_modified_files

app = FastAPI(title="File Copier", version="0.1.0")

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


class ConfigPayload(BaseModel):
    source_dir: str = Field("", description="Source directory to sync from")
    destination_dir: str = Field(
        "", description="Destination directory to copy files into"
    )
    overwrite_by_default: bool = False
    max_workers: int = Field(default_factory=lambda: AppConfig().max_workers)


class CopyPayload(BaseModel):
    overwrite: bool | None = Field(
        default=None,
        description="Whether to overwrite destination files. None uses config default.",
    )


@app.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    config = load_config()
    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "config": config.dict_for_storage(),
        },
    )


@app.get("/api/config")
async def get_config() -> dict[str, object]:
    return load_config().dict_for_storage()


@app.post("/api/config")
async def update_config(payload: ConfigPayload) -> dict[str, object]:
    try:
        config = AppConfig(**payload.dict())
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    save_config(config)
    return config.dict_for_storage()


def _handle_copy_operation(operation: CopySummary) -> dict[str, object]:
    response = operation.to_dict()
    response["copied_count"] = len(operation.copied)
    response["skipped_count"] = len(operation.skipped)
    response["failed_count"] = len(operation.failed)
    return response


@app.post("/api/copy")
async def trigger_copy(payload: CopyPayload) -> dict[str, object]:
    config = load_config()
    try:
        summary = copy_all(config, overwrite=payload.overwrite)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return _handle_copy_operation(summary)


@app.get("/api/modified")
async def list_modified() -> dict[str, object]:
    config = load_config()
    try:
        modified = get_modified_files(config)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return {"files": [item.to_dict() for item in modified]}


@app.post("/api/copy-modified")
async def trigger_copy_modified() -> dict[str, object]:
    config = load_config()
    try:
        summary = copy_modified(config)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    return _handle_copy_operation(summary)


# -------- Directory Browser API --------

def _list_windows_drives() -> List[str]:  # pragma: no cover - OS specific
    drives: List[str] = []
    if os.name == "nt":
        for letter in string.ascii_uppercase:
            root = Path(f"{letter}:/")
            if root.exists():
                drives.append(str(root))
    return drives


def _list_windows_portable_devices() -> List[Dict[str, str]]:  # pragma: no cover - OS specific
    """Enumerate visible portable (MTP) devices via Windows Shell.

    Returns a list of objects with 'name' and 'id'. The 'id' is the shell path.
    These are not normal filesystem paths and cannot be used directly for copy operations
    with the current implementation (shutil). Display only.
    """
    devices: List[Dict[str, str]] = []
    if os.name != "nt":
        return devices
    try:
        import win32com.client  # type: ignore
    except Exception:  # noqa: BLE001
        return devices
    try:
        shell = win32com.client.Dispatch("Shell.Application")
        # 0x11 = CSIDL_DRIVES (My Computer / This PC)
        namespace = shell.NameSpace(0x11)
        if not namespace:
            return devices
        for item in namespace.Items():
            # item.Path for drives is like 'C:\\', portable devices often '::{GUID}'
            path = item.Path
            if not path:
                continue
            if len(path) >= 2 and path[1] == ':' and path[0].isalpha():
                # Skip normal drive letters
                continue
            # Heuristic: treat non-drive entries as device
            devices.append({"name": item.Name, "id": path})
    except Exception:
        return []
    return devices


@app.get("/api/list-directories")
async def list_directories(path: str | None = Query(default=None, description="Absolute path to list. Omit for drive roots on Windows / root on POSIX.")) -> dict[str, object]:
    if not path:
        if os.name == "nt":
            return {
                "path": None,
                "directories": [],
                "drives": _list_windows_drives(),
                "parent": None,
                "devices": _list_windows_portable_devices(),
            }
        path = "/"

    base = Path(path)
    if not base.exists() or not base.is_dir():
        raise HTTPException(status_code=400, detail=f"Path is not a directory: {path}")

    try:
        children = [p for p in base.iterdir() if p.is_dir()]
    except PermissionError:  # pragma: no cover
        raise HTTPException(status_code=403, detail="Permission denied") from None

    children.sort(key=lambda p: p.name.lower())
    response = {
        "path": str(base),
        "parent": str(base.parent) if base.parent != base else None,
        "directories": [{"name": c.name, "path": str(c)} for c in children],
        "drives": _list_windows_drives() if os.name == "nt" and not path else [],
    }
    if path is None and os.name == "nt":  # unreachable due to earlier return, defensive
        response["devices"] = _list_windows_portable_devices()
    return response


