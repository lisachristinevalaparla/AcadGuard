"""Staff multi-regulation query orchestration service for AcadGuard AI.

What it does:
    Executes Two-Gate RAG queries under an explicit per-query scope for staff
    users (faculty, hod, admin) via `run_staff_query(request, user, db)` in
    three modes: `single` (1 regulation), `compare` (2 to 4 regulations), and
    `as_student` (resolved from a student's Regd. No.). Logs every staff query
    to `StaffQueryLog` and, in `compare` mode, synthesizes a neutral
    `comparison_note` from the already-produced answers only.

Why it exists:
    Staff members do not belong to a single student cohort (`User.regulation` is
    None). Without explicit per-query scope isolation, multi-regulation queries
    would mix chunks across batches in a single prompt or context window.

Gate & role rules enforced:
    - Accessible only to staff roles (`faculty`, `hod`, `admin`).
    - Gate 1 is locked per query via an explicit `regulation` argument passed to
      `TwoGateRAG.query(...)` — never relying on user profile.
    - In `compare` mode, `TwoGateRAG.query()` runs once per regulation in
      isolation; the final `comparison_note` LLM call receives ONLY the
      already-produced answers, never raw retrieved chunks.

Example:
    >>> resp = run_staff_query(
    ...     StaffChatRequest(
    ...         question="What is the minimum attendance for medical condonation?",
    ...         scope="compare",
    ...         regulations=["R23", "R26"],
    ...     ),
    ...     user=faculty_user,
    ...     db=db,
    ... )
"""

import json
import time
from typing import List, Optional

from fastapi import HTTPException, status
import httpx
from sqlalchemy.orm import Session

from app.cohort_detector import (
    get_supported_regulations,
    is_regulation_sensitive,
    parse_regd_no,
)
from app.config import settings
from app.database import StaffQueryLog, User
from app.rag_pipeline import two_gate_rag
from app.schemas import (
    CompareItem,
    ScopedAnswer,
    StaffChatRequest,
    StaffChatResponse,
    StaffQueryResponse,
    StaffScopeRequest,
)


def _generate_comparison_note(
    question: str, results: List[ScopedAnswer]
) -> str:
    """Summarize key differences across already-produced answers (no raw chunks)."""
    answer_summaries = "\n\n".join(
        f"### {item.regulation}\n{item.answer}" for item in results
    )
    system_prompt = (
        "You are an academic regulation analyst. Compare the already-produced "
        "cohort answers below neutrally. Highlight concrete numeric or policy "
        "differences only. Do not invent rules not present in the answers."
    )
    user_prompt = (
        f"Question: {question}\n\n"
        f"Cohort Answers:\n{answer_summaries}\n\n"
        "Provide a concise, neutral bulleted summary of the differences:"
    )

    try:
        with httpx.Client(timeout=settings.OLLAMA_TIMEOUT_SECONDS) as client:
            resp = client.post(
                f"{settings.OLLAMA_HOST}/api/chat",
                json={
                    "model": settings.OLLAMA_MODEL,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "stream": False,
                    "keep_alive": "10m",
                    "options": {
                        "temperature": 0.1,
                        "num_ctx": 2048,
                        "num_predict": 220,
                    },
                },
            )
            resp.raise_for_status()
            content = resp.json().get("message", {}).get("content", "").strip()
            if content:
                return content
    except (httpx.HTTPError, ValueError):
        # WHY: Fall back deterministically if Ollama is offline so compare mode
        # always returns a structured comparison note.
        pass

    lines = ["Comparison Summary (extractive fallback):"]
    for item in results:
        snippet = item.answer.replace("\n", " ").strip()[:180]
        lines.append(f"- **{item.regulation}**: {snippet}")
    return "\n".join(lines)


def _validate_regulations(regs: List[str], supported: List[str]) -> List[str]:
    """Normalize, deduplicate, and validate regulation codes against registry."""
    unique: List[str] = []
    for raw in regs:
        clean = raw.strip().upper()
        if clean and clean not in unique:
            unique.append(clean)
    invalid = [r for r in unique if r not in supported]
    if invalid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported regulation(s): {invalid}. Supported: {supported}",
        )
    return unique


def run_staff_query(
    request: StaffChatRequest,
    user: User,
    db: Session,
) -> StaffChatResponse:
    """Validate staff scope, run isolated TwoGateRAG per regulation, and log to SQLite."""
    t0 = time.perf_counter()
    supported = get_supported_regulations()
    user_ident = user.email or user.regd_no or str(user.id)

    target_regs: List[str] = []
    resolved_regd_no: Optional[str] = None

    # WHY: Unscoped staff query must trigger Clarification Gate without calling LLM.
    if not request.scope:
        clar_resp = two_gate_rag.query(
            query=request.question,
            regulation=None,
            user_identifier=user_ident,
            user_id=user.id,
            session_id=request.session_id,
            db=db,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
        db.add(
            StaffQueryLog(
                user_id=user.id,
                scope="unscoped",
                regulations="[]",
                as_student_regd_no=None,
                question=request.question,
                clarification=True,
                blocked_count=0,
                latency_ms=elapsed_ms,
            )
        )
        db.commit()
        return StaffChatResponse(
            scope="unscoped",
            results=[
                ScopedAnswer(
                    regulation=None,
                    answer=clar_resp.answer,
                    citations=[],
                    audit_log=clar_resp.audit_log,
                    clarification=True,
                )
            ],
            comparison_note=None,
        )

    if request.scope == "single":
        target_regs = _validate_regulations(request.regulations, supported)
        if len(target_regs) != 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Scope 'single' requires exactly 1 regulation.",
            )
    elif request.scope == "compare":
        target_regs = _validate_regulations(request.regulations, supported)
        if not (2 <= len(target_regs) <= 4):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Scope 'compare' requires between 2 and 4 distinct regulations.",
            )
    else:  # request.scope == "as_student"
        if not request.regd_no or not request.regd_no.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Scope 'as_student' requires a student regd_no.",
            )
        parsed = parse_regd_no(request.regd_no)
        if not parsed["valid"] or not parsed["regulation"]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=parsed["message"],
            )
        resolved_regd_no = parsed["regd_no"]
        target_regs = _validate_regulations([parsed["regulation"]], supported)

    # WHY: Run TwoGateRAG once per regulation with an explicit regulation arg
    # so contexts from different cohorts never share a prompt or vector query.
    results: List[ScopedAnswer] = []
    total_blocked = 0
    any_clarification = False

    for reg in target_regs:
        rag_resp = two_gate_rag.query(
            query=request.question,
            regulation=reg,
            user_identifier=user_ident,
            user_id=user.id,
            session_id=request.session_id,
            db=db,
        )
        total_blocked += len(rag_resp.audit_log.gate2.blocked_clauses)
        if rag_resp.clarification_required:
            any_clarification = True
        results.append(
            ScopedAnswer(
                regulation=reg,
                answer=rag_resp.answer,
                citations=rag_resp.citations,
                audit_log=rag_resp.audit_log,
                clarification=rag_resp.clarification_required,
            )
        )

    comparison_note: Optional[str] = None
    if request.scope == "compare" and len(results) >= 2:
        comparison_note = _generate_comparison_note(request.question, results)

    elapsed_ms = round((time.perf_counter() - t0) * 1000, 2)
    db.add(
        StaffQueryLog(
            user_id=user.id,
            scope=request.scope,
            regulations=json.dumps(target_regs),
            as_student_regd_no=resolved_regd_no,
            question=request.question,
            clarification=any_clarification,
            blocked_count=total_blocked,
            latency_ms=elapsed_ms,
        )
    )
    db.commit()

    return StaffChatResponse(
        scope=request.scope,
        results=results,
        comparison_note=comparison_note,
    )


def _clarification_response(message: str) -> StaffQueryResponse:
    """Return a Gate 1 Clarification Gate response without calling the LLM."""
    return StaffQueryResponse(
        scope_mode=None,
        clarification_required=True,
        available_regulations=get_supported_regulations(),
        message=message,
    )


def execute_staff_query(
    payload: StaffScopeRequest,
    current_user: User,
    db: Session,
) -> StaffQueryResponse:
    """Legacy wrapper delegating to run_staff_query for existing /api/staff/query."""
    supported = get_supported_regulations()
    if not payload.scope_mode:
        if is_regulation_sensitive(payload.question):
            return _clarification_response(
                "Please choose a query scope (single regulation, compare 2+ regulations, "
                "or lookup by student Regd. No.) before retrieving rules."
            )
        return _clarification_response("Select a target regulation scope.")

    regs = (
        [payload.regulation]
        if payload.scope_mode == "single" and payload.regulation
        else payload.regulations
    )
    if payload.scope_mode == "single" and not regs:
        return _clarification_response("Single-regulation scope requires one regulation.")
    if payload.scope_mode == "compare" and len(regs) < 2:
        if not regs and is_regulation_sensitive(payload.question):
            return _clarification_response("Compare mode requires at least two regulations.")

    chat_req = StaffChatRequest(
        question=payload.question,
        scope=payload.scope_mode,
        regulations=regs,
        regd_no=payload.regd_no,
        session_id=payload.session_id,
    )
    chat_resp = run_staff_query(chat_req, current_user, db)

    if payload.scope_mode == "compare":
        return StaffQueryResponse(
            scope_mode="compare",
            clarification_required=False,
            available_regulations=supported,
            compare_results=[
                CompareItem(
                    regulation=item.regulation or "",
                    response={
                        "answer": item.answer,
                        "clarification_required": item.clarification,
                        "available_regulations": supported,
                        "citations": item.citations,
                        "audit_log": item.audit_log,
                    },
                )
                for item in chat_resp.results
            ],
        )

    first = chat_resp.results[0]
    resolved_student = (
        parse_regd_no(payload.regd_no) if payload.scope_mode == "as_student" else None
    )
    return StaffQueryResponse(
        scope_mode=payload.scope_mode,
        clarification_required=first.clarification,
        available_regulations=supported,
        single_response={
            "answer": first.answer,
            "clarification_required": first.clarification,
            "available_regulations": supported,
            "citations": first.citations,
            "audit_log": first.audit_log,
        },
        resolved_student=resolved_student,
    )
