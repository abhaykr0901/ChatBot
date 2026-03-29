"""
Groq OpenAI-compatible chat completions (streaming) using stdlib only.
"""

from __future__ import annotations

import json
import os
import ssl
from collections.abc import Iterator
from http.client import HTTPSConnection
from pathlib import Path
from typing import Any

GROQ_HOST = "api.groq.com"
GROQ_PATH = "/openai/v1/chat/completions"
DEFAULT_MODEL = "llama-3.3-70b-versatile"


def load_env_file(base: Path) -> None:
    env_path = base / ".env"
    if not env_path.is_file():
        return
    for raw in env_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        k = key.strip()
        v = val.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


def get_groq_api_key() -> str | None:
    key = os.environ.get("GROQ_API_KEY", "").strip()
    return key or None


def get_groq_model() -> str:
    return os.environ.get("GROQ_MODEL", DEFAULT_MODEL).strip() or DEFAULT_MODEL


def _parse_sse_line(line: bytes) -> str | None:
    if not line.startswith(b"data: "):
        return None
    payload = line[6:].strip()
    if payload == b"[DONE]":
        return "__DONE__"
    try:
        obj = json.loads(payload.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    choices = obj.get("choices") or []
    if not choices:
        return None
    delta = (choices[0] or {}).get("delta") or {}
    return delta.get("content") or None


def stream_chat_completion(
    api_key: str,
    messages: list[dict[str, str]],
    model: str | None = None,
) -> Iterator[str]:
    """Yield text fragments from Groq streaming API."""
    m = model or get_groq_model()
    body = json.dumps(
        {
            "model": m,
            "messages": messages,
            "stream": True,
            "temperature": 0.35,
        },
        ensure_ascii=False,
    ).encode("utf-8")

    ctx = ssl.create_default_context()
    conn = HTTPSConnection(GROQ_HOST, context=ctx, timeout=120)
    try:
        conn.request(
            "POST",
            GROQ_PATH,
            body,
            {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
        )
        resp = conn.getresponse()
        if resp.status != 200:
            err_body = resp.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Groq API {resp.status}: {err_body}")

        while True:
            line = resp.readline()
            if not line:
                break
            line = line.rstrip(b"\r\n")
            if not line:
                continue
            piece = _parse_sse_line(line)
            if piece == "__DONE__":
                return
            if piece:
                yield piece
    finally:
        conn.close()


def complete_chat_non_stream(
    api_key: str,
    messages: list[dict[str, str]],
    model: str | None = None,
) -> str:
    """Single non-streaming completion (collect full text)."""
    m = model or get_groq_model()
    body = json.dumps(
        {
            "model": m,
            "messages": messages,
            "stream": False,
            "temperature": 0.35,
        },
        ensure_ascii=False,
    ).encode("utf-8")

    ctx = ssl.create_default_context()
    conn = HTTPSConnection(GROQ_HOST, context=ctx, timeout=120)
    try:
        conn.request(
            "POST",
            GROQ_PATH,
            body,
            {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
        )
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8", errors="replace")
        if resp.status != 200:
            raise RuntimeError(f"Groq API {resp.status}: {raw}")
        obj: dict[str, Any] = json.loads(raw)
        choices = obj.get("choices") or []
        if not choices:
            raise RuntimeError("Groq returned no choices")
        msg = (choices[0] or {}).get("message") or {}
        content = msg.get("content")
        if not isinstance(content, str):
            raise RuntimeError("Groq returned empty content")
        return content
    finally:
        conn.close()
