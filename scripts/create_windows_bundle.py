from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Iterable

ROOT = Path(__file__).resolve().parent.parent
DIST_DIR = ROOT / "dist"
BUNDLE_NAME = "file-copier-windows"
BUNDLE_ROOT = DIST_DIR / "file-copier"
VENV_DIR = BUNDLE_ROOT / "venv"

# New distribution targets
EXECUTABLE_NAME = "file-copier"  # will become file-copier.exe
INTERNAL_DIR = DIST_DIR / "internal_"  # holds runtime resources for the exe
LAUNCHER_SCRIPT = DIST_DIR / "launcher.py"
CONFIG_FILE = DIST_DIR / "file-copier.config"

# items located at project root that should be included when present
COPY_ITEMS: tuple[str, ...] = (
    "app",
    "config.json",
    "README.md",
    "pyproject.toml",
    "sync_state.json",
)

EXCLUDE_PATTERNS = ["__pycache__", "*.pyc", "*.pyo", ".venv", "dist", "internal_", "build"]


def _run(cmd: list[str], *, cwd: Path | None = None) -> None:
    subprocess.run(cmd, cwd=cwd, check=True)


def _create_clean_directory(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path)
    path.mkdir(parents=True, exist_ok=True)


def _copy_item(src: Path, dst: Path) -> None:
    if src.is_dir():
        shutil.copytree(
            src,
            dst,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns(*EXCLUDE_PATTERNS),
        )
    else:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)


def copy_project_payload() -> None:
    for item in COPY_ITEMS:
        src = ROOT / item
        if src.exists():
            _copy_item(src, BUNDLE_ROOT / item)

    license_file = next((ROOT / name for name in ("LICENSE", "LICENSE.txt") if (ROOT / name).exists()), None)
    if license_file is not None:
        _copy_item(license_file, BUNDLE_ROOT / license_file.name)


def create_virtualenv(python: str) -> tuple[Path, Path]:
    if not python:
        raise ValueError("Python executable path must be provided")
    python_path = Path(python)
    if not python_path.exists():
        raise FileNotFoundError(f"Python executable not found: {python_path}")

    _run([str(python_path), "-m", "venv", str(VENV_DIR)])

    scripts_dir = VENV_DIR / ("Scripts" if os.name == "nt" else "bin")
    python_exe = scripts_dir / ("python.exe" if os.name == "nt" else "python")
    pip_exe = scripts_dir / ("pip.exe" if os.name == "nt" else "pip")

    return python_exe, pip_exe


def install_dependencies(python_exe: Path) -> None:
    _run([str(python_exe), "-m", "pip", "install", "--upgrade", "pip"])
    _run([str(python_exe), "-m", "pip", "install", "."], cwd=BUNDLE_ROOT)


def write_launch_scripts() -> None:
    ps1_content = """param(
    [string]$Host = "0.0.0.0",
    [int]$Port = 8000
)

$ErrorActionPreference = "Stop"
$venvPath = Join-Path $PSScriptRoot "venv"
$python = Join-Path $venvPath "Scripts\\python.exe"

& $python -m uvicorn app.main:app --host $Host --port $Port
"""

    bat_content = r"""@echo off
setlocal
set VENV_DIR=%~dp0venv
set PYTHON=%VENV_DIR%\Scripts\python.exe
"%PYTHON%" -m uvicorn app.main:app --host 0.0.0.0 --port 8000
"""

    (BUNDLE_ROOT / "run_app.ps1").write_text(ps1_content, encoding="utf-8")
    (BUNDLE_ROOT / "run_app.bat").write_text(bat_content, encoding="utf-8")


def remove_pycache(target: Path) -> None:
    for path in target.rglob("__pycache__"):
        shutil.rmtree(path)
    for pyc in target.rglob("*.pyc"):
        pyc.unlink()


def _create_internal_resources() -> None:
    """Populate the internal_ folder with app code and mutable assets.

    This allows the generated executable to remain a thin launcher while
    templates, static files, and config remain editable by end users.
    """
    _create_clean_directory(INTERNAL_DIR)
    # copy app package + config files
    for item in ("app", "config.json", "README.md"):
        src = ROOT / item
        if src.exists():
            _copy_item(src, INTERNAL_DIR / item)
    # Provide an initial sync_state.json if present; otherwise create empty placeholder
    sync_state_src = ROOT / "sync_state.json"
    if sync_state_src.exists():
        _copy_item(sync_state_src, INTERNAL_DIR / "sync_state.json")
    else:
        (INTERNAL_DIR / "sync_state.json").write_text("{}", encoding="utf-8")

    license_file = next((ROOT / name for name in ("LICENSE", "LICENSE.txt") if (ROOT / name).exists()), None)
    if license_file is not None:
        _copy_item(license_file, INTERNAL_DIR / license_file.name)
    # Add distribution README inside internal_
    bundle_readme = ROOT / "scripts" / "bundle_README_template.txt"
    if bundle_readme.exists():
        shutil.copy2(bundle_readme, INTERNAL_DIR / "README_bundle.txt")


def _write_launcher_script() -> None:
    """Create the lightweight launcher used to build an executable.

    The launcher defers importing the application until runtime and ensures the
    internal_ directory is inserted into sys.path so the app package is importable.
    """
    LAUNCHER_SCRIPT.write_text(
           """from __future__ import annotations\n\nimport argparse\nimport os\nimport sys\nfrom pathlib import Path\n\n# Base / internal resource resolution\nBASE_DIR = Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parent)) if hasattr(sys, '_MEIPASS') else Path(__file__).resolve().parent\nINTERNAL_DIR = BASE_DIR / 'internal_'\nif INTERNAL_DIR.exists():\n    sys.path.insert(0, str(INTERNAL_DIR))\n\n# External config file (same level as exe / launcher) for host & port\nCONFIG_FILE = BASE_DIR / 'file-copier.config'\nCONFIG_HOST = '127.0.0.1'\nCONFIG_PORT = 8000\nif CONFIG_FILE.exists():\n    try:\n        for line in CONFIG_FILE.read_text(encoding='utf-8').splitlines():\n            if not line or line.strip().startswith('#'):\n                continue\n            if '=' in line:\n                k, v = line.split('=', 1)\n                k = k.strip().lower()\n                v = v.strip()\n                if k == 'host' and v:\n                    CONFIG_HOST = v\n                elif k == 'port':\n                    try:\n                        CONFIG_PORT = int(v)\n                    except ValueError:  # ignore invalid port line\n                        pass\n    except Exception:  # pragma: no cover - defensive read\n        pass\n\n# Environment file overrides (internal resources)\nos.environ.setdefault('FILE_COPIER_CONFIG_FILE', str(INTERNAL_DIR / 'config.json'))\nos.environ.setdefault('FILE_COPIER_STATE_FILE', str(INTERNAL_DIR / 'sync_state.json'))\n\nimport uvicorn  # type: ignore  # noqa: E402\n\nDEFAULT_HOST = CONFIG_HOST\nDEFAULT_PORT = CONFIG_PORT\n\n\ndef parse_args(argv: list[str] | None = None):\n    parser = argparse.ArgumentParser(description='File Copier server launcher')\n    parser.add_argument('--host', default=DEFAULT_HOST, help=f'Bind host (default: {DEFAULT_HOST})')\n    parser.add_argument('--port', type=int, default=DEFAULT_PORT, help=f'Bind port (default: {DEFAULT_PORT})')\n    parser.add_argument('--reload', action='store_true', help='Enable auto-reload (development)')\n    return parser.parse_args(argv)\n\n\ndef main():\n    args = parse_args()\n    from app.main import app  # noqa: WPS433,E402\n    uvicorn.run(app, host=args.host, port=args.port, reload=args.reload)\n\nif __name__ == '__main__':\n    main()\n""",
        encoding="utf-8",
    )


def build_zip_bundle(python: str) -> Path:
    """Existing bundle approach with embedded virtual environment."""
    _create_clean_directory(BUNDLE_ROOT)
    copy_project_payload()
    python_exe, _ = create_virtualenv(python)
    install_dependencies(python_exe)
    write_launch_scripts()
    remove_pycache(BUNDLE_ROOT)
    archive_base = DIST_DIR / BUNDLE_NAME
    if (archive_base.with_suffix(".zip")).exists():
        (archive_base.with_suffix(".zip")).unlink()
    archive_path = shutil.make_archive(str(archive_base), "zip", root_dir=BUNDLE_ROOT.parent, base_dir=BUNDLE_ROOT.name)
    # Place a copy of bundle README next to archive for convenience
    bundle_readme = ROOT / "scripts" / "bundle_README_template.txt"
    if bundle_readme.exists():
        shutil.copy2(bundle_readme, DIST_DIR / "README_bundle.txt")
    return Path(archive_path)


def build_executable(python: str) -> Path:
    """Build a standalone executable plus internal_ resources folder.

    Uses PyInstaller (installed on demand) to generate a single-file exe that
    launches the FastAPI app, reading mutable resources from internal_.
    """
    _create_internal_resources()
    _write_launcher_script()

    # Install pyinstaller into a temporary build venv (reuse system if desired)
    # We intentionally invoke provided interpreter to ensure consistent versions.
    subprocess.run([python, "-m", "pip", "install", "--upgrade", "pip"], check=True)
    subprocess.run([python, "-m", "pip", "install", "pyinstaller"], check=True)

    # Invoke PyInstaller
    cmd = [
        python,
        "-m",
        "PyInstaller",
        "--clean",
        "--onefile",
        "--name",
        EXECUTABLE_NAME,
        str(LAUNCHER_SCRIPT),
    ]
    subprocess.run(cmd, check=True, cwd=DIST_DIR)

    # PyInstaller outputs to dist/ (nested) by default inside DIST_DIR
    produced = DIST_DIR / "dist" / f"{EXECUTABLE_NAME}.exe"
    final_target = DIST_DIR / f"{EXECUTABLE_NAME}.exe"
    if produced.exists():
        shutil.move(str(produced), final_target)
    # Write a config file if not present (users can edit defaults)
    if not CONFIG_FILE.exists():
        CONFIG_FILE.write_text("host=127.0.0.1\nport=8000\n", encoding="utf-8")
    # Create a small build zip that contains only the mutable runtime resources
    # and a simple config file so Windows users can deploy the internal_
    # folder and configure the exe's default host/port without replacing the exe.
    try:
        build_zip_root = DIST_DIR / "file-copier-build"
        if build_zip_root.exists():
            shutil.rmtree(build_zip_root, ignore_errors=True)
        build_zip_root.mkdir(parents=True, exist_ok=True)

        # copy internal_ folder
        if INTERNAL_DIR.exists():
            shutil.copytree(INTERNAL_DIR, build_zip_root / INTERNAL_DIR.name)

        # copy config file
        if CONFIG_FILE.exists():
            shutil.copy2(CONFIG_FILE, build_zip_root / CONFIG_FILE.name)

        # include bundle README for convenience
        readme_bundle = DIST_DIR / "README_bundle.txt"
        if readme_bundle.exists():
            shutil.copy2(readme_bundle, build_zip_root / readme_bundle.name)

        archive_base = DIST_DIR / "file-copier-build"
        if (archive_base.with_suffix('.zip')).exists():
            (archive_base.with_suffix('.zip')).unlink()
        shutil.make_archive(str(archive_base), "zip", root_dir=build_zip_root.parent, base_dir=build_zip_root.name)
        # cleanup staging folder
        shutil.rmtree(build_zip_root, ignore_errors=True)
    except Exception:
        # non-fatal: bundling the build zip failed; keep going
        pass
    # Clean PyInstaller build artifacts we don't need
    for extra in (DIST_DIR / "build", DIST_DIR / f"{EXECUTABLE_NAME}.spec", DIST_DIR / "dist"):
        if isinstance(extra, Path) and extra.exists():
            if extra.is_dir():
                shutil.rmtree(extra, ignore_errors=True)
            else:
                extra.unlink(missing_ok=True)
    return final_target


def parse_args(argv: Iterable[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Build distribution artifacts: a zip bundle with virtualenv and/or a standalone exe with internal_ resources."
        )
    )
    parser.add_argument(
        "--python",
        dest="python",
        default=None,
        help="Path to Python interpreter to use (defaults to current interpreter).",
    )
    parser.add_argument(
        "--no-zip",
        action="store_true",
        help="Skip creating the legacy zip virtualenv bundle.",
    )
    parser.add_argument(
        "--no-exe",
        action="store_true",
        help="Skip building the executable + internal_ resources.",
    )
    parser.add_argument(
        "--zip-exe",
        action="store_true",
        help="After building the executable, create a zip containing the exe and internal_ folder.",
    )
    return parser.parse_args(list(argv))


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv or sys.argv[1:])
    python_path = args.python or sys.executable

    _create_clean_directory(DIST_DIR)  # always start fresh

    created: list[Path] = []
    if not args.no_zip:
        try:
            created.append(build_zip_bundle(python_path))
        except Exception as exc:  # pragma: no cover - build safeguard
            print(f"[WARN] Zip bundle failed: {exc}")
    if not args.no_exe:
        try:
            created.append(build_executable(python_path))
        except Exception as exc:  # pragma: no cover
            print(f"[WARN] Executable build failed: {exc}")
        else:
            if args.zip_exe:
                try:
                    # Create archive containing exe + internal_ folder
                    exe_zip_root = DIST_DIR / "file-copier-exe"
                    if exe_zip_root.exists():
                        shutil.rmtree(exe_zip_root)
                    exe_zip_root.mkdir(parents=True, exist_ok=True)
                    exe_path = DIST_DIR / f"{EXECUTABLE_NAME}.exe"
                    if exe_path.exists():
                        shutil.copy2(exe_path, exe_zip_root / exe_path.name)
                    # copy config file
                    if CONFIG_FILE.exists():
                        shutil.copy2(CONFIG_FILE, exe_zip_root / CONFIG_FILE.name)
                    # copy internal_ folder
                    if INTERNAL_DIR.exists():
                        shutil.copytree(INTERNAL_DIR, exe_zip_root / INTERNAL_DIR.name)
                    # include bundle README if present
                    readme_bundle = DIST_DIR / "README_bundle.txt"
                    if readme_bundle.exists():
                        shutil.copy2(readme_bundle, exe_zip_root / readme_bundle.name)
                    archive_base = DIST_DIR / "file-copier-exe-bundle"
                    if (archive_base.with_suffix('.zip')).exists():
                        (archive_base.with_suffix('.zip')).unlink()
                    shutil.make_archive(str(archive_base), "zip", root_dir=exe_zip_root.parent, base_dir=exe_zip_root.name)
                    created.append(archive_base.with_suffix('.zip'))
                    # cleanup staging folder
                    shutil.rmtree(exe_zip_root, ignore_errors=True)
                except Exception as exc:  # pragma: no cover
                    print(f"[WARN] Failed to create exe zip bundle: {exc}")

    if created:
        print("✅ Artifacts created:")
        for path in created:
            print(f" - {path}")
    else:
        print("No artifacts were produced. Check logs for errors.")


if __name__ == "__main__":
    main()
