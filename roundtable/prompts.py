"""Pure-function prompt builders, @mention parsing, topic gist extraction, and Markdown export."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

MENTION_ALIASES = {
    "antigravity": {"agy"},
    "summarizer": {"claude", "opus", "总结官", "总结"},
    "claude": {"claude", "opus", "sonnet"},
    "gemini": {"gemini"},
    "qwen": {"qwen", "通义"},
    "copilot": {"copilot", "gh"},
    "kiro": {"kiro", "q"},
    "ollama": {"ollama"},
}
MENTION_ALL_TOKENS = {"all", "全体", "所有人"}
MENTION_RE = re.compile(r"(?<![\w@＠])[@＠]([a-zA-Z0-9_-]+|[\u4e00-\u9fff]+)")

_TITLE_LEAD_RE = re.compile(
    r"^(?:请(?:问|帮我|帮忙|你|给我|告诉我|对比一下|分析一下)?|麻烦(?:帮我|你)?|帮我|我想(?:问一下|了解一下|请教一下|买|选|做|去|问)?|"
    r"准备(?:趁假期安排|安排|去|买|做)?|平时(?:经常|总是)?|最近(?:准备|打算|经常|想)?|手里有一笔|现在的主力|"
    r"能不能|可以帮我|想请教一下|想问一下|你好[，,！! ]*)+",
    re.IGNORECASE,
)
_TITLE_TAIL_RE = re.compile(
    r"(?:请问.*|请给出.*|请对比.*|请分析.*|请帮我.*|怎么选.*|怎么办.*|怎么调.*|怎么买.*|有什么建议.*|可以吗|行吗|好吗|[？?！!。，,；;：:…\.]+)$"
)


def valid_answer(msg: dict[str, Any]) -> bool:
    return msg.get("sender_type") == "agent" and not msg.get("error") and not msg.get("is_summary") and bool(msg.get("content", "").strip())


def parse_mentioned_agents(text: str, agents: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Resolve @member aliases and @all into ordered enabled agents."""
    selected: dict[str, dict[str, Any]] = {}
    for match in MENTION_RE.finditer(text):
        token = match[1].lower()
        if token in MENTION_ALL_TOKENS:
            enabled_all = [a for a in agents if a.get("enabled", True)]
            if not enabled_all:
                raise ValueError("当前没有已启用的讨论成员")
            for ag in enabled_all:
                selected[ag["id"]] = ag
            continue
        matches = [
            a for a in agents
            if token in {a["id"].lower(), a["name"].lower(), a.get("cli", "").lower(), *MENTION_ALIASES.get(a["id"], ())}
        ]
        enabled = [a for a in matches if a.get("enabled", True)]
        if len(enabled) > 1:
            exact = [a for a in enabled if token in {a["id"].lower(), a["name"].lower()}]
            if len(exact) == 1:
                enabled = exact
            else:
                choices = " 或 ".join("@" + a["name"] for a in enabled)
                raise ValueError(f"@{token} 对应多位成员，请改用 {choices}")
        if not enabled:
            if matches:
                raise ValueError(f"{matches[0]['name']} 已关闭，请先启用或修改点名")
            raise ValueError(f"未找到点名成员 @{token}")
        selected[enabled[0]["id"]] = enabled[0]
    return list(selected.values())


def _excerpt(text: str, limit: int = 2400) -> str:
    clean = (text or "").strip()
    return clean if len(clean) <= limit else clean[:limit].rstrip() + "\n…（已截断）"


def _attachment_block(attachments: list[dict[str, Any]]) -> str:
    if not attachments:
        return ""
    parts: list[str] = []
    for att in attachments:
        if not isinstance(att, dict):
            continue
        name = att.get("name") or "未命名文件"
        if att.get("kind") == "image":
            path_hint = att.get("path") or ""
            parts.append(f"[附带图片：{name}，本地路径：{path_hint}（请直接识别该图片内容）]")
        else:
            extracted = (att.get("extracted_text") or "").strip()
            parts.append(f"[附带文档：{name}]\n{extracted}\n[/{name}]" if extracted else f"[附带文档：{name}（未提取到文字内容）]")
    return "\n\n".join(parts)


def _transcript_block(messages: list[dict[str, Any]], max_items: int = 18, per_msg_limit: int = 2200) -> str:
    lines: list[str] = []
    for m in messages[-max_items:]:
        if m.get("error") or m.get("is_summary"):
            continue
        who = "用户" if m.get("sender_type") == "human" else m.get("sender_name", "Agent")
        stage = f"（{m['stage_label']}）" if m.get("stage_label") else ""
        body_parts: list[str] = []
        txt = (m.get("content") or "").strip()
        if txt:
            body_parts.append(_excerpt(txt, per_msg_limit))
        att_txt = _attachment_block(m.get("attachments") or [])
        if att_txt:
            body_parts.append(att_txt)
        if body_parts:
            lines.append(f"### {who}{stage}\n" + "\n\n".join(body_parts))
    return "\n\n".join(lines)


def _persona_header(agent: dict[str, Any]) -> str:
    role = (agent.get("role") or "").strip()
    custom = (agent.get("system_prompt") or "").strip()
    parts = [f"你是本地多 Agent 圆桌讨论中的「{agent['name']}」。"]
    if role:
        parts.append(f"你的角色定位：{role}。")
    if custom:
        parts.append(f"附加要求：{custom}")
    parts.append("这是一个纯讨论环境，不要修改外部代码或假设拥有未提供的本地文件；如用户附带了图片或文档内容，请直接基于附件回答。")
    return "\n".join(parts)


def build_independent_proposal_prompt(agent: dict[str, Any], topic: str, messages: list[dict[str, Any]]) -> str:
    users = [m for m in messages if m.get("sender_type") == "human"]
    user_block = _transcript_block(users, max_items=10, per_msg_limit=3500) or topic
    return (
        f"{_persona_header(agent)}\n\n"
        "【当前阶段：第一阶段 · 独立盲答】\n"
        "其他成员尚未发言，请完全独立思考并给出你的完整观点与可执行方案：\n"
        "- 直奔核心结论，不要客套寒暄；\n"
        "- 给出清晰的结构、权衡依据、关键风险与避坑点；\n"
        "- 如存在不确定前提，直接说明你的假设。\n\n"
        f"## 用户议题与补充\n{user_block}"
    )


def build_cross_critique_prompt(
    agent: dict[str, Any],
    topic: str,
    messages: list[dict[str, Any]],
    previous_answers: list[dict[str, Any]],
    round_num: int,
) -> str:
    users = [m for m in messages if m.get("sender_type") == "human"]
    user_block = _transcript_block(users, max_items=10, per_msg_limit=2600) or topic
    peers = [m for m in previous_answers if m.get("sender_id") != agent["id"]]
    mine = next((m for m in previous_answers if m.get("sender_id") == agent["id"]), None)
    peer_block = "\n\n".join(
        f"### {m['sender_name']}\n{_excerpt(m.get('content', ''), 2000)}" for m in peers
    )
    mine_block = _excerpt(mine.get("content", ""), 1600) if mine else "（暂无）"
    return (
        f"{_persona_header(agent)}\n\n"
        f"【当前阶段：交叉互评 · 第 {round_num} 轮】\n"
        "请审阅其他成员的回答，完成高质量交叉质疑与方案修订：\n"
        "1. 指出其他成员中最有价值的补充点，以及存在漏洞、过度乐观或遗漏之处（指名道姓、言之有据）；\n"
        "2. 针对他人可能质疑的弱点，修订并升级你自己的方案；\n"
        "3. 不要复述完整旧文，只保留修订后的关键增量与明确立场。\n\n"
        f"## 用户议题\n{user_block}\n\n"
        f"## 你上一轮的观点\n{mine_block}\n\n"
        f"## 其他成员上一轮的观点\n{peer_block}"
    )


def build_round_robin_prompt(
    agent: dict[str, Any],
    topic: str,
    messages: list[dict[str, Any]],
    reply_target: dict[str, Any] | None = None,
) -> str:
    transcript = _transcript_block(messages, max_items=20, per_msg_limit=2200) or topic
    extra = ""
    if reply_target:
        extra = (
            f"\n特别提示：用户正在针对「{reply_target.get('sender_name', 'Agent')}」的一条发言追问：\n"
            f"> {_excerpt(reply_target.get('content', ''), 600)}\n"
            "请围绕该追问精准展开回应。\n"
        )
    return (
        f"{_persona_header(agent)}\n\n"
        "【当前阶段：群聊发言】\n"
        "请结合已有讨论记录直接发表你的观点，避免重复大家已经说过的套话，提供增量洞见与清晰建议。"
        f"{extra}\n"
        f"## 讨论记录\n{transcript}"
    )


def build_synthesis_prompt(
    agent: dict[str, Any],
    topic: str,
    user_messages: list[dict[str, Any]],
    answers: list[dict[str, Any]],
) -> str:
    user_block = _transcript_block(user_messages, max_items=10, per_msg_limit=2600) or topic
    answers_block = "\n\n".join(
        f"### {m['sender_name']}（{m.get('stage_label') or '发言'}）\n{_excerpt(m.get('content', ''), 2000)}"
        for m in answers
    )
    return (
        f"{_persona_header(agent)}\n\n"
        "【当前阶段：最终总结与查缺补漏】\n"
        "请综合上述所有成员的盲答与互评，输出一份可直接拍板执行的最终结论：\n"
        "1. **核心结论与推荐方案**：给出清晰、可直接落地的最终建议；\n"
        "2. **主要共识与关键分歧**：用简洁条目或表格归纳各方一致点与真正分歧点；\n"
        "3. **查缺补漏与风险提醒**：补全所有成员都遗漏但很关键的前提、边界条件或避坑点；\n"
        "4. **下一步行动清单**：3–5 条按优先级排序的具体动作。\n\n"
        f"## 用户议题与补充\n{user_block}\n\n"
        f"## 各成员有效发言\n{answers_block}"
    )


def clean_generated_title(raw: str, max_len: int = 18) -> str:
    """Normalize an auto-generated topic title to a crisp, punctuation-free headline."""
    line = next((part.strip() for part in str(raw or "").splitlines() if part.strip()), "")
    line = re.sub(r"^(?:标题|主题|群聊名称|名称)\s*[:：]\s*", "", line)
    line = re.sub(r"[。！？!?…\.]+$", "", line).strip()
    line = line.strip(" \t\"'“”‘’《》【】[]()（）`#*—-")
    line = re.sub(r"[。！？!?…\.]+$", "", line).strip()
    line = re.sub(r"\s+", " ", line)
    if len(line) > max_len:
        line = line[:max_len].rstrip(" ，,、：:；;-")
    return line


def extract_topic_title_local(text: str, attachments: list[dict[str, Any]] | None = None) -> str:
    """Instant 0ms local gist extraction before background AI refinement finishes."""
    cleaned = MENTION_RE.sub("", str(text or "")).strip()
    cleaned = re.sub(r"```[\s\S]*?```", " ", cleaned)
    cleaned = re.sub(r"[#>*`]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    if not cleaned:
        names = [Path(str(a.get("name") or "")).stem for a in (attachments or []) if isinstance(a, dict) and a.get("name")]
        if names:
            base = clean_generated_title(names[0], max_len=14)
            return f"{base}分析" if base and len(base) <= 12 else (base or "附件讨论")
        return "新群聊议题"

    sentences = [s.strip() for s in re.split(r"[。！？!?\n]+", cleaned) if s.strip()]
    first = sentences[0] if sentences else cleaned
    clauses = [c.strip() for c in re.split(r"[，,；;]+", first) if c.strip()]
    core = clauses[0] if clauses else first
    core = _TITLE_LEAD_RE.sub("", core).strip()
    core = re.sub(r"(?:左右|大概|大约)?\s*(?:想买|准备买|打算买|要买)\s*(?:一台|一部|一辆|一套|一个|一款)?", "买", core)
    core = re.sub(r"预算\s*(\d+)\s*元", r"\1元", core)
    if len(core) < 4 and len(clauses) > 1:
        core = _TITLE_LEAD_RE.sub("", f"{core} {clauses[1]}".strip()).strip()
    core = _TITLE_TAIL_RE.sub("", core).strip() or first
    return clean_generated_title(core, max_len=16) or clean_generated_title(cleaned, max_len=16) or "新群聊议题"


def export_session_markdown(session: dict[str, Any]) -> str:
    """Render a full discussion room session to clean Markdown."""
    parts = [
        f"# {session.get('title', '群聊纪要')}",
        "",
        f"- 创建时间：{session.get('created_at', '')}",
        f"- 更新时间：{session.get('updated_at', '')}",
        "",
    ]
    if (session.get("summary") or "").strip():
        parts.extend(["## 讨论总结与查缺补漏", "", session["summary"].strip(), "", "---", ""])
    parts.extend(["## 完整讨论记录", ""])
    for msg in session.get("messages", []):
        if msg.get("sender_type") == "summary":
            continue
        who = "我" if msg.get("sender_type") == "human" else msg.get("sender_name", "Agent")
        stage = f" · {msg['stage_label']}" if msg.get("stage_label") else ""
        ts = msg.get("timestamp") or ""
        parts.append(f"### {who}{stage}（{ts}）")
        parts.append("")
        if msg.get("attachments"):
            att_list = ", ".join(a.get("name", "附件") for a in msg["attachments"] if isinstance(a, dict))
            parts.extend([f"> 附件：{att_list}", ""])
        if msg.get("error"):
            parts.extend([f"> 未完成 · {msg.get('error_detail') or '调用失败'}", ""])
        parts.extend([(msg.get("content") or "").strip(), ""])
    return "\n".join(parts).strip() + "\n"
