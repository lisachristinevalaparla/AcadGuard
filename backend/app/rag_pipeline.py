"""Two-Gate RAG Pipeline: Gate 1 (Cohort Lock), Gate 2 (Supersession Pruning), and Mentor Mode."""

from collections import deque
import json
import re
import time
from typing import Any, Deque, Dict, Generator, List, Optional, Set, Tuple

import httpx
from sqlalchemy.orm import Session

from app.cohort_detector import (
    get_supported_regulations,
    is_regulation_sensitive,
    resolve_profile,
)
from app.config import settings
from app.database import ChatMessage, ChatSession, UserUpload
from app.graph_pruner import SupersessionGraphPruner, build_audit_log, graph_pruner
from app.ingest import get_chroma_collection, get_embedder
from app.router import classify_intent
from app.user_docs import answer_document_query
from app.schemas import (
    ChatQueryResponse,
    CitationItem,
    Gate1Audit,
    Gate2Audit,
    LatencyBreakdown,
    TwoGateAuditLog,
)

# Detect stray non-Latin scripts (CJK, Devanagari, Arabic, Cyrillic, Hangul, Kana)
NON_LATIN_RE = re.compile(
    r"[\u0400-\u04FF\u0600-\u06FF\u0900-\u097F\u3040-\u30FF\u4E00-\u9FFF\uAC00-\uD7AF]+"
)

PERF_HISTORY: Deque[Dict[str, Any]] = deque(maxlen=20)


class _TTLCache:
    """Lightweight in-memory TTL cache for embeddings and cohort-isolated retrieval."""

    def __init__(self, ttl_seconds: float, max_size: int = 128) -> None:
        self.ttl = ttl_seconds
        self.max_size = max_size
        self._store: Dict[Tuple[Any, ...], Tuple[float, Any]] = {}

    def get(self, key: Tuple[Any, ...]) -> Optional[Any]:
        entry = self._store.get(key)
        if entry is None:
            return None
        expires_at, val = entry
        if time.monotonic() > expires_at:
            self._store.pop(key, None)
            return None
        return val

    def set(self, key: Tuple[Any, ...], val: Any) -> None:
        if len(self._store) >= self.max_size:
            oldest_key = next(iter(self._store))
            self._store.pop(oldest_key, None)
        self._store[key] = (time.monotonic() + self.ttl, val)


_EMBED_CACHE = _TTLCache(ttl_seconds=settings.RETRIEVAL_CACHE_TTL_SECONDS)
_RETRIEVAL_CACHE = _TTLCache(ttl_seconds=settings.RETRIEVAL_CACHE_TTL_SECONDS)


def _strip_non_latin(text: str) -> str:
    """Remove stray non-Latin script tokens and collapse extra whitespace."""
    cleaned = NON_LATIN_RE.sub("", text)
    return re.sub(r" {2,}", " ", cleaned).strip()


def _is_assignment_like(query: str) -> bool:
    """Detect assignment/homework/lab-style coding prompts to default to hints."""
    q = (query or "").lower()
    return any(
        kw in q
        for kw in (
            "assignment", "homework", "lab", "exercise", "problem set",
            "solve this", "write a program", "write a code", "implement",
            "submission", "practical",
        )
    )


def _resolve_code_model() -> Tuple[str, str]:
    """Use CODE_MODEL with short keep_alive if pulled, else fall back to OLLAMA_MODEL."""
    try:
        with httpx.Client(
            timeout=httpx.Timeout(connect=2.0, read=2.0, write=2.0, pool=2.0),
            transport=httpx.HTTPTransport(retries=0),
        ) as client:
            resp = client.get(f"{settings.OLLAMA_HOST}/api/tags")
            if resp.status_code == 200:
                names = [m.get("name", "") for m in resp.json().get("models", [])]
                if any(settings.CODE_MODEL in n for n in names):
                    return settings.CODE_MODEL, settings.CODE_MODEL_KEEP_ALIVE
    except httpx.HTTPError:
        pass
    return settings.OLLAMA_MODEL, settings.OLLAMA_KEEP_ALIVE


def _infer_actions(query: str, answer: str, intent: str) -> List[Dict[str, Any]]:
    """Return suggested PDF/Image actions when the answer contains a plan or procedure."""
    q_low = (query or "").lower()
    a_low = (answer or "").lower()
    if "not found" in a_low or "unreachable" in a_low:
        return []

    is_plan_or_proc = (
        intent in {"placement", "document"}
        or any(
            kw in q_low
            for kw in (
                "roadmap", "plan", "timetable", "schedule", "condonation",
                "revaluation", "backlog", "apply", "steps", "how to", "summarize",
            )
        )
        or ("\n-" in answer or "\n1." in answer or "•" in answer)
    )
    if not is_plan_or_proc:
        return []

    if "condonation" in q_low:
        tpl, title = "condonation", "Medical Attendance Condonation Application"
        chart_type, img_title = "revaluation_flow", "Condonation Application Steps"
    elif "revaluation" in q_low:
        tpl, title = "revaluation", "Answer Script Revaluation Application"
        chart_type, img_title = "revaluation_flow", "How to Apply for Revaluation"
    elif "backlog" in q_low or "supplementary" in q_low:
        tpl, title = "backlog_registration", "Supplementary / Backlog Exam Registration"
        chart_type, img_title = "revaluation_flow", "Backlog Registration Steps"
    elif "timetable" in q_low or "schedule" in q_low:
        tpl, title = "study_timetable", "Personalized Study Timetable"
        chart_type, img_title = "study_timeline", "Study Timeline"
    elif intent == "document" or "summarize" in q_low:
        tpl, title = "summary", "Document Study Summary"
        chart_type, img_title = "study_timeline", "Key Takeaways Timeline"
    else:
        tpl, title = "placement_roadmap", "Placement & Preparation Roadmap"
        chart_type, img_title = "study_timeline", "Placement Preparation Timeline"

    return [
        {"type": "download_pdf", "label": "Download PDF", "template": tpl, "title": title},
        {
            "type": "make_timeline_image",
            "label": "Make timeline image",
            "chart_type": chart_type,
            "title": img_title,
        },
    ]


def _mentor_offline_message(reason: str) -> str:
    """Helpful error message when Ollama is unreachable in non-regulation modes."""
    return (
        f"Local AI model `{settings.OLLAMA_MODEL}` is currently unreachable ({reason}).\n\n"
        "**What to do next:**\n"
        "- Start the Ollama server: `ollama serve`\n"
        f"- Ensure the model is downloaded: `ollama pull {settings.OLLAMA_MODEL}`\n"
        "- Retry your question once Ollama is running."
    )


def _record_perf(
    mode: str, regulation: Optional[str], breakdown: LatencyBreakdown, total_ms: float
) -> None:
    """Store the last 20 latency breakdowns for GET /api/health/perf."""
    PERF_HISTORY.append(
        {
            "mode": mode,
            "regulation": regulation,
            "total_ms": total_ms,
            "breakdown_ms": breakdown.model_dump(),
            "timestamp": time.time(),
        }
    )


class TwoGateRAG:
    """Implements Gate 1 metadata lock, Gate 2 supersession pruning, and Ollama synthesis."""

    def __init__(self, pruner: Optional[SupersessionGraphPruner] = None) -> None:
        self.pruner = pruner or graph_pruner

    def _get_recent_history(
        self, db: Optional[Session], session_id: Optional[int], limit: int = 4
    ) -> List[Dict[str, str]]:
        """Load recent turns from ChatMessage for multi-turn conversational context."""
        if db is None or session_id is None:
            return []
        rows = (
            db.query(ChatMessage)
            .filter(ChatMessage.session_id == session_id)
            .order_by(ChatMessage.id.desc())
            .limit(limit)
            .all()
        )
        return [
            {"role": r.role, "content": r.content}
            for r in reversed(rows)
            if r.role in {"user", "assistant"} and r.content
        ]

    @staticmethod
    def _ollama_options(num_predict: int, temperature: float) -> Dict[str, Any]:
        return {
            "temperature": temperature,
            "num_ctx": settings.OLLAMA_NUM_CTX,
            "num_predict": num_predict,
            "num_thread": settings.OLLAMA_NUM_THREAD,
        }

    @staticmethod
    def _no_retry_client(timeout: httpx.Timeout) -> httpx.Client:
        return httpx.Client(
            timeout=timeout,
            transport=httpx.HTTPTransport(retries=0),
        )

    def _embed_and_retrieve(
        self, query: str, reg_upper: str
    ) -> Tuple[List[Dict[str, Any]], float, float]:
        """Embed query and retrieve top-k chunks for reg_upper with cohort-safe caching."""
        norm_q = " ".join(query.lower().split())
        t_emb0 = time.perf_counter()
        query_embedding = _EMBED_CACHE.get((norm_q,))
        if query_embedding is None:
            embedder = get_embedder()
            query_embedding = embedder.encode(
                [query], normalize_embeddings=True
            ).tolist()
            _EMBED_CACHE.set((norm_q,), query_embedding)
        embed_ms = round((time.perf_counter() - t_emb0) * 1000, 2)

        t_chr0 = time.perf_counter()
        cache_key = (norm_q, reg_upper, self.pruner.version)
        candidates = _RETRIEVAL_CACHE.get(cache_key)
        if candidates is None:
            collection = get_chroma_collection()
            raw_results = collection.query(
                query_embeddings=query_embedding,
                n_results=settings.TOP_K_RETRIEVAL,
                where={"regulation": {"$eq": reg_upper}},
            )
            docs = (raw_results.get("documents") or [[]])[0]
            metas = (raw_results.get("metadatas") or [[]])[0]
            distances = (raw_results.get("distances") or [[]])[0]
            ids = (raw_results.get("ids") or [[]])[0]
            candidates = [
                {
                    "id": cid,
                    "text": doc_text,
                    "metadata": meta,
                    "score": max(0.0, round(1.0 - float(dist), 4)),
                }
                for cid, doc_text, meta, dist in zip(ids, docs, metas, distances)
            ]
            _RETRIEVAL_CACHE.set(cache_key, candidates)
        chroma_ms = round((time.perf_counter() - t_chr0) * 1000, 2)
        return candidates, embed_ms, chroma_ms

    @staticmethod
    def _build_context_and_citations(
        final_chunks: List[Dict[str, Any]], reg_upper: str
    ) -> Tuple[List[str], List[CitationItem]]:
        """Deduplicate by section_id and truncate chunks to CHUNK_CHAR_BUDGET."""
        seen_sections: Set[str] = set()
        context_blocks: List[str] = []
        citations: List[CitationItem] = []

        for item in final_chunks:
            meta = item["metadata"]
            section_id = meta.get("section_id") or meta.get("clause_id") or "UNKNOWN"
            if section_id in seen_sections:
                continue
            seen_sections.add(section_id)

            doc_id = meta.get("doc_id", "")
            title = meta.get("title", "")
            raw_text = " ".join(item["text"].split())
            budgeted = (
                raw_text[: settings.CHUNK_CHAR_BUDGET] + "..."
                if len(raw_text) > settings.CHUNK_CHAR_BUDGET
                else raw_text
            )
            context_blocks.append(f"[{section_id}] ({title}): {budgeted}")
            citations.append(
                CitationItem(
                    doc=doc_id,
                    section=section_id,
                    page=int(meta.get("page", 1)),
                    snippet=raw_text[:260] + ("..." if len(raw_text) > 260 else ""),
                    title=title,
                    regulation=meta.get("regulation", reg_upper),
                    doc_type=meta.get("doc_type", "regulation"),
                    score=float(item.get("score", 0.0)),
                )
            )
            if len(context_blocks) >= settings.TOP_K_RETRIEVAL:
                break

        return context_blocks, citations

    @staticmethod
    def _regulation_prompts(
        query: str, reg_upper: str, context_blocks: List[str], detail_level: str
    ) -> Tuple[List[Dict[str, str]], int]:
        word_limit = 350 if detail_level == "detailed" else 150
        num_predict = 260 if detail_level == "detailed" else 140
        sys_prompt = (
            "You are AcadGuard AI, a helpful university academic regulation advisor. "
            "Use clear, simple English ONLY (no other languages or non-Latin scripts). "
            f"Answer ONLY from the provided {reg_upper} context and cite every claim "
            "with exact [source_id] tags like [CIRC_2025_04]. "
            "Shape: 1) one-line direct answer, 2) short bullet points for conditions "
            "and numbers, 3) a 'What to do next:' line when useful. "
            f"Keep the answer under {word_limit} words. "
            'If the answer is absent from the context, respond with "not found".'
        )
        usr_prompt = (
            f"Regulation: {reg_upper}\n"
            f"Verified Context:\n{chr(10).join(context_blocks)}\n\n"
            f"Question: {query}"
        )
        return [
            {"role": "system", "content": sys_prompt},
            {"role": "user", "content": usr_prompt},
        ], num_predict

    @staticmethod
    def _mentor_prompts(
        query: str,
        effective_reg: Optional[str],
        history: List[Dict[str, str]],
        detail_level: str,
        intent: str = "general",
    ) -> Tuple[List[Dict[str, str]], int]:
        word_limit = 350 if detail_level == "detailed" else 150
        num_predict = 260 if detail_level == "detailed" else 150
        cohort_hint = (
            f"The student is in the {effective_reg} cohort."
            if effective_reg
            else ""
        )
        focus_map = {
            "code": "Help with coding, debugging, algorithms, and clean code examples in fenced blocks.",
            "placement": "Help with campus placements, DSA roadmaps, resumes, projects, and interviews.",
            "document": "Help summarize, explain, or extract key study points from the student's document.",
            "general": "Help with placements, DSA roadmaps, coding, study tips, and friendly conversation.",
        }
        focus = focus_map.get(intent, focus_map["general"])
        sys_prompt = (
            "You are AcadGuard AI, a warm, encouraging engineering mentor. "
            "Use clear, simple English ONLY (no other languages or non-Latin scripts). "
            f"{cohort_hint} {focus} "
            "Shape: 1) one-line direct answer, 2) short Markdown bullets for steps/numbers, "
            f"3) a 'What to do next:' line. Keep under {word_limit} words. "
            "Never invent official college exam or attendance rules."
        )
        messages = [{"role": "system", "content": sys_prompt}]
        messages.extend(history)
        messages.append({"role": "user", "content": query})
        return messages, num_predict

    @staticmethod
    def _code_prompts(
        query: str,
        history: List[Dict[str, str]],
        detail_level: str,
        code_solution_mode: str = "auto",
    ) -> Tuple[List[Dict[str, str]], int, str]:
        """Build static code-assistant prompt (never executes user code on server)."""
        resolved_mode = (
            ("hint" if _is_assignment_like(query) else "full")
            if code_solution_mode == "auto"
            else code_solution_mode
        )
        num_predict = 300 if detail_level == "detailed" else 180
        if resolved_mode == "hint":
            mode_rule = (
                "HINT-ONLY MODE: Do NOT give the complete copy-pasteable solution. "
                "Give step-by-step hints, key intuition, edge cases, and time/space "
                "complexity guidance so the student can write the code themselves."
            )
        else:
            mode_rule = (
                "FULL-SOLUTION MODE: Write, debug, explain, or convert the code clearly. "
                "Include: 1) fenced code block(s) with language tag, 2) short explanation "
                "with Time & Space complexity, 3) a Sample Input and Sample Output."
            )

        sys_prompt = (
            "You are AcadGuard AI Code Assistant. Use clear, simple English ONLY. "
            "Help students write, explain, debug, convert code, and analyze complexity. "
            f"{mode_rule} Never claim to have executed the code."
        )
        messages = [{"role": "system", "content": sys_prompt}]
        messages.extend(history)
        messages.append({"role": "user", "content": query})
        return messages, num_predict, resolved_mode

    def _stream_ollama_chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float,
        num_predict: int,
        fallback_text: str,
        fallback_backend: str,
        model_name: Optional[str] = None,
        keep_alive: Optional[str] = None,
    ) -> Generator[Dict[str, Any], None, None]:
        """Stream tokens from Ollama with 5s connect, 45s first-token, 90s total timeouts."""
        target_model = model_name or settings.OLLAMA_MODEL
        target_keep_alive = keep_alive or settings.OLLAMA_KEEP_ALIVE
        timeout = httpx.Timeout(
            connect=settings.OLLAMA_CONNECT_TIMEOUT,
            read=settings.OLLAMA_FIRST_TOKEN_TIMEOUT,
            write=10.0,
            pool=5.0,
        )
        t_llm0 = time.perf_counter()
        first_token_ms: Optional[float] = None
        chunks: List[str] = []

        try:
            with self._no_retry_client(timeout) as client:
                with client.stream(
                    "POST",
                    f"{settings.OLLAMA_HOST}/api/chat",
                    json={
                        "model": target_model,
                        "messages": messages,
                        "stream": True,
                        "keep_alive": target_keep_alive,
                        "options": self._ollama_options(num_predict, temperature),
                    },
                ) as resp:
                    resp.raise_for_status()
                    for line in resp.iter_lines():
                        if (time.perf_counter() - t_llm0) > settings.OLLAMA_TOTAL_TIMEOUT:
                            raise httpx.ReadTimeout(
                                f"Exceeded total {settings.OLLAMA_TOTAL_TIMEOUT}s limit."
                            )
                        if not line:
                            continue
                        data = json.loads(line)
                        tok = data.get("message", {}).get("content", "")
                        if tok:
                            if first_token_ms is None:
                                first_token_ms = round(
                                    (time.perf_counter() - t_llm0) * 1000, 2
                                )
                            clean_tok = NON_LATIN_RE.sub("", tok)
                            if clean_tok:
                                chunks.append(clean_tok)
                                yield {"type": "token", "content": clean_tok}
                        if data.get("done"):
                            break

            if chunks:
                llm_total_ms = round((time.perf_counter() - t_llm0) * 1000, 2)
                yield {
                    "type": "_meta",
                    "answer": "".join(chunks).strip(),
                    "llm_backend": f"ollama:{target_model}",
                    "ollama_error": None,
                    "llm_first_token": first_token_ms or llm_total_ms,
                    "llm_total": llm_total_ms,
                }
                return
            err_msg = f"Ollama ({settings.OLLAMA_MODEL}) returned an empty stream."
        except httpx.ConnectError as exc:
            err_msg = f"Cannot connect to Ollama at {settings.OLLAMA_HOST} ({exc})"
        except httpx.TimeoutException as exc:
            err_msg = f"Ollama timed out ({exc})"
        except (httpx.HTTPError, ValueError, json.JSONDecodeError) as exc:
            err_msg = f"Ollama error: {exc}"

        llm_total_ms = round((time.perf_counter() - t_llm0) * 1000, 2)
        text_to_send = (
            fallback_text
            if fallback_backend == "extractive-fallback"
            else _mentor_offline_message(err_msg)
        )
        words = text_to_send.split(" ")
        for idx, word in enumerate(words):
            tok = word + (" " if idx < len(words) - 1 else "")
            yield {"type": "token", "content": tok}
        yield {
            "type": "_meta",
            "answer": text_to_send,
            "llm_backend": fallback_backend,
            "ollama_error": err_msg,
            "llm_first_token": llm_total_ms,
            "llm_total": llm_total_ms,
        }

    def _call_ollama_sync(
        self,
        messages: List[Dict[str, str]],
        temperature: float,
        num_predict: int,
        model_name: Optional[str] = None,
        keep_alive: Optional[str] = None,
    ) -> Tuple[Optional[str], Optional[str], float, float]:
        """Single-attempt streaming read for sync query() with English-only re-ask."""
        target_model = model_name or settings.OLLAMA_MODEL
        target_keep_alive = keep_alive or settings.OLLAMA_KEEP_ALIVE
        timeout = httpx.Timeout(
            connect=settings.OLLAMA_CONNECT_TIMEOUT,
            read=settings.OLLAMA_FIRST_TOKEN_TIMEOUT,
            write=10.0,
            pool=5.0,
        )
        t_llm0 = time.perf_counter()
        first_token_ms: Optional[float] = None
        chunks: List[str] = []

        try:
            with self._no_retry_client(timeout) as client:
                with client.stream(
                    "POST",
                    f"{settings.OLLAMA_HOST}/api/chat",
                    json={
                        "model": target_model,
                        "messages": messages,
                        "stream": True,
                        "keep_alive": target_keep_alive,
                        "options": self._ollama_options(num_predict, temperature),
                    },
                ) as resp:
                    resp.raise_for_status()
                    for line in resp.iter_lines():
                        if (time.perf_counter() - t_llm0) > settings.OLLAMA_TOTAL_TIMEOUT:
                            raise httpx.ReadTimeout(
                                f"Exceeded total {settings.OLLAMA_TOTAL_TIMEOUT}s limit."
                            )
                        if not line:
                            continue
                        data = json.loads(line)
                        tok = data.get("message", {}).get("content", "")
                        if tok:
                            if first_token_ms is None:
                                first_token_ms = round(
                                    (time.perf_counter() - t_llm0) * 1000, 2
                                )
                            chunks.append(tok)
                        if data.get("done"):
                            break
        except (httpx.HTTPError, ValueError, json.JSONDecodeError) as exc:
            total_ms = round((time.perf_counter() - t_llm0) * 1000, 2)
            return None, str(exc), total_ms, total_ms

        raw_answer = "".join(chunks).strip()
        if not raw_answer:
            total_ms = round((time.perf_counter() - t_llm0) * 1000, 2)
            return None, "Empty Ollama response", total_ms, total_ms

        # Re-ask once if stray non-Latin characters appear, else strip
        if NON_LATIN_RE.search(raw_answer):
            stricter_msgs = list(messages) + [
                {"role": "assistant", "content": raw_answer},
                {
                    "role": "user",
                    "content": "Rewrite your answer using ONLY simple English (ASCII/Latin script). Remove any non-English words or characters.",
                },
            ]
            try:
                with self._no_retry_client(timeout) as client:
                    retry_resp = client.post(
                        f"{settings.OLLAMA_HOST}/api/chat",
                        json={
                            "model": settings.OLLAMA_MODEL,
                            "messages": stricter_msgs,
                            "stream": False,
                            "keep_alive": settings.OLLAMA_KEEP_ALIVE,
                            "options": self._ollama_options(num_predict, temperature),
                        },
                    )
                    retry_resp.raise_for_status()
                    retried = retry_resp.json().get("message", {}).get("content", "").strip()
                    if retried:
                        raw_answer = retried
            except (httpx.HTTPError, ValueError):
                pass
            raw_answer = _strip_non_latin(raw_answer)

        total_ms = round((time.perf_counter() - t_llm0) * 1000, 2)
        return raw_answer, None, (first_token_ms or total_ms), total_ms

    def _call_ollama(
        self, query: str, regulation: str, context_blocks: List[str]
    ) -> Tuple[str, str, Optional[str]]:
        """Backward-compatible wrapper used by tests and evaluate.py."""
        messages, num_predict = self._regulation_prompts(
            query, regulation, context_blocks, "short"
        )
        ans, err, _, _ = self._call_ollama_sync(
            messages, settings.OLLAMA_TEMPERATURE, num_predict
        )
        if ans:
            return ans, f"ollama:{settings.OLLAMA_MODEL}", None
        fallback = (
            f"Verified {regulation} active regulation context:\n\n"
            + "\n\n".join(context_blocks[:2])
        )
        return fallback, "extractive-fallback", err

    def _call_mentor_ollama(
        self,
        query: str,
        regulation: Optional[str],
        history: List[Dict[str, str]],
    ) -> Tuple[str, str, Optional[str]]:
        """Backward-compatible mentor wrapper used by tests."""
        messages, num_predict = self._mentor_prompts(
            query, regulation, history, "short"
        )
        ans, err, _, _ = self._call_ollama_sync(messages, 0.5, num_predict)
        if ans:
            return ans, f"ollama:{settings.OLLAMA_MODEL}", None
        return _mentor_offline_message(err or "offline"), "ollama-offline", err

    @staticmethod
    def _persist_turn(
        db: Optional[Session],
        user_id: Optional[int],
        session_id: Optional[int],
        regulation: Optional[str],
        query: str,
        response: ChatQueryResponse,
    ) -> None:
        """Persist user + assistant messages with JSON citations and audit log."""
        if db is None or user_id is None:
            return
        chat_session = (
            db.query(ChatSession).filter(ChatSession.id == session_id).first()
            if session_id is not None
            else None
        )
        if chat_session is None:
            chat_session = ChatSession(
                user_id=user_id,
                title=query[:80],
                regulation=regulation,
            )
            db.add(chat_session)
            db.flush()

        db.add(ChatMessage(session_id=chat_session.id, role="user", content=query))
        db.add(
            ChatMessage(
                session_id=chat_session.id,
                role="assistant",
                content=response.answer,
                citations_json=json.dumps([c.model_dump() for c in response.citations]),
                audit_log_json=json.dumps(response.audit_log.model_dump()),
            )
        )
        db.commit()

    def query(
        self,
        query: str,
        regulation: Optional[str] = None,
        user: Any = None,
        user_identifier: str = "anonymous",
        user_id: Optional[int] = None,
        session_id: Optional[int] = None,
        db: Optional[Session] = None,
        detail_level: str = "short",
        mode: str = "auto",
        code_solution_mode: str = "auto",
    ) -> ChatQueryResponse:
        """Execute Intent Router, Gate 1, Gate 2, and grounded generation."""
        start_time = time.perf_counter()
        profile_target = regulation if (regulation and regulation.strip()) else user
        resolved = resolve_profile(profile_target, query)
        effective_reg = resolved["regulation"]

        has_attachment = bool(
            db is not None
            and user_id is not None
            and session_id is not None
            and db.query(UserUpload)
            .filter(
                UserUpload.user_id == user_id,
                UserUpload.session_id == session_id,
            )
            .count()
            > 0
        )
        route = classify_intent(
            query, has_attachment=(mode == "document" or has_attachment)
        )
        split_reg = route["split_parts"]["regulation_part"]
        split_gen = route["split_parts"]["general_part"]

        # SAFETY RULE: rules/exam questions ALWAYS go through TwoGateRAG
        is_reg_mode = mode == "regulation" or route["intent"] == "regulation"
        effective_intent = (
            route["intent"]
            if mode == "auto"
            else ("regulation" if is_reg_mode else mode)
        )

        if not is_reg_mode:
            if effective_intent == "document" and user_id is not None and session_id is not None and db is not None:
                t_doc0 = time.perf_counter()
                doc_ans, doc_cites, doc_backend, doc_err = answer_document_query(
                    query=query,
                    user_id=user_id,
                    session_id=session_id,
                    detail_level=detail_level,
                    db=db,
                )
                doc_ms = round((time.perf_counter() - t_doc0) * 1000, 2)
                total_ms = round((time.perf_counter() - start_time) * 1000, 2)
                bd = LatencyBreakdown(llm_first_token=doc_ms, llm_total=doc_ms)
                _record_perf("document", None, bd, total_ms)
                response = ChatQueryResponse(
                    answer=doc_ans,
                    clarification_required=False,
                    available_regulations=resolved["available_regulations"],
                    citations=doc_cites,
                    audit_log=TwoGateAuditLog(
                        gate1=Gate1Audit(
                            status="GENERAL_MENTOR",
                            regulation=effective_reg,
                            filter=None,
                            chunks_retrieved=len(doc_cites),
                        ),
                        gate2=Gate2Audit(
                            status="SKIPPED",
                            blocked_clauses=[],
                            injected_circulars=[],
                            reason=["Private session document mode (user_docs collection)."],
                        ),
                        llm_backend=doc_backend,
                        ollama_error=doc_err,
                        latency_ms=total_ms,
                        latency_breakdown_ms=bd,
                    ),
                )
                self._persist_turn(db, user_id, session_id, effective_reg, query, response)
                return response
            t_pb0 = time.perf_counter()
            history = self._get_recent_history(db, session_id)
            target_model = settings.OLLAMA_MODEL
            target_ka = settings.OLLAMA_KEEP_ALIVE
            if effective_intent == "code":
                target_model, target_ka = _resolve_code_model()
                messages, num_predict, resolved_code_mode = self._code_prompts(
                    query, history, detail_level, code_solution_mode
                )
                reason_note = f"Code assistant ({resolved_code_mode} mode, model {target_model})."
            else:
                messages, num_predict = self._mentor_prompts(
                    query, effective_reg, history, detail_level, intent=effective_intent
                )
                reason_note = f"Intent '{effective_intent}' (not college regulations)."
            prompt_ms = round((time.perf_counter() - t_pb0) * 1000, 2)
            t_llm0 = time.perf_counter()
            ans, err, _, _ = self._call_ollama_sync(
                messages,
                0.2 if effective_intent == "code" else 0.5,
                num_predict,
                model_name=target_model,
                keep_alive=target_ka,
            )
            if ans:
                answer, llm_backend, ollama_error = (
                    ans,
                    f"ollama:{target_model}",
                    None,
                )
            else:
                answer, llm_backend, ollama_error = (
                    _mentor_offline_message(err or "offline"),
                    "ollama-offline",
                    err,
                )
            llm_ms = round((time.perf_counter() - t_llm0) * 1000, 2)
            total_ms = round((time.perf_counter() - start_time) * 1000, 2)
            bd = LatencyBreakdown(
                prompt_build=prompt_ms, llm_first_token=llm_ms, llm_total=llm_ms
            )
            _record_perf(effective_intent, effective_reg, bd, total_ms)
            response = ChatQueryResponse(
                answer=answer,
                clarification_required=False,
                available_regulations=resolved["available_regulations"],
                citations=[],
                actions=_infer_actions(query, answer, effective_intent),
                audit_log=TwoGateAuditLog(
                    gate1=Gate1Audit(
                        status="GENERAL_MENTOR",
                        regulation=effective_reg,
                        filter=None,
                        chunks_retrieved=0,
                    ),
                    gate2=Gate2Audit(
                        status="SKIPPED",
                        blocked_clauses=[],
                        injected_circulars=[],
                        reason=[reason_note],
                    ),
                    llm_backend=llm_backend,
                    ollama_error=ollama_error,
                    latency_ms=total_ms,
                    latency_breakdown_ms=bd,
                ),
            )
            self._persist_turn(db, user_id, session_id, effective_reg, query, response)
            return response

        # Mixed message: split regulation part via TwoGateRAG, general part separately
        if split_reg and split_gen and mode != "regulation":
            reg_resp = self.query(
                query=split_reg,
                regulation=regulation,
                user=user,
                user_identifier=user_identifier,
                user_id=None,
                session_id=None,
                db=None,
                detail_level=detail_level,
                mode="regulation",
            )
            gen_intent = route.get("secondary_intent") or "general"
            gen_msgs, gen_pred = self._mentor_prompts(
                split_gen, effective_reg, [], detail_level, intent=gen_intent
            )
            gen_ans, gen_err, _, _ = self._call_ollama_sync(gen_msgs, 0.5, gen_pred)
            gen_text = gen_ans or _mentor_offline_message(gen_err or "offline")
            combined = (
                f"**College Regulation Answer:**\n{reg_resp.answer}\n\n"
                f"---\n\n**General Guidance ({gen_intent}):**\n{gen_text}"
            )
            reg_resp.answer = combined
            self._persist_turn(db, user_id, session_id, effective_reg, query, reg_resp)
            return reg_resp

        if resolved["needs_clarification"] or not effective_reg:
            total_ms = round((time.perf_counter() - start_time) * 1000, 2)
            bd = LatencyBreakdown()
            _record_perf("clarification", None, bd, total_ms)
            response = ChatQueryResponse(
                answer=(
                    "Academic rules differ across cohorts (e.g., R20, R23, R26). "
                    "Please confirm your academic regulation before I retrieve your rules."
                ),
                clarification_required=True,
                available_regulations=resolved["available_regulations"],
                citations=[],
                audit_log=TwoGateAuditLog(
                    gate1=Gate1Audit(
                        status="CLARIFICATION_REQUIRED",
                        regulation=None,
                        filter=None,
                        chunks_retrieved=0,
                    ),
                    gate2=Gate2Audit(
                        status="SKIPPED",
                        blocked_clauses=[],
                        injected_circulars=[],
                        reason=[resolved["reason"]],
                    ),
                    llm_backend="none",
                    latency_ms=total_ms,
                    latency_breakdown_ms=bd,
                ),
            )
            self._persist_turn(db, user_id, session_id, None, query, response)
            return response

        reg_upper = effective_reg.strip().upper()
        where_filter = {"regulation": {"$eq": reg_upper}}
        candidates, embed_ms, chroma_ms = self._embed_and_retrieve(query, reg_upper)

        t_g2 = time.perf_counter()
        kept_chunks, pruned_records, injected_circulars = self.pruner.prune_chunks(
            chunks=candidates, regulation=reg_upper, collection=get_chroma_collection()
        )
        gate2_ms = round((time.perf_counter() - t_g2) * 1000, 2)
        gate2_payload = build_audit_log(pruned_records, injected_circulars)
        final_chunks = injected_circulars + kept_chunks

        if not final_chunks:
            total_ms = round((time.perf_counter() - start_time) * 1000, 2)
            bd = LatencyBreakdown(
                embed_query=embed_ms, chroma_search=chroma_ms, gate2_prune=gate2_ms
            )
            _record_perf("regulation", reg_upper, bd, total_ms)
            response = ChatQueryResponse(
                answer=(
                    f"not found in {reg_upper} regulations or active circulars. "
                    "Please contact the Exam Branch for official clarification."
                ),
                clarification_required=False,
                available_regulations=get_supported_regulations(),
                citations=[],
                audit_log=TwoGateAuditLog(
                    gate1=Gate1Audit(
                        status="LOCKED",
                        regulation=reg_upper,
                        filter=where_filter,
                        chunks_retrieved=len(candidates),
                    ),
                    gate2=Gate2Audit(**gate2_payload),
                    llm_backend="none",
                    latency_ms=total_ms,
                    latency_breakdown_ms=bd,
                ),
            )
            self._persist_turn(db, user_id, session_id, reg_upper, query, response)
            return response

        t_pb0 = time.perf_counter()
        context_blocks, citations = self._build_context_and_citations(
            final_chunks, reg_upper
        )
        prompt_ms = round((time.perf_counter() - t_pb0) * 1000, 2)

        t_llm0 = time.perf_counter()
        answer, llm_backend, ollama_error = self._call_ollama(
            query=query, regulation=reg_upper, context_blocks=context_blocks
        )
        llm_ms = round((time.perf_counter() - t_llm0) * 1000, 2)
        total_ms = round((time.perf_counter() - start_time) * 1000, 2)
        bd = LatencyBreakdown(
            embed_query=embed_ms,
            chroma_search=chroma_ms,
            gate2_prune=gate2_ms,
            prompt_build=prompt_ms,
            llm_first_token=llm_ms,
            llm_total=llm_ms,
        )
        _record_perf("regulation", reg_upper, bd, total_ms)

        response = ChatQueryResponse(
            answer=answer,
            clarification_required=False,
            available_regulations=get_supported_regulations(),
            citations=citations,
            actions=_infer_actions(query, answer, "regulation"),
            audit_log=TwoGateAuditLog(
                gate1=Gate1Audit(
                    status="LOCKED",
                    regulation=reg_upper,
                    filter=where_filter,
                    chunks_retrieved=len(candidates),
                ),
                gate2=Gate2Audit(**gate2_payload),
                llm_backend=llm_backend,
                ollama_error=ollama_error,
                latency_ms=total_ms,
                latency_breakdown_ms=bd,
            ),
        )
        self._persist_turn(db, user_id, session_id, reg_upper, query, response)
        return response

    def stream_query(
        self,
        query: str,
        regulation: Optional[str] = None,
        user: Any = None,
        user_identifier: str = "anonymous",
        user_id: Optional[int] = None,
        session_id: Optional[int] = None,
        db: Optional[Session] = None,
        detail_level: str = "short",
        mode: str = "auto",
        code_solution_mode: str = "auto",
    ) -> Generator[Dict[str, Any], None, None]:
        """Execute Intent Router, Gate 1 & Gate 2 and yield SSE events."""
        start_time = time.perf_counter()
        yield {"type": "status", "message": "Checking your regulation..."}

        profile_target = regulation if (regulation and regulation.strip()) else user
        resolved = resolve_profile(profile_target, query)
        effective_reg = resolved["regulation"]

        has_attachment = bool(
            db is not None
            and user_id is not None
            and session_id is not None
            and db.query(UserUpload)
            .filter(
                UserUpload.user_id == user_id,
                UserUpload.session_id == session_id,
            )
            .count()
            > 0
        )
        route = classify_intent(
            query, has_attachment=(mode == "document" or has_attachment)
        )
        split_reg = route["split_parts"]["regulation_part"]
        split_gen = route["split_parts"]["general_part"]
        is_reg_mode = mode == "regulation" or route["intent"] == "regulation"
        effective_intent = (
            route["intent"]
            if mode == "auto"
            else ("regulation" if is_reg_mode else mode)
        )

        if not is_reg_mode:
            if effective_intent == "document" and user_id is not None and session_id is not None and db is not None:
                yield {"type": "status", "message": "Reading your uploaded document..."}
                t_doc0 = time.perf_counter()
                doc_ans, doc_cites, doc_backend, doc_err = answer_document_query(
                    query=query,
                    user_id=user_id,
                    session_id=session_id,
                    detail_level=detail_level,
                    db=db,
                )
                doc_ms = round((time.perf_counter() - t_doc0) * 1000, 2)
                total_ms = round((time.perf_counter() - start_time) * 1000, 2)
                bd = LatencyBreakdown(llm_first_token=doc_ms, llm_total=doc_ms)
                _record_perf("document", None, bd, total_ms)
                words = doc_ans.split(" ")
                for idx, w in enumerate(words):
                    yield {"type": "token", "content": w + (" " if idx < len(words) - 1 else "")}
                response = ChatQueryResponse(
                    answer=doc_ans,
                    clarification_required=False,
                    available_regulations=resolved["available_regulations"],
                    citations=doc_cites,
                    audit_log=TwoGateAuditLog(
                        gate1=Gate1Audit(
                            status="GENERAL_MENTOR",
                            regulation=effective_reg,
                            filter=None,
                            chunks_retrieved=len(doc_cites),
                        ),
                        gate2=Gate2Audit(
                            status="SKIPPED",
                            blocked_clauses=[],
                            injected_circulars=[],
                            reason=["Private session document mode (user_docs collection)."],
                        ),
                        llm_backend=doc_backend,
                        ollama_error=doc_err,
                        latency_ms=total_ms,
                        latency_breakdown_ms=bd,
                    ),
                )
                self._persist_turn(db, user_id, session_id, effective_reg, query, response)
                yield {
                    "type": "done",
                    "clarification_required": False,
                    "available_regulations": response.available_regulations,
                    "citations": [c.model_dump() for c in doc_cites],
                    "audit_log": response.audit_log.model_dump(),
                }
                return
            yield {"type": "status", "message": "Writing answer..."}
            t_pb0 = time.perf_counter()
            history = self._get_recent_history(db, session_id)
            target_model = settings.OLLAMA_MODEL
            target_ka = settings.OLLAMA_KEEP_ALIVE
            if effective_intent == "code":
                target_model, target_ka = _resolve_code_model()
                messages, num_predict, resolved_code_mode = self._code_prompts(
                    query, history, detail_level, code_solution_mode
                )
                reason_note = (
                    f"Code assistant ({resolved_code_mode} mode; static guidance, "
                    "no server code execution)."
                )
            else:
                messages, num_predict = self._mentor_prompts(
                    query, effective_reg, history, detail_level, intent=effective_intent
                )
                reason_note = f"Intent '{effective_intent}' (not college regulations)."
            prompt_ms = round((time.perf_counter() - t_pb0) * 1000, 2)

            meta_info: Dict[str, Any] = {}
            for evt in self._stream_ollama_chat(
                messages=messages,
                temperature=0.2 if effective_intent == "code" else 0.5,
                num_predict=num_predict,
                fallback_text="",
                fallback_backend="ollama-offline",
                model_name=target_model,
                keep_alive=target_ka,
            ):
                if evt["type"] == "_meta":
                    meta_info = evt
                else:
                    yield evt

            total_ms = round((time.perf_counter() - start_time) * 1000, 2)
            bd = LatencyBreakdown(
                prompt_build=prompt_ms,
                llm_first_token=meta_info.get("llm_first_token", 0.0),
                llm_total=meta_info.get("llm_total", 0.0),
            )
            _record_perf(effective_intent, effective_reg, bd, total_ms)
            actions = _infer_actions(query, meta_info.get("answer", ""), effective_intent)
            response = ChatQueryResponse(
                answer=meta_info.get("answer", ""),
                clarification_required=False,
                available_regulations=resolved["available_regulations"],
                citations=[],
                actions=actions,
                audit_log=TwoGateAuditLog(
                    gate1=Gate1Audit(
                        status="GENERAL_MENTOR",
                        regulation=effective_reg,
                        filter=None,
                        chunks_retrieved=0,
                    ),
                    gate2=Gate2Audit(
                        status="SKIPPED",
                        blocked_clauses=[],
                        injected_circulars=[],
                        reason=[reason_note],
                    ),
                    llm_backend=meta_info.get("llm_backend", "none"),
                    ollama_error=meta_info.get("ollama_error"),
                    latency_ms=total_ms,
                    latency_breakdown_ms=bd,
                ),
            )
            self._persist_turn(db, user_id, session_id, effective_reg, query, response)
            yield {
                "type": "done",
                "clarification_required": False,
                "available_regulations": response.available_regulations,
                "citations": [],
                "actions": actions,
                "audit_log": response.audit_log.model_dump(),
            }
            return

        # Mixed message: stream regulation part via TwoGateRAG, then general part
        if split_reg and split_gen and mode != "regulation":
            reg_done: Dict[str, Any] = {}
            reg_tokens: List[str] = []
            for evt in self.stream_query(
                query=split_reg,
                regulation=regulation,
                user=user,
                user_identifier=user_identifier,
                user_id=None,
                session_id=None,
                db=None,
                detail_level=detail_level,
                mode="regulation",
            ):
                if evt["type"] == "done":
                    reg_done = evt
                elif evt["type"] == "token":
                    reg_tokens.append(evt["content"])
                    yield evt
                else:
                    yield evt

            gen_intent = route.get("secondary_intent") or "general"
            sep = f"\n\n---\n\n**General Guidance ({gen_intent}):**\n"
            yield {"type": "token", "content": sep}
            gen_msgs, gen_pred = self._mentor_prompts(
                split_gen, effective_reg, [], detail_level, intent=gen_intent
            )
            gen_tokens: List[str] = []
            for evt in self._stream_ollama_chat(
                messages=gen_msgs,
                temperature=0.5,
                num_predict=gen_pred,
                fallback_text="",
                fallback_backend="ollama-offline",
            ):
                if evt["type"] == "token":
                    gen_tokens.append(evt["content"])
                    yield evt

            full_ans = "".join(reg_tokens) + sep + "".join(gen_tokens)
            persisted = ChatQueryResponse(
                answer=full_ans,
                clarification_required=bool(reg_done.get("clarification_required")),
                available_regulations=reg_done.get("available_regulations", []),
                citations=[CitationItem(**c) for c in reg_done.get("citations", [])],
                audit_log=TwoGateAuditLog(**reg_done["audit_log"]),
            )
            self._persist_turn(db, user_id, session_id, effective_reg, query, persisted)
            yield reg_done
            return

        if resolved["needs_clarification"] or not effective_reg:
            clar_text = (
                "Academic rules differ across cohorts (e.g., R20, R23, R26). "
                "Please confirm your academic regulation before I retrieve your rules."
            )
            total_ms = round((time.perf_counter() - start_time) * 1000, 2)
            bd = LatencyBreakdown()
            _record_perf("clarification", None, bd, total_ms)
            response = ChatQueryResponse(
                answer=clar_text,
                clarification_required=True,
                available_regulations=resolved["available_regulations"],
                citations=[],
                audit_log=TwoGateAuditLog(
                    gate1=Gate1Audit(
                        status="CLARIFICATION_REQUIRED",
                        regulation=None,
                        filter=None,
                        chunks_retrieved=0,
                    ),
                    gate2=Gate2Audit(
                        status="SKIPPED",
                        blocked_clauses=[],
                        injected_circulars=[],
                        reason=[resolved["reason"]],
                    ),
                    llm_backend="none",
                    latency_ms=total_ms,
                    latency_breakdown_ms=bd,
                ),
            )
            self._persist_turn(db, user_id, session_id, None, query, response)
            yield {"type": "token", "content": clar_text}
            yield {
                "type": "done",
                "clarification_required": True,
                "available_regulations": response.available_regulations,
                "citations": [],
                "audit_log": response.audit_log.model_dump(),
            }
            return

        reg_upper = effective_reg.strip().upper()
        where_filter = {"regulation": {"$eq": reg_upper}}
        candidates, embed_ms, chroma_ms = self._embed_and_retrieve(query, reg_upper)

        yield {"type": "status", "message": "Applying circulars..."}
        t_g2 = time.perf_counter()
        kept_chunks, pruned_records, injected_circulars = self.pruner.prune_chunks(
            chunks=candidates, regulation=reg_upper, collection=get_chroma_collection()
        )
        gate2_ms = round((time.perf_counter() - t_g2) * 1000, 2)
        gate2_payload = build_audit_log(pruned_records, injected_circulars)
        final_chunks = injected_circulars + kept_chunks

        if not final_chunks:
            nf_text = (
                f"not found in {reg_upper} regulations or active circulars. "
                "Please contact the Exam Branch for official clarification."
            )
            total_ms = round((time.perf_counter() - start_time) * 1000, 2)
            bd = LatencyBreakdown(
                embed_query=embed_ms, chroma_search=chroma_ms, gate2_prune=gate2_ms
            )
            _record_perf("regulation", reg_upper, bd, total_ms)
            response = ChatQueryResponse(
                answer=nf_text,
                clarification_required=False,
                available_regulations=get_supported_regulations(),
                citations=[],
                audit_log=TwoGateAuditLog(
                    gate1=Gate1Audit(
                        status="LOCKED",
                        regulation=reg_upper,
                        filter=where_filter,
                        chunks_retrieved=len(candidates),
                    ),
                    gate2=Gate2Audit(**gate2_payload),
                    llm_backend="none",
                    latency_ms=total_ms,
                    latency_breakdown_ms=bd,
                ),
            )
            self._persist_turn(db, user_id, session_id, reg_upper, query, response)
            yield {"type": "token", "content": nf_text}
            yield {
                "type": "done",
                "clarification_required": False,
                "available_regulations": response.available_regulations,
                "citations": [],
                "actions": actions,
                "audit_log": response.audit_log.model_dump(),
            }
            return

        yield {"type": "status", "message": "Writing answer..."}
        t_pb0 = time.perf_counter()
        context_blocks, citations = self._build_context_and_citations(
            final_chunks, reg_upper
        )
        messages, num_predict = self._regulation_prompts(
            query, reg_upper, context_blocks, detail_level
        )
        prompt_ms = round((time.perf_counter() - t_pb0) * 1000, 2)
        fallback_reg = (
            f"Verified {reg_upper} active regulation clauses:\n\n"
            + "\n\n".join(context_blocks[:2])
        )

        meta_info = {}
        for evt in self._stream_ollama_chat(
            messages=messages,
            temperature=settings.OLLAMA_TEMPERATURE,
            num_predict=num_predict,
            fallback_text=fallback_reg,
            fallback_backend="extractive-fallback",
        ):
            if evt["type"] == "_meta":
                meta_info = evt
            else:
                yield evt

        total_ms = round((time.perf_counter() - start_time) * 1000, 2)
        bd = LatencyBreakdown(
            embed_query=embed_ms,
            chroma_search=chroma_ms,
            gate2_prune=gate2_ms,
            prompt_build=prompt_ms,
            llm_first_token=meta_info.get("llm_first_token", 0.0),
            llm_total=meta_info.get("llm_total", 0.0),
        )
        _record_perf("regulation", reg_upper, bd, total_ms)

        actions = _infer_actions(query, meta_info.get("answer", ""), "regulation")
        response = ChatQueryResponse(
            answer=meta_info.get("answer", ""),
            clarification_required=False,
            available_regulations=get_supported_regulations(),
            citations=citations,
            actions=actions,
            audit_log=TwoGateAuditLog(
                gate1=Gate1Audit(
                    status="LOCKED",
                    regulation=reg_upper,
                    filter=where_filter,
                    chunks_retrieved=len(candidates),
                ),
                gate2=Gate2Audit(**gate2_payload),
                llm_backend=meta_info.get("llm_backend", "none"),
                ollama_error=meta_info.get("ollama_error"),
                latency_ms=total_ms,
                latency_breakdown_ms=bd,
            ),
        )
        self._persist_turn(db, user_id, session_id, reg_upper, query, response)
        yield {
            "type": "done",
            "clarification_required": False,
            "available_regulations": response.available_regulations,
            "citations": [c.model_dump() for c in citations],
            "actions": actions,
            "audit_log": response.audit_log.model_dump(),
        }


two_gate_rag = TwoGateRAG()
