"""Localhost-only HTTP HUD server for Hybrid Jarvis (zero extra framework deps)."""

from __future__ import annotations

import json
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from jarvis.brain import HybridRouter
from jarvis.config import JarvisConfig, load_config
from jarvis.safety import ConfirmationStore
from jarvis.tools import ToolRegistry

UI_HTML_PATH = Path(__file__).resolve().parent / "ui" / "index.html"


class JarvisApp:
    """Shared state container for the HTTP server."""

    def __init__(self, config: JarvisConfig | None = None) -> None:
        self.config = config or load_config()
        self.confirmations = ConfirmationStore()
        self.registry = ToolRegistry(self.config, self.confirmations)
        self.router = HybridRouter(self.config, self.registry)

    def full_status(self) -> dict[str, Any]:
        return {
            "ok": True,
            "config": self.config.public_summary(),
            "brain": self.router.status(),
            "laptop": self.registry.execute("system_status", {}),
            "pending_actions": self.confirmations.list_pending(),
            "reminders": self.registry.execute("list_reminders", {}).get("reminders", []),
            "youtube_queue": self.registry.execute("list_youtube_queue", {}).get("queue", []),
            "tools": self.registry.list_tools(),
        }

    def run_quick_action(self, action: str) -> dict[str, Any]:
        mapping = {
            "screenshot": ("take_screenshot", {"label": "hud"}),
            "open_youtube": ("open_website", {"url": "https://www.youtube.com"}),
            "open_youtube_studio": ("open_website", {"url": "https://studio.youtube.com"}),
            "open_notepad": ("open_app", {"app_name": "notepad"}),
            "open_explorer": ("open_app", {"app_name": "explorer"}),
            "vol_up": ("control_volume", {"action": "up", "steps": 4}),
            "vol_down": ("control_volume", {"action": "down", "steps": 4}),
            "vol_mute": ("control_volume", {"action": "mute", "steps": 1}),
            "lock_screen": ("lock_screen", {}),
        }
        item = mapping.get(action)
        if item is None:
            return {"ok": False, "error": f"Unknown quick action: {action}"}
        tool_name, args = item
        return self.registry.execute(tool_name, args)


def make_handler(app: JarvisApp) -> type[BaseHTTPRequestHandler]:
    class JarvisHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return  # keep console clean

        def _send_json(self, code: int, payload: dict[str, Any]) -> None:
            body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length <= 0 or length > 1_000_000:
                return {}
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}

        def _valid_host(self) -> bool:
            host_header = (self.headers.get("Host") or "").split(":")[0].lower()
            return host_header in {"127.0.0.1", "localhost", ""}

        def do_GET(self) -> None:  # noqa: N802
            if not self._valid_host():
                self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "Forbidden host"})
                return
            path = urlparse(self.path).path
            if path in {"/", "/index.html"}:
                if not UI_HTML_PATH.exists():
                    self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "UI file missing"})
                    return
                html = UI_HTML_PATH.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(html)
                return
            if path == "/api/status":
                self._send_json(HTTPStatus.OK, app.full_status())
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"})

        def do_POST(self) -> None:  # noqa: N802
            if not self._valid_host():
                self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "Forbidden host"})
                return
            path = urlparse(self.path).path
            try:
                body = self._read_json()
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": f"Invalid JSON: {exc}"})
                return

            if path == "/api/chat":
                msg = str(body.get("message") or "").strip()
                if not msg:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "message is required"})
                    return
                res = app.router.chat(msg)
                self._send_json(
                    HTTPStatus.OK,
                    {
                        **res.to_dict(),
                        "pending_actions": app.confirmations.list_pending(),
                        "youtube_queue": app.registry.execute("list_youtube_queue", {}).get("queue", []),
                        "reminders": app.registry.execute("list_reminders", {}).get("reminders", []),
                    },
                )
                return

            if path == "/api/mode":
                mode = str(body.get("mode") or "")
                try:
                    updated = app.router.set_mode(mode)
                    self._send_json(HTTPStatus.OK, {"ok": True, "mode": updated, "brain": app.router.status()})
                except ValueError as exc:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                return

            if path == "/api/reset":
                app.router.reset_memory()
                self._send_json(HTTPStatus.OK, {"ok": True, "message": "Memory cleared"})
                return

            if path == "/api/confirm":
                action_id = str(body.get("action_id") or "").strip()
                approve = bool(body.get("approve"))
                res = app.confirmations.resolve(action_id, approve, app.registry.execute_approved)
                code = HTTPStatus.OK if res.get("ok") else HTTPStatus.BAD_REQUEST
                self._send_json(
                    code,
                    {**res, "pending_actions": app.confirmations.list_pending()},
                )
                return

            if path == "/api/quick":
                action = str(body.get("action") or "").strip()
                res = app.run_quick_action(action)
                self._send_json(
                    HTTPStatus.OK,
                    {**res, "pending_actions": app.confirmations.list_pending()},
                )
                return

            if path == "/api/draft":
                title = str(body.get("title") or "").strip()
                description = str(body.get("description") or "").strip()
                if not title:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "title is required"})
                    return
                res = app.registry.execute(
                    "yt_create_video_draft",
                    {
                        "title": title,
                        "description": description,
                        "tags": body.get("tags") or [],
                        "script": str(body.get("script") or ""),
                        "thumbnail_prompt": str(body.get("thumbnail_prompt") or ""),
                        "scheduled_for": str(body.get("scheduled_for") or ""),
                        "video_file": str(body.get("video_file") or ""),
                    },
                )
                self._send_json(
                    HTTPStatus.OK,
                    {
                        **res,
                        "youtube_queue": app.registry.execute("list_youtube_queue", {}).get("queue", []),
                    },
                )
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"})

    return JarvisHandler


def create_server(config: JarvisConfig | None = None) -> tuple[ThreadingHTTPServer, JarvisApp]:
    app = JarvisApp(config)
    server = ThreadingHTTPServer((app.config.host, app.config.port), make_handler(app))
    return server, app


def main() -> None:
    server, app = create_server()
    url = f"http://{app.config.host}:{server.server_address[1]}"
    print(f"J.A.R.V.I.S. HUD running at {url}")
    print("Press Ctrl+C to stop.")
    if "--no-browser" not in __import__("sys").argv:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Jarvis HUD...")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
