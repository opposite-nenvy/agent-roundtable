# CLI Adapters Reference

`roundtable/adapters.py` uses a single declarative registry (`CLI_SPECS`) to support 12 local CLI ecosystems without duplicating orchestration code.

## Supported Protocols

| `cli` key | Command | Output Format | Multimodal Images | Quota Source |
| :--- | :--- | :--- | :--- | :--- |
| `codex` | `codex exec --json -s read-only -c model_context_window=1000000 -` | JSONL (`item.delta` / `item.completed` / `turn.completed`) | Native `-i <path>` | `~/.codex/sessions/**/*.jsonl` (`rate_limits`) |
| `agy` | `agy --output-format stream-json --disable-slash-commands -p <prompt>` | JSONL (`init` / `step_update` / `result`) | `--add-dir data/uploads` | `agy usage --json` |
| `claude` | `claude -p --output-format stream-json --verbose --include-partial-messages --no-session-persistence --tools ""` | Anthropic stream-json | `--input-format stream-json` base64 blocks | Not exposed by CLI |
| `codebuddy` | `codebuddy -p --output-format stream-json --verbose --include-partial-messages --no-session-persistence --tools ""` | Anthropic stream-json | `--input-format stream-json` base64 blocks | Not exposed by CLI |
| `gemini` | `gemini --output-format stream-json -p <prompt>` | Gemini stream-json | Text/path in prompt | Not exposed by CLI |
| `qwen` | `qwen --output-format stream-json -p <prompt>` | Gemini-compatible stream-json | Text/path in prompt | Not exposed by CLI |
| `opencode` | `opencode run --format json <prompt>` | OpenCode JSON events | Text/path in prompt | Not exposed by CLI |
| `aider` | `aider --no-git --no-auto-commits --yes-always --no-pretty --message <prompt>` | Plain stdout (ANSI stripped) | Text/path in prompt | Not exposed by CLI |
| `copilot` | `copilot -p <prompt>` | Plain stdout (ANSI stripped) | Text/path in prompt | Not exposed by CLI |
| `kiro` | `kiro-cli chat --no-interactive <prompt>` | Plain stdout (ANSI stripped) | Text/path in prompt | Not exposed by CLI |
| `ollama` | `ollama run <model>` (prompt via stdin) | Plain stdout (ANSI stripped) | Text/path in prompt | Local offline (unlimited) |
| `custom` | User executable + `{prompt}` / `{model}` args or stdin | Plain stdout | Text/path in prompt | N/A |

## Auto-Discovery Rule

On startup, `_select_active_builtin_roster()` scans all built-in candidates against the refreshed system `PATH`:
- Only CLIs actually installed on the user's machine are placed onto the initial roundtable.
- If `agy` is installed, Claude joins via `agy` (`summarizer`) to avoid duplicate Claude cards; otherwise native `claude` CLI is used.
- Users can still import any of the 12 adapters (including multiple instances with distinct models/roles/appearances) via the sidebar **导入** button, or hide/edit any card via right-click.
