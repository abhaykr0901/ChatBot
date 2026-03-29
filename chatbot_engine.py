"""
College Information Chatbot — intent detection and response formatting.
Uses knowledge_base.json; never fabricates numbers when values are null.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

KB_PATH = Path(__file__).resolve().parent / "knowledge_base.json"

UNAVAILABLE = (
    "This information is currently unavailable. "
    "Please check the official website or contact administration."
)


def load_kb() -> dict[str, Any]:
    with open(KB_PATH, encoding="utf-8") as f:
        return json.load(f)


def detect_audience(text: str) -> str:
    t = text.lower()
    if any(w in t for w in ("parent", "parents", "guardian", "my son", "my daughter")):
        return "parent"
    if any(
        w in t
        for w in (
            "already admitted",
            "current student",
            "i study here",
            "on campus",
            "hostel life",
            "club",
        )
    ):
        return "current_student"
    if any(
        w in t
        for w in (
            "apply",
            "admission",
            "fee",
            "placement",
            "cutoff",
            "entrance",
            "prospect",
        )
    ):
        return "prospective_student"
    return "general"


def detect_topics(text: str) -> list[str]:
    t = text.lower()
    topics: list[str] = []
    rules: list[tuple[str, list[str]]] = [
        ("courses", ["course", "program", "degree", "b.tech", "m.tech", "syllabus", "branch"]),
        ("fees", ["fee", "fees", "tuition", "hostel fee", "scholarship", "financial"]),
        ("placements", ["placement", "package", "salary", "recruiter", "company", "job"]),
        ("alumni", ["alumni", "alumnus", "graduate famous", "notable"]),
        ("admission", ["admission", "apply", "eligibility", "entrance", "deadline", "cutoff"]),
        ("campus", ["campus", "hostel", "library", "lab", "sports", "facility", "facilities"]),
        ("faculty", ["faculty", "professor", "department", "departments"]),
        ("events", ["event", "club", "fest", "student life", "extra curricular"]),
        ("safety", ["safe", "safety", "security", "ragging"]),
        ("compare", ["compare", "versus", "vs ", " better "]),
    ]
    for topic, keywords in rules:
        if any(k in t for k in keywords):
            topics.append(topic)
    return topics if topics else ["general"]


def _fmt_money(val: Any, currency: str) -> str:
    if val is None:
        return UNAVAILABLE
    return f"{currency} {val:,.0f}"


def _fmt_package_inr(val: Any, cur: str, label: str) -> str:
    """Show INR amount and LPA equivalent for Indian placement reporting."""
    if val is None:
        return f"- **{label}:** {UNAVAILABLE}"
    if cur != "INR" or not isinstance(val, (int, float)):
        return f"- **{label}:** {cur} {float(val):,.0f}"
    v = float(val)
    lpa = v / 100000.0
    if lpa >= 100:
        cr = lpa / 100.0
        extra = f" (~{cr:.2f} Cr p.a. headline)"
    else:
        extra = f" (~{lpa:.1f} LPA)"
    return f"- **{label}:** {cur} {v:,.0f}{extra}"


def section_courses(kb: dict[str, Any]) -> str:
    c = kb["courses"]
    lines = ["### Courses & programs"]
    lines.append("**Undergraduate:** " + "; ".join(c["undergraduate"]))
    lines.append("**Postgraduate:** " + "; ".join(c["postgraduate"]))
    lines.append("**Doctoral:** " + "; ".join(c["doctoral"]))
    return "\n".join(lines)


def section_fees(kb: dict[str, Any]) -> str:
    f = kb["fees"]
    cur = f.get("currency", "INR")
    lines = ["### Fee structure"]
    lines.append("- **Tuition (per year):** " + _fmt_money(f.get("tuition_per_year"), cur))
    if f.get("tuition_note"):
        lines.append(f"  - *Details:* {f['tuition_note']}")
    lines.append("- **Hostel (per year):** " + _fmt_money(f.get("hostel_per_year"), cur))
    if f.get("hostel_note"):
        lines.append(f"  - *Details:* {f['hostel_note']}")
    lines.append("- **Other charges:** " + f.get("other_charges_note", UNAVAILABLE))
    lines.append("- **Scholarships:**")
    for s in f.get("scholarships", []):
        lines.append(f"  - {s}")
    return "\n".join(lines)


def section_placements(kb: dict[str, Any]) -> str:
    p = kb["placements"]
    cur = p.get("currency") or kb.get("fees", {}).get("currency", "INR")
    lines = ["### Placements"]
    avg = p.get("average_package")
    med = p.get("median_package")
    high = p.get("highest_package")
    lines.append(_fmt_package_inr(avg, cur, "Average package"))
    lines.append(_fmt_package_inr(med, cur, "Median package"))
    lines.append(_fmt_package_inr(high, cur, "Highest package"))
    if p.get("highest_package_note"):
        lines.append(f"  - *Note:* {p['highest_package_note']}")
    pr = p.get("placement_rate_percent")
    if pr is not None:
        lines.append(f"- **Placement rate:** {pr}%")
    lines.append("- **Top recruiters:**")
    for r in p.get("top_recruiters", []):
        lines.append(f"  - {r}")
    if p.get("notes"):
        lines.append(f"\n*{p['notes']}*")
    return "\n".join(lines)


def section_alumni(kb: dict[str, Any]) -> str:
    lines = ["### Notable alumni"]
    for a in kb.get("alumni", []):
        lines.append(f"- **{a['name']}** — *{a['field']}*")
        lines.append(f"  - {a['achievements']}")
    return "\n".join(lines)


def section_admission(kb: dict[str, Any]) -> str:
    a = kb["admission"]
    lines = ["### Admission process"]
    lines.append("**Steps:**")
    for i, step in enumerate(a.get("process_steps", []), 1):
        lines.append(f"{i}. {step}")
    lines.append("\n**Eligibility:**")
    for k, v in a.get("eligibility", {}).items():
        lines.append(f"- **{k.replace('_', ' ').title()}:** {v}")
    lines.append("\n**Entrance exams:**")
    for e in a.get("entrance_exams", []):
        lines.append(f"- {e}")
    lines.append("\n**Deadlines:** " + a.get("important_dates_note", UNAVAILABLE))
    return "\n".join(lines)


def section_campus(kb: dict[str, Any]) -> str:
    c = kb["campus"]
    lines = ["### Campus facilities"]
    lines.append(f"- **Hostel:** {c.get('hostel', UNAVAILABLE)}")
    lines.append(f"- **Library:** {c.get('library', UNAVAILABLE)}")
    lines.append(f"- **Labs:** {c.get('labs', UNAVAILABLE)}")
    lines.append(f"- **Sports:** {c.get('sports', UNAVAILABLE)}")
    return "\n".join(lines)


def section_faculty(kb: dict[str, Any]) -> str:
    f = kb["faculty"]
    lines = ["### Faculty & departments"]
    lines.append(f"{f.get('overview', '')}")
    lines.append("\n**Departments:**")
    for d in f.get("departments", []):
        lines.append(f"- {d}")
    return "\n".join(lines)


def section_events(kb: dict[str, Any]) -> str:
    s = kb["student_life"]
    lines = ["### Events, clubs & student life"]
    lines.append("**Clubs:**")
    for x in s.get("clubs", []):
        lines.append(f"- {x}")
    lines.append("\n**Events:**")
    for x in s.get("events", []):
        lines.append(f"- {x}")
    return "\n".join(lines)


def section_safety(kb: dict[str, Any]) -> str:
    s = kb.get("safety_parent_info", {})
    lines = ["### Safety & campus life (for parents)"]
    lines.append(f"- **Security:** {s.get('campus_security', UNAVAILABLE)}")
    lines.append(f"- **Anti-ragging:** {s.get('anti_ragging', UNAVAILABLE)}")
    return "\n".join(lines)


def section_compare(_kb: dict[str, Any]) -> str:
    return (
        "### Comparison\n"
        "*(Note to AI: Use the WEB SEARCH CONTEXT to provide a detailed comparison between this institute and the other college mentioned by the user.)*"
    )


def section_general(kb: dict[str, Any]) -> str:
    c = kb["college"]
    scope = c.get("scope_note", "")
    extra = f"\n\n*{scope}*" if scope else ""
    return (
        f"### {c['name']} ({c.get('short_name', '')})\n"
        f"- **Location:** {c.get('location', UNAVAILABLE)}\n"
        f"- **Website:** {c.get('website', UNAVAILABLE)}\n"
        f"- **Contact:** {c.get('admin_email', UNAVAILABLE)}\n"
        f"{extra}\n\n"
        "Ask about **courses**, **fees**, **placements**, **admissions**, **campus**, **faculty**, **events**, or **alumni**."
    )


def boost_priority(topics: list[str], preferred: list[str]) -> list[str]:
    """Move preferred topics to the front when they appear in topics; keep relative order."""
    present = [p for p in preferred if p in topics]
    rest = [t for t in topics if t not in present]
    return present + rest


TOPIC_HANDLERS = {
    "courses": section_courses,
    "fees": section_fees,
    "placements": section_placements,
    "alumni": section_alumni,
    "admission": section_admission,
    "campus": section_campus,
    "faculty": section_faculty,
    "events": section_events,
    "safety": section_safety,
    "compare": section_compare,
    "general": section_general,
}


def is_vague(text: str) -> bool:
    t = text.strip().lower()
    if len(t) < 12:
        return True
    vague = {"hello", "hi", "hey", "help", "info", "information", "tell me", "what about college"}
    if t in vague or t.rstrip("?.!") in vague:
        return True
    if re.fullmatch(r"[\s\w]{0,15}", t) and len(t.split()) <= 2:
        return True
    return False


def build_response(user_message: str, kb: dict[str, Any] | None = None) -> dict[str, Any]:
    kb = kb or load_kb()
    audience = detect_audience(user_message)
    topics = detect_topics(user_message)

    if is_vague(user_message) and topics == ["general"]:
        return {
            "reply": (
                "I can help with **courses**, **fees & scholarships**, **placements**, **admissions**, "
                "**campus facilities**, **faculty**, **events & clubs**, and **alumni**. "
                "What would you like to know? (For example: “B.Tech fees and placement stats for last year.”)"
            ),
            "audience": audience,
            "topics": topics,
        }

    parts: list[str] = []
    seen: set[str] = set()
    order = [
        "general",
        "admission",
        "fees",
        "placements",
        "courses",
        "campus",
        "faculty",
        "events",
        "alumni",
        "safety",
        "compare",
    ]
    prioritized = [x for x in order if x in topics] + [x for x in topics if x not in order]

    if audience == "parent":
        prioritized = boost_priority(prioritized, ["safety", "fees", "placements"])
    elif audience == "current_student":
        prioritized = boost_priority(prioritized, ["campus", "events", "faculty"])
    elif audience == "prospective_student":
        prioritized = boost_priority(prioritized, ["admission", "fees", "placements", "courses"])

    for topic in prioritized:
        if topic in seen:
            continue
        seen.add(topic)
        fn = TOPIC_HANDLERS.get(topic, section_general)
        parts.append(fn(kb))

    reply = "\n\n---\n\n".join(parts)
    return {"reply": reply.strip(), "audience": audience, "topics": list(dict.fromkeys(prioritized))}
