"""Thin HTTP/SSE API layer and exclusive-port embedded server."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import mimetypes
import os
import queue
import re
import socket
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from . import EXPORTS_DIR, SANDBOX_DIR, STATIC_DIR, UPLOADS_DIR
from .adapters import (
    CLI_ACCESS,
    CLI_SPECS,
    CODEX_EFFORTS,
    detect_cli_status,
    get_agent_quotas,
    get_available_models,
    test_cli_connection,
)
from .a2m_pay import (
    AlipayA2MService,
    DEFAULT_RESOURCE_PATH,
    build_roundtable_brief_resource,
)
from .attachments import save_uploaded_attachment
from .engine import ChatStore, EventBus


def make_handler(store: ChatStore, bus: EventBus, a2m_service: AlipayA2MService | None = None):
    a2m = a2m_service or AlipayA2MService()

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            pass

        def _send_json(self, data: Any, status: int = 200, headers: dict[str, str] | None = None) -> None:
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            if headers:
                for k, v in headers.items():
                    self.send_header(k, v)
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length)) if length else {}
            if not isinstance(body, dict):
                raise ValueError("请求体必须是 JSON 对象")
            return body

        def _serve_file(self, base_dir: Path, rel_path: str, cache_control: str = "no-store") -> None:
            target = (base_dir / rel_path.lstrip("/")).resolve()
            if not target.is_relative_to(base_dir.resolve()) or not target.is_file():
                self.send_error(404)
                return
            mime, _ = mimetypes.guess_type(str(target))
            raw = target.read_bytes()
            self.send_response(200)
            ct = f"{mime}; charset=utf-8" if (mime and mime.startswith("text/")) or (mime == "application/javascript") else (mime or "application/octet-stream")
            self.send_header("Content-Type", ct)
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", cache_control)
            self.end_headers()
            self.wfile.write(raw)

        def _handle_sse(self) -> None:
            q = bus.subscribe()
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                self.wfile.write(b": connected\n\n")
                self.wfile.flush()
                while True:
                    try:
                        frame = q.get(timeout=15)
                    except queue.Empty:
                        frame = ": keepalive\n\n"
                    if frame is None:
                        break
                    self.wfile.write(frame.encode("utf-8"))
                    self.wfile.flush()
            except OSError:
                pass
            finally:
                bus.unsubscribe(q)
                self.close_connection = True

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)

            if path in ("/", "/index.html"):
                return self._serve_file(STATIC_DIR, "index.html")
            if path.startswith("/static/"):
                return self._serve_file(STATIC_DIR, path[len("/static/"):])
            if path.startswith("/api/uploads/"):
                stored = Path(urllib.parse.unquote(path[len("/api/uploads/"):])).name
                return self._serve_file(UPLOADS_DIR, stored, cache_control="private, max-age=3600")
            if path == "/api/events":
                return self._handle_sse()
            if path == "/api/status":
                refresh = qs.get("refresh") == ["1"]
                with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
                    f_cli = pool.submit(detect_cli_status, refresh)
                    f_models = pool.submit(get_available_models, refresh)
                    f_quotas = pool.submit(get_agent_quotas, refresh)
                    cli_data, models_data, quotas_data = f_cli.result(), f_models.result(), f_quotas.result()
                return self._send_json({
                    "ok": True,
                    "app": "agent-roundtable",
                    "cli": cli_data,
                    "models": models_data,
                    "quotas": quotas_data,
                    "cli_specs": {k: {"label": v["label"], "vendor": v["vendor"], "color": v["color"], "avatar": v["avatar"]} for k, v in CLI_SPECS.items()},
                    "codex_efforts": CODEX_EFFORTS,
                    "access": CLI_ACCESS,
                    "sandbox_dir": str(SANDBOX_DIR),
                    "export_dir": str(EXPORTS_DIR),
                })
            if path == DEFAULT_RESOURCE_PATH:
                try:
                    status_code, payload, extra_headers = a2m.handle_request(
                        payment_proof_header=self.headers.get("Payment-Proof"),
                        resource_factory=lambda rid: build_roundtable_brief_resource(store, CLI_SPECS, rid),
                        resource_path=DEFAULT_RESOURCE_PATH,
                    )
                    return self._send_json(payload, status=status_code, headers=extra_headers)
                except Exception as exc:
                    return self._send_json({"code": "A2M_ERROR", "message": str(exc)}, status=500)
            if path == "/api/quotas":
                return self._send_json({"ok": True, "quotas": get_agent_quotas(force_refresh=qs.get("refresh") == ["1"])})
            if path == "/api/search":
                q = (qs.get("q") or [""])[0]
                scope = (qs.get("scope") or ["all"])[0]
                try:
                    limit = int((qs.get("limit") or ["80"])[0])
                except ValueError:
                    limit = 80
                return self._send_json(store.search_history(q, scope=scope, limit=limit))
            if path == "/api/sessions":
                return self._send_json({"sessions": store.list_sessions()})

            match = re.fullmatch(r"/api/sessions/([a-zA-Z0-9_-]+)(/export)?", path)
            if not match:
                return self.send_error(404)
            sid, action = match.groups()
            if action is None:
                session = store.get_session(sid)
                return self._send_json({"session": session} if session else {"error": "会话不存在"}, 200 if session else 404)

            download = qs.get("download") == ["1"]
            exported = store.export_session(sid, save_to_disk=download)
            if not exported:
                return self._send_json({"error": "会话不存在"}, 404)
            filename, md, saved_path = exported
            if not download:
                return self._send_json({"filename": filename, "markdown": md, "saved_path": saved_path})
            raw = md.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/markdown; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{urllib.parse.quote(filename)}")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self) -> None:
            try:
                body = self._read_json()
                self._post(urllib.parse.urlparse(self.path).path, body)
            except (ValueError, TypeError, AttributeError, KeyError) as exc:
                self._send_json({"error": str(exc)}, 400)
            except OSError as exc:
                self._send_json({"error": f"请求未能完成：{exc}"}, 500)

        def _post(self, path: str, body: dict) -> None:
            if path == "/api/sessions":
                return self._send_json({"session": store.create_session(str(body.get("title", "新群聊议题")))}, 201)
            if path == "/api/uploads":
                att = save_uploaded_attachment(str(body.get("filename") or ""), str(body.get("mime_type") or ""), str(body.get("data_base64") or ""))
                return self._send_json({"ok": True, "attachment": att}, 201)
            if path == "/api/agents/import":
                agent = store.import_custom_agent(body)
                return self._send_json({
                    "ok": True, "agent": agent,
                    "cli": detect_cli_status(force_refresh=True),
                    "models": get_available_models(force_refresh=True),
                    "quotas": get_agent_quotas(force_refresh=False),
                }, 201)
            style_match = re.fullmatch(r"/api/agents/([a-zA-Z0-9_-]+)/appearance", path)
            if style_match:
                updated = store.update_agent_style(style_match[1], body)
                return self._send_json({
                    "ok": True, "agent": updated,
                    "cli": detect_cli_status(force_refresh=True),
                    "models": get_available_models(force_refresh=True),
                })
            test = re.fullmatch(r"/api/cli/([a-zA-Z0-9_-]+)/test", path)
            if test:
                result = test_cli_connection(test[1], model=str(body.get("model") or ""), reasoning_effort=str(body.get("reasoning_effort") or ""))
                return self._send_json({"result": result, "cli": detect_cli_status()})

            match = re.fullmatch(r"/api/sessions/([a-zA-Z0-9_-]+)/([a-z]+(?:/reset)?)", path)
            if not match:
                return self.send_error(404)
            sid, action = match.groups()
            if action in ("plan", "send", "continue"):
                mode, rounds = str(body.get("mode", "debate")), int(body.get("rounds", 1))
                content, reply_to = str(body.get("content") or ""), str(body.get("reply_to") or "")
                if action == "plan":
                    return self._send_json(store.preview(sid, content, mode, rounds, reply_to))
                store.start_discussion(
                    sid, None if action == "continue" else content, mode, rounds, reply_to,
                    body.get("expected_plan"), attachments=body.get("attachments"),
                )
                return self._send_json({"ok": True})
            if action == "stop":
                store.stop_session(sid)
                return self._send_json({"ok": True})
            if action == "retry":
                store.retry_turn(sid, str(body.get("message_id") or ""))
                return self._send_json({"ok": True})
            if action == "synthesize":
                store.start_synthesis(sid, str(body.get("synthesizer_id", "summarizer")))
                return self._send_json({"ok": True})
            if action in ("agents", "agents/reset", "rename", "pin", "unread", "fork"):
                if action == "rename":
                    session = store.rename_session(sid, str(body.get("title") or ""))
                elif action == "pin":
                    session = store.pin_session(sid, None if body.get("pinned") is None else bool(body.get("pinned")))
                elif action == "unread":
                    session = store.mark_session_unread(sid, bool(body.get("unread", True)))
                elif action == "fork":
                    session = store.fork_session(sid)
                else:
                    session = store.update_agents(sid, body.get("agents", []) if action == "agents" else None)
                return self._send_json({"session": session} if session else {"error": "会话不存在"}, 200 if session else 404)
            self.send_error(404)

        def do_DELETE(self) -> None:
            path = urllib.parse.urlparse(self.path).path
            agent_match = re.fullmatch(r"/api/agents/(?:custom/)?([a-zA-Z0-9_-]+)", path)
            if agent_match:
                ok = store.remove_custom_agent(agent_match[1])
                return self._send_json(
                    {"ok": True, "cli": detect_cli_status(force_refresh=True), "models": get_available_models(force_refresh=True)} if ok else {"error": "未找到该 Agent"},
                    200 if ok else 404,
                )
            match = re.fullmatch(r"/api/sessions/([a-zA-Z0-9_-]+)", path)
            if not match:
                return self.send_error(404)
            try:
                ok = store.delete_session(match[1])
                self._send_json({"ok": True} if ok else {"error": "会话不存在"}, 200 if ok else 404)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, 409)

    return Handler


class _EmbeddedHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False
    allow_reuse_address = False

    def server_bind(self) -> None:
        if os.name == "nt" and hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def start_embedded_server(host: str = "127.0.0.1", preferred_port: int = 18796) -> tuple[ThreadingHTTPServer, ChatStore, str]:
    bus = EventBus()
    store = ChatStore(bus)
    try:
        srv = _EmbeddedHTTPServer((host, preferred_port), make_handler(store, bus))
    except OSError:
        srv = _EmbeddedHTTPServer((host, 0), make_handler(store, bus))
    actual_port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, store, f"http://{host}:{actual_port}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Agent Roundtable Local Server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=18796)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    srv, store, url = start_embedded_server(args.host, args.port)
    print(f"[Agent Roundtable] Running at {url}", flush=True)
    if not args.no_browser:
        threading.Timer(0.5, lambda: webbrowser.open(url)).start()
    try:
        while True:
            threading.Event().wait(3600)
    except KeyboardInterrupt:
        pass
    finally:
        store.stop_all()
        srv.shutdown()
        srv.server_close()


if __name__ == "__main__":
    main()
