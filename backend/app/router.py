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
    "regulation", "regulations", "circular", "circulars", "pass", "fee", "fees",
    "capstone", "on-duty", "re-registration", "syllabus", "cgpa", "sgpa",
    "r19", "r20", "r23", "r26", "r29", "lateral", "exam branch",
}

CODE_KEYWORDS = {
    "code", "codes", "coding", "snippet", "script", "python", "java", "c++",
    "javascript", "typescript", "react", "sql", "debug", "bug", "error",
    "traceback", "function", "algorithm", "leetcode", "array", "linked list",
    "tree", "graph", "dp", "recursion", "sorting", "binary search", "api",
    "html", "css", "oop", "program",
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


_TELUGU_RE = re.compile(r"[\u0C00-\u0C7F]")
_HINGLISH_WORDS = {
    "kya", "hai", "kaise", "kitna", "kitne", "bhai", "yaar", "batao", "chahiye",
    "entha", "emi", "enti", "cheppu", "kavali", "ledu", "avunu", "ela", "eppudu",
}
_GREETING_RE = re.compile(
    r"^(?:hi|hello|hey|hii+|helo|good\s+(?:morning|afternoon|evening)|namaste|greetings)[!.,\s]*$",
    re.IGNORECASE,
)
_THANKS_RE = re.compile(
    r"^(?:thanks(?:\s+a\s+lot|\s+so\s+much)?|many\s+thanks|thank\s+you(?:\s+so\s+much|\s+very\s+much)?|thx|ty|appreciate\s+it)[!.,\s]*$",
    re.IGNORECASE,
)
_MENU_RE = re.compile(
    r"(?:what\s+can\s+you\s+do|help\s+me|your\s+features|show\s+menu|capabilities|how\s+can\s+you\s+help)",
    re.IGNORECASE,
)
_STRESS_RE = re.compile(
    r"\b(?:stressed|stress|anxious|anxiety|overwhelmed|worried|nervous|scared\s+of\s+exams?|burnout|tired\s+of\s+studying)\b",
    re.IGNORECASE,
)
_IDK_RE = re.compile(
    r"^(?:i\s+don'?t\s+know|idk|not\s+sure|no\s+idea|unsure)[!.,?\s]*$",
    re.IGNORECASE,
)


def classify_conversational_special(message: str) -> Dict[str, Any]:
    """Classify instant template cases (empty, idk, menu, small talk, Telugu/Hinglish)."""
    raw = (message or "").strip()
    low = " ".join(raw.lower().split())
    has_telugu = bool(_TELUGU_RE.search(raw))
    toks = set(re.findall(r"[a-z]+", low))
    has_hinglish = bool(toks & _HINGLISH_WORDS)
    has_reg = _has_keyword(low, REGULATION_KEYWORDS)

    if not raw:
        return {"kind": "empty", "has_reg": False, "multilingual": False}
    if _IDK_RE.match(low):
        return {"kind": "idk", "has_reg": False, "multilingual": False}
    if _MENU_RE.search(low):
        return {"kind": "menu", "has_reg": False, "multilingual": False}
    if _GREETING_RE.match(low):
        return {"kind": "greeting", "has_reg": False, "multilingual": False}
    if _THANKS_RE.match(low):
        return {"kind": "thanks", "has_reg": False, "multilingual": False}
    if _STRESS_RE.search(low) and not _has_keyword(
        low,
        ["rule", "regulation", "percent", "credit", "marks", "attendance", "fee", "fees", "condonation", "detained", "sgpa", "cgpa", "circular", "pattern"],
    ):
        return {"kind": "stress", "has_reg": False, "multilingual": False}
    if (has_telugu or has_hinglish) and not has_reg:
        return {"kind": "multilingual_general", "has_reg": False, "multilingual": True}
    return {"kind": None, "has_reg": has_reg, "multilingual": has_telugu or has_hinglish}
