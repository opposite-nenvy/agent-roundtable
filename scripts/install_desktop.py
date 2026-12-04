"""One-click installer for Agent Roundtable desktop environment & optional Windows desktop shortcut."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
VENV_DIR = ROOT_DIR / ".venv"
DEPS = ["pywebview>=6.0", "pypdf>=5.0"]


def _venv_python(windowed: bool = False) -> Path:
    if os.name == "nt":
        return VENV_DIR / "Scripts" / ("pythonw.exe" if windowed else "python.exe")
    return VENV_DIR / "bin" / "python"


def ensure_venv() -> Path:
    py = _venv_python(windowed=False)
    uv = shutil.which("uv")
    if not py.exists():
        print("[1/3] Creating virtual environment (.venv)...", flush=True)
        if uv:
            subprocess.run([uv, "venv", str(VENV_DIR), "--python", "3.12"], check=True)
        else:
            subprocess.run([sys.executable, "-m", "venv", str(VENV_DIR)], check=True)
    else:
        print("[1/3] Reusing existing .venv", flush=True)

    print("[2/3] Installing minimal dependencies (pywebview, pypdf)...", flush=True)
    if uv:
        subprocess.run([uv, "pip", "install", "--python", str(py), *DEPS], check=True)
    else:
        subprocess.run([str(py), "-m", "pip", "install", "--upgrade", *DEPS], check=True)
    return py


def create_windows_shortcut(name: str = "Agent 群聊室") -> Path | None:
    if os.name != "nt":
        return None
    pyw = _venv_python(windowed=True)
    desktop_dir = Path.home() / "Desktop"
    lnk_path = desktop_dir / f"{name}.lnk"
    icon_path = ROOT_DIR / "assets" / "app.ico"
    script_path = ROOT_DIR / "desktop.py"

    ps = (
        "$ws = New-Object -ComObject WScript.Shell; "
        f"$s = $ws.CreateShortcut('{str(lnk_path).replace("'", "''")}'); "
        f"$s.TargetPath = '{str(pyw).replace("'", "''")}'; "
        f"$s.Arguments = '\"{str(script_path).replace("'", "''")}\"'; "
        f"$s.WorkingDirectory = '{str(ROOT_DIR).replace("'", "''")}'; "
        + (f"$s.IconLocation = '{str(icon_path).replace("'", "''")},0'; " if icon_path.exists() else "")
        + "$s.Save();"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
    return lnk_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Install Agent Roundtable desktop environment.")
    parser.add_argument("--no-shortcut", action="store_true", help="Skip creating Windows Desktop shortcut")
    parser.add_argument("--shortcut-name", default="Agent 群聊室", help="Shortcut filename (without .lnk)")
    parser.add_argument("--smoke-test", action="store_true", help="Run desktop smoke test after install")
    args = parser.parse_args()

    py = ensure_venv()
    if os.name == "nt" and not args.no_shortcut:
        lnk = create_windows_shortcut(args.shortcut_name)
        print(f"[3/3] Created desktop shortcut: {lnk}", flush=True)
    else:
        print("[3/3] Setup complete.", flush=True)

    if args.smoke_test:
        print("[Verify] Running desktop smoke test...", flush=True)
        subprocess.run([str(py), str(ROOT_DIR / "desktop.py"), "--smoke-test"], check=True)

    print(f"Done! Launch with: {py} {ROOT_DIR / 'desktop.py'}", flush=True)


if __name__ == "__main__":
    main()
