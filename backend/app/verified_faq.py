"""Verified FAQ service: deterministic checks, Gate 1 cohort lock, and Gate 2 supersession guard.

What it does:
    Loads and validates `backend/data/verified_faq.json`, runs deterministic PDF-page
    checks (quote on page, numbers on page, clean boundaries), and matches incoming
    student/staff queries against `machine_checked` or `verified` entries inside
    their locked regulation.

Why it exists:
    Serves Exam-Branch-verified or regulation-checked FAQs instantly with zero LLM
    calls while guaranteeing Gate 1 cohort isolation and Gate 2 supersession safety.

Gate & role rules enforced:
    - Gate 1: Only entries whose `regulation` matches the locked cohort are searched.
    - Gate 2: Entries citing a clause superseded by an active circular are never served
      and are flagged `status = "needs_review"`.
    - Only Exam Branch admins may mark entries `"verified"` (`Verified by Exam Branch`);
      machine-checked entries display `"Checked against the regulation"`.

Example:
    >>> from app.verified_faq import match_verified_faq
    >>> from app.graph_pruner import graph_pruner
    >>> match_verified_faq("What is the minimum attendance?", "R23", graph_pruner)
"""

import hashlib
import json
from pathlib import Path
import re
from threading import Lock
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pymupdf

from app.config import settings
from app.ingest import get_embedder

_FAQ_LOCK = Lock()
_PAGE_TEXT_CACHE: Dict[Tuple[str, int], str] = {}
_FAQ_INDEX_CACHE: Dict[Tuple[str, int, str], Dict[str, Any]] = {}
_FAQ_QUERY_CACHE: Dict[Tuple[str, str, int, str], Optional[Dict[str, Any]]] = {}


def _faq_config_hash() -> str:
    """Return a short config hash so cache keys invalidate on threshold/file changes."""
    mtime = (
        int(settings.VERIFIED_FAQ_PATH.stat().st_mtime_ns)
        if settings.VERIFIED_FAQ_PATH.exists()
        else 0
    )
    raw = f"{settings.VERIFIED_FAQ_THRESHOLD:.4f}:{mtime}"
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:12]


def clear_faq_caches() -> None:
    """Clear in-memory FAQ embedding and query caches (called after admin edits)."""
    _FAQ_INDEX_CACHE.clear()
    _FAQ_QUERY_CACHE.clear()


def load_faq_entries() -> List[Dict[str, Any]]:
    """Load all FAQ entries from `settings.VERIFIED_FAQ_PATH`."""
    if not settings.VERIFIED_FAQ_PATH.exists():
        return []
    with settings.VERIFIED_FAQ_PATH.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    return data if isinstance(data, list) else data.get("entries", [])


def save_faq_entries(entries: List[Dict[str, Any]]) -> None:
    """Atomically persist FAQ entries to `settings.VERIFIED_FAQ_PATH` and reset caches."""
    settings.VERIFIED_FAQ_PATH.parent.mkdir(parents=True, exist_ok=True)
    tmp = settings.VERIFIED_FAQ_PATH.with_suffix(".json.tmp")
    with tmp.open("w", encoding="utf-8") as fh:
        json.dump(entries, fh, indent=2, ensure_ascii=False)
    tmp.replace(settings.VERIFIED_FAQ_PATH)
    clear_faq_caches()


def _normalize_ws(text: str) -> str:
    """Collapse whitespace, newlines, and pipes for deterministic PDF text matching."""
    cleaned = (text or "").replace("-\n", "").replace("|", " ")
    return " ".join(cleaned.split()).lower()


def _alnum_tokens(text: str) -> List[str]:
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def _resolve_pdf_path(doc_name: str) -> Optional[Path]:
    """Find the matching PDF in `settings.PDFS_DIR` by filename or stem."""
    if not doc_name or not settings.PDFS_DIR.exists():
        return None
    target = doc_name.strip().lower()
    for p in settings.PDFS_DIR.rglob("*.pdf"):
        if p.name.lower() == target or p.stem.lower() == target:
            return p
    return None


def get_pdf_page_text(doc_name: str, page_1based: int) -> str:
    """Extract 1-indexed PDF page text from `raw_pdfs/` (cached)."""
    key = (doc_name, int(page_1based))
    if key in _PAGE_TEXT_CACHE:
        return _PAGE_TEXT_CACHE[key]
    pdf_path = _resolve_pdf_path(doc_name)
    if pdf_path is None or page_1based < 1:
        return ""
    try:
        with pymupdf.open(str(pdf_path)) as doc:
            if page_1based > len(doc):
                return ""
            txt = doc[page_1based - 1].get_text("text") or ""
    except Exception:
        txt = ""
    _PAGE_TEXT_CACHE[key] = txt
    return txt


def _extract_numbers(text: str) -> List[str]:
    """Extract significant numeric literals (percentages, decimals, integers) from text."""
    return re.findall(r"\b\d+(?:\.\d+)?%?", text or "")


def verify_faq_entry(entry: Dict[str, Any]) -> Dict[str, Any]:
    """Run deterministic checks on an FAQ entry and return updated checks + status.

    Never promotes an entry to `'verified'` (that is reserved for human/admin approval).
    """
    answer = (entry.get("answer") or "").strip()
    clauses = entry.get("source_clauses") or []
    quote = (entry.get("quote") or "").strip()

    page_texts: List[str] = []
    for c in clauses:
        doc_name = c.get("doc") or ""
        page_num = int(c.get("page") or 0)
        txt = get_pdf_page_text(doc_name, page_num)
        if txt:
            page_texts.append(txt)

    combined_page_norm = _normalize_ws(" ".join(page_texts))
    combined_page_tokens = set(_alnum_tokens(" ".join(page_texts)))

    # 1. quote_on_page: check explicit quote if provided, else >=70% of answer content tokens on page
    if quote:
        q_norm = _normalize_ws(quote)
        quote_ok = bool(combined_page_norm and q_norm in combined_page_norm)
        if not quote_ok and combined_page_tokens:
            q_toks = _alnum_tokens(quote)
            overlap = sum(1 for t in q_toks if t in combined_page_tokens) / max(len(q_toks), 1)
            quote_ok = overlap >= 0.85
    else:
        ans_toks = [t for t in _alnum_tokens(answer) if len(t) >= 3]
        overlap = (
            sum(1 for t in ans_toks if t in combined_page_tokens) / max(len(ans_toks), 1)
            if ans_toks
            else 0.0
        )
        quote_ok = bool(page_texts) and overlap >= 0.70

    # 2. numbers_on_page: every number/percentage in answer appears on the cited PDF page(s)
    ans_nums = _extract_numbers(answer)
    page_nums_raw = set(re.findall(r"\d+(?:\.\d+)?", " ".join(page_texts)))
    missing_nums = [
        n for n in ans_nums if n.rstrip("%") not in page_nums_raw
    ]
    numbers_ok = bool(page_texts) and len(missing_nums) == 0

    # 3. snippet_clean: non-empty answer (>= 30 chars), valid source_clauses, no trailing partial hyphen
    snippet_ok = (
        len(answer) >= 30
        and len(clauses) >= 1
        and not answer.endswith("-")
        and all(c.get("doc") and int(c.get("page") or 0) >= 1 for c in clauses)
    )

    all_pass = quote_ok and numbers_ok and snippet_ok
    checks = {
        "quote_on_page": quote_ok,
        "numbers_on_page": numbers_ok,
        "missing_numbers": missing_nums,
        "snippet_clean": snippet_ok,
    }
    updated = dict(entry)
    updated["checks"] = checks
    if updated.get("status") == "verified" and all_pass:
        pass  # preserve human-verified status when still valid
    elif updated.get("status") in {"rejected", "needs_review"}:
        pass
    else:
        updated["status"] = "machine_checked" if all_pass else "draft"
    return updated


def _is_faq_superseded(
    entry: Dict[str, Any], regulation: str, pruner: Any
) -> Tuple[bool, List[str]]:
    """Return (is_superseded, overriding_circular_ids) using Gate 2 pruner."""
    if pruner is None or not getattr(pruner, "graph", None):
        return False, []
    reg_upper = regulation.strip().upper()
    overriding_ids: List[str] = []

    for c in entry.get("source_clauses") or []:
        candidates = [
            c.get("clause_id") or "",
            c.get("section_id") or "",
            c.get("doc") or "",
        ]
        # Also match graph nodes belonging to this regulation & page/doc if clause_id wasn't stored
        doc_stem = Path(c.get("doc") or "").stem.upper()
        page_num = int(c.get("page") or 0)
        for nid, attrs in pruner.graph.nodes(data=True):
            if str(attrs.get("regulation", "")).upper() != reg_upper:
                continue
            nid_up = str(nid).upper()
            if doc_stem and doc_stem in nid_up and (not page_num or f"P{page_num}" in nid_up):
                candidates.append(nid)

        for cand in [x for x in candidates if x]:
            if pruner.is_superseded(cand):
                overrides = pruner.get_overriding_circulars(cand, regulation=reg_upper)
                if overrides:
                    overriding_ids.extend(o["id"] for o in overrides)
                else:
                    # Check if any incoming SUPERSEDES edge has an active circular for reg_upper
                    for src, _, data in pruner.graph.in_edges(cand, data=True):
                        if data.get("relation", "SUPERSEDES") == "SUPERSEDES":
                            s_attrs = pruner.graph.nodes.get(src, {})
                            if (
                                s_attrs.get("status") == "active"
                                and str(s_attrs.get("regulation", "")).upper() == reg_upper
                            ):
                                overriding_ids.append(src)

    return bool(overriding_ids), sorted(set(overriding_ids))


def _flag_needs_review(faq_id: str) -> None:
    """Persist status='needs_review' when a cited FAQ clause becomes superseded."""
    with _FAQ_LOCK:
        entries = load_faq_entries()
        changed = False
        for e in entries:
            if e.get("id") == faq_id and e.get("status") != "needs_review":
                e["status"] = "needs_review"
                changed = True
        if changed:
            save_faq_entries(entries)


def _get_reg_faq_index(reg_upper: str, pruner_version: int) -> Dict[str, Any]:
    """Build or fetch cached normalized embeddings for one regulation's active FAQs."""
    cfg_hash = _faq_config_hash()
    cache_key = (reg_upper, pruner_version, cfg_hash)
    if cache_key in _FAQ_INDEX_CACHE:
        return _FAQ_INDEX_CACHE[cache_key]

    entries = [
        e
        for e in load_faq_entries()
        if str(e.get("regulation", "")).upper() == reg_upper
        and e.get("status") in {"machine_checked", "verified"}
    ]
    texts: List[str] = []
    owner_idx: List[int] = []
    alias_lookup: Dict[str, int] = {}

    for idx, e in enumerate(entries):
        phrases = [e.get("question", "")] + list(e.get("alt_phrasings") or [])
        for ph in phrases:
            clean = " ".join((ph or "").strip().split())
            if not clean:
                continue
            texts.append(clean)
            owner_idx.append(idx)
            alias_lookup[clean.lower().rstrip("?.!")] = idx

    embeddings = None
    if texts:
        embedder = get_embedder()
        embeddings = embedder.encode(texts, normalize_embeddings=True)

    payload = {
        "entries": entries,
        "owner_idx": owner_idx,
        "alias_lookup": alias_lookup,
        "embeddings": embeddings,
    }
    _FAQ_INDEX_CACHE[cache_key] = payload
    return payload


def match_verified_faq(
    query: str,
    regulation: str,
    pruner: Any = None,
) -> Optional[Dict[str, Any]]:
    """Match a regulation-locked query to a machine_checked or verified FAQ entry.

    Returns a dict with `entry`, `score`, `badge`, and `match_type`, or `None` if no
    entry passes the threshold or if the matched entry's clause is superseded.
    """
    reg_upper = (regulation or "").strip().upper()
    norm_q = " ".join((query or "").strip().lower().split()).rstrip("?.!")
    if not reg_upper or not norm_q:
        return None

    pruner_ver = getattr(pruner, "version", 0)
    cfg_hash = _faq_config_hash()
    q_cache_key = (norm_q, reg_upper, pruner_ver, cfg_hash)
    if q_cache_key in _FAQ_QUERY_CACHE:
        cached = _FAQ_QUERY_CACHE[q_cache_key]
        if cached is not None:
            sup, _ = _is_faq_superseded(cached["entry"], reg_upper, pruner)
            if sup:
                _flag_needs_review(cached["entry"]["id"])
                return None
        return cached

    index = _get_reg_faq_index(reg_upper, pruner_ver)
    entries = index["entries"]
    if not entries:
        _FAQ_QUERY_CACHE[q_cache_key] = None
        return None

    best_idx: Optional[int] = None
    best_score = 0.0
    match_type = "embedding"

    # 1. Exact alias match
    if norm_q in index["alias_lookup"]:
        best_idx = index["alias_lookup"][norm_q]
        best_score = 1.0
        match_type = "alias"
    elif index["embeddings"] is not None:
        embedder = get_embedder()
        q_vec = embedder.encode([query], normalize_embeddings=True)[0]
        sims = np.dot(index["embeddings"], q_vec)
        pos = int(np.argmax(sims))
        best_score = float(sims[pos])
        if best_score >= settings.VERIFIED_FAQ_THRESHOLD:
            best_idx = index["owner_idx"][pos]
            match_type = "embedding"

    if best_idx is None:
        _FAQ_QUERY_CACHE[q_cache_key] = None
        return None

    entry = entries[best_idx]

    # Gate 2: never serve an FAQ whose cited clause is superseded
    sup, _ = _is_faq_superseded(entry, reg_upper, pruner)
    if sup:
        _flag_needs_review(entry["id"])
        _FAQ_QUERY_CACHE[q_cache_key] = None
        return None

    badge = (
        "Verified by Exam Branch"
        if entry.get("status") == "verified"
        else "Checked against the regulation"
    )
    result = {
        "entry": entry,
        "score": round(best_score, 4),
        "badge": badge,
        "match_type": match_type,
    }
    _FAQ_QUERY_CACHE[q_cache_key] = result
    return result
