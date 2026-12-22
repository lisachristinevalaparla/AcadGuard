"""Staff, HOD, and Admin API router mounted under /api/staff.

What it does:
    Exposes scoped multi-regulation chat (`POST /api/staff/chat`), regulation
    summaries, read-only document and supersession graph views, student cohort
    lookup with human-readable explanations, HOD analytics, and full query logs.

Why it exists:
    Keeps `main.py` modular while enforcing server-side RBAC for `faculty`,
    `hod`, and `admin` roles without altering student chat behavior.

Gate & role rules enforced:
    - All `/api/staff/*` routes reject `student` (HTTP 403) via `require_roles`.
    - `analytics` and `query-log` allow only `hod` and `admin` (`faculty` -> 403).
    - No `/api/staff/*` route permits modifying documents or supersessions.

Example:
    POST /api/staff/chat with {"question": "...", "scope": "single", "regulations": ["R23"]}
"""

from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.analytics import get_hod_analytics, get_query_log
from app.auth import require_roles
from app.cohort_detector import get_supported_regulations, parse_regd_no
from app.database import ChatSession, Document, RegulationAuditLog, User, get_db
from app.graph_pruner import graph_pruner
from app.ingest import get_chunk_counts
from app.schemas import (
    DocumentListItem,
    StaffChatRequest,
    StaffChatResponse,
    StudentRegulationUpdateRequest,
)
from app.staff_service import run_staff_query

router = APIRouter(prefix="/api/staff", tags=["staff"])


@router.post("/chat", response_model=StaffChatResponse)
async def staff_chat(
    payload: StaffChatRequest,
    current_user: User = Depends(require_roles("faculty", "hod", "admin")),
    db: Session = Depends(get_db),
) -> StaffChatResponse:
    """Execute scoped Two-Gate RAG query for staff in threadpool."""
    if payload.session_id is not None:
        session = (
            db.query(ChatSession)
            .filter(ChatSession.id == payload.session_id)
            .first()
        )
        if session is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Chat session {payload.session_id} not found.",
            )
        if session.user_id != current_user.id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied to another user's chat session.",
            )

    return await run_in_threadpool(
        run_staff_query, request=payload, user=current_user, db=db
    )


@router.get("/regulations")
def staff_regulations(
    _staff: User = Depends(require_roles("faculty", "hod", "admin")),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    """Return supported regulations with doc counts, chunk counts, and active circular counts."""
    supported = get_supported_regulations()
    docs = db.query(Document).all()
    chunks_by_reg = get_chunk_counts().get("by_regulation", {})
    nodes = graph_pruner.raw_data.get("nodes", {})

    summary: List[Dict[str, Any]] = []
    for reg in supported:
        reg_docs = [d for d in docs if d.regulation == reg]
        active_circulars = sum(
            1
            for n in nodes.values()
            if n.get("regulation") == reg
            and n.get("type") == "circular"
            and n.get("status") == "active"
        )
        summary.append(
            {
                "regulation": reg,
                "doc_count": len(reg_docs),
                "chunk_count": chunks_by_reg.get(reg, 0),
                "active_circular_count": active_circulars,
            }
        )
    return summary


@router.get("/documents", response_model=List[DocumentListItem])
def staff_documents(
    regulation: Optional[str] = Query(default=None),
    _staff: User = Depends(require_roles("faculty", "hod", "admin")),
    db: Session = Depends(get_db),
) -> List[DocumentListItem]:
    """Read-only list of ingested documents, optionally filtered by regulation."""
    query = db.query(Document)
    if regulation and regulation.strip():
        query = query.filter(Document.regulation == regulation.strip().upper())
    rows = query.order_by(Document.created_at.desc()).all()
    return [DocumentListItem.model_validate(r) for r in rows]


@router.get("/supersessions")
def staff_supersessions(
    regulation: Optional[str] = Query(default=None),
    _staff: User = Depends(require_roles("faculty", "hod", "admin")),
) -> Dict[str, Any]:
    """Read-only supersession edges with node status and currently_pruned flag."""
    nodes = graph_pruner.raw_data.get("nodes", {})
    edges = graph_pruner.raw_data.get("edges", [])
    reg_filter = regulation.strip().upper() if regulation and regulation.strip() else None

    enriched: List[Dict[str, Any]] = []
    for edge in edges:
        src = edge.get("source", "")
        tgt = edge.get("target", "")
        src_node = nodes.get(src, {})
        tgt_node = nodes.get(tgt, {})
        edge_reg = src_node.get("regulation") or tgt_node.get("regulation") or ""
        if reg_filter and edge_reg != reg_filter:
            continue
        enriched.append(
            {
                **edge,
                "regulation": edge_reg,
                "source_status": src_node.get("status", "active"),
                "target_status": tgt_node.get("status", "superseded"),
                # WHY: Expose whether Gate 2 actively prunes the target clause.
                "currently_pruned": graph_pruner.is_superseded(tgt)
                and src_node.get("status", "active") == "active",
            }
        )

    return {"edges": enriched, "total": len(enriched)}


@router.get("/student-lookup")
def staff_student_lookup(
    regd_no: str = Query(..., min_length=1),
    _staff: User = Depends(require_roles("faculty", "hod", "admin")),
) -> Dict[str, Any]:
    """Parse student Regd. No. and include a clear cohort resolution explanation."""
    parsed = parse_regd_no(regd_no)
    if parsed["valid"]:
        prefix = parsed["regd_no"][:2]
        code = "5A" if parsed["entry_type"] == "lateral" else "1A"
        join_note = (
            "joins 2nd year" if parsed["entry_type"] == "lateral" else "joins 1st year"
        )
        explanation = (
            f"{prefix}FE{code} = {parsed['entry_type']} entry, {join_note} "
            f"(admitted {parsed['admission_year']}), therefore {parsed['regulation']}."
        )
    else:
        explanation = parsed["message"]

    return {**parsed, "explanation": explanation}


@router.get("/analytics")
def staff_analytics(
    _hod_or_admin: User = Depends(require_roles("hod", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """HOD & Admin analytics summary (totals by scope, clarification rate, Gate 2 blocks)."""
    return get_hod_analytics(db)


@router.get("/query-log")
def staff_query_log(
    limit: int = Query(default=50, ge=1, le=500),
    regulation: Optional[str] = Query(default=None),
    _hod_or_admin: User = Depends(require_roles("hod", "admin")),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    """HOD & Admin full staff query audit trail."""
    return get_query_log(db=db, limit=limit, regulation=regulation)


@router.put("/students/{regd_no}/regulation")
def correct_student_regulation(
    regd_no: str,
    payload: StudentRegulationUpdateRequest,
    actor: User = Depends(require_roles("hod", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """HOD/Admin-only endpoint to correct a student's regulation with a mandatory audit row."""
    target_regd = regd_no.strip().upper()
    new_reg = payload.regulation.strip().upper()
    supported = get_supported_regulations()
    if new_reg not in supported:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported regulation '{new_reg}'. Supported: {supported}",
        )

    student = (
        db.query(User)
        .filter(User.regd_no == target_regd, User.role == "student")
        .first()
    )
    if student is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Student {target_regd} not found.",
        )

    old_reg = student.regulation
    student.regulation = new_reg
    audit = RegulationAuditLog(
        student_id=student.id,
        student_regd_no=target_regd,
        changed_by_user_id=actor.id,
        changed_by_email=actor.email or actor.regd_no or str(actor.id),
        old_regulation=old_reg,
        new_regulation=new_reg,
        reason=payload.reason.strip(),
    )
    db.add(audit)
    db.commit()
    db.refresh(audit)
    return {
        "student_regd_no": target_regd,
        "old_regulation": old_reg,
        "new_regulation": new_reg,
        "changed_by": audit.changed_by_email,
        "reason": audit.reason,
        "audit_id": audit.id,
    }
