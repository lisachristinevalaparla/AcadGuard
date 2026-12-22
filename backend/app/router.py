"""Intent router for AcadGuard AI (keyword-first, LLM fallback only when ambiguous).

What it does:
    Classifies incoming student messages into `regulation`, `document`, `code`,
    `placement`, or `general`, and splits mixed messages containing both
    college-regulation questions and general/code/placement requests.

Why it exists:
    Gives students a ChatGPT-like experience for coding, placements, and
    document help while guaranteeing that academic rule and exam questions
    ALWAYS pass through TwoGateRAG (Gate 1 + Gate 2).
"""

import re
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.config import settings

REGULATION_KEYWORDS = {
    "attendance", "condonation", "detention", "detained", "credit", "credits",
    "promotion", "grade", "grading", "internal", "external", "cie", "see",
    "marks", "supplementary", "backlog", "backlogs", "grace", "exam", "exams",
    "regulation", "regulations", "circular", "circulars", "pass", "fee",
    "capstone", "on-duty", "re-registration", "syllabus", "cgpa", "sgpa",
    "r19", "r20", "r23", "r26", "r29", "lateral", "exam branch",
}

CODE_KEYWORDS = {
    "code", "python", "java", "c++", "javascript", "typescript", "react",
    "sql", "debug", "bug", "error", "traceback", "function", "algorithm",
    "leetcode", "array", "linked list", "tree", "graph", "dp", "recursion",
    "sorting", "binary search", "api", "html", "css", "oop", "program",
}

PLACEMENT_KEYWORDS = {
    "placement", "placements", "interview", "interviews", "resume", "cv",
    "roadmap", "dsa", "company", "companies", "internship", "internships",
    "aptitude", "hr", "mock", "portfolio", "job", "jobs", "career", "campus",
}

DOCUMENT_KEYWORDS = {
    "my document", "my pdf", "uploaded pdf", "this document", "this pdf",
    "attached", "summarize this", "summarize my",
}


def _has_keyword(text_lower: str, keywords: set) -> bool:
    tokens = set(re.findall(r"[a-z0-9\-\+]+", text_lower))
    for kw in keywords:
        if " " in kw:
            if kw in text_lower:
                return True
        elif kw in tokens:
            return True
    return False


def _split_mixed_message(message: str) -> Tuple[Optional[str], Optional[str]]:
    """Split a mixed message into (regulation_part, general_part)."""
    clauses = [
        c.strip()
        for c in re.split(
            r"[.?!;\n]+|\b(?:and also|also|and)\b(?=\s+(?:give|explain|how|write|help|suggest|what|can))",
            message,
            flags=re.IGNORECASE,
        )
        if c.strip()
    ]
    reg_clauses: List[str] = []
    gen_clauses: List[str] = []
    for cl in clauses:
        cl_lower = cl.lower()
        if _has_keyword(cl_lower, REGULATION_KEYWORDS):
            reg_clauses.append(cl)
        else:
            gen_clauses.append(cl)

    if reg_clauses and gen_clauses:
        return ". ".join(reg_clauses), ". ".join(gen_clauses)
    return None, None


def _llm_classify_ambiguous(message: str) -> str:
    """Short low-token Ollama classification used ONLY when keyword rules are ambiguous."""
    prompt = (
        "Classify the student message into exactly one word from: "
        "regulation, document, code, placement, general.\n"
        f"Message: {message}\nCategory:"
    )
    try:
        with httpx.Client(
            timeout=httpx.Timeout(connect=3.0, read=6.0, write=3.0, pool=3.0),
            transport=httpx.HTTPTransport(retries=0),
        ) as client:
            resp = client.post(
                f"{settings.OLLAMA_HOST}/api/generate",
                json={
                    "model": settings.OLLAMA_MODEL,
                    "prompt": prompt,
                    "stream": False,
                    "keep_alive": settings.OLLAMA_KEEP_ALIVE,
                    "options": {"temperature": 0.0, "num_predict": 8, "num_ctx": 512},
                },
            )
            resp.raise_for_status()
            raw = resp.json().get("response", "").strip().lower()
            for label in ("regulation", "document", "code", "placement", "general"):
                if label in raw:
                    return label
    except (httpx.HTTPError, ValueError):
        pass
    return "general"


def classify_intent(
    message: str,
    has_attachment: bool = False,
    session: Any = None,
) -> Dict[str, Any]:
    """Classify message intent with keyword rules first and optional LLM disambiguation."""
    text_lower = (message or "").lower().strip()
    if not text_lower:
        return {
            "intent": "general",
            "secondary_intent": None,
            "split_parts": {"regulation_part": None, "general_part": None},
            "method": "keyword",
        }

    is_reg = _has_keyword(text_lower, REGULATION_KEYWORDS)
    is_code = _has_keyword(text_lower, CODE_KEYWORDS)
    is_place = _has_keyword(text_lower, PLACEMENT_KEYWORDS)
    is_doc = has_attachment or _has_keyword(text_lower, DOCUMENT_KEYWORDS)

    # Check mixed message (regulation + non-regulation)
    if is_reg and (is_code or is_place or is_doc):
        reg_part, gen_part = _split_mixed_message(message)
        if reg_part and gen_part:
            sec = "code" if is_code else "placement" if is_place else "document"
            return {
                "intent": "regulation",
                "secondary_intent": sec,
                "split_parts": {
                    "regulation_part": reg_part,
                    "general_part": gen_part,
                },
                "method": "keyword_split",
            }

    if is_reg:
        return {
            "intent": "regulation",
            "secondary_intent": None,
            "split_parts": {"regulation_part": None, "general_part": None},
            "method": "keyword",
        }
    if is_doc:
        return {
            "intent": "document",
            "secondary_intent": None,
            "split_parts": {"regulation_part": None, "general_part": None},
            "method": "attachment" if has_attachment else "keyword",
        }
    if is_code:
        return {
            "intent": "code",
            "secondary_intent": None,
            "split_parts": {"regulation_part": None, "general_part": None},
            "method": "keyword",
        }
    if is_place:
        return {
            "intent": "placement",
            "secondary_intent": None,
            "split_parts": {"regulation_part": None, "general_part": None},
            "method": "keyword",
        }

    # Short greetings -> immediate general without LLM overhead
    if len(text_lower.split()) <= 3:
        return {
            "intent": "general",
            "secondary_intent": None,
            "split_parts": {"regulation_part": None, "general_part": None},
            "method": "keyword",
        }

    llm_intent = _llm_classify_ambiguous(message)
    return {
        "intent": llm_intent,
        "secondary_intent": None,
        "split_parts": {"regulation_part": None, "general_part": None},
        "method": "llm",
    }
