"""Agent Roundtable — local-first multi-agent roundtable discussion engine."""

from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
SESSIONS_DIR = DATA_DIR / "sessions"
UPLOADS_DIR = DATA_DIR / "uploads"
SANDBOX_DIR = DATA_DIR / "sandbox_empty"
EXPORTS_DIR = ROOT_DIR / "exports"
STATIC_DIR = ROOT_DIR / "static"
ASSETS_DIR = ROOT_DIR / "assets"

__version__ = "1.0.0"
