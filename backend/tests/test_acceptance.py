"""Acceptance test suite covering isolation, routing, Latin-only output, and PDF Regd. No."""

import re
from unittest.mock import MagicMock, patch

import fitz
from fastapi.testclient import TestClient

from app.auth import create_access_token
from app.database import SessionLocal, User, init_db, seed_demo_users
from app.generator import generate_pdf_artifact
from app.ingest import get_chroma_collection
from app.main import app
from app.rag_pipeline import TwoGateRAG, _RETRIEVAL_CACHE, _strip_non_latin
from app.router import classify_intent
from app.user_docs import answer_document_query, delete_user_file, save_and_index_user_file

NON_LATIN_RE = re.compile(r"[\u0400-\u04ff\u0600-\u06ff\u0900-\u097f\u4e00-\u9fff]")


def test_no_cross_regulation_leakage_with_cache():
    """R23 never sees R20 chunks even with caching enabled and R20 mentioned in query."""
    _RETRIEVAL_CACHE._store.clear()
    rag = TwoGateRAG()
    q = "What is the maximum duration to complete the B.Tech program under R20?"

    with patch.object(
        rag,
        "_call_ollama_sync",
        return_value=("Grounded answer.", None, 10.0, 20.0),
    ):
        r23 = rag.query(query=q, regulation="R23")
        r20 = rag.query(query=q, regulation="R20")

    assert r23.audit_log.gate1.regulation == "R23"
    assert r20.audit_log.gate1.regulation == "R20"
    assert all(c.regulation == "R23" for c in r23.citations)
    assert all(c.regulation == "R20" for c in r20.citations)

    cache_regs = {k[1] for k in _RETRIEVAL_CACHE._store.keys()}
    assert "R23" in cache_regs and "R20" in cache_regs


def test_user_isolation_and_regulation_collection_unchanged():
    """User A's uploads are invisible to User B, and regulation collection count is unchanged."""
    init_db()
    db = SessionLocal()
    seed_demo_users(db)
    try:
        user_a = db.query(User).filter(User.regd_no == "23FE1A0542").first()
        user_b = db.query(User).filter(User.regd_no == "26FE1A0501").first()
        assert user_a is not None and user_b is not None

        reg_count_before = get_chroma_collection().count()

        row = save_and_index_user_file(
            user_id=user_a.id,
            session_id=9001,
            filename="secret_notes.txt",
            content=b"Top secret placement notes for user A only: AlphaProject123.",
            db=db,
        )
        reg_count_after = get_chroma_collection().count()
        assert reg_count_after == reg_count_before

        # User B querying user_docs with User A's session_id gets nothing
        ans_b, cites_b, _, _ = answer_document_query(
            query="What is in secret_notes?",
            user_id=user_b.id,
            session_id=9001,
            detail_level="short",
            db=db,
        )
        assert "AlphaProject123" not in ans_b
        assert cites_b == []

        # User B cannot delete User A's file via API
        client = TestClient(app)
        tok_b = create_access_token(user_b)
        del_resp = client.delete(
            f"/api/files/{row.id}",
            headers={"Authorization": f"Bearer {tok_b}"},
        )
        assert del_resp.status_code == 403

        # Cleanup
        delete_user_file(row, db)
    finally:
        db.close()


def test_rules_questions_never_route_to_general():
    """Regulation/exam questions always route to regulation or mixed, never general."""
    rule_queries = [
        "What is the minimum attendance required?",
        "How do I apply for condonation?",
        "What are the credit promotion rules from 2nd year to 3rd year?",
        "How many backlogs are allowed for placement eligibility CGPA?",
        "What is the supplementary exam fee and grading rule?",
    ]
    for q in rule_queries:
        routed = classify_intent(q)
        assert routed["intent"] in {"regulation", "mixed"}, f"{q} -> {routed}"


def test_outputs_contain_no_non_latin_characters():
    """Post-processing strips non-Latin scripts and RAG output is Latin-only."""
    cleaned = _strip_non_latin("Hello 你好 мир नमस्ते world!")
    assert not NON_LATIN_RE.search(cleaned)

    rag = TwoGateRAG()
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "message": {"content": "Use 75% attendance rule 你好 [CIRC_2025_04]."}
    }
    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.post.return_value = mock_resp

    with patch("app.rag_pipeline.httpx.Client", return_value=mock_client):
        resp = rag.query(query="What is the minimum attendance required?", regulation="R23")
    assert not NON_LATIN_RE.search(resp.answer)


def test_generated_pdf_contains_correct_regd_no():
    """Generated PDFs embed the student's exact Regd. No. and regulation."""
    init_db()
    db = SessionLocal()
    seed_demo_users(db)
    try:
        student = db.query(User).filter(User.regd_no == "23FE1A0542").first()
        art = generate_pdf_artifact(
            template="condonation",
            title="Attendance Condonation Request",
            content="Requesting medical condonation for semester attendance.",
            details={},
            user=student,
            db=db,
        )
        doc = fitz.open(art.file_path)
        full_text = "\n".join(page.get_text() for page in doc)
        doc.close()
        assert "23FE1A0542" in full_text
        assert "R23" in full_text
    finally:
        db.close()
