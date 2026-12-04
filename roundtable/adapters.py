"""Declarative multi-CLI adapter engine supporting 12+ local AI agents.

First-principles design:
- One declarative registry (`CLI_SPECS`) describes binary resolution, model discovery,
  command construction, stream parsing, token accounting, and quota lookup.
- Auto-discovers whichever CLIs are installed on the user's machine so every user
  gets a clean, ready-to-use roundtable out of the box with zero API keys.
"""

from __future__ import annotations

import base64
import copy
import json
import mimetypes
import os
import re
import shlex
import shutil
import subprocess
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from . import DATA_DIR, SANDBOX_DIR, UPLOADS_DIR
from .prompts import MENTION_RE, clean_generated_title

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

CUSTOM_AGENTS_FILE = DATA_DIR / "custom_agents.json"
AGENT_OVERRIDES_FILE = DATA_DIR / "agent_overrides.json"

CODEX_CONTEXT_WINDOW = 1_000_000
CODEX_AUTO_COMPACT_LIMIT = 850_000

CODEX_EFFORTS = [
    {"id": "", "label": "默认"},
    {"id": "low", "label": "Low (快)"},
    {"id": "medium", "label": "Medium (均)"},
    {"id": "high", "label": "High (强)"},
    {"id": "xhigh", "label": "Max (深)"},
]

# Declarative spec for all 12 supported CLI ecosystems.
CLI_SPECS: dict[str, dict[str, Any]] = {
    "codex": {
        "label": "Codex CLI (OpenAI)",
        "vendor": "OpenAI",
        "binaries": ["codex"],
        "access": "只读沙箱 + 1M 上下文",
        "invocation": "codex exec --json -c model_context_window=1000000",
        "color": "#1F6E52",
        "avatar": "X",
        "default_context": CODEX_CONTEXT_WINDOW,
        "fallback_models": [
            {"id": "gpt-6.2-sol", "label": "GPT-6.2-Sol"},
            {"id": "gpt-6.2-astra", "label": "GPT-6.2-Astra"},
            {"id": "gpt-6.1-terra", "label": "GPT-6.1 Terra"},
            {"id": "gpt-6.1-sol", "label": "GPT-6.1-Sol"},
            {"id": "gpt-6-astra", "label": "GPT-6-Astra"},
            {"id": "gpt-5.4", "label": "GPT-5.4"},
        ],
    },
    "agy": {
        "label": "Antigravity CLI (Google / Anthropic)",
        "vendor": "Google",
        "binaries": ["agy"],
        "access": "空工作目录隔离",
        "invocation": "agy --output-format stream-json",
        "color": "#2457A6",
        "avatar": "A",
        "default_context": 1_000_000,
        "fallback_models": [
            {"id": "gemini-4-carbon-high", "label": "Gemini 4 Carbon (High)"},
            {"id": "gemini-4-neon-high", "label": "Gemini 4 Neon (High)"},
            {"id": "gemini-4-hydrogen-high", "label": "Gemini 4 Hydrogen (High)"},
            {"id": "claude-opus-5-5-high", "label": "Claude Opus 5.5 (High)"},
            {"id": "claude-sonnet-5-5-high", "label": "Claude Sonnet 5.5 (High)"},
            {"id": "gemini-3.5-flash", "label": "Gemini 3.5 Flash"},
        ],
    },
    "claude": {
        "label": "Claude Code CLI (Anthropic)",
        "vendor": "Anthropic",
        "binaries": ["claude"],
        "access": "禁用工具 + 无持久化",
        "invocation": "claude -p --output-format stream-json --tools ''",
        "color": "#424245",
        "avatar": "Cl",
        "default_context": 200_000,
        "fallback_models": [
            {"id": "claude-opus-4-6", "label": "Claude Opus 4.6"},
            {"id": "claude-sonnet-4-6", "label": "Claude Sonnet 4.6"},
            {"id": "claude-haiku-4-5", "label": "Claude Haiku 4.5"},
        ],
    },
    "codebuddy": {
        "label": "CodeBuddy CLI (腾讯)",
        "vendor": "腾讯",
        "binaries": ["codebuddy"],
        "access": "禁用工具 + 无持久化",
        "invocation": "codebuddy -p --output-format stream-json --tools ''",
        "color": "#B35C1E",
        "avatar": "C",
        "default_context": 256_000,
        "fallback_models": [
            {"id": "kimi-k3", "label": "Kimi K3"},
            {"id": "deepseek-v4.1-flash", "label": "DeepSeek V4.1 Flash"},
            {"id": "glm-5.3", "label": "GLM 5.3"},
            {"id": "glm-5.3-flash", "label": "GLM 5.3 Flash"},
            {"id": "hy4-preview", "label": "Hunyuan 4 Preview"},
            {"id": "fast-model", "label": "极速模式 (fast-model)"},
        ],
    },
    "gemini": {
        "label": "Gemini CLI (Google 开源)",
        "vendor": "Google",
        "binaries": ["gemini"],
        "access": "空工作目录隔离",
        "invocation": "gemini --output-format stream-json",
        "color": "#0071E3",
        "avatar": "Gm",
        "default_context": 1_000_000,
        "fallback_models": [
            {"id": "gemini-2.5-pro", "label": "Gemini 2.5 Pro"},
            {"id": "gemini-2.5-flash", "label": "Gemini 2.5 Flash"},
        ],
    },
    "qwen": {
        "label": "Qwen Code CLI (阿里通义)",
        "vendor": "Alibaba",
        "binaries": ["qwen"],
        "access": "空工作目录隔离",
        "invocation": "qwen --output-format stream-json",
        "color": "#0E7490",
        "avatar": "Qw",
        "default_context": 256_000,
        "fallback_models": [
            {"id": "qwen3-coder-plus", "label": "Qwen3 Coder Plus"},
            {"id": "qwen3-max", "label": "Qwen3 Max"},
        ],
    },
    "opencode": {
        "label": "OpenCode CLI (开源多模型)",
        "vendor": "OpenCode",
        "binaries": ["opencode"],
        "access": "空工作目录隔离",
        "invocation": "opencode run --format json",
        "color": "#334155",
        "avatar": "OC",
        "default_context": 200_000,
        "fallback_models": [],
    },
    "aider": {
        "label": "Aider CLI (开源多模型)",
        "vendor": "Aider",
        "binaries": ["aider"],
        "access": "禁用 Git + 只读讨论",
        "invocation": "aider --no-git --no-auto-commits --yes-always --message",
        "color": "#15803D",
        "avatar": "Ai",
        "default_context": 200_000,
        "fallback_models": [],
    },
    "copilot": {
        "label": "GitHub Copilot CLI",
        "vendor": "GitHub",
        "binaries": ["copilot"],
        "access": "空工作目录隔离",
        "invocation": "copilot -p",
        "color": "#24292F",
        "avatar": "Cp",
        "default_context": 200_000,
        "fallback_models": [],
    },
    "kiro": {
        "label": "Kiro / Amazon Q CLI (AWS)",
        "vendor": "AWS",
        "binaries": ["kiro-cli", "q"],
        "access": "空工作目录隔离",
        "invocation": "kiro-cli chat --no-interactive",
        "color": "#9A3412",
        "avatar": "Kr",
        "default_context": 200_000,
        "fallback_models": [],
    },
    "ollama": {
        "label": "Ollama (本地离线开源模型)",
        "vendor": "Ollama 本地",
        "binaries": ["ollama"],
        "access": "100% 本地离线推理",
        "invocation": "ollama run <model>",
        "color": "#52525B",
        "avatar": "Ol",
        "default_context": 128_000,
        "fallback_models": [
            {"id": "qwen3:8b", "label": "Qwen3 8B"},
            {"id": "deepseek-r1:8b", "label": "DeepSeek-R1 8B"},
            {"id": "llama3.2", "label": "Llama 3.2"},
        ],
    },
    "custom": {
        "label": "自定义本地 CLI（通用 stdin / 模板）",
        "vendor": "Custom",
        "binaries": [],
        "access": "空工作目录隔离",
        "invocation": "自定义本地 CLI",
        "color": "#6B4E3D",
        "avatar": "Ag",
        "default_context": None,
        "fallback_models": [],
    },
}

CLI_ACCESS = {k: v["access"] for k, v in CLI_SPECS.items()}

# Candidate roster checked on startup: installed CLIs automatically join the roundtable.
BUILTIN_ROSTER_CANDIDATES: list[dict[str, Any]] = [
    {
        "id": "codex",
        "name": "Codex",
        "cli": "codex",
        "vendor": "OpenAI",
        "avatar": "X",
        "color": "#1F6E52",
        "model": "gpt-6.2-sol",
        "reasoning_effort": "xhigh",
        "role": "",
        "system_prompt": "",
        "enabled": True,
        "is_summarizer": False,
    },
    {
        "id": "antigravity",
        "name": "Antigravity",
        "cli": "agy",
        "vendor": "Google",
        "avatar": "A",
        "color": "#2457A6",
        "model": "gemini-4-carbon-high",
        "reasoning_effort": "",
        "role": "",
        "system_prompt": "",
        "enabled": True,
        "is_summarizer": False,
    },
    {
        "id": "codebuddy",
        "name": "CodeBuddy",
        "cli": "codebuddy",
        "vendor": "腾讯",
        "avatar": "C",
        "color": "#B35C1E",
        "model": "kimi-k3",
        "reasoning_effort": "",
        "role": "",
        "system_prompt": "",
        "enabled": True,
        "is_summarizer": False,
    },
    {
        "id": "summarizer",
        "name": "Claude",
        "cli": "agy",
        "vendor": "Anthropic",
        "avatar": "Cl",
        "color": "#424245",
        "model": "claude-opus-5-5-high",
        "reasoning_effort": "",
        "role": "",
        "system_prompt": "",
        "enabled": True,
        "is_summarizer": True,
    },
    {
        "id": "claude",
        "name": "Claude",
        "cli": "claude",
        "vendor": "Anthropic",
        "avatar": "Cl",
        "color": "#424245",
        "model": "",
        "reasoning_effort": "",
        "role": "",
        "system_prompt": "",
        "enabled": True,
        "is_summarizer": True,
    },
    {
        "id": "gemini",
        "name": "Gemini",
        "cli": "gemini",
        "vendor": "Google",
        "avatar": "Gm",
        "color": "#0071E3",
        "model": "",
        "reasoning_effort": "",
        "role": "",
        "system_prompt": "",
        "enabled": True,
        "is_summarizer": False,
    },
    {
        "id": "qwen",
        "name": "Qwen",
        "cli": "qwen",
        "vendor": "Alibaba",
        "avatar": "Qw",
        "color": "#0E7490",
        "model": "",
        "reasoning_effort": "",
        "role": "",
        "system_prompt": "",
        "enabled": True,
        "is_summarizer": False,
    },
    {
        "id": "opencode",
        "name": "OpenCode",
        "cli": "opencode",
        "vendor": "OpenCode",
        "avatar": "OC",
        "color": "#334155",
        "model": "",
        "reasoning_effort": "",
        "role": "",
        "system_prompt": "",
        "enabled": True,
        "is_summarizer": False,
    },
    {
        "id": "aider",
        "name": "Aider",
        "cli": "aider",
        "vendor": "Aider",
        "avatar": "Ai",
        "color": "#15803D",
        "model": "",
        "reasoning_effort": "",
        "role": "",
        "system_prompt": "",
        "enabled": True,
        "is_summarizer": False,
    },
    {
        "id": "copilot",
        "name": "Copilot",
        "cli": "copilot",
        "vendor": "GitHub",
        "avatar": "Cp",
        "color": "#24292F",
        "model": "",
        "reasoning_effort": "",
        "role": "",
        "system_prompt": "",
        "enabled": True,
        "is_summarizer": False,
    },
    {
        "id": "kiro",
        "name": "Kiro",
        "cli": "kiro",
        "vendor": "AWS",
        "avatar": "Kr",
        "color": "#9A3412",
        "model": "",
        "reasoning_effort": "",
        "role": "",
        "system_prompt": "",
        "enabled": True,
        "is_summarizer": False,
    },
    {
        "id": "ollama",
        "name": "Ollama",
        "cli": "ollama",
        "vendor": "Ollama 本地",
        "avatar": "Ol",
        "color": "#52525B",
        "model": "",
        "reasoning_effort": "",
        "role": "",
        "system_prompt": "",
        "enabled": True,
        "is_summarizer": False,
    },
]

# Caches
_CACHE_LOCK = threading.Lock()
_CLI_CACHE: Optional[dict[str, dict[str, Any]]] = None
_MODELS_CACHE: Optional[dict[str, list[dict[str, str]]]] = None
_QUOTA_CACHE: Optional[dict[str, dict[str, Any]]] = None
_QUOTA_CACHE_AT: float = 0.0
_CODEX_CTX_CACHE: Optional[dict[str, int]] = None


class CLIInvokeError(RuntimeError):
    """Raised when a local CLI invocation fails or is cancelled."""


class ActiveProcessTracker:
    """Thread-safe subprocess lifecycle tracker for instant session cancellation."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cancelled = False
        self._procs: list[subprocess.Popen] = []

    @property
    def is_cancelled(self) -> bool:
        with self._lock:
            return self._cancelled

    @property
    def cancelled(self) -> bool:
        return self.is_cancelled

    def add_proc(self, proc: subprocess.Popen) -> None:
        with self._lock:
            if self._cancelled:
                self._kill(proc)
                return
            self._procs.append(proc)

    def remove_proc(self, proc: subprocess.Popen) -> None:
        with self._lock:
            if proc in self._procs:
                self._procs.remove(proc)

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
            procs = list(self._procs)
            self._procs.clear()
        for p in procs:
            self._kill(p)

    @staticmethod
    def _kill(proc: subprocess.Popen) -> None:
        if proc.poll() is not None:
            return
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                    capture_output=True,
                    timeout=5,
                    creationflags=CREATE_NO_WINDOW,
                )
            else:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


def build_refreshed_env() -> dict[str, str]:
    """Merge current process env with fresh Windows registry PATH so newly installed CLIs are found."""
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    if os.name == "nt":
        try:
            import winreg

            extra_paths: list[str] = []
            for root, sub in (
                (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                (winreg.HKEY_CURRENT_USER, r"Environment"),
            ):
                try:
                    with winreg.OpenKey(root, sub) as key:
                        val, _ = winreg.QueryValueEx(key, "Path")
                        extra_paths.extend(p for p in str(val).split(os.pathsep) if p)
                except OSError:
                    pass
            existing = env.get("PATH", "").split(os.pathsep)
            merged = list(dict.fromkeys([*existing, *extra_paths]))
            env["PATH"] = os.pathsep.join(merged)
        except Exception:
            pass
    return env


def resolve_cli_executable(cli_name: str, env: Optional[dict[str, str]] = None, custom_executable: str = "") -> str:
    """Resolve an executable path across Windows (.exe/.cmd/.bat) and POSIX."""
    env = env or build_refreshed_env()
    path_str = env.get("PATH", "")

    if (custom_executable or "").strip():
        cand = Path(custom_executable.strip().strip('"'))
        if cand.is_file():
            return str(cand)
        found = shutil.which(custom_executable.strip(), path=path_str)
        return found or ""

    spec = CLI_SPECS.get(cli_name) or {}
    binaries = spec.get("binaries") or ([cli_name] if cli_name != "custom" else [])
    for bin_name in binaries:
        if os.name == "nt":
            for suffix in ("", ".exe", ".cmd", ".bat"):
                found = shutil.which(f"{bin_name}{suffix}", path=path_str)
                if found:
                    return found
        else:
            found = shutil.which(bin_name, path=path_str)
            if found:
                return found
    return ""


def _read_json_file(path: Path, fallback: Any) -> Any:
    if not path.exists():
        return copy.deepcopy(fallback)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return copy.deepcopy(fallback)


def _write_json_file(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def invalidate_caches() -> None:
    global _CLI_CACHE, _MODELS_CACHE, _QUOTA_CACHE
    with _CACHE_LOCK:
        _CLI_CACHE = None
        _MODELS_CACHE = None
        _QUOTA_CACHE = None


def load_custom_agents() -> list[dict[str, Any]]:
    raw = _read_json_file(CUSTOM_AGENTS_FILE, [])
    return [item for item in raw if isinstance(item, dict) and item.get("id")] if isinstance(raw, list) else []


def load_agent_overrides() -> dict[str, Any]:
    raw = _read_json_file(AGENT_OVERRIDES_FILE, {"styles": {}, "hidden": []})
    if not isinstance(raw, dict):
        return {"styles": {}, "hidden": []}
    return {
        "styles": raw.get("styles") if isinstance(raw.get("styles"), dict) else {},
        "hidden": raw.get("hidden") if isinstance(raw.get("hidden"), list) else [],
    }


def _select_active_builtin_roster() -> list[dict[str, Any]]:
    """Auto-discover installed CLIs on this machine for zero-config onboarding."""
    env = build_refreshed_env()
    has_agy = bool(resolve_cli_executable("agy", env))
    has_native_claude = bool(resolve_cli_executable("claude", env))

    installed: list[dict[str, Any]] = []
    for cand in BUILTIN_ROSTER_CANDIDATES:
        aid = cand["id"]
        # Avoid duplicate Claude cards: prefer native `claude` if installed and `agy` is absent;
        # if `agy` is installed, keep the classic `summarizer` Claude card via `agy`.
        if aid == "summarizer" and not has_agy:
            continue
        if aid == "claude" and has_agy:
            continue
        if aid == "claude" and not has_native_claude:
            continue
        if resolve_cli_executable(cand["cli"], env):
            installed.append(copy.deepcopy(cand))

    if not installed:
        # Fresh machine with no CLIs installed yet: show the 4 flagship slots so the UI stays welcoming.
        fallback_ids = ("codex", "claude", "gemini", "ollama")
        installed = [copy.deepcopy(c) for c in BUILTIN_ROSTER_CANDIDATES if c["id"] in fallback_ids]

    if not any(a.get("is_summarizer") for a in installed) and installed:
        installed[-1]["is_summarizer"] = True
    return installed


def get_all_default_agents() -> list[dict[str, Any]]:
    """Return active built-in agents (with appearance overrides & hidden filter) + custom imported agents."""
    overrides = load_agent_overrides()
    hidden = set(overrides["hidden"])
    styles = overrides["styles"]

    result: list[dict[str, Any]] = []
    for ag in _select_active_builtin_roster():
        if ag["id"] in hidden:
            continue
        style = styles.get(ag["id"])
        if isinstance(style, dict):
            for key in ("name", "vendor", "avatar", "color"):
                if style.get(key):
                    ag[key] = str(style[key])
        result.append(ag)

    for custom in load_custom_agents():
        if custom["id"] not in hidden:
            result.append(copy.deepcopy(custom))

    if result and not any(a.get("is_summarizer") for a in result):
        result[-1]["is_summarizer"] = True
    return result


def add_custom_agent(payload: dict[str, Any]) -> dict[str, Any]:
    name = str(payload.get("name") or "").strip()
    cli = str(payload.get("cli") or "custom").strip().lower()
    if not name:
        raise ValueError("请输入 Agent 名称")
    if cli not in CLI_SPECS:
        raise ValueError(f"不支持的 CLI 适配器类型：{cli}")

    spec = CLI_SPECS[cli]
    vendor = str(payload.get("vendor") or "").strip() or spec["vendor"]
    avatar = (str(payload.get("avatar") or "").strip() or name[:2])[:2]
    color = str(payload.get("color") or "").strip()
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        color = spec["color"]

    agent = {
        "id": f"custom_{uuid.uuid4().hex[:8]}",
        "name": name[:32],
        "cli": cli,
        "vendor": vendor[:32],
        "avatar": avatar,
        "color": color,
        "model": str(payload.get("model") or "").strip(),
        "reasoning_effort": "xhigh" if cli == "codex" else "",
        "executable": str(payload.get("executable") or "").strip(),
        "extra_args": str(payload.get("extra_args") or "").strip(),
        "role": str(payload.get("role") or "").strip(),
        "system_prompt": str(payload.get("system_prompt") or "").strip(),
        "enabled": True,
        "is_summarizer": False,
        "is_custom": True,
    }
    items = load_custom_agents()
    items.append(agent)
    _write_json_file(CUSTOM_AGENTS_FILE, items)
    invalidate_caches()
    return agent


def update_agent_appearance(agent_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ValueError("Agent 名称不能为空")
    vendor = str(payload.get("vendor") or "").strip()
    avatar = (str(payload.get("avatar") or "").strip() or name[:2])[:2]
    color = str(payload.get("color") or "").strip()
    if color and not re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        color = ""

    customs = load_custom_agents()
    for item in customs:
        if item["id"] == agent_id:
            item["name"] = name[:32]
            if vendor:
                item["vendor"] = vendor[:32]
            item["avatar"] = avatar
            if color:
                item["color"] = color
            if "executable" in payload:
                item["executable"] = str(payload.get("executable") or "").strip()
            if "extra_args" in payload:
                item["extra_args"] = str(payload.get("extra_args") or "").strip()
            _write_json_file(CUSTOM_AGENTS_FILE, customs)
            invalidate_caches()
            return copy.deepcopy(item)

    overrides = load_agent_overrides()
    overrides["styles"][agent_id] = {
        "name": name[:32],
        "vendor": vendor[:32],
        "avatar": avatar,
        "color": color,
    }
    _write_json_file(AGENT_OVERRIDES_FILE, overrides)
    invalidate_caches()
    return {
        "id": agent_id,
        "name": name[:32],
        "vendor": vendor[:32],
        "avatar": avatar,
        "color": color,
    }


def delete_any_agent(agent_id: str) -> bool:
    customs = load_custom_agents()
    kept = [c for c in customs if c["id"] != agent_id]
    if len(kept) != len(customs):
        _write_json_file(CUSTOM_AGENTS_FILE, kept)
        invalidate_caches()
        return True

    overrides = load_agent_overrides()
    if agent_id not in overrides["hidden"]:
        overrides["hidden"].append(agent_id)
        _write_json_file(AGENT_OVERRIDES_FILE, overrides)
        invalidate_caches()
        return True
    return False


def restore_builtin_agents() -> None:
    overrides = load_agent_overrides()
    overrides["hidden"] = []
    _write_json_file(AGENT_OVERRIDES_FILE, overrides)
    invalidate_caches()


def _probe_version(exe: str, env: dict[str, str]) -> str:
    try:
        res = subprocess.run(
            [exe, "--version"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=5,
            creationflags=CREATE_NO_WINDOW,
        )
        out = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
        first = next((ln.strip() for ln in out.splitlines() if ln.strip()), "")
        return first[:48]
    except Exception:
        return ""


def detect_cli_status(force_refresh: bool = False) -> dict[str, dict[str, Any]]:
    global _CLI_CACHE
    with _CACHE_LOCK:
        if _CLI_CACHE is not None and not force_refresh:
            return copy.deepcopy(_CLI_CACHE)

    env = build_refreshed_env()
    version_cache: dict[str, str] = {}
    status: dict[str, dict[str, Any]] = {}
    for ag in get_all_default_agents():
        aid = ag["id"]
        cli = ag["cli"]
        exe = resolve_cli_executable(cli, env, ag.get("executable") or "")
        ver = ""
        if exe:
            if exe not in version_cache:
                version_cache[exe] = _probe_version(exe, env)
            ver = version_cache[exe]
        spec = CLI_SPECS.get(cli, CLI_SPECS["custom"])
        status[aid] = {
            "id": aid,
            "name": ag["name"],
            "cli": cli,
            "available": bool(exe),
            "status": "ready" if exe else "not_found",
            "status_label": "已发现" if exe else "未安装",
            "path": exe,
            "version": ver,
            "invocation": spec["invocation"],
            "access": spec["access"],
        }

    with _CACHE_LOCK:
        _CLI_CACHE = status
        return copy.deepcopy(status)


def _load_agy_models(env: dict[str, str]) -> list[dict[str, str]]:
    items = [{"id": "", "label": "跟随 CLI 默认"}]
    exe = resolve_cli_executable("agy", env)
    parsed: list[dict[str, str]] = []
    if exe:
        try:
            res = subprocess.run(
                [exe, "models"], capture_output=True, text=True, encoding="utf-8",
                errors="replace", env=env, timeout=8, creationflags=CREATE_NO_WINDOW,
            )
            for line in (res.stdout or "").splitlines():
                if "\t" in line:
                    mid, label = (p.strip() for p in line.split("\t", 1))
                    if mid and label:
                        parsed.append({"id": mid, "label": label})
        except Exception:
            pass
    items.extend(parsed if parsed else CLI_SPECS["agy"]["fallback_models"])
    return items


def _load_codex_models() -> list[dict[str, str]]:
    items = [{"id": "", "label": "跟随 CLI 默认"}]
    cache_path = Path.home() / ".codex" / "models_cache.json"
    parsed: list[dict[str, str]] = []
    if cache_path.exists():
        try:
            data = json.loads(cache_path.read_text(encoding="utf-8"))
            for m in data.get("models", []):
                if m.get("visibility") == "list" and m.get("slug"):
                    parsed.append({"id": m["slug"], "label": m.get("display_name") or m["slug"]})
        except Exception:
            pass
    items.extend(parsed if parsed else CLI_SPECS["codex"]["fallback_models"])
    return items


def _load_ollama_models(env: dict[str, str]) -> list[dict[str, str]]:
    items = [{"id": "", "label": "跟随 CLI 默认"}]
    exe = resolve_cli_executable("ollama", env)
    parsed: list[dict[str, str]] = []
    if exe:
        try:
            res = subprocess.run(
                [exe, "list"], capture_output=True, text=True, encoding="utf-8",
                errors="replace", env=env, timeout=6, creationflags=CREATE_NO_WINDOW,
            )
            for idx, line in enumerate((res.stdout or "").splitlines()):
                if idx == 0 and "NAME" in line.upper():
                    continue
                parts = line.split()
                if parts:
                    parsed.append({"id": parts[0], "label": parts[0]})
        except Exception:
            pass
    items.extend(parsed if parsed else CLI_SPECS["ollama"]["fallback_models"])
    return items


def get_available_models(force_refresh: bool = False) -> dict[str, list[dict[str, str]]]:
    global _MODELS_CACHE
    with _CACHE_LOCK:
        if _MODELS_CACHE is not None and not force_refresh:
            return copy.deepcopy(_MODELS_CACHE)

    env = build_refreshed_env()
    by_cli: dict[str, list[dict[str, str]]] = {}

    def _models_for(cli: str) -> list[dict[str, str]]:
        if cli in by_cli:
            return by_cli[cli]
        if cli == "agy":
            out = _load_agy_models(env)
        elif cli == "codex":
            out = _load_codex_models()
        elif cli == "ollama":
            out = _load_ollama_models(env)
        else:
            out = [{"id": "", "label": "跟随 CLI 默认"}, *CLI_SPECS.get(cli, {}).get("fallback_models", [])]
        by_cli[cli] = out
        return out

    result = {ag["id"]: copy.deepcopy(_models_for(ag["cli"])) for ag in get_all_default_agents()}
    with _CACHE_LOCK:
        _MODELS_CACHE = result
        return copy.deepcopy(result)


# ---------------------------------------------------------------------------
# Quota Lookup (Codex local session rate_limits & Antigravity `agy usage`)
# ---------------------------------------------------------------------------

def _format_reset_delta(reset_ts: Optional[float]) -> str:
    if not isinstance(reset_ts, (int, float)):
        return ""
    secs = max(0, int(reset_ts - time.time()))
    if secs < 60:
        return "即将重置"
    days, rem = divmod(secs, 86400)
    hours, rem = divmod(rem, 3600)
    mins = rem // 60
    if days > 0:
        return f"{days} 天 {hours} 小时后重置"
    if hours > 0:
        return f"{hours} 小时 {mins} 分钟后重置"
    return f"{mins} 分钟后重置"


def _parse_iso_ts(raw: str) -> Optional[float]:
    if not raw:
        return None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()
    except Exception:
        return None


def _read_agy_quotas(env: dict[str, str]) -> dict[str, dict[str, Any]]:
    exe = resolve_cli_executable("agy", env)
    if not exe:
        return {}
    try:
        res = subprocess.run(
            [exe, "usage", "--json"], capture_output=True, text=True,
            encoding="utf-8", errors="replace", env=env, timeout=10, creationflags=CREATE_NO_WINDOW,
        )
        if res.returncode != 0 or not (res.stdout or "").strip():
            return {}
        data = json.loads(res.stdout)
        groups = (((data.get("command") or {}).get("data") or {}).get("groups")) or []
        out: dict[str, dict[str, Any]] = {}
        for grp in groups:
            gname = str(grp.get("name") or "")
            low = gname.lower()
            target_key = "gemini" if "gemini" in low else ("claude" if "claude" in low else "")
            if not target_key:
                continue
            weekly = five_hour = None
            for b in grp.get("buckets") or []:
                frac = b.get("remaining_fraction")
                if not isinstance(frac, (int, float)):
                    continue
                ts = _parse_iso_ts(str(b.get("reset_time") or ""))
                entry = {"remaining_percent": max(0, min(100, int(round(frac * 100)))), "reset_at": ts, "reset_label": _format_reset_delta(ts)}
                win = str(b.get("window") or "").lower()
                if win == "weekly":
                    weekly = entry
                elif win in ("5h", "five_hour", "5_hour"):
                    five_hour = entry
            if weekly or five_hour:
                out[target_key] = {"available": True, "group_name": gname, "weekly": weekly, "five_hour": five_hour, "source": "agy usage"}
        return out
    except Exception:
        return {}


def _read_codex_quota() -> dict[str, Any]:
    sess_dir = Path.home() / ".codex" / "sessions"
    if not sess_dir.exists():
        return {"available": False, "note": "尚未记录到 Codex 额度数据，对话一次后自动显示"}
    try:
        files = sorted(sess_dir.rglob("*.jsonl"), key=lambda p: p.stat().st_mtime, reverse=True)
        for fp in files[:8]:
            for ln in reversed(fp.read_text(encoding="utf-8", errors="replace").splitlines()):
                if "rate_limits" not in ln:
                    continue
                try:
                    obj = json.loads(ln)
                except json.JSONDecodeError:
                    continue
                rl = (obj.get("payload") or {}).get("rate_limits") or obj.get("rate_limits")
                if not isinstance(rl, dict):
                    continue
                weekly = five_hour = None
                for key in ("secondary", "primary"):
                    bucket = rl.get(key)
                    if not isinstance(bucket, dict) or not isinstance(bucket.get("used_percent"), (int, float)):
                        continue
                    ts = float(bucket["resets_at"]) if isinstance(bucket.get("resets_at"), (int, float)) else None
                    entry = {
                        "remaining_percent": max(0, min(100, int(round(100.0 - float(bucket["used_percent"]))))),
                        "reset_at": ts,
                        "reset_label": _format_reset_delta(ts),
                    }
                    if int(bucket.get("window_minutes") or 0) >= 1440 or key == "secondary":
                        weekly = entry
                    else:
                        five_hour = entry
                if weekly or five_hour:
                    return {"available": True, "group_name": "Codex 订阅额度", "weekly": weekly, "five_hour": five_hour, "source": "codex session"}
    except Exception:
        pass
    return {"available": False, "note": "尚未记录到 Codex 额度数据，对话一次后自动显示"}


def get_agent_quotas(force_refresh: bool = False) -> dict[str, dict[str, Any]]:
    global _QUOTA_CACHE, _QUOTA_CACHE_AT
    with _CACHE_LOCK:
        if _QUOTA_CACHE is not None and not force_refresh and (time.time() - _QUOTA_CACHE_AT) < 60:
            return copy.deepcopy(_QUOTA_CACHE)

    env = build_refreshed_env()
    agy_groups = _read_agy_quotas(env)
    codex_q = _read_codex_quota()
    quotas: dict[str, dict[str, Any]] = {}
    for ag in get_all_default_agents():
        aid, cli = ag["id"], ag["cli"]
        model_low = (ag.get("model") or "").lower()
        if cli == "codex":
            quotas[aid] = codex_q
        elif cli == "agy":
            key = "claude" if (aid == "summarizer" or "claude" in model_low) else "gemini"
            quotas[aid] = agy_groups.get(key) or {"available": False, "note": f"暂未获取到 {key.title()} 额度"}
        elif cli == "ollama":
            quotas[aid] = {"available": False, "note": "Ollama 为本地离线推理，无云端限额"}
        else:
            quotas[aid] = {"available": False, "note": f"{ag['name']} CLI 暂未开放周额度查询接口"}

    with _CACHE_LOCK:
        _QUOTA_CACHE = quotas
        _QUOTA_CACHE_AT = time.time()
        return copy.deepcopy(quotas)


# ---------------------------------------------------------------------------
# Context Window & Token Accounting
# ---------------------------------------------------------------------------

def _get_codex_context_windows() -> dict[str, int]:
    global _CODEX_CTX_CACHE
    if _CODEX_CTX_CACHE is not None:
        return _CODEX_CTX_CACHE
    windows: dict[str, int] = {}
    cache_path = Path.home() / ".codex" / "models_cache.json"
    if cache_path.exists():
        try:
            for m in json.loads(cache_path.read_text(encoding="utf-8")).get("models", []):
                slug, cw = (m.get("slug") or "").strip().lower(), m.get("context_window")
                if slug and isinstance(cw, (int, float)) and cw > 0:
                    windows[slug] = int(cw)
        except Exception:
            pass
    _CODEX_CTX_CACHE = windows
    return windows


def resolve_context_window(cli_name: str, model: str = "", reported_model: str = "", reported_window: Optional[int] = None) -> Optional[int]:
    if isinstance(reported_window, (int, float)) and reported_window > 0:
        return int(reported_window)
    if cli_name == "codex":
        return CODEX_CONTEXT_WINDOW
    cand = (reported_model or model or "").strip().lower()
    if cand and cand != "未报告":
        if cand in _get_codex_context_windows():
            return _get_codex_context_windows()[cand]
        if cand.startswith(("gemini-4", "gemini-3", "gemini-2.5", "gemini-pro", "claude-opus-5", "claude-sonnet-5")):
            return 1_000_000
        if cand.startswith(("claude-", "glm-")):
            return 200_000
        if cand.startswith(("kimi-", "hy4", "hy3", "qwen")):
            return 256_000
        if cand.startswith("deepseek-"):
            return 128_000
    return CLI_SPECS.get(cli_name, {}).get("default_context")


def _compute_total_tokens(cli_name: str, usage: Optional[dict[str, Any]]) -> Optional[int]:
    if not isinstance(usage, dict):
        return None

    def _num(key: str) -> int:
        try:
            return max(0, int(usage.get(key) or 0))
        except (TypeError, ValueError):
            return 0

    if cli_name == "codex":
        total = max(_num("total_tokens"), max(_num("input_tokens"), _num("cached_input_tokens")) + _num("output_tokens"))
    elif cli_name == "agy":
        total = max(_num("total_tokens"), _num("input_tokens") + _num("cache_read_tokens") + (_num("cache_write_tokens") or _num("cache_creation_input_tokens")) + _num("output_tokens"))
    elif cli_name in ("codebuddy", "claude"):
        total = max(_num("total_tokens"), _num("input_tokens") + _num("cache_creation_input_tokens") + _num("cache_read_input_tokens") + _num("output_tokens"))
    else:
        total = max(_num("total_tokens"), _num("input_tokens") + _num("output_tokens"))
    return total if total > 0 else None


# ---------------------------------------------------------------------------
# Unified CLI Command Builder & Stream Parser
# ---------------------------------------------------------------------------

def _build_command(
    cli_name: str,
    exe: str,
    prompt: str,
    model: str,
    reasoning_effort: str,
    extra: list[str],
    valid_images: list[str],
) -> tuple[list[str], Optional[str]]:
    """Build (argv, stdin_payload) for any of the 12 supported CLI adapters."""
    if cli_name == "agy":
        args = [exe, "--output-format", "stream-json", "--disable-slash-commands", *extra]
        if valid_images:
            args.extend(["--add-dir", str(UPLOADS_DIR)])
        if model:
            args.extend(["--model", model])
        args.extend(["-p", prompt])
        if os.name == "nt" and len(subprocess.list2cmdline(args).encode("utf-16-le")) // 2 >= 32767:
            raise CLIInvokeError("输入内容超过 agy 的 Windows 命令行长度限制")
        return args, None

    if cli_name in ("codebuddy", "claude"):
        args = [exe, "-p", "--output-format", "stream-json", "--verbose", "--include-partial-messages", "--no-session-persistence", "--tools", "", *extra]
        if model:
            args.extend(["--model", model])
        if valid_images:
            args.extend(["--input-format", "stream-json"])
            blocks: list[dict[str, Any]] = []
            for img_path in valid_images:
                p = Path(img_path)
                mime = mimetypes.guess_type(p.name)[0] or "image/png"
                if mime not in ("image/png", "image/jpeg", "image/webp", "image/gif"):
                    mime = "image/png"
                blocks.append({"type": "image", "source": {"type": "base64", "media_type": mime, "data": base64.b64encode(p.read_bytes()).decode("ascii")}})
            blocks.append({"type": "text", "text": prompt})
            return args, json.dumps({"type": "user", "message": {"role": "user", "content": blocks}}, ensure_ascii=False) + "\n"
        return args, prompt

    if cli_name == "codex":
        args = [
            exe, "exec", "--json", "--skip-git-repo-check", "-s", "read-only",
            "-c", f"model_context_window={CODEX_CONTEXT_WINDOW}",
            "-c", f"model_auto_compact_token_limit={CODEX_AUTO_COMPACT_LIMIT}",
            *extra,
        ]
        for img_path in valid_images:
            args.extend(["-i", img_path])
        if model:
            args.extend(["-m", model])
        if reasoning_effort:
            args.extend(["-c", f'model_reasoning_effort="{reasoning_effort}"'])
        args.append("-")
        return args, prompt

    if cli_name in ("gemini", "qwen"):
        args = [exe, "--output-format", "stream-json", *extra]
        if model:
            args.extend(["-m", model])
        args.extend(["-p", prompt])
        return args, None

    if cli_name == "opencode":
        args = [exe, "run", "--format", "json", *extra]
        if model:
            args.extend(["-m", model])
        args.append(prompt)
        return args, None

    if cli_name == "aider":
        args = [exe, "--no-git", "--no-auto-commits", "--yes-always", "--no-pretty", *extra]
        if model:
            args.extend(["--model", model])
        args.extend(["--message", prompt])
        return args, None

    if cli_name == "copilot":
        args = [exe, "-p", prompt, *extra]
        if model:
            args.extend(["--model", model])
        return args, None

    if cli_name == "kiro":
        args = [exe, "chat", "--no-interactive", *extra, prompt]
        return args, None

    if cli_name == "ollama":
        chosen = model or "qwen3:8b"
        return [exe, "run", chosen, *extra], prompt

    if cli_name == "custom":
        used_prompt = False
        rendered: list[str] = []
        for tok in extra:
            if "{prompt}" in tok:
                used_prompt = True
                tok = tok.replace("{prompt}", prompt)
            if "{model}" in tok:
                tok = tok.replace("{model}", model)
            rendered.append(tok)
        return [exe, *rendered], (None if used_prompt else prompt)

    raise CLIInvokeError(f"不支持的 CLI 类型: {cli_name}")


def _parse_stream_line(cli_name: str, raw_line: str) -> tuple[Optional[str], Optional[str], Optional[str], Optional[str], Optional[dict[str, Any]]]:
    """Parse one stdout line -> (delta_text, final_override, reported_model, error_text, usage_dict)."""
    if cli_name in ("custom", "aider", "copilot", "kiro", "ollama"):
        cleaned = re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", raw_line)
        return (cleaned if cleaned else None), None, None, None, None

    line = raw_line.strip()
    if not line or not line.startswith("{"):
        return None, None, None, None, None
    try:
        obj = json.loads(line)
    except json.JSONDecodeError:
        return None, None, None, None, None

    if cli_name == "agy":
        ev = obj.get("event")
        if ev == "init":
            return None, None, (obj.get("init") or {}).get("model") or None, None, None
        if ev == "step_update":
            su = obj.get("step_update") or {}
            usage = su.get("usage") if isinstance(su.get("usage"), dict) else None
            if su.get("step_type") == "agent_response":
                delta = su.get("text_delta")
                if delta or usage:
                    return (str(delta) if delta else None), None, None, None, usage
        if ev == "result":
            res = obj.get("result") or {}
            usage = res.get("usage") if isinstance(res.get("usage"), dict) else None
            if res.get("status") and str(res.get("status")).upper() not in ("SUCCESS", "OK"):
                return None, None, None, str(res.get("error") or res.get("response") or "执行失败"), usage
            return None, (str(res["response"]) if res.get("response") else None), None, None, usage
        return None, None, None, None, None

    if cli_name in ("codebuddy", "claude"):
        typ = obj.get("type")
        if typ == "stream_event":
            inner = obj.get("event") or {}
            itype = inner.get("type")
            if itype == "message_start":
                msg = inner.get("message") or {}
                return None, None, msg.get("model") or None, None, (msg.get("usage") if isinstance(msg.get("usage"), dict) else None)
            if itype == "message_delta":
                return None, None, None, None, (inner.get("usage") if isinstance(inner.get("usage"), dict) else None)
            if itype == "content_block_delta":
                d = inner.get("delta") or {}
                if d.get("type") == "text_delta" and d.get("text"):
                    return str(d["text"]), None, None, None, None
            return None, None, None, None, None
        if typ == "assistant":
            msg = obj.get("message") or {}
            parts = [c.get("text", "") for c in (msg.get("content") or []) if isinstance(c, dict) and c.get("type") == "text"]
            return None, ("".join(parts) if parts else None), msg.get("model") or None, None, (msg.get("usage") if isinstance(msg.get("usage"), dict) else None)
        if typ == "result":
            usage = dict(obj["usage"]) if isinstance(obj.get("usage"), dict) else None
            if isinstance(obj.get("modelUsage"), dict):
                for info in obj["modelUsage"].values():
                    if isinstance(info, dict) and isinstance(info.get("contextWindow"), (int, float)) and info["contextWindow"] > 0:
                        usage = usage or {}
                        usage["_context_window"] = int(info["contextWindow"])
                        break
            if obj.get("is_error"):
                return None, None, None, str(obj.get("result") or "执行失败"), usage
            return None, (str(obj["result"]) if obj.get("result") else None), None, None, usage
        return None, None, None, None, None

    if cli_name == "codex":
        typ = obj.get("type")
        if typ == "item.delta":
            d = obj.get("delta")
            if isinstance(d, str) and d:
                return d, None, None, None, None
            if isinstance(d, dict) and d.get("text"):
                return str(d["text"]), None, None, None, None
        if typ in ("item.completed", "item.updated"):
            item = obj.get("item") or {}
            if item.get("type") == "agent_message" and item.get("text"):
                return None, str(item["text"]), None, None, None
        if typ == "turn.completed":
            return None, None, None, None, (obj.get("usage") if isinstance(obj.get("usage"), dict) else None)
        if typ == "error":
            return None, None, None, str(obj.get("message") or "Codex 执行失败"), None
        if typ == "turn.failed":
            return None, None, None, str((obj.get("error") or {}).get("message") or "Codex 回合失败"), None
        return None, None, None, None, None

    if cli_name in ("gemini", "qwen"):
        typ = obj.get("type")
        if typ == "init":
            return None, None, obj.get("model") or None, None, None
        if typ == "message" and obj.get("role") == "assistant" and isinstance(obj.get("content"), str) and obj["content"]:
            return (obj["content"] if obj.get("delta") else None), (None if obj.get("delta") else obj["content"]), None, None, None
        if typ == "result":
            stats = obj.get("stats") if isinstance(obj.get("stats"), dict) else None
            if obj.get("status") and str(obj.get("status")).lower() not in ("success", "ok"):
                return None, None, None, str(obj.get("error") or f"{cli_name} 执行失败"), stats
            return None, None, None, None, stats
        if typ == "error":
            return None, None, None, str(obj.get("message") or obj.get("error") or f"{cli_name} 执行失败"), None
        return None, None, None, None, None

    if cli_name == "opencode":
        typ = obj.get("type")
        if typ == "text":
            part = obj.get("part") or {}
            txt = part.get("text") or obj.get("text")
            if isinstance(txt, str) and txt:
                return txt, None, None, None, None
        if typ == "error":
            return None, None, None, str(obj.get("message") or obj.get("error") or "OpenCode 执行失败"), None
        return None, None, None, None, None

    return None, None, None, None, None


def stream_cli_agent(
    cli_name: str,
    prompt: str,
    tracker: ActiveProcessTracker,
    on_event: Optional[Callable[[str, dict[str, Any]], None]] = None,
    model: str = "",
    reasoning_effort: str = "",
    timeout: int = 300,
    executable: str = "",
    extra_args: str = "",
    image_paths: Optional[list[str]] = None,
) -> dict[str, Any]:
    """Run any registered CLI adapter inside an empty sandbox directory and emit unified stream events."""
    def emit(ev: str, payload: dict[str, Any]) -> None:
        if on_event:
            try:
                on_event(ev, payload)
            except Exception:
                pass

    if tracker.is_cancelled:
        raise CLIInvokeError("讨论已取消")

    SANDBOX_DIR.mkdir(parents=True, exist_ok=True)
    env = build_refreshed_env()
    exe = resolve_cli_executable(cli_name, env, executable)
    if not exe:
        msg = f"未找到命令 `{executable or cli_name}`，请确认已安装或检查路径。"
        emit("error", {"message": msg})
        raise CLIInvokeError(msg)

    parsed_extra: list[str] = []
    if (extra_args or "").strip():
        try:
            parsed_extra = shlex.split(extra_args.strip(), posix=(os.name != "nt"))
        except ValueError:
            parsed_extra = extra_args.strip().split()

    valid_images = [p for p in (image_paths or []) if p and Path(p).is_file()][:6]
    args, stdin_payload = _build_command(
        cli_name, exe, prompt, (model or "").strip(), (reasoning_effort or "").strip(), parsed_extra, valid_images
    )

    t0 = time.monotonic()
    try:
        proc = subprocess.Popen(
            args,
            cwd=str(SANDBOX_DIR),
            stdin=subprocess.PIPE if stdin_payload is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
            env=env,
            creationflags=CREATE_NO_WINDOW,
        )
    except OSError as exc:
        raise CLIInvokeError(f"`{cli_name}` 无法启动：{exc}") from exc

    tracker.add_proc(proc)
    emit("start", {})

    stderr_chunks: list[str] = []
    threading.Thread(target=lambda: stderr_chunks.extend(proc.stderr or []), daemon=True).start()

    timed_out = threading.Event()
    timer = threading.Timer(timeout, lambda: (timed_out.set(), ActiveProcessTracker._kill(proc)) if proc.poll() is None else None)
    timer.daemon = True
    timer.start()

    if stdin_payload is not None and proc.stdin is not None:
        def _feed() -> None:
            try:
                proc.stdin.write(stdin_payload)
                proc.stdin.close()
            except Exception:
                pass
        threading.Thread(target=_feed, daemon=True).start()

    streamed: list[str] = []
    final_override: Optional[str] = None
    reported_model: Optional[str] = None
    error_text: Optional[str] = None
    merged_usage: dict[str, Any] = {}
    reported_window: Optional[int] = None

    try:
        assert proc.stdout is not None
        for raw_line in proc.stdout:
            if tracker.is_cancelled:
                break
            delta, override, mdl, err, usage = _parse_stream_line(cli_name, raw_line)
            if mdl:
                reported_model = mdl
            if isinstance(usage, dict):
                if isinstance(usage.get("_context_window"), (int, float)):
                    reported_window = int(usage["_context_window"])
                for k, v in usage.items():
                    if k != "_context_window" and v is not None:
                        merged_usage[k] = v
            if err:
                error_text = err
            if override is not None:
                final_override = override
            if delta:
                streamed.append(delta)
                total_tok = _compute_total_tokens(cli_name, merged_usage)
                ctx_win = resolve_context_window(cli_name, model, reported_model or "", reported_window)
                emit("delta", {"delta": delta, "reported_model": reported_model, "total_tokens": total_tok, "context_window": ctx_win})
        proc.wait(timeout=10)
    finally:
        timer.cancel()
        tracker.remove_proc(proc)

    elapsed = round(time.monotonic() - t0, 2)
    if tracker.is_cancelled:
        raise CLIInvokeError("讨论已取消")
    if timed_out.is_set():
        raise CLIInvokeError(f"{cli_name} 响应超时（>{timeout}s）")

    text = (final_override if (final_override and len(final_override) >= len("".join(streamed))) else "".join(streamed)).strip()
    if error_text and not text:
        raise CLIInvokeError(error_text)
    if proc.returncode != 0 and not text:
        err_tail = "".join(stderr_chunks).strip()[-400:]
        raise CLIInvokeError(err_tail or f"{cli_name} 返回非零退出码 {proc.returncode}")
    if not text:
        raise CLIInvokeError(f"{cli_name} 未返回有效内容")

    total_tokens = _compute_total_tokens(cli_name, merged_usage)
    context_window = resolve_context_window(cli_name, model, reported_model or "", reported_window)
    context_percent = round(min(100.0, (total_tokens * 100.0) / context_window), 1) if (total_tokens and context_window) else None

    result = {
        "text": text,
        "elapsed": elapsed,
        "reported_model": reported_model or model or "CLI 默认",
        "total_tokens": total_tokens,
        "context_window": context_window,
        "context_percent": context_percent,
    }
    emit("done", result)
    return result


def test_cli_connection(agent_id: str, model: str = "", reasoning_effort: str = "") -> dict[str, Any]:
    """Run a quick live connectivity check against one configured agent."""
    ag = next((a for a in get_all_default_agents() if a["id"] == agent_id), None)
    if ag is None:
        return {"ok": False, "message": "未找到该 Agent 配置"}
    try:
        res = stream_cli_agent(
            ag["cli"],
            "请只回复两个字：正常",
            ActiveProcessTracker(),
            model=model or ag.get("model", ""),
            reasoning_effort=reasoning_effort or ag.get("reasoning_effort", ""),
            timeout=45,
            executable=ag.get("executable", ""),
            extra_args=ag.get("extra_args", ""),
        )
        return {"ok": True, "message": f"连接正常（{res['elapsed']}s · {res['reported_model']}）", "elapsed": res["elapsed"], "reported_model": res["reported_model"]}
    except Exception as exc:
        return {"ok": False, "message": str(exc)}


def generate_topic_title_ai(
    text: str,
    attachments: list[dict[str, Any]] | None = None,
    tracker: ActiveProcessTracker | None = None,
) -> str:
    """Summarize the user's opening message into a crisp 6-14 char topic headline via a fast local CLI."""
    body = MENTION_RE.sub("", str(text or "")).strip()
    att_names = [str(a.get("name") or "") for a in (attachments or []) if isinstance(a, dict) and a.get("name")]
    if not body and not att_names:
        return ""
    snippet = "\n".join(p for p in (body[:700], ("附带文件：" + "、".join(att_names[:5])) if att_names else "") if p)
    prompt = (
        "请根据下面用户的发言提炼一个简洁、准确的中文群聊主题名称"
        "（提取核心主旨大意，6到14个字，不要引号、书名号、句号或省略号，只输出标题本身，不要任何解释或前缀）：\n\n"
        f"{snippet}"
    )

    env = build_refreshed_env()
    candidates: list[tuple[str, str]] = []
    if resolve_cli_executable("codebuddy", env):
        candidates.extend([("codebuddy", "glm-5.3-flash"), ("codebuddy", "deepseek-v4.1-flash")])
    if resolve_cli_executable("gemini", env):
        candidates.append(("gemini", "gemini-2.5-flash"))
    if resolve_cli_executable("agy", env):
        candidates.append(("agy", "gemini-3.5-flash"))
    if resolve_cli_executable("claude", env):
        candidates.append(("claude", "claude-haiku-4-5"))
    if resolve_cli_executable("qwen", env):
        candidates.append(("qwen", ""))
    if resolve_cli_executable("codex", env):
        candidates.append(("codex", ""))

    active = tracker or ActiveProcessTracker()
    for cli_name, model_id in candidates:
        if active.is_cancelled:
            return ""
        try:
            res = stream_cli_agent(cli_name, prompt, active, model=model_id, timeout=30)
            title = clean_generated_title(res.get("text") or "", max_len=18)
            if 2 <= len(title) <= 18:
                return title
        except Exception:
            continue
    return ""
