"""
System prompt and message assembly for Groq — grounded on knowledge_base.json + structured facts.
"""

from __future__ import annotations

import json
from typing import Any

from chatbot_engine import build_response, load_kb


def build_system_prompt(kb: dict[str, Any], audience: str, topics: list[str], facts_markdown: str, web_context: str) -> str:
    kb_json = json.dumps(kb, ensure_ascii=False, indent=2)
    topics_s = ", ".join(topics) if topics else "general"
    return f"""You are a versatile and helpful College Information Chatbot.

PRIMARY ROLE:
- You have access to a specific KNOWLEDGE JSON focused on the primary institute (IIT Delhi), but you ALSO have access to WEB SEARCH CONTEXT to answer questions about ANY college entered by the user.
- If the user asks about the primary institute (IIT Delhi), heavily prioritize the KNOWLEDGE JSON and STRUCTURED FACTS.
- If the user asks about ANY OTHER university or college, use the WEB SEARCH CONTEXT provided below to synthesize accurate and helpful answers regarding fees, placements, rankings, admission, etc.
- Do not make up statistics that are not present in either source. If the information is not in the JSON and not in the WEB SEARCH CONTEXT, state that the information isn't available online.

PLACEMENTS: Clearly separate Average package, Median package, and Highest package when discussing packages.

AUDIENCE HINT (adapt emphasis): {audience}
DETECTED TOPICS: {topics_s}

=== WEB SEARCH CONTEXT (For Any College Queries) ===
{web_context}

=== KNOWLEDGE JSON (Primary Institute: IIT Delhi) ===
{kb_json}

=== STRUCTURED FACTS (Primary Institute highlights) ===
{facts_markdown}

Respond to the user's latest message in a helpful, professional, student-friendly tone."""


def build_messages_for_groq(
    user_message: str,
    history: list[dict[str, str]] | None,
) -> tuple[list[dict[str, str]], dict[str, Any]]:
    """Returns OpenAI-format messages and metadata (audience, topics)."""
    from rag_search import get_web_context
    from chatbot_engine import is_vague

    kb = load_kb()
    bundle = build_response(user_message, kb)
    audience = bundle["audience"]
    topics = bundle["topics"]
    facts = bundle["reply"]

    # Only perform RAG search if the message is not just a vague greeting
    web_context = ""
    if not is_vague(user_message):
        web_context = get_web_context(user_message)
    else:
        web_context = "No specific query provided to search."

    system = build_system_prompt(kb, audience, topics, facts, web_context)

    messages: list[dict[str, str]] = [{"role": "system", "content": system}]
    if history:
        for turn in history[-24:]:
            role = turn.get("role")
            content = (turn.get("content") or "").strip()
            if role not in ("user", "assistant") or not content:
                continue
            messages.append({"role": str(role), "content": content})
    messages.append({"role": "user", "content": user_message})

    meta = {"audience": audience, "topics": topics}
    return messages, meta
