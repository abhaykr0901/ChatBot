"""
College Information Chatbot — HTTP server (stdlib only; no pip required).

Loads optional `.env` for GROQ_API_KEY (Groq). If set, chat uses Groq with streaming.

Run: python main.py
Then open http://127.0.0.1:8765
"""

from __future__ import annotations

import json
import mimetypes
import re
import traceback
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from socketserver import ThreadingMixIn
from urllib.parse import unquote, urlparse

from chatbot_engine import build_response
from groq_client import complete_chat_non_stream, get_groq_api_key, load_env_file, stream_chat_completion
from llm_prompt import build_messages_for_groq

BASE = Path(__file__).resolve().parent
STATIC = BASE / "static"
HOST = "127.0.0.1"
# Default avoids collisions with other tools that bind :8000 (Docker, other APIs, etc.)
PORT = 8765

load_env_file(BASE)


def _safe_static_path(rel: str) -> Path | None:
    """Return path under STATIC or None if invalid."""
    if ".." in rel or rel.startswith(("/", "\\")):
        return None
    rel = unquote(rel).replace("\\", "/").lstrip("/")
    candidate = (STATIC / rel).resolve()
    try:
        candidate.relative_to(STATIC.resolve())
    except ValueError:
        return None
    return candidate if candidate.is_file() else None


def _request_path(handler: BaseHTTPRequestHandler) -> str:
    """Path only, no query; normalize slashes and trailing slash."""
    p = urlparse(handler.path).path
    p = unquote(p)
    p = re.sub(r"/+", "/", p)
    if len(p) > 1 and p.endswith("/"):
        p = p.rstrip("/")
    return p


class ChatbotHandler(BaseHTTPRequestHandler):
    server_version = "CollegeChatbot/1.0"

    def log_message(self, format: str, *args: object) -> None:
        print(f"[{self.address_string()}] {format % args}")

    def end_headers(self) -> None:
        """CORS on every response (including send_error HTML), so cross-origin fetch can read status/body."""
        self.send_header("Access-Control-Allow-Origin", "*")
        super().end_headers()

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj: object) -> None:
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self._send(code, data, "application/json; charset=utf-8")

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Accept")
        self.send_header("Access-Control-Max-Age", "86400")
        self.end_headers()

    def do_GET(self) -> None:
        path = _request_path(self)
        if path == "/api/health":
            self._json(
                200,
                {
                    "status": "ok",
                    "service": "college-chatbot",
                    "port": PORT,
                    "groq_configured": bool(get_groq_api_key()),
                },
            )
            return
        if path == "/":
            fp = STATIC / "index.html"
            if fp.is_file():
                raw = fp.read_bytes()
                self._send(200, raw, "text/html; charset=utf-8")
            else:
                self.send_error(404)
            return
        if path.startswith("/static/"):
            rel = path[len("/static/") :]
            fp = _safe_static_path(rel)
            if fp:
                ctype = mimetypes.guess_type(str(fp))[0] or "application/octet-stream"
                self._send(200, fp.read_bytes(), ctype)
            else:
                self.send_error(404)
            return
        self.send_error(404)

    def _parse_chat_body(self) -> tuple[str, list[dict[str, str]] | None] | None:
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length else b""
        try:
            data = json.loads(raw.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            return None
        message = (data.get("message") or "").strip()
        history = data.get("history")
        hist: list[dict[str, str]] | None = None
        if isinstance(history, list):
            hist = [x for x in history if isinstance(x, dict)]
        return (message, hist)

    def _sse_write(self, obj: object) -> None:
        line = "data: " + json.dumps(obj, ensure_ascii=False) + "\n\n"
        self.wfile.write(line.encode("utf-8"))
        self.wfile.flush()

    def do_POST(self) -> None:
        path = _request_path(self)
        if path == "/api/chat/stream":
            parsed = self._parse_chat_body()
            if parsed is None:
                self._json(400, {"error": "Invalid JSON"})
                return
            message, history = parsed
            if not message:
                self._json(400, {"error": "message is required"})
                return
            api_key = get_groq_api_key()
            if not api_key:
                self._json(503, {"error": "GROQ_API_KEY is not set. Add it to .env (see env.example)."})
                return
            try:
                messages, meta = build_messages_for_groq(message, history)
            except Exception:
                self._json(500, {"error": "Failed to build prompt", "detail": traceback.format_exc()})
                return

            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.end_headers()

            try:
                for fragment in stream_chat_completion(api_key, messages):
                    if fragment:
                        self._sse_write({"type": "token", "text": fragment})
                self._sse_write(
                    {
                        "type": "done",
                        "audience": meta["audience"],
                        "topics": meta["topics"],
                    }
                )
            except Exception as e:
                self._sse_write({"type": "error", "message": str(e)})
            return

        if path != "/api/chat":
            self._json(
                404,
                {
                    "error": "not_found",
                    "path": path,
                    "hint": "Use POST /api/chat or POST /api/chat/stream",
                },
            )
            return
        parsed = self._parse_chat_body()
        if parsed is None:
            self._json(400, {"error": "Invalid JSON"})
            return
        message, history = parsed
        if not message:
            self._json(400, {"error": "message is required"})
            return

        api_key = get_groq_api_key()
        if api_key:
            try:
                messages, meta = build_messages_for_groq(message, history)
                reply = complete_chat_non_stream(api_key, messages)
                self._json(200, {"reply": reply, "audience": meta["audience"], "topics": meta["topics"]})
            except Exception as e:
                self._json(502, {"error": str(e)})
            return

        out = build_response(message)
        self._json(200, out)


class ThreadedHTTPServer(ThreadingMixIn, HTTPServer):
    """Allow concurrent requests (health check + streaming) without blocking."""

    daemon_threads = True


def run() -> None:
    try:
        httpd = ThreadedHTTPServer((HOST, PORT), ChatbotHandler)
    except OSError as e:
        print(f"Cannot bind {HOST}:{PORT} — {e}")
        print("Another program may be using that port. Close it or change PORT in main.py.")
        raise SystemExit(1) from e
    print(f"College Information Chatbot — http://{HOST}:{PORT}")
    print("GET /api/health should show service=college-chatbot")
    print("Press Ctrl+C to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
        httpd.server_close()


if __name__ == "__main__":
    run()
