"""FastAPI routes for Phase 7: Placement Coach (/api/placement/*)."""

from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.database import User, get_db
from app.placement_coach import (
    check_aptitude_answer,
    export_roadmap_pdf,
    generate_aptitude_question,
    get_role_roadmap,
    list_roles,
    review_uploaded_resume,
    start_mock_interview,
    submit_mock_answer,
)

router = APIRouter(prefix="/api/placement", tags=["placement"])


class RoadmapPdfRequest(BaseModel):
    role_id: str = Field(..., min_length=2, max_length=64)
    weeks: Literal[4, 8, 12] = 8


class AptitudeQuestionRequest(BaseModel):
    topic: Literal[
        "mixed", "percentages", "time_work", "speed_distance", "profit_loss", "series"
    ] = "mixed"
    seed: Optional[int] = None


class AptitudeCheckRequest(BaseModel):
    question_id: str = Field(..., min_length=4, max_length=64)
    selected_option: str = Field(..., min_length=1, max_length=2)


class InterviewStartRequest(BaseModel):
    role_id: str = Field(..., min_length=2, max_length=64)


class InterviewAnswerRequest(BaseModel):
    interview_id: str = Field(..., min_length=4, max_length=64)
    answer: str = Field(..., min_length=2, max_length=4000)


class ResumeReviewRequest(BaseModel):
    file_id: int
    role_id: str = Field(..., min_length=2, max_length=64)


@router.get("/roles")
def placement_roles(
    _current_user: User = Depends(get_current_user),
) -> List[Dict[str, Any]]:
    """Return supported placement roles, skills, topics, and projects."""
    return list_roles()


@router.get("/roadmap")
def placement_roadmap(
    role_id: str = Query(..., min_length=2, max_length=64),
    weeks: int = Query(default=8),
    _current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """Return a 4-, 8-, or 12-week roadmap for the requested role."""
    try:
        return get_role_roadmap(role_id=role_id, weeks=weeks)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/roadmap/pdf", status_code=status.HTTP_201_CREATED)
async def placement_roadmap_pdf(
    payload: RoadmapPdfRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Export the chosen placement roadmap as a pre-filled ReportLab PDF."""
    try:
        row = await run_in_threadpool(
            export_roadmap_pdf, payload.role_id, payload.weeks, current_user, db
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return {
        "id": row.id,
        "filename": row.filename,
        "download_url": f"/api/generate/download/{row.id}",
        "expires_at": row.expires_at.isoformat(),
    }


@router.post("/aptitude/question")
def placement_aptitude_question(
    payload: AptitudeQuestionRequest,
    _current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """Generate a Python-computed aptitude question."""
    return generate_aptitude_question(topic=payload.topic, seed=payload.seed)


@router.post("/aptitude/check")
def placement_aptitude_check(
    payload: AptitudeCheckRequest,
    _current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """Check an aptitude answer deterministically in Python."""
    try:
        return check_aptitude_answer(payload.question_id, payload.selected_option)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/interview/start")
def placement_interview_start(
    payload: InterviewStartRequest,
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """Start a 1-question-at-a-time mock interview session."""
    try:
        return start_mock_interview(current_user.id, payload.role_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/interview/answer")
async def placement_interview_answer(
    payload: InterviewAnswerRequest,
    current_user: User = Depends(get_current_user),
) -> Dict[str, Any]:
    """Score the current mock interview answer and advance or summarize."""
    try:
        return await run_in_threadpool(
            submit_mock_answer, payload.interview_id, current_user.id, payload.answer
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/resume/review")
async def placement_resume_review(
    payload: ResumeReviewRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Review an owned uploaded resume against target role requirements."""
    try:
        return await run_in_threadpool(
            review_uploaded_resume, payload.file_id, payload.role_id, current_user, db
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
