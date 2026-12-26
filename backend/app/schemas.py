"""Pydantic v2 schemas for authentication, profiles, Two-Gate RAG, and admin routes."""

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field


class SignupRequest(BaseModel):
    """Student registration payload."""

    regd_no: str = Field(..., min_length=6, max_length=20)
    full_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)
    regulation_override: Optional[str] = Field(default=None, max_length=16)


class LoginRequest(BaseModel):
    """Login payload accepting either student Regd. No. or admin email."""

    identifier: str = Field(..., min_length=3, max_length=120)
    password: str = Field(..., min_length=4, max_length=128)


class UserProfile(BaseModel):
    """Public user profile returned to clients."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    regd_no: Optional[str] = None
    email: Optional[EmailStr] = None
    full_name: str
    role: str
    regulation: Optional[str] = None
    entry_type: Optional[str] = None
    created_at: datetime


class TokenResponse(BaseModel):
    """JWT access token response paired with user profile."""

    access_token: str
    token_type: str = "bearer"
    user: UserProfile


class ProfileUpdateRequest(BaseModel):
    """Profile update payload; regulation/entry_type are rejected for students."""

    regulation: Optional[str] = Field(default=None, min_length=2, max_length=16)
    entry_type: Optional[str] = Field(default=None, min_length=2, max_length=32)
    full_name: Optional[str] = Field(default=None, min_length=2, max_length=120)


class StudentRegulationUpdateRequest(BaseModel):
    """HOD/Admin-only payload to correct a student's regulation with an audit reason."""

    regulation: str = Field(..., min_length=2, max_length=16)
    reason: str = Field(..., min_length=5, max_length=500)


class ChatQueryRequest(BaseModel):
    """Student or admin RAG query payload."""

    query: str = Field(..., min_length=3, max_length=1000)
    regulation_override: Optional[str] = Field(default=None, max_length=16)


class CitationItem(BaseModel):
    """Verified regulation or circular citation returned with an answer."""

    doc: str
    section: str
    page: int = 1
    snippet: str
    title: str = ""
    regulation: str = ""
    doc_type: str = "regulation"
    score: float = 0.0
    display_label: str = ""


class Gate1Audit(BaseModel):
    """Gate 1 cohort metadata isolation audit details."""

    status: str  # LOCKED | CLARIFICATION_REQUIRED
    regulation: Optional[str] = None
    filter: Optional[dict] = None
    chunks_retrieved: int = 0


class Gate2Audit(BaseModel):
    """Gate 2 supersession graph pruning audit details."""

    status: str  # PRUNED_AND_INJECTED | NO_SUPERSESSIONS | SKIPPED
    blocked_clauses: List[str] = Field(default_factory=list)
    injected_circulars: List[str] = Field(default_factory=list)
    reason: List[str] = Field(default_factory=list)


class LatencyBreakdown(BaseModel):
    """Per-stage timing breakdown in milliseconds and token/call counts."""

    routing: float = 0.0
    rewrite: float = 0.0
    embed_query: float = 0.0
    chroma_search: float = 0.0
    bm25: float = 0.0
    gate2_prune: float = 0.0
    rerank: float = 0.0
    prompt_build: float = 0.0
    prompt_tokens: int = 0
    llm_load: float = 0.0
    llm_first_token: float = 0.0
    llm_total: float = 0.0
    output_tokens: int = 0
    llm_calls: int = 0


class TwoGateAuditLog(BaseModel):
    """Transparent audit trail of Gate 1 metadata lock & Gate 2 graph pruning."""

    gate1: Gate1Audit
    gate2: Gate2Audit
    reranker_model: str = "none"
    reranked_order: List[Dict[str, Any]] = Field(default_factory=list)
    abstained: bool = False
    llm_backend: str
    ollama_error: Optional[str] = None
    latency_ms: float = 0.0
    latency_breakdown_ms: LatencyBreakdown = Field(default_factory=LatencyBreakdown)


class ChatQueryResponse(BaseModel):
    """Structured Two-Gate RAG response."""

    answer: str
    clarification_required: bool = False
    available_regulations: List[str] = Field(default_factory=list)
    citations: List[CitationItem] = Field(default_factory=list)
    actions: List[Dict[str, Any]] = Field(default_factory=list)
    follow_ups: List[str] = Field(default_factory=list)
    faq_badge: Optional[str] = None
    faq_id: Optional[str] = None
    audit_log: Optional[TwoGateAuditLog] = None


class DocumentUploadMeta(BaseModel):
    """Metadata submitted alongside a PDF upload by Exam Branch admin."""

    doc_id: str = Field(..., min_length=2, max_length=64)
    title: str = Field(..., min_length=3, max_length=255)
    regulation: str = Field(..., min_length=2, max_length=16)
    doc_type: str = Field(default="circular", pattern="^(regulation|circular)$")
    supersedes_clause_id: Optional[str] = Field(default=None, max_length=64)
    supersession_reason: Optional[str] = Field(default=None, max_length=500)
    effective_date: Optional[str] = Field(default=None, max_length=32)


class DocumentListItem(BaseModel):
    """Document metadata item returned in admin document listing."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    doc_id: str
    title: str
    regulation: str
    doc_type: str
    chunk_count: int
    supersedes_clause_id: Optional[str] = None
    uploaded_by: str
    created_at: datetime


class CircularSupersessionInput(BaseModel):
    """Admin input for adding a directed SUPERSEDES edge in supersession_map.json."""

    source_clause_id: str = Field(..., min_length=2, max_length=64)
    target_clause_id: str = Field(..., min_length=2, max_length=64)
    regulation: str = Field(..., min_length=2, max_length=16)
    source_title: Optional[str] = Field(default=None, max_length=255)
    reason: str = Field(..., min_length=4, max_length=500)
    effective_date: str = Field(..., min_length=4, max_length=32)


class StaffChatRequest(BaseModel):
    """Staff multi-regulation query request with explicit Gate 1 scope."""

    question: str = Field(..., min_length=3, max_length=1000)
    scope: Optional[Literal["single", "compare", "as_student"]] = None
    regulations: List[str] = Field(default_factory=list)
    regd_no: Optional[str] = Field(default=None, max_length=20)
    session_id: Optional[int] = None


class ScopedAnswer(BaseModel):
    """Isolated Two-Gate RAG answer for a single regulation."""

    regulation: Optional[str] = None
    answer: str
    citations: List[CitationItem] = Field(default_factory=list)
    audit_log: TwoGateAuditLog
    clarification: bool = False


class StaffChatResponse(BaseModel):
    """Structured staff query response supporting single, compare, and as_student."""

    scope: str
    results: List[ScopedAnswer] = Field(default_factory=list)
    comparison_note: Optional[str] = None


class StudentLookupResponse(BaseModel):
    """Staff student cohort lookup result."""

    regd_no: str
    valid: bool
    entry_type: Optional[str] = None
    regulation: Optional[str] = None
    admission_year: Optional[int] = None
    message: str


class AnalyticsSummary(BaseModel):
    """HOD & Admin system-wide Two-Gate analytics summary."""

    users_by_role: Dict[str, int]
    total_documents: int
    chunks_by_regulation: Dict[str, int]
    total_staff_queries: int
    total_student_messages: int
    clarification_count: int
    total_blocked_clauses: int
    total_injected_circulars: int
    mean_latency_ms: float
    staff_queries_by_scope: Dict[str, int] = Field(default_factory=dict)


# Backward-compatible aliases for existing routes
class StaffScopeRequest(BaseModel):
    """Staff multi-regulation query payload with explicit Gate 1 scope."""

    question: str = Field(..., min_length=3, max_length=1000)
    scope_mode: Optional[str] = Field(
        default=None, pattern="^(single|compare|as_student)$"
    )
    regulation: Optional[str] = Field(default=None, max_length=16)
    regulations: List[str] = Field(default_factory=list)
    regd_no: Optional[str] = Field(default=None, max_length=20)
    session_id: Optional[int] = None


class CompareItem(BaseModel):
    """Isolated Two-Gate RAG output for a single regulation in compare mode."""

    regulation: str
    response: ChatQueryResponse


class StaffQueryResponse(BaseModel):
    """Structured response for staff single, compare, or as_student queries."""

    scope_mode: Optional[str] = None
    clarification_required: bool = False
    available_regulations: List[str] = Field(default_factory=list)
    message: Optional[str] = None
    single_response: Optional[ChatQueryResponse] = None
    compare_results: List[CompareItem] = Field(default_factory=list)
    resolved_student: Optional[dict] = None


class FaqSourceClause(BaseModel):
    """Real PDF source reference for a Verified FAQ entry."""

    doc: str
    page: int = Field(..., ge=1)
    clause_id: Optional[str] = None


class FaqEntry(BaseModel):
    """Verified FAQ entry stored in backend/data/verified_faq.json."""

    id: str
    regulation: str
    question: str
    alt_phrasings: List[str] = Field(default_factory=list)
    answer: str
    source_clauses: List[FaqSourceClause] = Field(default_factory=list)
    status: str = "draft"
    verified_by: Optional[str] = None
    verified_on: Optional[str] = None
    checks: Optional[Dict[str, Any]] = None


class FaqCreateRequest(BaseModel):
    """Admin request to create a new Verified FAQ entry."""

    regulation: str = Field(..., min_length=2, max_length=16)
    question: str = Field(..., min_length=5, max_length=500)
    alt_phrasings: List[str] = Field(default_factory=list)
    answer: str = Field(..., min_length=10, max_length=2000)
    source_clauses: List[FaqSourceClause] = Field(..., min_length=1)


class FaqUpdateRequest(BaseModel):
    """Admin action to approve, edit, or reject a Verified FAQ entry."""

    action: str = Field(..., pattern="^(approve|edit|reject)$")
    question: Optional[str] = Field(default=None, min_length=5, max_length=500)
    alt_phrasings: Optional[List[str]] = None
    answer: Optional[str] = Field(default=None, min_length=10, max_length=2000)
    source_clauses: Optional[List[FaqSourceClause]] = None
