"""Pytest suite for private student file uploads, user_docs isolation, and cleanup."""

import io
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app.ingest import get_chunk_counts
from app.main import app


def _blank_scanned_pdf() -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.showPage()
    c.save()
    return buf.getvalue()


def _text_pdf(text: str) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawString(72, 750, text)
    c.save()
    return buf.getvalue()


def test_user_uploads_isolation_scanned_pdf_and_cleanup(monkeypatch):
    from app import user_docs

    monkeypatch.setattr(
        user_docs,
        "_ollama_generate_short",
        lambda prompt, system, num_predict=260: (
            "Summary: Binary trees have O(log n) average search (p.1).",
            None,
        ),
    )

    before_reg_counts = get_chunk_counts()

    with TestClient(app) as client:
        tok_r23 = client.post(
            "/api/auth/login",
            json={"identifier": "23FE1A0542", "password": "student123"},
        ).json()["access_token"]
        tok_r26 = client.post(
            "/api/auth/login",
            json={"identifier": "26FE1A0501", "password": "student123"},
        ).json()["access_token"]

        h23 = {"Authorization": f"Bearer {tok_r23}"}
        h26 = {"Authorization": f"Bearer {tok_r26}"}

        sess = client.post(
            "/api/chat/sessions", json={"title": "DSA Notes"}, headers=h23
        )
        assert sess.status_code == 201
        sid = sess.json()["id"]

        # 1. Scanned PDF (no text layer) -> clean 400
        scanned = client.post(
            "/api/files/upload",
            files={"file": ("scan.pdf", _blank_scanned_pdf(), "application/pdf")},
            data={"session_id": str(sid)},
            headers=h23,
        )
        assert scanned.status_code == 400
        assert "scanned" in scanned.json()["detail"].lower()

        # 2. Valid PDF upload -> indexed into user_docs
        up_pdf = client.post(
            "/api/files/upload",
            files={
                "file": (
                    "notes.pdf",
                    _text_pdf("Binary search trees support O(log n) lookup."),
                    "application/pdf",
                )
            },
            data={"session_id": str(sid)},
            headers=h23,
        )
        assert up_pdf.status_code == 201
        fid = up_pdf.json()["id"]
        assert "private" in up_pdf.json()["notice"].lower()

        # 3. Regulation collection untouched
        assert get_chunk_counts() == before_reg_counts

        # 4. Cross-user isolation: R26 user cannot list or delete R23 user's file
        assert client.get("/api/files", headers=h26).json() == []
        assert client.delete(f"/api/files/{fid}", headers=h26).status_code == 403

        # 5. Document Q&A with page citations
        qa = client.post(
            "/api/chat",
            json={
                "question": "Summarize my uploaded notes",
                "session_id": sid,
                "mode": "document",
            },
            headers=h23,
        )
        assert qa.status_code == 200
        body = qa.json()
        assert "Binary trees" in body["answer"]
        assert body["citations"][0]["doc_type"] == "user_document"
        assert body["citations"][0]["page"] == 1

        # 6. Deleting session auto-deletes uploaded files
        del_sess = client.delete(f"/api/chat/sessions/{sid}", headers=h23)
        assert del_sess.status_code == 200
        assert client.get("/api/files", params={"session_id": sid}, headers=h23).json() == []
