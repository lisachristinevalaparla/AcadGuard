"""HOD & Admin analytics aggregation and full Two-Gate audit log service.

What it does:
    Aggregates user role counts, indexed document/chunk counts, Gate 1 cohort
    lock distribution, Gate 2 supersession pruning counts, top questions,
    per-day query counts, and full audit trail entries from SQLite.

Why it exists:
    Department Heads (HOD) and Exam Branch admins need visibility into rule
    usage, Clarification Gate rates, and superseded-clause blocks without
    exposing audit logs to students or faculty.

Gate & role rules enforced:
    - Restricted to `hod` and `admin` via `require_roles("hod", "admin")`.
    - Students and `faculty` are blocked (HTTP 403) at the FastAPI route layer.

Example:
    >>> report = get_hod_analytics(db)
    >>> report["clauses_blocked_by_gate2"]
    4
"""

from collections import Counter
import json
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from app.database import ChatMessage, ChatSession, Document, MessageFeedback, StaffQueryLog, User
from app.graph_pruner import graph_pruner
from app.ingest import get_chunk_counts


def get_hod_analytics(db: Session, audit_limit: int = 50) -> Dict[str, Any]:
    """Compute system-wide Two-Gate RAG analytics and summary metrics."""
    users = db.query(User).all()
    users_by_role: Dict[str, int] = {}
    for u in users:
        users_by_role[u.role] = users_by_role.get(u.role, 0) + 1

    docs = db.query(Document).all()
    chunk_counts = get_chunk_counts()

    sessions = db.query(ChatSession).all()
    session_map = {s.id: s for s in sessions}
    user_map = {u.id: (u.regd_no or u.email or str(u.id)) for u in users}

    assistant_msgs = (
        db.query(ChatMessage)
        .filter(ChatMessage.role == "assistant")
        .order_by(ChatMessage.id.desc())
        .all()
    )
    user_msgs = db.query(ChatMessage).filter(ChatMessage.role == "user").all()
    staff_logs = db.query(StaffQueryLog).order_by(StaffQueryLog.id.desc()).all()

    gate1_by_regulation: Dict[str, int] = {}
    clarification_count = 0
    total_blocked = 0
    total_injected = 0
    latencies: List[float] = []
    per_day: Dict[str, int] = {}
    audit_entries: List[Dict[str, Any]] = []

    for msg in assistant_msgs:
        day_key = msg.created_at.strftime("%Y-%m-%d")
        per_day[day_key] = per_day.get(day_key, 0) + 1

        if not msg.audit_log_json:
            continue
        try:
            audit = json.loads(msg.audit_log_json)
        except json.JSONDecodeError:
            # WHY: Skip malformed legacy rows rather than failing the whole dashboard.
            continue

        g1 = audit.get("gate1", {})
        g2 = audit.get("gate2", {})
        reg = g1.get("regulation") or "UNPROFILED"
        gate1_by_regulation[reg] = gate1_by_regulation.get(reg, 0) + 1

        if g1.get("status") == "CLARIFICATION_REQUIRED":
            clarification_count += 1

        blocked = g2.get("blocked_clauses", [])
        injected = g2.get("injected_circulars", [])
        total_blocked += len(blocked)
        total_injected += len(injected)

        if isinstance(audit.get("latency_ms"), (int, float)):
            latencies.append(float(audit["latency_ms"]))

        if len(audit_entries) < audit_limit:
            sess = session_map.get(msg.session_id)
            actor = user_map.get(sess.user_id, "unknown") if sess else "unknown"
            audit_entries.append(
                {
                    "message_id": msg.id,
                    "session_id": msg.session_id,
                    "actor": actor,
                    "session_title": sess.title if sess else "",
                    "gate1_status": g1.get("status"),
                    "regulation": g1.get("regulation"),
                    "chunks_retrieved": g1.get("chunks_retrieved", 0),
                    "gate2_status": g2.get("status"),
                    "blocked_clauses": blocked,
                    "injected_circulars": injected,
                    "llm_backend": audit.get("llm_backend"),
                    "latency_ms": audit.get("latency_ms", 0.0),
                    "created_at": msg.created_at.isoformat(),
                }
            )

    totals_by_scope: Dict[str, int] = {}
    staff_clarifications = 0
    question_counter: Counter = Counter()

    for m in user_msgs:
        question_counter[m.content.strip()] += 1

    for slog in staff_logs:
        totals_by_scope[slog.scope] = totals_by_scope.get(slog.scope, 0) + 1
        if slog.clarification:
            staff_clarifications += 1
        question_counter[slog.question.strip()] += 1

    total_queries = len(assistant_msgs) + len(staff_logs)
    total_clarifications = clarification_count + staff_clarifications
    clarification_rate = (
        round((total_clarifications / total_queries) * 100, 2)
        if total_queries > 0
        else 0.0
    )
    avg_latency = round(sum(latencies) / max(len(latencies), 1), 2) if latencies else 0.0

    top_questions = [
        {"question": q, "count": cnt} for q, cnt in question_counter.most_common(5)
    ]
    per_day_counts = [
        {"date": d, "count": per_day[d]} for d in sorted(per_day.keys())
    ]

    feedback_rows = db.query(MessageFeedback).all()
    feedback_summary = {
        "up": sum(1 for f in feedback_rows if f.rating == "up"),
        "down": sum(1 for f in feedback_rows if f.rating == "down"),
    }

    return {
        "users_by_role": users_by_role,
        "feedback_summary": feedback_summary,
        "total_documents": len(docs),
        "chunks_by_regulation": chunk_counts.get("by_regulation", {}),
        "total_sessions": len(sessions),
        "total_audited_responses": len(assistant_msgs),
        "total_staff_queries": len(staff_logs),
        "totals_by_scope": totals_by_scope,
        "queries_per_regulation": gate1_by_regulation,
        "gate1_by_regulation": gate1_by_regulation,
        "clarification_gate_count": total_clarifications,
        "clarification_rate": clarification_rate,
        "clauses_blocked_by_gate2": total_blocked,
        "gate2_summary": {
            "active_supersession_edges": graph_pruner.graph.number_of_edges(),
            "total_blocked_clauses": total_blocked,
            "total_injected_circulars": total_injected,
        },
        "top_questions": top_questions,
        "per_day_counts": per_day_counts,
        "mean_latency_ms": avg_latency,
        "recent_audit_logs": audit_entries,
    }


def get_query_log(
    db: Session, limit: int = 50, regulation: Optional[str] = None
) -> List[Dict[str, Any]]:
    """Return full staff query audit trail, optionally filtered by regulation."""
    users = {
        u.id: (u.email or u.regd_no or str(u.id)) for u in db.query(User).all()
    }
    rows = db.query(StaffQueryLog).order_by(StaffQueryLog.id.desc()).all()
    reg_filter = regulation.strip().upper() if regulation else None

    out: List[Dict[str, Any]] = []
    for row in rows:
        try:
            regs = json.loads(row.regulations)
        except json.JSONDecodeError:
            regs = []
        if reg_filter and reg_filter not in regs:
            continue
        out.append(
            {
                "id": row.id,
                "actor": users.get(row.user_id, str(row.user_id)),
                "scope": row.scope,
                "regulations": regs,
                "as_student_regd_no": row.as_student_regd_no,
                "question": row.question,
                "clarification": row.clarification,
                "blocked_count": row.blocked_count,
                "latency_ms": row.latency_ms,
                "created_at": row.created_at.isoformat(),
            }
        )
        if len(out) >= limit:
            break
    return out
