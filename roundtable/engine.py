"""Session store, SSE event bus, multi-stage roundtable orchestrator, and in-memory history search."""

from __future__ import annotations

import concurrent.futures
import copy
import json
import queue
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable

from . import EXPORTS_DIR, SESSIONS_DIR
from .adapters import (
    ActiveProcessTracker,
    CLI_ACCESS,
    CLIInvokeError,
    add_custom_agent,
    delete_any_agent,
    generate_topic_title_ai,
    get_all_default_agents,
    restore_builtin_agents,
    stream_cli_agent,
    update_agent_appearance,
)
from .attachments import collect_message_image_paths
from .prompts import (
    build_cross_critique_prompt,
    build_independent_proposal_prompt,
    build_round_robin_prompt,
    build_synthesis_prompt,
    export_session_markdown,
    extract_topic_title_local,
    parse_mentioned_agents,
    valid_answer,
)


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def new_id() -> str:
    return uuid.uuid4().hex[:10]


def safe_filename(name: str) -> str:
    cleaned = re.sub(r'[\\/:*?"<>|\r\n]+', "_", name).strip(" ._")
    return (cleaned or "agent_roundtable")[:60]


class EventBus:
    """Thread-safe SSE fan-out with clean shutdown."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._subscribers: list[queue.Queue] = []

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=500)
        with self._lock:
            self._subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._subscribers:
                self._subscribers.remove(q)

    def close_all(self) -> None:
        with self._lock:
            for q in self._subscribers[:]:
                try:
                    q.put_nowait(None)
                except queue.Full:
                    pass
            self._subscribers.clear()

    def publish(self, event: str, payload: dict[str, Any]) -> None:
        frame = f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"
        with self._lock:
            for q in self._subscribers[:]:
                try:
                    q.put_nowait(frame)
                except queue.Full:
                    self._subscribers.remove(q)
                    while not q.empty():
                        try:
                            q.get_nowait()
                        except queue.Empty:
                            break
                    q.put_nowait(None)


@dataclass
class Run:
    id: str = field(default_factory=new_id)
    tracker: ActiveProcessTracker = field(default_factory=ActiveProcessTracker)
    streaming: dict[str, dict] = field(default_factory=dict)
    next_agents: list[dict] = field(default_factory=list)


@dataclass
class Plan:
    kind: str
    agents: list[dict]
    rounds: int = 1
    summarizer: dict | None = None
    previous: list[dict] = field(default_factory=list)
    reply: dict | None = None

    @property
    def recipients(self) -> list[dict]:
        return self.agents + ([self.summarizer] if self.summarizer else [])

    def preview(self) -> dict[str, Any]:
        size = len(self.agents)
        if self.kind == "interject":
            detail, calls = "补充将在下一阶段生效", 0
        elif self.kind in ("debate", "continue"):
            blind = size if self.kind == "debate" else 0
            review = size * self.rounds if size >= 2 else 0
            summary = int(self.summarizer is not None)
            calls = blind + review + summary
            detail = " → ".join(
                f"{count} {label}" for count, label in ((blind, "盲答"), (review, "互评"), (summary, "总结")) if count
            )
        else:
            calls = size * self.rounds
            detail = f"点名 {size} 人" if self.kind == "mention" else f"{size} 人 × {self.rounds} 轮"
        targets = {
            a["id"]: {"name": a["name"], "vendor": a["vendor"], "access": CLI_ACCESS.get(a["cli"], "空工作目录隔离")}
            for a in self.recipients
        }
        return {"kind": self.kind, "targets": list(targets.values()), "calls": calls, "detail": detail}

    def key(self, run_id: str) -> str:
        recipients = ",".join(dict.fromkeys(a["id"] for a in self.recipients))
        return f"{run_id}:{self.kind}:{self.rounds}:{recipients}"


class ChatStore:
    """JSON-backed session store, roundtable scheduler, and millisecond history search engine."""

    def __init__(self, bus: EventBus) -> None:
        self.bus = bus
        self._lock = threading.RLock()
        self._sessions: dict[str, dict] = {}
        self._runs: dict[str, Run] = {}
        self._run_state: dict[str, dict] = {}
        self._title_trackers: list[ActiveProcessTracker] = []
        self._seq = 0
        SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
        self._load_all()
        if not self._sessions:
            self.create_session("新群聊议题")

    def _load_all(self) -> None:
        defaults = get_all_default_agents()
        for fp in sorted(SESSIONS_DIR.glob("*.json")):
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
                if not isinstance(data, dict) or not data.get("id"):
                    continue
                if not data.get("agents"):
                    data["agents"] = copy.deepcopy(defaults)
                self._sessions[data["id"]] = data
            except Exception:
                continue

    def _save(self, session: dict) -> None:
        self._sessions[session["id"]] = session
        SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
        dest = SESSIONS_DIR / f"{session['id']}.json"
        tmp = dest.with_suffix(".tmp")
        tmp.write_text(json.dumps(session, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(dest)

    def _emit(self, sid: str, event: str, **payload: Any) -> None:
        with self._lock:
            self._seq += 1
            seq = self._seq
        self.bus.publish(event, {"session_id": sid, "seq": seq, **payload})

    def _sessions_changed(self) -> None:
        self.bus.publish("sessions_changed", {"sessions": self.list_sessions()})

    @staticmethod
    def _public_message(msg: dict) -> dict:
        out = {k: v for k, v in msg.items() if k != "retry_spec"}
        out["can_retry"] = bool(msg.get("error") and msg.get("retry_spec"))
        return out

    # --- Session CRUD, Pin, Unread, Fork ---

    def list_sessions(self) -> list[dict]:
        with self._lock:
            return sorted(
                ({
                    "id": s["id"],
                    "title": s["title"],
                    "created_at": s["created_at"],
                    "updated_at": s["updated_at"],
                    "message_count": len(s.get("messages", [])),
                    "has_summary": bool(s.get("summary")),
                    "running": s["id"] in self._runs,
                    "pinned": bool(s.get("pinned")),
                    "unread": bool(s.get("unread")),
                } for s in self._sessions.values()),
                key=lambda s: (1 if s["pinned"] else 0, s["updated_at"]),
                reverse=True,
            )

    def get_session(self, sid: str) -> dict | None:
        with self._lock:
            s = self._sessions.get(sid)
            if s is None:
                return None
            run = self._runs.get(sid)
            return copy.deepcopy({
                **s,
                "messages": [self._public_message(m) for m in s.get("messages", [])],
                "streaming": list(run.streaming.values()) if run else [],
                "run_state": self._run_state.get(sid, {"running": False}),
                "event_seq": self._seq,
            })

    def create_session(self, title: str = "新群聊议题") -> dict:
        with self._lock:
            sid, ts = new_id(), now_str()
            self._save({
                "id": sid,
                "title": title.strip() or "新群聊议题",
                "created_at": ts,
                "updated_at": ts,
                "agents": copy.deepcopy(get_all_default_agents()),
                "messages": [],
                "summary": "",
                "summary_updated_at": "",
            })
            self._sessions_changed()
            return self.get_session(sid)  # type: ignore[return-value]

    def rename_session(self, sid: str, title: str) -> dict | None:
        with self._lock:
            s = self._sessions.get(sid)
            if s is None:
                return None
            self._save({**s, "title": title.strip() or s["title"], "title_manual": True, "updated_at": now_str()})
            self._sessions_changed()
            return self.get_session(sid)

    def pin_session(self, sid: str, pinned: bool | None = None) -> dict | None:
        with self._lock:
            s = self._sessions.get(sid)
            if s is None:
                return None
            next_pinned = (not bool(s.get("pinned"))) if pinned is None else bool(pinned)
            self._save({**s, "pinned": next_pinned})
            self._sessions_changed()
            return self.get_session(sid)

    def mark_session_unread(self, sid: str, unread: bool = True) -> dict | None:
        with self._lock:
            s = self._sessions.get(sid)
            if s is None:
                return None
            if bool(s.get("unread")) == bool(unread):
                return self.get_session(sid)
            self._save({**s, "unread": bool(unread)})
            self._sessions_changed()
            return self.get_session(sid)

    def fork_session(self, sid: str) -> dict | None:
        with self._lock:
            src = self._sessions.get(sid)
            if src is None:
                return None
            new_sid, ts = new_id(), now_str()
            base_title = re.sub(r"\s*·\s*分支(?:\s*\d+)?$", "", src["title"]).strip() or src["title"]
            cloned = copy.deepcopy(src)
            cloned.update(id=new_sid, title=f"{base_title} · 分支", created_at=ts, updated_at=ts, pinned=False, unread=False)
            self._save(cloned)
            self._sessions_changed()
            return self.get_session(new_sid)

    def delete_session(self, sid: str) -> bool:
        with self._lock:
            if sid not in self._sessions:
                return False
            if sid in self._runs:
                raise ValueError("请先停止讨论，等任务结束后再删除")
            (SESSIONS_DIR / f"{sid}.json").unlink(missing_ok=True)
            del self._sessions[sid]
            self._run_state.pop(sid, None)
            if not self._sessions:
                self.create_session()
            else:
                self._sessions_changed()
            return True

    # --- Agent Configuration Sync ---

    def update_agents(self, sid: str, updates: list[dict] | None = None) -> dict | None:
        with self._lock:
            s = self._sessions.get(sid)
            if s is None:
                return None
            if updates is None:
                restore_builtin_agents()
            agents = copy.deepcopy(get_all_default_agents() if updates is None else s["agents"])
            if updates is not None:
                by_id = {item["id"]: item for item in updates if isinstance(item, dict) and item.get("id")}
                for ag in agents:
                    patch = by_id.get(ag["id"])
                    if not patch:
                        continue
                    for key in ("enabled", "model", "reasoning_effort", "role", "system_prompt"):
                        if key in patch:
                            ag[key] = bool(patch[key]) if key == "enabled" else str(patch[key] or "")
            self._save({**s, "agents": agents})
            self._emit(sid, "agents_changed", agents=agents)
            return self.get_session(sid)

    def import_custom_agent(self, payload: dict[str, Any]) -> dict[str, Any]:
        agent = add_custom_agent(payload)
        with self._lock:
            for sid, s in list(self._sessions.items()):
                if any(a["id"] == agent["id"] for a in s["agents"]):
                    continue
                agents = [*s["agents"], copy.deepcopy(agent)]
                self._save({**s, "agents": agents})
                self._emit(sid, "agents_changed", agents=agents)
        return agent

    def update_agent_style(self, agent_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        updated = update_agent_appearance(agent_id, payload)
        with self._lock:
            for sid, s in list(self._sessions.items()):
                changed = False
                agents = copy.deepcopy(s["agents"])
                for ag in agents:
                    if ag["id"] == agent_id:
                        for key in ("name", "vendor", "avatar", "color", "executable", "extra_args"):
                            if key in updated and updated[key] != "":
                                ag[key] = updated[key]
                        changed = True
                if changed:
                    self._save({**s, "agents": agents})
                    self._emit(sid, "agents_changed", agents=agents)
        return updated

    def remove_custom_agent(self, agent_id: str) -> bool:
        if not delete_any_agent(agent_id):
            return False
        with self._lock:
            for sid, s in list(self._sessions.items()):
                agents = [a for a in s["agents"] if a["id"] != agent_id]
                if len(agents) != len(s["agents"]):
                    self._save({**s, "agents": agents})
                    self._emit(sid, "agents_changed", agents=agents)
        return True

    # --- Run Lifecycle & Scheduling ---

    def _status(self, sid: str, run: Run, phase: str, label: str, running: bool = True) -> None:
        state = {
            "running": running,
            "phase": phase,
            "label": label,
            "run_id": run.id,
            "started_at": time.time(),
            "can_interject": running and phase != "stopping" and bool(run.next_agents),
        }
        self._run_state[sid] = state
        self._emit(sid, "status", **state)

    def stop_session(self, sid: str) -> None:
        with self._lock:
            run = self._runs.get(sid)
            if run is None or self._run_state.get(sid, {}).get("phase") == "stopping":
                return
            self._status(sid, run, "stopping", "正在停止，等待当前任务退出…")
        run.tracker.cancel()

    def stop_all(self) -> None:
        with self._lock:
            runs = list(self._runs.values())
            title_trackers = list(self._title_trackers)
        for run in runs:
            run.tracker.cancel()
        for t in title_trackers:
            t.cancel()
        self.bus.close_all()

    def _running(self, sid: str, run: Run) -> bool:
        return self._runs.get(sid) is run and self._run_state.get(sid, {}).get("phase") != "stopping"

    def _schedule_ai_title(self, sid: str, text: str, attachments: list[dict] | None) -> None:
        tracker = ActiveProcessTracker()
        with self._lock:
            self._title_trackers.append(tracker)

        def _worker() -> None:
            try:
                refined = generate_topic_title_ai(text, attachments, tracker=tracker)
                if not refined or tracker.is_cancelled:
                    return
                with self._lock:
                    cur = self._sessions.get(sid)
                    if cur is None or cur.get("title_manual") or cur.get("title") == refined:
                        return
                    self._save({**cur, "title": refined})
                    self._emit(sid, "title_updated", title=refined)
                    self._sessions_changed()
            except Exception:
                pass
            finally:
                with self._lock:
                    if tracker in self._title_trackers:
                        self._title_trackers.remove(tracker)

        threading.Thread(target=_worker, daemon=True).start()

    def _record(self, sid: str, msg: dict, event: str = "message") -> None:
        s = self._sessions[sid]
        messages = s["messages"][:]
        previous = next((i for i, m in enumerate(messages) if m["id"] == msg["id"]), None)
        if previous is None:
            messages.append(msg)
        else:
            messages[previous] = msg
        edition = {**s, "messages": messages, "updated_at": now_str()}
        should_auto_title = (
            len(messages) == 1
            and msg["sender_type"] == "human"
            and not s.get("title_manual")
            and s["title"] in ("新群聊议题", "未命名群聊")
        )
        if should_auto_title:
            edition["title"] = extract_topic_title_local(msg.get("content") or "", msg.get("attachments"))
        payload: dict[str, Any] = {"message": self._public_message(msg), "title": edition["title"]}
        version = s.get("context_version", 0)
        if msg.get("is_summary") and not msg.get("error"):
            edition.update(summary=msg["content"], summary_updated_at=now_str(), summary_stale=msg.get("summary_basis", version) != version)
            payload.update({k: edition[k] for k in ("summary", "summary_updated_at", "summary_stale")})
        elif (event == "turn_done" and valid_answer(msg)) or msg["sender_type"] == "human":
            edition["context_version"] = version + 1
            if edition.get("summary") and not edition.get("summary_stale"):
                payload["summary_stale"] = edition["summary_stale"] = True
        self._save(edition)
        self._emit(sid, event, **payload)
        if should_auto_title:
            self._schedule_ai_title(sid, msg.get("content") or "", msg.get("attachments"))

    def _apply_notes(self, sid: str, run: Run, label: str) -> None:
        s = self._sessions[sid]
        changed = [{**m, "pending": False, "note": label} for m in s["messages"] if m.get("run_id") == run.id and m.get("pending")]
        if not changed:
            return
        by_id = {m["id"]: m for m in changed}
        self._save({**s, "messages": [by_id.get(m["id"], m) for m in s["messages"]]})
        for m in changed:
            self._emit(sid, "message", message=self._public_message(m), title=s["title"])

    def _latest_answers(self, s: dict, agents: list[dict]) -> list[dict]:
        candidates = [m for m in s["messages"] if valid_answer(m)]
        latest: dict[str, dict] = {}
        if candidates:
            batch = candidates[-1].get("run_id")
            for m in candidates:
                if m.get("run_id") == batch:
                    latest[m["sender_id"]] = m
        return [latest[a["id"]] for a in agents if a["id"] in latest]

    def _plan(self, sid: str, content: str | None, mode: str, rounds: int, reply_to: str = "") -> Plan:
        s = self._sessions.get(sid)
        if s is None:
            raise ValueError("群聊会话不存在")
        if mode not in ("debate", "round_robin"):
            raise ValueError("未知讨论模式")
        declared = s["agents"]
        enabled = [a for a in declared if a.get("enabled", True)]
        reply = next((m for m in s["messages"] if m["id"] == reply_to), None) if reply_to else None
        if reply_to:
            if not reply or reply.get("sender_type") != "agent" or reply.get("error"):
                raise ValueError("要追问的发言不可用")
            mentions = [a for a in enabled if a["id"] == reply["sender_id"]]
            if not mentions:
                raise ValueError("这位成员已关闭，请先启用")
        else:
            mentions = parse_mentioned_agents(content or "", declared)
        run = self._runs.get(sid)
        if run:
            if content is not None and not mentions and self._running(sid, run) and run.next_agents:
                return Plan("interject", run.next_agents, 0)
            if self._run_state.get(sid, {}).get("phase") == "stopping":
                raise ValueError("任务正在停止，请稍候")
            raise ValueError("请等当前讨论结束后再" + ("点名追问" if mentions else "发送"))
        if mentions:
            return Plan("mention", mentions, reply=reply)
        if not enabled:
            raise ValueError("请至少启用一位讨论成员")
        if content is None and not s["messages"]:
            raise ValueError("请先输入讨论议题")
        rounds = max(1, min(20, rounds))
        if mode == "round_robin":
            return Plan(mode, enabled, rounds)
        summarizer = next((a for a in enabled if a.get("is_summarizer")), None)
        if content is None:
            previous = self._latest_answers(s, enabled)
            if len(previous) >= 2:
                reviewers = {m["sender_id"] for m in previous}
                return Plan("continue", [a for a in enabled if a["id"] in reviewers], 1, summarizer, previous)
        return Plan("debate", enabled, rounds, summarizer)

    def preview(self, sid: str, content: str, mode: str, rounds: int, reply_to: str) -> dict[str, Any]:
        with self._lock:
            plan = self._plan(sid, content, mode, rounds, reply_to)
            run = self._runs.get(sid)
            return {**plan.preview(), "key": plan.key(run.id if run else "")}

    def _launch(self, sid: str, run: Run, worker: Callable[[], str]) -> None:
        self._runs[sid] = run
        self._status(sid, run, "starting", "正在准备…")
        self._sessions_changed()

        def _work() -> None:
            label = "讨论已结束"
            try:
                label = worker()
            except Exception as exc:
                label = f"本次任务中断：{exc}"
            finally:
                with self._lock:
                    if self._runs.get(sid) is run:
                        del self._runs[sid]
                    run.next_agents = []
                    run.streaming.clear()
                    if run.tracker.is_cancelled:
                        label = "讨论已停止"
                    self._apply_notes(sid, run, "未进入后续阶段" if run.tracker.is_cancelled else "已纳入后续阶段")
                    self._status(sid, run, "idle", label, running=False)
                    self._sessions_changed()

        threading.Thread(target=_work, daemon=True).start()

    def start_discussion(
        self,
        sid: str,
        content: str | None,
        mode: str = "debate",
        rounds: int = 1,
        reply_to: str = "",
        expected_plan: str | None = None,
        attachments: list[dict] | None = None,
    ) -> None:
        with self._lock:
            plan = self._plan(sid, content, mode, rounds, reply_to)
            run = self._runs.get(sid)
            if expected_plan and expected_plan != plan.key(run.id if run else ""):
                raise ValueError("发送范围已变化，请确认后再发送")
            clean_atts = [a for a in (attachments or []) if isinstance(a, dict) and a.get("id")]
            text = (content or "").strip() if content is not None else None
            if content is not None and not text and not clean_atts:
                raise ValueError("请输入内容或添加附件后再发送")

            if plan.kind == "interject" and run is not None:
                self._record(sid, {
                    "id": new_id(), "sender_type": "human", "sender_id": "human", "sender_name": "我",
                    "content": text or "", "attachments": clean_atts, "timestamp": now_str(),
                    "run_id": run.id, "pending": True, "note": "将在下一阶段生效",
                })
                return

            new_run = Run()
            if content is not None:
                msg: dict[str, Any] = {
                    "id": new_id(), "sender_type": "human", "sender_id": "human", "sender_name": "我",
                    "content": text or "", "attachments": clean_atts, "timestamp": now_str(), "run_id": new_run.id,
                }
                if plan.reply:
                    msg["reply_to"] = plan.reply["id"]
                    msg["reply_preview"] = f"{plan.reply['sender_name']}：{plan.reply['content'][:48]}"
                self._record(sid, msg)
                self._sessions_changed()

            if plan.kind in ("debate", "continue"):
                self._launch(sid, new_run, lambda: self._debate(sid, new_run, plan))
            else:
                self._launch(sid, new_run, lambda: self._free_discussion(sid, new_run, plan))

    def _phase(self, sid: str, run: Run, phase: str, label: str, upcoming: list[dict]) -> tuple[str, list[dict]] | None:
        with self._lock:
            if not self._running(sid, run):
                return None
            self._apply_notes(sid, run, f"已纳入「{label}」")
            run.next_agents = upcoming
            self._status(sid, run, phase, label)
            s = self._sessions[sid]
            return s["title"], copy.deepcopy(s["messages"])

    def _execute_turn(
        self,
        sid: str,
        run: Run,
        agent: dict,
        prompt: str,
        stage: str,
        stage_label: str,
        round_num: int,
        message_id: str | None = None,
        batch_id: str | None = None,
        summary_members: list[str] | None = None,
        summary_basis: int | None = None,
        image_paths: list[str] | None = None,
    ) -> dict | None:
        mid = message_id or new_id()
        is_summary = stage == "summary"
        with self._lock:
            if not self._running(sid, run):
                return None
            basis = self._sessions[sid].get("context_version", 0) if summary_basis is None else summary_basis
            draft: dict[str, Any] = {
                "id": mid,
                "sender_type": "agent",
                "sender_id": agent["id"],
                "sender_name": agent["name"],
                "avatar": agent.get("avatar") or agent["name"][:2],
                "color": agent.get("color") or "#424245",
                "cli": agent["cli"],
                "requested_model": agent.get("model") or "",
                "reported_model": agent.get("model") or "",
                "reasoning_effort": agent.get("reasoning_effort") or "",
                "stage": stage,
                "stage_label": stage_label,
                "round": round_num,
                "run_id": batch_id or run.id,
                "is_summary": is_summary,
                "summary_members": summary_members or [],
                "summary_basis": basis,
                "content": "",
                "streaming": True,
                "started_at": time.time(),
                "timestamp": now_str(),
            }
            run.streaming[mid] = draft
            self._emit(sid, "turn_start", message=self._public_message(draft))

        def on_event(ev: str, data: dict[str, Any]) -> None:
            if ev != "delta":
                return
            with self._lock:
                cur = run.streaming.get(mid)
                if cur is None:
                    return
                cur["content"] += data.get("delta", "")
                if data.get("reported_model"):
                    cur["reported_model"] = data["reported_model"]
                if data.get("total_tokens") is not None:
                    cur["total_tokens"] = data["total_tokens"]
                if data.get("context_window") is not None:
                    cur["context_window"] = data["context_window"]
                self._emit(
                    sid, "turn_delta",
                    message_id=mid, delta=data.get("delta", ""),
                    reported_model=cur.get("reported_model"),
                    total_tokens=cur.get("total_tokens"),
                    context_window=cur.get("context_window"),
                )

        retry_spec = {
            "agent": copy.deepcopy(agent),
            "prompt": prompt,
            "summary_members": summary_members,
            "summary_basis": basis,
            "image_paths": list(image_paths or []),
        }
        try:
            res = stream_cli_agent(
                agent["cli"],
                prompt,
                run.tracker,
                on_event=on_event,
                model=agent.get("model") or "",
                reasoning_effort=agent.get("reasoning_effort") or "",
                executable=agent.get("executable") or "",
                extra_args=agent.get("extra_args") or "",
                image_paths=image_paths,
            )
            final_msg = {
                **draft,
                "content": res["text"],
                "streaming": False,
                "duration": res["elapsed"],
                "reported_model": res["reported_model"],
                "total_tokens": res["total_tokens"],
                "context_window": res["context_window"],
                "context_percent": res["context_percent"],
                "error": False,
            }
        except CLIInvokeError as exc:
            if run.tracker.is_cancelled:
                with self._lock:
                    run.streaming.pop(mid, None)
                return None
            final_msg = {
                **draft,
                "content": draft["content"] or f"调用失败：{exc}",
                "streaming": False,
                "duration": round(time.time() - draft["started_at"], 2),
                "error": True,
                "error_detail": str(exc),
                "retry_spec": retry_spec,
            }
        except Exception as exc:
            final_msg = {
                **draft,
                "content": f"异常中断：{exc}",
                "streaming": False,
                "duration": round(time.time() - draft["started_at"], 2),
                "error": True,
                "error_detail": str(exc),
                "retry_spec": retry_spec,
            }

        with self._lock:
            run.streaming.pop(mid, None)
            self._record(sid, final_msg, event="turn_done")
        return final_msg

    def _parallel_stage(
        self,
        sid: str,
        run: Run,
        agents: list[dict],
        prompt_fn: Callable[[dict], str],
        stage: str,
        label: str,
        round_num: int,
        image_paths: list[str] | None = None,
    ) -> list[dict]:
        results: dict[str, dict] = {}
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, len(agents))) as pool:
            futs = {
                pool.submit(self._execute_turn, sid, run, a, prompt_fn(a), stage, label, round_num, image_paths=image_paths): a["id"]
                for a in agents
            }
            for fut in concurrent.futures.as_completed(futs):
                msg = fut.result()
                if msg and valid_answer(msg):
                    results[futs[fut]] = msg
        return [results[a["id"]] for a in agents if a["id"] in results]

    def _debate(self, sid: str, run: Run, plan: Plan) -> str:
        summary_agents = [plan.summarizer] if plan.summarizer else []
        if plan.kind == "debate":
            upcoming = (plan.agents if len(plan.agents) >= 2 else []) + summary_agents
            ctx = self._phase(sid, run, "blind", "第一阶段 · 独立盲答", upcoming)
            if ctx is None:
                return ""
            topic, messages = ctx
            imgs = collect_message_image_paths(messages)
            previous = self._parallel_stage(
                sid, run, plan.agents, lambda a: build_independent_proposal_prompt(a, topic, messages),
                "blind", "独立盲答", 1, image_paths=imgs,
            )
        else:
            previous = list(plan.previous)

        if not previous:
            return "本轮未收到有效盲答，讨论已结束"

        answers = previous[:]
        for round_num in range(1, plan.rounds + 1):
            if len(previous) < 2:
                break
            active = {m["sender_id"] for m in previous}
            reviewers = [a for a in plan.agents if a["id"] in active]
            label = f"交叉互评 · 第 {round_num} 轮"
            upcoming = (reviewers if round_num < plan.rounds else []) + summary_agents
            ctx = self._phase(sid, run, "review", label, upcoming)
            if ctx is None:
                return ""
            topic, messages = ctx
            imgs = collect_message_image_paths(messages)
            previous = self._parallel_stage(
                sid, run, reviewers, lambda a: build_cross_critique_prompt(a, topic, messages, previous, round_num),
                "review", label, round_num, image_paths=imgs,
            )
            answers.extend(previous)

        members = list(dict.fromkeys(m["sender_name"] for m in answers))
        if plan.summarizer:
            res = self._summarize(sid, run, plan.summarizer, answers)
            if res and res.get("error"):
                return "讨论结束，总结未完成"
        return f"讨论结束，只有 {members[0]} 提供有效发言" if len(members) == 1 else "讨论已结束"

    def _free_discussion(self, sid: str, run: Run, plan: Plan) -> str:
        schedule = plan.agents * plan.rounds
        failed = 0
        for i, agent in enumerate(schedule):
            stage = plan.kind
            label = "点名答复" if stage == "mention" else "自由发言"
            round_num = i // len(plan.agents) + 1
            ctx = self._phase(sid, run, stage, f"{label} · {agent['name']}", schedule[i + 1:])
            if ctx is None:
                return ""
            topic, messages = ctx
            imgs = collect_message_image_paths(messages)
            prompt = build_round_robin_prompt(agent, topic, messages, plan.reply)
            msg = self._execute_turn(sid, run, agent, prompt, stage, label, round_num, image_paths=imgs)
            failed += int(not msg or bool(msg.get("error")))
        return f"本轮有 {failed} 次发言未完成" if failed else "讨论已结束"

    def _summarize(self, sid: str, run: Run, agent: dict, answers: list[dict]) -> dict | None:
        ctx = self._phase(sid, run, "summary", f"{agent['name']} 正在总结", [])
        if ctx is None:
            return None
        topic, messages = ctx
        users = [m for m in messages if m["sender_type"] == "human"]
        imgs = collect_message_image_paths(messages)
        prompt = build_synthesis_prompt(agent, topic, users, answers)
        members = list(dict.fromkeys(m["sender_name"] for m in answers))
        return self._execute_turn(sid, run, agent, prompt, "summary", "总结与查缺补漏", 1, summary_members=members, image_paths=imgs)

    def _idle_session(self, sid: str) -> dict:
        if sid not in self._sessions:
            raise ValueError("群聊会话不存在")
        if sid in self._runs:
            raise ValueError("请等当前任务结束")
        return self._sessions[sid]

    def start_synthesis(self, sid: str, agent_id: str) -> None:
        with self._lock:
            s = self._idle_session(sid)
            answers = [m for m in s["messages"] if valid_answer(m)]
            if not answers:
                raise ValueError("当前没有有效发言可供总结")
            agent = next((a for a in s["agents"] if a["id"] == agent_id and a["enabled"]), None)
            if agent is None:
                raise ValueError("请选择一位已启用的总结成员")
            run = Run()
            self._launch(sid, run, lambda: "总结完成" if (r := self._summarize(sid, run, agent, answers)) and not r.get("error") else "总结未完成")

    def retry_turn(self, sid: str, message_id: str) -> None:
        with self._lock:
            s = self._idle_session(sid)
            msg = next((m for m in s["messages"] if m["id"] == message_id and m.get("error")), None)
            spec = msg.get("retry_spec") if msg else None
            if not spec:
                raise ValueError("这条发言没有可用的重试记录")
            agent = spec["agent"]
            if not any(a["id"] == agent["id"] and a["enabled"] for a in s["agents"]):
                raise ValueError("请先启用该成员")
            run = Run()

            def _retry() -> str:
                if self._phase(sid, run, "retry", f"正在重试 {agent['name']} 的发言", []) is None:
                    return ""
                res = self._execute_turn(
                    sid, run, agent, spec["prompt"], msg["stage"], msg["stage_label"], msg["round"],
                    message_id=message_id, batch_id=msg["run_id"],
                    summary_members=spec.get("summary_members"),
                    summary_basis=spec.get("summary_basis"),
                    image_paths=spec.get("image_paths"),
                )
                return "单条发言已重试" if res and not res.get("error") else "重试未完成"

            self._launch(sid, run, _retry)

    def export_session(self, sid: str, save_to_disk: bool = False) -> tuple[str, str, str] | None:
        with self._lock:
            s = self._sessions.get(sid)
            if s is None:
                return None
            filename = f"{safe_filename(s['title'])}_{datetime.now():%Y%m%d_%H%M%S_%f}.md"
            md = export_session_markdown(s)
            if not save_to_disk:
                return filename, md, ""
            EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
            path = EXPORTS_DIR / filename
            path.write_text(md, encoding="utf-8")
            return filename, md, str(path)

    # --- Millisecond Full-Text & Code Block Search ---

    @staticmethod
    def _extract_snippet(text: str, terms: list[str], before: int = 70, after: int = 120, keep_newlines: bool = False) -> str:
        raw = text if keep_newlines else re.sub(r"\s+", " ", text).strip()
        if not raw:
            return ""
        low = raw.lower()
        pos = min((idx for t in terms if (idx := low.find(t)) != -1), default=-1)
        if pos == -1:
            return raw[: before + after] + ("…" if len(raw) > before + after else "")
        start, end = max(0, pos - before), min(len(raw), pos + after)
        chunk = raw[start:end].strip()
        return ("… " if start > 0 else "") + chunk + (" …" if end < len(raw) else "")

    def search_history(self, query: str, scope: str = "all", limit: int = 80) -> dict[str, Any]:
        q = (query or "").strip()
        terms = [t.lower() for t in re.split(r"\s+", q) if t]
        scope = scope if scope in ("all", "text", "code") else "all"
        limit = max(1, min(200, int(limit or 80)))
        with self._lock:
            ordered = sorted(self._sessions.values(), key=lambda s: (1 if s.get("pinned") else 0, s.get("updated_at", "")), reverse=True)
            if not terms:
                recent = []
                for s in ordered[:12]:
                    msgs = [m for m in s.get("messages", []) if (m.get("content") or "").strip()]
                    preview = re.sub(r"\s+", " ", msgs[-1]["content"]).strip()[:110] if msgs else "暂无发言记录"
                    recent.append({
                        "id": s["id"], "title": s["title"], "updated_at": s.get("updated_at", ""),
                        "pinned": bool(s.get("pinned")), "message_count": len(s.get("messages", [])),
                        "title_matched": False, "preview": preview, "first_message_id": "",
                    })
                return {"query": "", "terms": [], "sessions": recent, "matches": [], "counts": {"all": 0, "text": 0, "code": 0}}

            code_re = re.compile(r"```([^\n`]*)\n([\s\S]*?)```")
            matched_sessions: list[dict[str, Any]] = []
            all_matches: list[dict[str, Any]] = []

            for s in ordered:
                title = s.get("title") or ""
                title_hit = all(t in title.lower() for t in terms)
                session_hits: list[dict[str, Any]] = []
                visible_idx = 0

                for msg in s.get("messages", []):
                    if msg.get("sender_type") == "summary":
                        continue
                    visible_idx += 1
                    content = msg.get("content") or ""
                    att_names = " ".join(a.get("name", "") for a in (msg.get("attachments") or []) if isinstance(a, dict))
                    searchable = f"{content}\n{att_names}".strip()
                    if not searchable or not all(t in searchable.lower() for t in terms):
                        continue

                    role_tag = "提问" if msg.get("sender_type") == "human" else (
                        f"{msg.get('sender_name', 'Agent')} · 总结" if msg.get("is_summary") else (msg.get("sender_name") or "Agent")
                    )

                    code_matched = False
                    for m_cb in code_re.finditer(content):
                        cb = m_cb.group(2)
                        if all(t in cb.lower() for t in terms):
                            code_matched = True
                            hit = {
                                "session_id": s["id"], "session_title": title, "message_id": msg["id"],
                                "message_index": visible_idx, "sender_type": msg.get("sender_type") or "agent",
                                "sender_name": msg.get("sender_name") or "", "role_tag": role_tag, "kind": "code",
                                "snippet": self._extract_snippet(cb, terms, 60, 140, keep_newlines=True),
                                "code_block": cb.rstrip("\n"), "timestamp": msg.get("timestamp") or s.get("updated_at", ""),
                            }
                            session_hits.append(hit)
                            all_matches.append(hit)

                    prose = f"{code_re.sub(' ', content)} {att_names}".strip()
                    if all(t in prose.lower() for t in terms) or not code_matched:
                        src_txt = prose if all(t in prose.lower() for t in terms) else searchable
                        hit = {
                            "session_id": s["id"], "session_title": title, "message_id": msg["id"],
                            "message_index": visible_idx, "sender_type": msg.get("sender_type") or "agent",
                            "sender_name": msg.get("sender_name") or "", "role_tag": role_tag, "kind": "text",
                            "snippet": self._extract_snippet(src_txt, terms, 75, 135, keep_newlines=False),
                            "code_block": "", "timestamp": msg.get("timestamp") or s.get("updated_at", ""),
                        }
                        session_hits.append(hit)
                        all_matches.append(hit)

                if title_hit or session_hits:
                    first_hit = session_hits[0] if session_hits else None
                    if first_hit:
                        preview = re.sub(r"\s+", " ", first_hit["snippet"]).strip()
                    else:
                        msgs = [m for m in s.get("messages", []) if (m.get("content") or "").strip()]
                        preview = re.sub(r"\s+", " ", msgs[-1]["content"]).strip()[:110] if msgs else "暂无发言记录"
                    matched_sessions.append({
                        "id": s["id"], "title": title, "updated_at": s.get("updated_at", ""),
                        "pinned": bool(s.get("pinned")), "message_count": len(s.get("messages", [])),
                        "title_matched": title_hit, "hit_count": len(session_hits),
                        "preview": preview, "first_message_id": first_hit["message_id"] if first_hit else "",
                    })

            matched_sessions.sort(key=lambda item: (1 if item["title_matched"] else 0, item["hit_count"], item["updated_at"]), reverse=True)
            counts = {
                "all": len(all_matches),
                "text": sum(1 for m in all_matches if m["kind"] == "text"),
                "code": sum(1 for m in all_matches if m["kind"] == "code"),
            }
            filtered = all_matches if scope == "all" else [m for m in all_matches if m["kind"] == scope]
            return {"query": q, "terms": terms, "sessions": matched_sessions[:12], "matches": filtered[:limit], "counts": counts}
