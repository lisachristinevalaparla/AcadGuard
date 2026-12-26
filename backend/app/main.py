"""FastAPI application entrypoint and REST/SSE API routes for AcadGuard AI."""

from contextlib import asynccontextmanager
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import re
import tempfile
from typing import Any, Dict, Generator, List, Literal, Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
import httpx
import psutil
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.analytics import get_hod_analytics
from app.auth import (
    create_access_token,
    get_current_user,
    hash_password,
    require_role,
    require_roles,
    to_user_profile,
    verify_password,
)
from app.cohort_detector import (
    add_supported_regulation,
    get_supported_regulations,
    parse_regd_no,
)
from app.config import settings
from app.database import (
    ChatMessage,
    ChatSession,
    Document,
    GeneratedArtifact,
    MessageFeedback,
    SessionLocal,
    User,
    UserUpload,
    get_db,
    init_db,
    seed_demo_users,
)
from app.generator import (
    cleanup_expired_artifacts,
    generate_image_artifact,
    generate_pdf_artifact,
    resolve_safe_artifact_path,
)
from app.user_docs import (
    cleanup_expired_uploads,
    delete_session_uploads,
    delete_user_file,
    get_user_docs_collection,
    save_and_index_user_file,
)
from app.graph_pruner import graph_pruner, reload_graph
from app.ingest import (
    delete_document,
    get_chunk_counts,
    get_chroma_collection,
    get_embedder,
    ingest_pdf,
)
from app.rag_pipeline import PERF_HISTORY, get_reranker, two_gate_rag
from app.verified_faq import load_faq_entries, save_faq_entries, verify_faq_entry
from app.schemas import (
    ChatQueryResponse,
    CircularSupersessionInput,
    FaqCreateRequest,
    FaqEntry,
    FaqUpdateRequest,
    DocumentListItem,
    LoginRequest,
    ProfileUpdateRequest,
    SignupRequest,
    StaffQueryResponse,
    StaffScopeRequest,
    TokenResponse,
    UserProfile,
)
from app.placement_routes import router as placement_router
from app.staff_routes import router as staff_router
from app.staff_service import execute_staff_query

logger = logging.getLogger("acadguard")
MAX_PDF_BYTES = 15 * 1024 * 1024  # 15 MB limit


class APIError(Exception):
    """Structured application error returning {'detail': ..., 'code': ...}."""

    def __init__(self, status_code: int, detail: str, code: str) -> None:
        self.status_code = status_code
        self.detail = detail
        self.code = code
        super().__init__(detail)


class ChatEndpointRequest(BaseModel):
    """Request body for POST /api/chat and POST /api/chat/stream."""

    question: str = Field(default="", max_length=5000)
    session_id: Optional[int] = None
    regulation_override: Optional[str] = Field(default=None, max_length=16)
    scope: Optional[str] = Field(default=None, max_length=32)
    regulations: Optional[List[str]] = None
    detail_level: Literal["short", "detailed"] = "short"
    mode: Literal["auto", "regulation", "document", "code", "placement"] = "auto"
    code_solution_mode: Literal["auto", "hint", "full"] = "auto"


class FeedbackRequest(BaseModel):
    """Request body for POST /api/chat/feedback."""

    session_id: Optional[int] = None
    question: str = Field(..., min_length=1, max_length=1000)
    answer_excerpt: Optional[str] = Field(default="", max_length=500)
    rating: Literal["up", "down"]
    mode: Optional[str] = Field(default="auto", max_length=32)


class SessionCreateRequest(BaseModel):
    """Request body for POST /api/chat/sessions."""

    title: str = Field(default="Academic Query Session", min_length=1, max_length=255)
    regulation: Optional[str] = Field(default=None, max_length=16)


def _check_ollama_status() -> str:
    """Return 'online' if Ollama responds, otherwise 'offline'."""
    try:
        with httpx.Client(timeout=2.5) as client:
            resp = client.get(f"{settings.OLLAMA_HOST}/api/tags")
            if resp.status_code == 200:
                return "online"
    except httpx.HTTPError:
        pass
    return "offline"


def _atomic_write_json(path: Path, data: Dict[str, Any]) -> None:
    """Atomically write JSON to disk using a temporary file and os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def _validate_regulation_override(reg: Optional[str]) -> Optional[str]:
    """Validate regulation_override against known supported regulations."""
    if reg is None or not reg.strip():
        return None
    reg_upper = reg.strip().upper()
    supported = get_supported_regulations()
    if reg_upper not in supported:
        raise APIError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported regulation '{reg_upper}'. Supported: {supported}",
            code="INVALID_REGULATION",
        )
    return reg_upper


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize DB, seed demo users, load supersession graph, warm embedder, check Ollama."""
    print(
        "[AcadGuard Storage Paths]\n"
        f"  SQLite DB    : {settings.SQLITE_DB_PATH} (URL={settings.DATABASE_URL})\n"
        f"  chroma_db/   : {settings.CHROMA_DIR}\n"
        f"  raw_pdfs/    : {settings.PDFS_DIR}\n"
        f"  user_uploads/: {settings.USER_UPLOADS_DIR}\n"
        f"  generated/   : {settings.GENERATED_DIR}"
    )
    init_db()
    db = SessionLocal()
    try:
        seed_demo_users(db)
        cleanup_expired_uploads(db)
        cleanup_expired_artifacts(db)
    finally:
        db.close()

    reload_graph()
    get_embedder()
    get_reranker(settings.RERANKER_MODEL)
    get_chroma_collection()
    get_user_docs_collection()

    ollama_status = _check_ollama_status()
    if ollama_status != "online":
        logger.warning(
            "Ollama is offline at %s; TwoGateRAG will use extractive fallback.",
            settings.OLLAMA_HOST,
        )
    else:
        try:
            with httpx.Client(timeout=15.0) as client:
                client.post(
                    f"{settings.OLLAMA_HOST}/api/generate",
                    json={
                        "model": settings.OLLAMA_MODEL,
                        "prompt": "Hi",
                        "stream": False,
                        "keep_alive": settings.OLLAMA_KEEP_ALIVE,
                        "options": {
                            "num_ctx": settings.OLLAMA_NUM_CTX,
                            "num_predict": 4,
                            "num_thread": settings.OLLAMA_NUM_THREAD,
                        },
                    },
                )
        except httpx.HTTPError:
            pass
    yield


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(staff_router)
app.include_router(placement_router)


@app.exception_handler(APIError)
async def api_error_handler(_request: Request, exc: APIError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.detail, "code": exc.code},
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(_request: Request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": str(exc.detail), "code": f"HTTP_{exc.status_code}"},
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled server error: %s", exc)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal server error.", "code": "INTERNAL_ERROR"},
    )


@app.get("/api/health")
def health_check(db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Check SQLite DB, ChromaDB chunks, Ollama status, and NetworkX graph."""
    db_status = "ok"
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        db_status = "error"

    chunks = get_chunk_counts()
    return {
        "status": "ok" if db_status == "ok" else "degraded",
        "db": db_status,
        "chroma_chunks": chunks,
        "ollama": _check_ollama_status(),
        "graph": {
            "nodes": graph_pruner.graph.number_of_nodes(),
            "edges": graph_pruner.graph.number_of_edges(),
        },
    }


@app.get("/api/health/perf")
def health_perf() -> Dict[str, Any]:
    """Return loaded Ollama model status, process RAM usage, and last 20 latency breakdowns."""
    loaded_models: List[Dict[str, Any]] = []
    ollama_online = False
    try:
        with httpx.Client(timeout=settings.OLLAMA_CONNECT_TIMEOUT) as client:
            resp = client.get(f"{settings.OLLAMA_HOST}/api/ps")
            if resp.status_code == 200:
                ollama_online = True
                loaded_models = resp.json().get("models", [])
    except httpx.HTTPError:
        pass

    proc = psutil.Process(os.getpid())
    ram_mb = round(proc.memory_info().rss / (1024 * 1024), 2)
    return {
        "ollama_online": ollama_online,
        "configured_model": settings.OLLAMA_MODEL,
        "model_loaded": any(
            settings.OLLAMA_MODEL in m.get("name", "") for m in loaded_models
        ),
        "loaded_models": [
            {"name": m.get("name"), "size_vram": m.get("size_vram"), "expires_at": m.get("expires_at")}
            for m in loaded_models
        ],
        "ram_use_mb": ram_mb,
        "last_20_breakdowns": list(PERF_HISTORY),
    }


@app.get("/api/cohort/detect")
def detect_cohort(regd_no: str = Query(..., min_length=1)) -> Dict[str, Any]:
    """Public endpoint to auto-detect cohort regulation & entry type from Regd. No."""
    return parse_regd_no(regd_no)


@app.post("/api/auth/signup", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def signup(payload: SignupRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Register a student account with auto-detected cohort & optional override."""
    regd_no = payload.regd_no.strip().upper()
    if db.query(User).filter(User.regd_no == regd_no).first() is not None:
        raise APIError(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Student account for {regd_no} already exists.",
            code="ACCOUNT_EXISTS",
        )

    parsed = parse_regd_no(regd_no)
    if payload.regulation_override is not None and payload.regulation_override.strip():
        raise APIError(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Students cannot override their regulation; it is derived from Regd. No.",
            code="REGULATION_LOCKED",
        )
    if not parsed["valid"]:
        raise APIError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=parsed["message"],
            code="INVALID_REGD_NO",
        )

    regulation = parsed["regulation"]
    user = User(
        regd_no=regd_no,
        email=None,
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        role="student",
        regulation=regulation,
        entry_type=parsed["entry_type"] or "regular",
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    token = create_access_token(user)
    return TokenResponse(access_token=token, user=to_user_profile(user))


@app.post("/api/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    """Authenticate student (by regd_no) or Exam Branch admin (by email)."""
    raw_id = payload.identifier.strip()
    if "@" in raw_id:
        user = db.query(User).filter(User.email == raw_id.lower()).first()
    else:
        user = db.query(User).filter(User.regd_no == raw_id.upper()).first()

    if user is None or not verify_password(payload.password, user.hashed_password):
        raise APIError(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials.",
            code="INVALID_CREDENTIALS",
        )

    token = create_access_token(user)
    return TokenResponse(access_token=token, user=to_user_profile(user))


@app.get("/api/auth/me", response_model=UserProfile)
def get_me(current_user: User = Depends(get_current_user)) -> UserProfile:
    """Return authenticated user profile."""
    return to_user_profile(current_user)


@app.put("/api/auth/profile", response_model=UserProfile)
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfile:
    """Update user's full_name; reject regulation/entry_type changes from students."""
    if current_user.role == "student" and (
        payload.regulation is not None or payload.entry_type is not None
    ):
        raise APIError(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                "Student regulation and entry type are locked to your Regd. No. "
                "Ask the Exam Branch or HOD to correct your profile."
            ),
            code="REGULATION_LOCKED",
        )
    if payload.regulation is not None and current_user.role != "student":
        current_user.regulation = _validate_regulation_override(payload.regulation)
    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()
    db.commit()
    db.refresh(current_user)
    return to_user_profile(current_user)


@app.post("/api/chat/sessions", status_code=status.HTTP_201_CREATED)
def create_chat_session(
    payload: SessionCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Create a new chat session owned by current_user."""
    reg = _validate_regulation_override(payload.regulation) or current_user.regulation
    session = ChatSession(
        user_id=current_user.id,
        title=payload.title.strip(),
        regulation=reg,
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return {
        "id": session.id,
        "user_id": session.user_id,
        "title": session.title,
        "regulation": session.regulation,
        "created_at": session.created_at.isoformat(),
    }


@app.get("/api/chat/sessions")
def list_chat_sessions(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    """List chat sessions belonging only to current_user."""
    sessions = (
        db.query(ChatSession)
        .filter(ChatSession.user_id == current_user.id)
        .order_by(ChatSession.created_at.desc())
        .all()
    )
    return [
        {
            "id": s.id,
            "user_id": s.user_id,
            "title": s.title,
            "regulation": s.regulation,
            "created_at": s.created_at.isoformat(),
        }
        for s in sessions
    ]


def _get_owned_session(session_id: int, current_user: User, db: Session) -> ChatSession:
    """Fetch a ChatSession ensuring ownership by current_user."""
    session = db.query(ChatSession).filter(ChatSession.id == session_id).first()
    if session is None:
        raise APIError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Chat session {session_id} not found.",
            code="SESSION_NOT_FOUND",
        )
    if session.user_id != current_user.id:
        raise APIError(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to another user's chat session.",
            code="SESSION_FORBIDDEN",
        )
    return session


@app.get("/api/chat/sessions/{session_id}")
def get_chat_session(
    session_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Retrieve a single owned chat session and its persisted messages."""
    session = _get_owned_session(session_id, current_user, db)
    messages = (
        db.query(ChatMessage)
        .filter(ChatMessage.session_id == session.id)
        .order_by(ChatMessage.id.asc())
        .all()
    )
    return {
        "id": session.id,
        "title": session.title,
        "regulation": session.regulation,
        "created_at": session.created_at.isoformat(),
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "citations": json.loads(m.citations_json) if m.citations_json else [],
                "audit_log": json.loads(m.audit_log_json) if m.audit_log_json else None,
                "created_at": m.created_at.isoformat(),
            }
            for m in messages
        ],
    }


@app.delete("/api/chat/sessions/{session_id}")
def delete_chat_session(
    session_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Delete an owned chat session, its messages, and its private uploads."""
    session = _get_owned_session(session_id, current_user, db)
    delete_session_uploads(session_id=session.id, user_id=current_user.id, db=db)
    db.query(ChatMessage).filter(ChatMessage.session_id == session.id).delete()
    db.delete(session)
    db.commit()
    return {"deleted": True, "session_id": session_id}


@app.post("/api/files/upload", status_code=status.HTTP_201_CREATED)
async def upload_user_file(
    file: UploadFile = File(...),
    session_id: int = Form(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Upload a private temporary PDF/DOCX/TXT scoped to user_id and session_id."""
    _get_owned_session(session_id, current_user, db)
    content = await file.read()
    row = await run_in_threadpool(
        save_and_index_user_file,
        filename=file.filename or "upload.txt",
        content=content,
        user_id=current_user.id,
        session_id=session_id,
        db=db,
    )
    return {
        "id": row.id,
        "session_id": row.session_id,
        "filename": row.filename,
        "file_type": row.file_type,
        "chunk_count": row.chunk_count,
        "expires_at": row.expires_at.isoformat(),
        "notice": (
            f"Private to your session. Automatically deleted when you delete the "
            f"session or after {settings.USER_UPLOAD_TTL_DAYS} days."
        ),
    }


@app.get("/api/files")
def list_user_files(
    session_id: Optional[int] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[Dict[str, Any]]:
    """List private uploaded files belonging to current_user."""
    cleanup_expired_uploads(db)
    query = db.query(UserUpload).filter(UserUpload.user_id == current_user.id)
    if session_id is not None:
        query = query.filter(UserUpload.session_id == session_id)
    rows = query.order_by(UserUpload.created_at.desc()).all()
    return [
        {
            "id": r.id,
            "session_id": r.session_id,
            "filename": r.filename,
            "file_type": r.file_type,
            "chunk_count": r.chunk_count,
            "expires_at": r.expires_at.isoformat(),
        }
        for r in rows
    ]


@app.delete("/api/files/{file_id}")
def remove_user_file(
    file_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Delete an owned uploaded file from disk, user_docs Chroma, and SQLite."""
    row = db.query(UserUpload).filter(UserUpload.id == file_id).first()
    if row is None:
        raise APIError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"File {file_id} not found.",
            code="FILE_NOT_FOUND",
        )
    if row.user_id != current_user.id:
        raise APIError(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to another user's uploaded file.",
            code="FILE_FORBIDDEN",
        )
    delete_user_file(row, db)
    return {"deleted": True, "id": file_id}


class GeneratePdfRequest(BaseModel):
    template: str = Field(default="summary", max_length=64)
    title: str = Field(..., min_length=2, max_length=200)
    content: str = Field(..., min_length=2, max_length=15000)
    details: Dict[str, Any] = Field(default_factory=dict)


class GenerateImageRequest(BaseModel):
    chart_type: str = Field(default="study_timeline", max_length=64)
    title: str = Field(..., min_length=2, max_length=200)
    data: Dict[str, Any] = Field(default_factory=dict)
    steps: List[str] = Field(default_factory=list)


@app.post("/api/generate/pdf", status_code=status.HTTP_201_CREATED)
async def create_generated_pdf(
    payload: GeneratePdfRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Generate an offline ReportLab PDF pre-filled with the user's profile."""
    row = await run_in_threadpool(
        generate_pdf_artifact,
        template=payload.template,
        title=payload.title,
        content=payload.content,
        details=payload.details,
        user=current_user,
        db=db,
    )
    return {
        "id": row.id,
        "filename": row.filename,
        "artifact_type": row.artifact_type,
        "download_url": f"/api/generate/download/{row.id}",
        "expires_at": row.expires_at.isoformat(),
    }


@app.post("/api/generate/image", status_code=status.HTTP_201_CREATED)
async def create_generated_image(
    payload: GenerateImageRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Generate an offline Matplotlib chart or Pillow diagram PNG."""
    row = await run_in_threadpool(
        generate_image_artifact,
        chart_type=payload.chart_type,
        title=payload.title,
        data=payload.data,
        steps=payload.steps,
        user=current_user,
        db=db,
    )
    return {
        "id": row.id,
        "filename": row.filename,
        "artifact_type": row.artifact_type,
        "download_url": f"/api/generate/download/{row.id}",
        "expires_at": row.expires_at.isoformat(),
    }


@app.get("/api/generate/download/{artifact_id}")
def download_generated_artifact(
    artifact_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FileResponse:
    """Authenticated, ownership-checked, path-traversal-safe artifact download."""
    cleanup_expired_artifacts(db)
    row = db.query(GeneratedArtifact).filter(GeneratedArtifact.id == artifact_id).first()
    if row is None:
        raise APIError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Artifact {artifact_id} not found or expired.",
            code="ARTIFACT_NOT_FOUND",
        )
    if row.user_id != current_user.id:
        raise APIError(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied to another user's generated artifact.",
            code="ARTIFACT_FORBIDDEN",
        )
    safe_path = resolve_safe_artifact_path(current_user.id, row.file_path)
    if not safe_path.exists():
        raise APIError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Artifact file no longer exists on disk.",
            code="ARTIFACT_MISSING",
        )
    media = "application/pdf" if row.artifact_type == "pdf" else "image/png"
    return FileResponse(path=str(safe_path), filename=row.filename, media_type=media)


def _enforce_chat_regulation_override(
    current_user: User,
    requested_override: Optional[str],
    scope: Optional[str] = None,
    regulations: Optional[List[str]] = None,
) -> Optional[str]:
    """Enforce student cohort lock (403 REGULATION_LOCKED on any override/scope/regulations)."""
    if current_user.role == "student" and (
        (requested_override is not None and requested_override.strip())
        or (scope is not None and scope.strip())
        or (regulations is not None and len(regulations) > 0)
    ):
        raise APIError(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=(
                f"Account is locked to {current_user.regulation}. "
                "Students cannot override regulation or pass staff scope parameters."
            ),
            code="REGULATION_LOCKED",
        )
    return _validate_regulation_override(requested_override)


@app.post("/api/chat", response_model=ChatQueryResponse)
async def chat_query(
    payload: ChatEndpointRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatQueryResponse:
    """Execute Two-Gate RAG query in threadpool using profile regulation or override."""
    if payload.session_id is not None:
        _get_owned_session(payload.session_id, current_user, db)

    override = _enforce_chat_regulation_override(
        current_user,
        payload.regulation_override,
        scope=payload.scope,
        regulations=payload.regulations,
    )
    return await run_in_threadpool(
        two_gate_rag.query,
        query=payload.question,
        regulation=override,
        user=current_user,
        user_identifier=current_user.regd_no or current_user.email or str(current_user.id),
        user_id=current_user.id,
        session_id=payload.session_id,
        db=db,
        detail_level=payload.detail_level,
        mode=payload.mode,
        code_solution_mode=payload.code_solution_mode,
    )


@app.post("/api/chat/stream")
def chat_stream(
    payload: ChatEndpointRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """Stream Two-Gate RAG status & tokens over SSE and finish with citations + audit log."""
    if payload.session_id is not None:
        _get_owned_session(payload.session_id, current_user, db)

    override = _enforce_chat_regulation_override(
        current_user,
        payload.regulation_override,
        scope=payload.scope,
        regulations=payload.regulations,
    )

    def event_generator() -> Generator[str, None, None]:
        for evt in two_gate_rag.stream_query(
            query=payload.question,
            regulation=override,
            user=current_user,
            user_identifier=current_user.regd_no or current_user.email or str(current_user.id),
            user_id=current_user.id,
            session_id=payload.session_id,
            db=db,
            detail_level=payload.detail_level,
            mode=payload.mode,
            code_solution_mode=payload.code_solution_mode,
        ):
            yield f"data: {json.dumps(evt)}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.post("/api/chat/feedback", status_code=status.HTTP_201_CREATED)
def submit_chat_feedback(
    payload: FeedbackRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Save thumbs-up / thumbs-down feedback on an assistant answer for analytics."""
    row = MessageFeedback(
        user_id=current_user.id,
        session_id=payload.session_id,
        question=payload.question[:1000],
        answer_excerpt=(payload.answer_excerpt or "")[:500],
        rating=payload.rating,
        mode=payload.mode,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return {"id": row.id, "rating": row.rating}


@app.post("/api/admin/documents", response_model=DocumentListItem, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    regulation: str = Form(...),
    doc_type: str = Form("circular"),
    title: str = Form(...),
    doc_id: Optional[str] = Form(None),
    supersedes_clause_id: Optional[str] = Form(None),
    _admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
) -> DocumentListItem:
    """Admin-only PDF upload -> save to raw_pdfs/ -> ingest -> Document row."""
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise APIError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .pdf files are accepted.",
            code="INVALID_FILE_TYPE",
        )

    content = await file.read()
    if len(content) == 0 or len(content) > MAX_PDF_BYTES:
        raise APIError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"PDF size must be between 1 byte and {MAX_PDF_BYTES // (1024 * 1024)} MB.",
            code="INVALID_FILE_SIZE",
        )
    if not content.startswith(b"%PDF-"):
        raise APIError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is not a valid PDF document.",
            code="INVALID_PDF_HEADER",
        )

    clean_type = doc_type.strip().lower()
    if clean_type not in {"regulation", "circular"}:
        raise APIError(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="doc_type must be 'regulation' or 'circular'.",
            code="INVALID_DOC_TYPE",
        )

    raw_doc_id = doc_id or Path(file.filename).stem
    safe_doc_id = re.sub(r"[^A-Za-z0-9_\-]", "_", raw_doc_id.strip().upper())
    reg_upper = regulation.strip().upper()
    add_supported_regulation(reg_upper)

    settings.PDFS_DIR.mkdir(parents=True, exist_ok=True)
    target_path = settings.PDFS_DIR / f"{safe_doc_id}.pdf"
    target_path.write_bytes(content)

    record = ingest_pdf(
        pdf_path=target_path,
        doc_id=safe_doc_id,
        title=title.strip(),
        regulation=reg_upper,
        doc_type=clean_type,
        uploaded_by=_admin.email or "admin@college.edu",
        db=db,
        supersedes_clause_id=supersedes_clause_id.strip() if supersedes_clause_id else None,
    )
    return DocumentListItem.model_validate(record)


@app.get("/api/admin/documents", response_model=List[DocumentListItem])
def list_documents(
    _staff: User = Depends(require_roles("faculty", "hod", "admin")),
    db: Session = Depends(get_db),
) -> List[DocumentListItem]:
    """List all ingested regulation and circular documents (faculty/hod/admin)."""
    rows = db.query(Document).order_by(Document.created_at.desc()).all()
    return [DocumentListItem.model_validate(r) for r in rows]


@app.delete("/api/admin/documents/{doc_row_id}")
def remove_document(
    doc_row_id: int,
    _admin: User = Depends(require_role("admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Delete a document's PDF file, SQLite row, and ChromaDB chunks."""
    record = db.query(Document).filter(Document.id == doc_row_id).first()
    if record is None:
        raise APIError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document {doc_row_id} not found.",
            code="DOCUMENT_NOT_FOUND",
        )

    pdf_path = settings.PDFS_DIR / record.filename
    if pdf_path.exists():
        pdf_path.unlink()

    removed_chunks = delete_document(record.doc_id)
    doc_id = record.doc_id
    db.delete(record)
    db.commit()
    return {"deleted": True, "id": doc_row_id, "doc_id": doc_id, "chunks_removed": removed_chunks}


@app.get("/api/admin/supersessions")
def get_supersessions(
    _staff: User = Depends(require_roles("faculty", "hod", "admin")),
) -> Dict[str, Any]:
    """Return nodes and edges of the NetworkX supersession graph (faculty/hod/admin)."""
    return {
        "nodes": graph_pruner.raw_data.get("nodes", {}),
        "edges": graph_pruner.raw_data.get("edges", []),
    }


@app.post("/api/admin/supersessions", status_code=status.HTTP_201_CREATED)
def add_supersession(
    payload: CircularSupersessionInput,
    _admin: User = Depends(require_role("admin")),
) -> Dict[str, Any]:
    """Atomically update supersession_map.json with a SUPERSEDES edge and reload graph."""
    data = json.loads(json.dumps(graph_pruner.raw_data))
    nodes = data.setdefault("nodes", {})
    edges = data.setdefault("edges", [])
    reg_upper = payload.regulation.strip().upper()

    nodes[payload.source_clause_id] = {
        "id": payload.source_clause_id,
        "title": payload.source_title or payload.source_clause_id,
        "regulation": reg_upper,
        "type": "circular",
        "effective_date": payload.effective_date,
        "status": "active",
    }
    if payload.target_clause_id in nodes:
        nodes[payload.target_clause_id]["status"] = "superseded"
    else:
        nodes[payload.target_clause_id] = {
            "id": payload.target_clause_id,
            "title": payload.target_clause_id,
            "regulation": reg_upper,
            "type": "regulation",
            "effective_date": "",
            "status": "superseded",
        }

    if not any(
        e["source"] == payload.source_clause_id and e["target"] == payload.target_clause_id
        for e in edges
    ):
        edges.append(
            {
                "source": payload.source_clause_id,
                "target": payload.target_clause_id,
                "relation": "SUPERSEDES",
                "reason": payload.reason.strip(),
                "effective_date": payload.effective_date.strip(),
            }
        )

    _atomic_write_json(settings.SUPERSESSION_MAP_PATH, data)
    reload_graph()
    return {
        "nodes": graph_pruner.raw_data.get("nodes", {}),
        "edges": graph_pruner.raw_data.get("edges", []),
    }


@app.delete("/api/admin/supersessions")
def delete_supersession(
    source: str = Query(..., min_length=1),
    target: str = Query(..., min_length=1),
    _admin: User = Depends(require_role("admin")),
) -> Dict[str, Any]:
    """Atomically remove a SUPERSEDES edge from supersession_map.json and reload graph."""
    data = json.loads(json.dumps(graph_pruner.raw_data))
    edges = data.get("edges", [])
    remaining = [
        e for e in edges if not (e.get("source") == source and e.get("target") == target)
    ]
    if len(remaining) == len(edges):
        raise APIError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Supersession edge {source} -> {target} not found.",
            code="SUPERSESSION_NOT_FOUND",
        )

    data["edges"] = remaining
    nodes = data.get("nodes", {})
    if target in nodes and not any(e.get("target") == target for e in remaining):
        nodes[target]["status"] = "active"

    _atomic_write_json(settings.SUPERSESSION_MAP_PATH, data)
    reload_graph()
    return {
        "deleted": True,
        "source": source,
        "target": target,
        "edges": graph_pruner.raw_data.get("edges", []),
    }


@app.get("/api/admin/faq")
def list_admin_faqs(
    regulation: Optional[str] = Query(default=None),
    status_filter: Optional[str] = Query(default=None, alias="status"),
    _admin: User = Depends(require_roles("admin")),
) -> List[Dict[str, Any]]:
    """List Verified FAQ entries for Exam Branch review (admin only)."""
    entries = load_faq_entries()
    if regulation:
        reg_up = regulation.strip().upper()
        entries = [e for e in entries if str(e.get("regulation", "")).upper() == reg_up]
    if status_filter:
        st_low = status_filter.strip().lower()
        entries = [e for e in entries if str(e.get("status", "")).lower() == st_low]
    return entries


@app.post("/api/admin/faq", status_code=status.HTTP_201_CREATED)
def create_admin_faq(
    payload: FaqCreateRequest,
    _admin: User = Depends(require_roles("admin")),
) -> Dict[str, Any]:
    """Create a new FAQ draft and run deterministic PDF checks (admin only)."""
    entries = load_faq_entries()
    reg_up = payload.regulation.strip().upper()
    new_id = f"FAQ_{reg_up}_{len(entries) + 1:03d}"
    draft = {
        "id": new_id,
        "regulation": reg_up,
        "question": payload.question.strip(),
        "alt_phrasings": [a.strip() for a in payload.alt_phrasings if a.strip()],
        "answer": payload.answer.strip(),
        "source_clauses": [sc.model_dump() for sc in payload.source_clauses],
        "status": "draft",
        "verified_by": None,
        "verified_on": None,
    }
    checked = verify_faq_entry(draft)
    entries.append(checked)
    save_faq_entries(entries)
    return checked


@app.put("/api/admin/faq/{faq_id}")
def update_admin_faq(
    faq_id: str,
    payload: FaqUpdateRequest,
    admin: User = Depends(require_roles("admin")),
) -> Dict[str, Any]:
    """Approve, edit, or reject a Verified FAQ entry (admin only)."""
    entries = load_faq_entries()
    target_idx = next((i for i, e in enumerate(entries) if e.get("id") == faq_id), None)
    if target_idx is None:
        raise APIError(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"FAQ entry '{faq_id}' not found.",
            code="FAQ_NOT_FOUND",
        )

    entry = dict(entries[target_idx])
    if payload.action == "approve":
        entry["status"] = "verified"
        entry["verified_by"] = admin.email or admin.full_name
        entry["verified_on"] = datetime.now(timezone.utc).date().isoformat()
    elif payload.action == "reject":
        entry["status"] = "rejected"
        entry["verified_by"] = None
        entry["verified_on"] = None
    elif payload.action == "edit":
        if payload.question is not None:
            entry["question"] = payload.question.strip()
        if payload.alt_phrasings is not None:
            entry["alt_phrasings"] = [a.strip() for a in payload.alt_phrasings if a.strip()]
        if payload.answer is not None:
            entry["answer"] = payload.answer.strip()
        if payload.source_clauses is not None:
            entry["source_clauses"] = [sc.model_dump() for sc in payload.source_clauses]
        entry["status"] = "draft"
        entry["verified_by"] = None
        entry["verified_on"] = None
        entry = verify_faq_entry(entry)

    entries[target_idx] = entry
    save_faq_entries(entries)
    return entry


@app.get("/api/staff/cohort-lookup")
def staff_cohort_lookup(
    regd_no: str = Query(..., min_length=1),
    _staff: User = Depends(require_roles("faculty", "hod", "admin")),
) -> Dict[str, Any]:
    """Staff-only Regd. No. cohort lookup honoring lateral entry rules."""
    return parse_regd_no(regd_no)


@app.post("/api/staff/query", response_model=StaffQueryResponse)
def staff_query(
    payload: StaffScopeRequest,
    current_user: User = Depends(require_roles("faculty", "hod", "admin")),
    db: Session = Depends(get_db),
) -> StaffQueryResponse:
    """Execute Two-Gate RAG under explicit staff scope (single | compare | as_student)."""
    return execute_staff_query(payload=payload, current_user=current_user, db=db)


@app.get("/api/hod/analytics")
def hod_analytics(
    _hod_or_admin: User = Depends(require_roles("hod", "admin")),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Return system analytics and full audit logs for HOD and Admin roles."""
    return get_hod_analytics(db)
