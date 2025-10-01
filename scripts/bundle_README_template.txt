File Copier Distribution
=========================

Thank you for using File Copier. This folder contains the resources bundled for distribution.

Artifacts you may see:
- file-copier-windows.zip  -> Zip bundle with embedded virtual environment
- file-copier.exe + internal_/ -> Executable plus editable resources

Zip bundle usage:
1. Extract the zip to a writable location (avoid Program Files if you need to edit config).
2. Run run_app.ps1 (PowerShell) or run_app.bat (Cmd) to start the server.
3. Open http://localhost:8000 in your browser.
4. Adjust source/destination paths via the UI or by editing config.json.

Executable usage:
1. Ensure file-copier.exe and internal_ directory stay together.
2. Launch the server:
   .\file-copier.exe --host 127.0.0.1 --port 8000
3. Edit internal_/config.json (or use the UI) for paths.
4. Remove internal_/sync_state.json to force a fresh modified-file scan.

Environment overrides (optional):
  FILE_COPIER_CONFIG_FILE -> path to alternate config.json
  FILE_COPIER_STATE_FILE  -> path to alternate sync_state.json

Troubleshooting:
- Port in use: pick another with --port 9001
- Nothing copies: verify source_dir and destination_dir are set and readable
- Stale modified list: delete sync_state.json and rescan

License: See included LICENSE file if present.

Enjoy fast, configurable file sync!
