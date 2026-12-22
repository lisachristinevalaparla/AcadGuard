"""Tests for Phase 7: Placement Coach (roles, PDF export, Python aptitude, mock interview, resume review, eligibility safety)."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app.database import Base, SessionLocal, User, UserUpload, engine, init_db, seed_demo_users
from app.placement_coach import (
    CAREER_DISCLAIMER,
    check_aptitude_answer,
    export_roadmap_pdf,
    generate_aptitude_question,
    get_role_roadmap,
    list_roles,
    review_uploaded_resume,
    start_mock_interview,
    submit_mock_answer,
)
from app.rag_pipeline import TwoGateRAG
from app.router import classify_intent


def test_roles_and_roadmaps_complete():
    """All 5 required roles exist with 4/8/12-week roadmaps and career disclaimer."""
    roles = list_roles()
    ids = {r["id"] for r in roles}
    assert ids == {
        "software_developer",
        "data_analyst",
        "qa_testing",
        "core_branches",
        "generic",
    }
    for rid in ids:
        for w in (4, 8, 12):
            rm = get_role_roadmap(rid, w)
            assert rm["weeks"] == w
            assert len(rm["plan"]) >= 3
            assert rm["disclaimer"] == CAREER_DISCLAIMER


def test_aptitude_computed_deterministically_in_python():
    """Aptitude questions and answers are computed in Python, never by the LLM."""
    for topic in ("percentages", "time_work", "speed_distance", "profit_loss", "series"):
        q = generate_aptitude_question(topic=topic, seed=42)
        assert q["computed_by"] == "python_deterministic"
        assert set(q["options"].keys()) == {"A", "B", "C", "D"}

        # Find the right option by checking each until is_correct is True
        results = [check_aptitude_answer(q["question_id"], opt) for opt in ("A", "B", "C", "D")]
        correct_ones = [r for r in results if r["is_correct"]]
        assert len(correct_ones) == 1
        assert correct_ones[0]["computed_by"] == "python_deterministic"


def test_mock_interview_one_question_at_a_time_and_summary():
    """Mock interview advances 1 question at a time and finishes with a rubric summary."""
    iv = start_mock_interview(user_id=999, role_id="software_developer")
    assert iv["question_number"] == 1
    assert iv["total_questions"] == 3
    assert iv["disclaimer"] == CAREER_DISCLAIMER

    with patch("app.placement_coach.httpx.Client", side_effect=RuntimeError("offline")):
        r1 = submit_mock_answer(
            iv["interview_id"],
            999,
            "A process has separate memory space while threads share memory with lower context switching.",
        )
        assert r1["completed"] is False
        assert r1["next_question_number"] == 2
        assert r1["evaluation"]["max_total"] == 30

        r2 = submit_mock_answer(iv["interview_id"], 999, "B-tree indexing speeds up SELECT but slows INSERT.")
        assert r2["completed"] is False
        assert r2["next_question_number"] == 3

        r3 = submit_mock_answer(iv["interview_id"], 999, "I diagnosed a race condition and fixed it with a lock.")
        assert r3["completed"] is True
        assert r3["summary"]["max_score"] == 90
        assert len(r3["summary"]["per_question"]) == 3


def test_roadmap_pdf_and_resume_review(tmp_path):
    """Exporting a roadmap PDF and reviewing an uploaded resume both succeed."""
    init_db()
    db = SessionLocal()
    seed_demo_users(db)
    try:
        student = db.query(User).filter(User.regd_no == "23FE1A0542").first()
        assert student is not None

        art = export_roadmap_pdf("data_analyst", 4, student, db)
        assert Path(art.file_path).exists()
        assert art.filename.endswith(".pdf")

        resume_path = tmp_path / "resume.txt"
        resume_path.write_text(
            "Skills: Python, SQL, pandas, Excel, Git.\nProject: Sales Dashboard in Power BI.",
            encoding="utf-8",
        )
        from datetime import datetime, timedelta, timezone

        up = UserUpload(
            user_id=student.id,
            session_id=1,
            filename="resume.txt",
            file_type="txt",
            file_path=str(resume_path),
            chunk_count=1,
            expires_at=datetime.now(timezone.utc) + timedelta(days=7),
        )
        db.add(up)
        db.commit()
        db.refresh(up)

        with patch("app.placement_coach.httpx.Client", side_effect=RuntimeError("offline")):
            rev = review_uploaded_resume(up.id, "data_analyst", student, db)
        assert rev["role_id"] == "data_analyst"
        assert len(rev["matched_skills"]) >= 2
        assert rev["disclaimer"] == CAREER_DISCLAIMER
    finally:
        db.close()


def test_placement_eligibility_routes_to_regulation_pipeline_only():
    """Questions about CGPA or backlog rules for placements MUST go through TwoGateRAG."""
    routed = classify_intent("What is the CGPA and backlog rule for placement eligibility?")
    assert routed["intent"] == "regulation"

    rag = TwoGateRAG()
    student = SimpleNamespace(
        id=1,
        regd_no="23FE1A0542",
        regulation="R23",
        entry_type="regular",
        role="student",
    )
    with patch.object(
        rag,
        "_call_ollama_sync",
        return_value=("CGPA and backlog promotion rules [R23_SEC_4_3].", None, 10.0, 20.0),
    ):
        resp = rag.query(
            query="What is the CGPA and backlog rule for placement eligibility?",
            user=student,
            mode="placement",
        )
    assert resp.audit_log.gate1.status == "LOCKED"
    assert resp.audit_log.gate1.regulation == "R23"
