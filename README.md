<p align="center">
  <strong>English</strong> &nbsp;|&nbsp; <a href="./README_ZH.md">简体中文</a>
</p>

# Agent Roundtable

> Bring the local AI CLI agents already installed on your machine — Claude, Codex, Gemini, Antigravity, CodeBuddy, Qwen, Ollama, and more — to one shared roundtable: **Blind Answers → Cross-Critique → Final Synthesis**.  
> **Zero API Keys · Zero Proxy Servers · Local-First Data · Frameless Native Desktop App · Ready-to-Use Agent Skill**

---

## Core Design

1. **Reuse Your Existing Local CLIs**: No extra API keys, no third-party relay servers, and no credential sharing. Whatever AI CLIs you already have logged in locally are **auto-discovered and seated automatically** on launch.
2. **True Blind Answers & Cross-Critique**: In Stage 1, every agent answers independently without seeing peers' responses to eliminate anchoring bias. In Stage 2, agents read and critique each other's proposals by name and refine their own. Finally, the synthesizer merges consensus, surfaces real disagreements, and fills blind spots.
3. **Minimal, Clean Architecture**: The entire backend consists of 5 single-responsibility Python modules. HTTP/SSE and Office document parsing rely purely on the Python standard library; external dependencies are just `pywebview` and `pypdf`.
4. **Both a Desktop App and a Standard Agent Skill**: Ships with a progressive-disclosure [`SKILL.md`](./SKILL.md) compatible with `hermes-agent`, Antigravity, Claude Code, and Codex, so your AI assistant can install, verify, and launch it for you in one step.

---

## Key Features

- **Seamless Frameless Desktop Window**: Dedicated `36px` integrated titlebar that matches light/dark surfaces seamlessly, with a 3-way theme pill switcher (**System / Light / Dark**, `220ms` smooth transition), hold-to-drag window movement, snap-to-maximize, double-click maximize, and 8-direction edge resize.
- **Auto-Discovery for 12+ Local CLI Agents**: Auto-detects installed CLIs on startup, supports one-click import of custom CLIs, right-click editing of name / avatar / color / deletion, and per-agent model & reasoning-effort selectors.
- **Live Weekly Quota Rings & Context Usage**: Sidebar displays real weekly quota rings for Codex / Antigravity / Claude (hover for weekly + 5-hour reset countdowns). Every turn displays `Context xx% · Duration xx.xs`.
- **Flexible Roundtable Modes**:
  - **Blind → Critique → Synthesis** and **Free Discussion** modes with **1–20 customizable rounds**;
  - **`@all`** quick mention to address every enabled model at once, plus `@member` direct mentions, per-message follow-ups, and one-click retry;
  - **30 curated everyday prompt starters**, randomly displaying 3 fresh ideas on every launch or new chat.
- **Multimodal & Document Attachments**: Attach files via the paperclip button, paste screenshots directly with `Ctrl+V`, or drag & drop. Supports **Images (PNG/JPG/WebP/GIF), PDF, Word (`.docx`), Excel (`.xlsx`), PowerPoint (`.pptx`), and plain text / source code**.
- **Fast History Management & Search**:
  - Double-click any history item to rename inline, or right-click for **7 actions** (Rename, Pin `Alt+Shift+P`, Mark Unread, Copy Markdown, Fork Session, Stop, Delete);
  - Automatic gist-based topic naming from your opening message (instant local extraction + background lightweight AI refinement; manually renamed titles are locked and never overwritten);
  - **`Ctrl+K` Global Search Palette** with millisecond in-memory search across session titles, prose, and fenced code blocks (`All / Prose / Code & Commands` filters, one-click Copy Code, and jump-to-keyword highlighting).

---

## Supported Local CLI Agents (12+ Ecosystems)

Installed CLIs join the roundtable automatically on launch; any others can be added anytime via the sidebar **Import** button:

| Agent | CLI Command | Ecosystem / Vendor | Native Images | Weekly Quota | Notes |
| :--- | :--- | :--- | :---: | :---: | :--- |
| **Codex** | `codex` | OpenAI | ✅ (`-i`) | ✅ | 1M context window enabled by default + reasoning effort |
| **Antigravity** | `agy` | Google / Anthropic | ✅ (`--add-dir`) | ✅ | Gemini 4 / Claude 5.5 models + live weekly/5h quotas |
| **Claude Code** | `claude` | Anthropic | ✅ (`stream-json`) | — | Official CLI with tools disabled for pure discussion |
| **CodeBuddy** | `codebuddy` | Tencent | ✅ (`stream-json`) | — | Kimi / DeepSeek / GLM / Hunyuan models |
| **Gemini CLI** | `gemini` | Google Open Source | Docs / Path | — | Official open-source Gemini CLI |
| **Qwen Code** | `qwen` | Alibaba | Docs / Path | — | Open-source Qwen CLI |
| **OpenCode** | `opencode` | Open Source | Docs / Path | — | Supports `opencode run --format json` |
| **Aider** | `aider` | Open Source | Docs / Path | — | Runs with `--no-git --no-auto-commits` |
| **GitHub Copilot** | `copilot` | GitHub | Docs / Path | — | Official terminal Copilot CLI |
| **Kiro / Amazon Q** | `kiro-cli` / `q` | AWS | Docs / Path | — | Non-interactive chat mode |
| **Ollama** | `ollama` | Local Offline | Docs / Path | Unlimited | Auto-discovers locally pulled models via `ollama list` |
| **Custom CLI** | Any executable | Custom | Docs / Path | — | Supports `{prompt}` / `{model}` templates or stdin pipe |

---

## Quick Start (Desktop App)

### Prerequisites
- Python `3.11+` ([`uv`](https://docs.astral.sh/uv/) recommended for instant setup)
- Windows 10/11 (built-in Edge WebView2), macOS, or Linux
- At least 1 local AI CLI installed and signed in (2+ recommended for cross-critique)

### One-Click Install & Desktop Shortcut

```bash
git clone <your-repo-url> agent-roundtable
cd agent-roundtable
python scripts/install_desktop.py
```

After setup:
- **Windows**: Double-click the **`Agent 群聊室`** shortcut on your Desktop (console-free native window);
- **macOS / Linux**: Run `.venv/bin/python desktop.py`;
- **Web mode (optional)**: Run `.venv/bin/python -m roundtable.server` and open `http://127.0.0.1:18796`.

---

## Use as an Agent Skill

This repository is a standard cross-ecosystem Agent Skill (`SKILL.md` + `references/` + `scripts/` + `assets/`) compatible with **Antigravity, Hermes Agent, Claude Code, Codex, and Cursor**:

```bash
# Copy or symlink this folder into your skills directory:
# Antigravity:  ~/.gemini/config/skills/agent-roundtable
# Hermes Agent: ~/.hermes/skills/agent-roundtable
# Claude Code:  ~/.claude/skills/agent-roundtable
```

Then simply ask your agent:
> "Install and launch the agent-roundtable desktop app."

---

## Project Structure

```text
agent-roundtable/
├── SKILL.md                   # Standard Agent Skill entry (progressive disclosure)
├── README.md                  # English documentation
├── README_ZH.md               # Simplified Chinese documentation
├── pyproject.toml             # Minimal dependencies (pywebview + pypdf)
├── desktop.py                 # Native frameless desktop shell
├── roundtable/                # 5 focused backend modules
│   ├── adapters.py            # Declarative 12+ CLI registry, streaming & quota telemetry
│   ├── attachments.py         # Image, PDF, Office (DOCX/XLSX/PPTX) & code extraction
│   ├── prompts.py             # Blind / critique / free / synthesis / gist naming / export
│   ├── engine.py              # Session store, scheduler, SSE bus & full-text search
│   └── server.py              # Thin HTTP/SSE router & exclusive-port embedded server
├── static/                    # Finalized Apple-inspired minimalist UI (zero build step)
├── scripts/install_desktop.py # One-click venv setup & Windows desktop shortcut installer
├── references/                # Progressive reference docs (adapters & troubleshooting)
└── assets/                    # App icon & sponsor QR codes
```

---

## Privacy & Isolation

- All chats, attachments, and settings stay strictly inside local `data/` — **nothing is ever sent to any intermediate cloud service**.
- Every CLI subprocess runs inside an isolated empty sandbox (`data/sandbox_empty/`) with tool/write access restricted wherever supported.
- Local CLI credentials and auth files are never read or exposed.

---

## Sponsor the Author

If **Agent Roundtable** saves you time and makes multi-model collaboration smoother, feel free to buy the author a coffee!

<table>
  <tr>
    <td align="center" width="240">
      <img src="./assets/wechat-pay.jpg" alt="WeChat Pay QR Code" width="200" /><br />
      <strong>WeChat Pay (微信赞赏)</strong>
    </td>
    <td align="center" width="240">
      <img src="./assets/alipay.jpg" alt="Alipay QR Code" width="200" /><br />
      <strong>Alipay (支付宝赞赏)</strong>
    </td>
  </tr>
</table>

---

## License

MIT © Agent Roundtable Contributors
