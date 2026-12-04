# Troubleshooting Reference

## 1. Double-clicking the desktop shortcut does nothing
- Check `data/desktop_error.log` for startup tracebacks.
- `desktop.py` includes automatic stale-PID recovery (`data/desktop.pid`) and non-blocking HTTP/SSE shutdown (`block_on_close = False` + `EventBus.close_all()`), so zombie processes should self-heal automatically.

## 2. Port collision with another local app on `127.0.0.1`
- The desktop shell defaults to exclusive port `18796` and enables `SO_EXCLUSIVEADDRUSE` on Windows.
- If `18796` is occupied, it automatically falls back to an OS-assigned free local port (`0`) and never hijacks another application's port.

## 3. Newly installed CLI shows "未安装"
- Click **扫描** in the sidebar to refresh `PATH` (including Windows User & System registry `PATH` entries).
- Or right-click a custom agent → **编辑名称与样式** / click **导入** and pick the `.exe`/`.cmd` binary directly via **浏览…**.

## 4. Quota ring shows `--`
- Only CLIs that expose real local quota telemetry (`agy usage --json` and `~/.codex/sessions` `rate_limits`) display remaining percentages.
- For Codex, send at least one message so Codex writes `rate_limits` into `~/.codex/sessions`.
- For Ollama (local offline models) or CLIs without a quota API, `--` is expected and honest.

## 5. PDF attachment text extraction says `pypdf` missing
- Re-run `python scripts/install_desktop.py --no-shortcut` to ensure `pypdf` is installed inside `.venv`.
