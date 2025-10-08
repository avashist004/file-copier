# File Copier

Fast, configurable file and folder synchronization with a clean web UI powered by FastAPI.

## ✨ Features

- 🔁 **Full directory sync** with options to overwrite or skip existing files
- ⚡ **Concurrent copies** tuned by a configurable worker pool for maximum throughput
- 🕵️ **Modified file tracking** to scan and sync only the files that changed
- 🧩 **Built-in configuration UI** to manage paths and performance knobs (now with folder browser)
- 📊 **Operation summaries** showing counts, transfer size, and elapsed time

## 🚀 Quick start

### Prerequisites

- Python 3.9 or newer
- (Windows) PowerShell 5.1 or newer as the default shell

### Setup

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -e .[dev]
```

### Run the web app

```powershell
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Open <http://localhost:8000> to access the UI.

## 🖥️ Using the interface

1. Visit the **Configuration** tab and set:
   - Source directory (folder to read from)
   - Destination directory (folder to mirror into)
   - Whether to overwrite files by default
   - Maximum worker threads for parallel copies
2. Switch to the **Sync** section to:
   - Scan for modified files and review the results table
   - Copy modified files only
   - Kick off a full copy with overwrite or skip semantics
3. The status panel summarizes copied, skipped, failed files, total bytes, and elapsed time.

Configuration is persisted to `config.json` in the project root. The application also maintains a `sync_state.json` file to track the last successful copies for modification detection. You can override their locations with environment variables:

- `FILE_COPIER_CONFIG_FILE`
- `FILE_COPIER_STATE_FILE`

## 🧪 Run tests

```powershell
python -m pytest
```

## 🧱 Distribution (Windows bundles & executable)

You can produce two artifact types with one script:

1. Zip bundle (includes a vendored virtual environment) – ready to unzip & run.
2. Standalone `file-copier.exe` plus an `internal_` folder (mutable resources side-by-side with the executable).

### Build both artifacts

```powershell
python scripts/create_windows_bundle.py
```

Outputs inside `dist/`:

- `file-copier-windows.zip`
- `file-copier.exe`
- `internal_/` (resources used by the exe: app code, templates, static, config/state)

### Flags

```text
--no-zip    Skip creating the zip bundle
--no-exe    Skip building the executable
--python    Use a specific interpreter for builds (default: current Python)
```

Examples:

```powershell
# Only the exe + internal_ folder
python scripts/create_windows_bundle.py --no-zip

# Only the legacy zip bundle
python scripts/create_windows_bundle.py --no-exe

# Use a specific Python installation
python scripts/create_windows_bundle.py --python C:\Python312\python.exe
```

### Zip bundle usage

1. Extract `file-copier-windows.zip` somewhere writable.
2. Launch:
   - `run_app.ps1 -Host 127.0.0.1 -Port 9000` (PowerShell)
   - or `run_app.bat` (defaults to `0.0.0.0:8000`)
3. Edit `config.json` (in place) or use the UI to set source/destination paths.
4. Optional: Remove `sync_state.json` to force a fresh modified scan.

### Executable + internal_ usage

1. Copy `file-copier.exe`, `file-copier.config`, and the `internal_` folder together (they are a set).
2. (Optional) Edit `file-copier.config` to change default host/port. Example:

   ```text
   host=0.0.0.0
   port=9000
   ```

3. Run:

   ```powershell
   .\file-copier.exe
   ```

   You can still override on the command line:

   ```powershell
   .\file-copier.exe --host 127.0.0.1 --port 8001
   ```

4. Modify `internal_/config.json` (or via UI). The exe reads & writes within `internal_`.
5. To reset state, delete `internal_/sync_state.json`.

### Updating / Replacing

- For the zip bundle: re-run the build and replace the entire extracted folder for a clean upgrade.
- For the exe form: replace only `file-copier.exe` if resource structure hasn’t changed; otherwise replace exe and `internal_` together.

### Distribution Notes

- The exe is produced with PyInstaller `--onefile`; first launch may be slower while extracting to a temp area.
- The zip bundle starts faster (no unpack step) but is larger due to vendored venv.
- Both forms rely on `uvicorn`; no admin rights required.
- Environment variables `FILE_COPIER_CONFIG_FILE` and `FILE_COPIER_STATE_FILE` still override defaults if set.
- Executable build also provides `file-copier.config` for host/port defaults; edit before launch if desired.

### Build-only zip (mutable runtime resources)

When you build the executable the script also produces a small build archive named `file-copier-build.zip` in the `dist/` folder. This archive contains only the mutable runtime resources and a simple config file so you can update templates or configuration without replacing the `file-copier.exe` binary.

Contents of `file-copier-build.zip`:

- `internal_/` — mutable resources (templates, static, a copy of the `app` package, and a `sync_state.json` placeholder)
- `file-copier.config` — default host and port read by the launcher/exe at startup
- `README_bundle.txt` — quick usage notes

Deployment steps:

1. Copy `file-copier.exe` to the target machine.
2. Extract `file-copier-build.zip` next to `file-copier.exe` so you have `file-copier.exe`, `file-copier.config`, and `internal_/` in the same folder.
3. Edit `file-copier.config` to change host/port defaults (for example `host=0.0.0.0` and `port=9000`).
4. Edit `internal_/config.json` or use the web UI to manage source/destination paths.
5. Launch the exe (it will read `file-copier.config` and use `internal_/` for runtime assets).

This lets you ship a stable single-file exe and update runtime assets independently of the binary.

## Project structure

```text
app/
   main.py          # FastAPI app and routes
   copier.py        # High-performance copy engine and diff logic
   config.py        # Persistent configuration handling
   state.py         # Lightweight sync state store
   templates/       # Jinja2 templates for the web UI
   static/          # CSS assets
config.json        # Default configuration
sync_state.json    # Created on first copy; stores last sync metadata
tests/             # Automated tests
```

### 📦 Architecture (module relationships)

The following diagram shows the high‑level relationships between core modules, persisted files, and the filesystem.

```mermaid
graph LR
   subgraph App_Layer[App Layer]
      main[main.py\nFastAPI routes]
      templates[templates/\nJinja2]
      static[static/\nCSS]
   end
   subgraph Core[Core Logic]
      copier[copier.py\nCopy engine]
      config_mod[config.py\nConfig I/O]
      state_mod[state.py\nState tracking]
   end
   subgraph Data[Persisted Data]
      cfg[config.json]
      st[sync_state.json]
      fs[(Filesystem)]
   end

   main --> copier
   main --> templates
   main --> static
   copier --> state_mod
   copier --> config_mod
   copier --> fs
   state_mod --> st
   config_mod --> cfg
   config_mod --> main
   state_mod --> copier
```

### 🔄 App flow (request -> copy lifecycle)

This sequence diagram illustrates a typical user session: loading the UI, listing modified files, and triggering a modified copy.

```mermaid
sequenceDiagram
   participant U as User (Browser)
   participant F as FastAPI (main.py)
   participant C as Copier Engine (copier.py)
   participant S as State (sync_state.json)
   participant CFG as Config (config.json)
   participant FS as File System

   U->>F: GET /
   F->>CFG: load_config()
   CFG-->>F: AppConfig
   F-->>U: HTML (index.html + config data)

   U->>F: GET /api/modified
   F->>CFG: load_config()
   F->>C: get_modified_files(config)
   C->>S: load_state()
   C->>FS: Snapshot source dir
   C-->>F: Modified file list
   F-->>U: JSON { files: [...] }

   U->>F: POST /api/copy-modified
   F->>CFG: load_config()
   F->>C: copy_modified(config)
   C->>FS: Read source files
   C->>FS: Write destination files
   C->>S: save_state()
   C-->>F: CopySummary
   F-->>U: JSON summary (counts, bytes, elapsed)
```

### Notes

- All file path validation and snapshotting happens inside `copier.py`.
- `state.py` is only concerned with lightweight metadata (mtime + size) for change detection.
- Overwrite behavior is governed first by the request payload, then by `overwrite_by_default` in `config.json`.
- The UI polls or triggers specific endpoints; no WebSocket channel is required for current functionality.

## 🤝 Contributing

1. Fork the repository and create a topic branch.
2. Make your changes with accompanying tests.
3. Run the full test suite (`python -m pytest`).
4. Open a pull request describing the change and validation steps.

## 📜 License

Released under the MIT License. See [LICENSE](LICENSE) if present in your workspace, or define an appropriate license for your distribution.
