"""End-to-end API test suite for AcadGuard AI FastAPI routes."""

import io
import json
from fastapi.testclient import TestClient
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app.main import app


def _make_sample_pdf_bytes(text: str) -> bytes:
    """Create a valid in-memory PDF for upload testing."""
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.drawString(72, 750, text)
    c.save()
    return buf.getvalue()


def _login(client: TestClient, identifier: str, password: str) -> str:
    resp = client.post(
        "/api/auth/login",
        json={"identifier": identifier, "password": password},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["access_token"]


def test_full_api_end_to_end():
    with TestClient(app) as client:
        # 1. Health
        health = client.get("/api/health")
        assert health.status_code == 200
        hdata = health.json()
        assert hdata["db"] == "ok"
        assert hdata["graph"]["nodes"] >= 6
        assert hdata["graph"]["edges"] >= 0

        # 2. Public Cohort Detect
        detect = client.get("/api/cohort/detect", params={"regd_no": "24FE5A4210"})
        assert detect.status_code == 200
        assert detect.json()["regulation"] == "R23"
        assert detect.json()["entry_type"] == "lateral"

        # 3. Signup (student only) + duplicate check
        signup = client.post(
            "/api/auth/signup",
            json={
                "regd_no": "25FE1A0599",
                "full_name": "Test Student",
                "password": "password123",
            },
        )
        assert signup.status_code in (201, 409)
        if signup.status_code == 201:
            assert signup.json()["user"]["regulation"] == "R23"

        # 4. Login as 23FE1A0542, 26FE1A0501, admin@college.edu
        tok_r23 = _login(client, "23FE1A0542", "student123")
        tok_r26 = _login(client, "26FE1A0501", "student123")
        tok_admin = _login(client, "admin@college.edu", "admin123")

        h_r23 = {"Authorization": f"Bearer {tok_r23}"}
        h_r26 = {"Authorization": f"Bearer {tok_r26}"}
        h_admin = {"Authorization": f"Bearer {tok_admin}"}

        # 5. Auth /me and PUT /auth/profile
        me = client.get("/api/auth/me", headers=h_r23)
        assert me.status_code == 200
        assert me.json()["regd_no"] == "23FE1A0542"

        bad_prof = client.put(
            "/api/auth/profile",
            json={"regulation": "R99"},
            headers=h_r23,
        )
        assert bad_prof.status_code == 403
        assert bad_prof.json()["code"] == "REGULATION_LOCKED"

        ok_prof = client.put(
            "/api/auth/profile",
            json={"full_name": "Aarav Sharma"},
            headers=h_r23,
        )
        assert ok_prof.status_code == 200

        # 6. Chat sessions + ownership isolation
        sess = client.post(
            "/api/chat/sessions",
            json={"title": "R23 Attendance Check"},
            headers=h_r23,
        )
        assert sess.status_code == 201
        sess_id = sess.json()["id"]

        listed = client.get("/api/chat/sessions", headers=h_r23)
        assert listed.status_code == 200
        assert any(s["id"] == sess_id for s in listed.json())

        # R26 student cannot access R23 student's session
        forbidden_sess = client.get(f"/api/chat/sessions/{sess_id}", headers=h_r26)
        assert forbidden_sess.status_code == 403
        assert forbidden_sess.json()["code"] == "SESSION_FORBIDDEN"

        # 7. POST /api/chat as R23 and R26 + regulation_override abuse check
        spoof = client.post(
            "/api/chat",
            json={
                "question": "What is the minimum attendance for medical condonation?",
                "regulation_override": "R26",
            },
            headers=h_r23,
        )
        assert spoof.status_code == 403
        assert spoof.json()["code"] == "REGULATION_LOCKED"

        chat_r23 = client.post(
            "/api/chat",
            json={
                "question": "What is the minimum attendance for medical condonation?",
                "session_id": sess_id,
            },
            headers=h_r23,
        )
        assert chat_r23.status_code == 200
        r23_body = chat_r23.json()
        assert r23_body["audit_log"]["gate1"]["regulation"] == "R23"
        assert any(c["section"] == "R23_SEC_17" for c in r23_body["citations"])

        chat_r26 = client.post(
            "/api/chat",
            json={"question": "What is the minimum attendance for medical condonation?"},
            headers=h_r26,
        )
        assert chat_r26.status_code == 200
        r26_body = chat_r26.json()
        assert r26_body["audit_log"]["gate1"]["regulation"] == "R26"
        assert all(c["regulation"] == "R26" for c in r26_body["citations"])

        # Verify persisted messages in session
        sess_detail = client.get(f"/api/chat/sessions/{sess_id}", headers=h_r23)
        assert sess_detail.status_code == 200
        assert len(sess_detail.json()["messages"]) == 2
        assert sess_detail.json()["messages"][1]["audit_log"] is not None

        # 8. POST /api/chat/stream (SSE)
        stream_resp = client.post(
            "/api/chat/stream",
            json={"question": "How many credits for 2nd to 3rd year promotion?"},
            headers=h_r23,
        )
        assert stream_resp.status_code == 200
        events = [
            json.loads(line.removeprefix("data: "))
            for line in stream_resp.text.splitlines()
            if line.startswith("data: ")
        ]
        assert any(e["type"] == "token" for e in events)
        done_events = [e for e in events if e["type"] == "done"]
        assert len(done_events) == 1
        assert "citations" in done_events[0]
        assert "audit_log" in done_events[0]

        # Delete session
        del_sess = client.delete(f"/api/chat/sessions/{sess_id}", headers=h_r23)
        assert del_sess.status_code == 200

        # 9. Admin RBAC & Document upload/list/delete
        student_upload = client.post(
            "/api/admin/documents",
            files={"file": ("test.pdf", _make_sample_pdf_bytes("hello"), "application/pdf")},
            data={"regulation": "R23", "doc_type": "circular", "title": "Blocked"},
            headers=h_r23,
        )
        assert student_upload.status_code == 403

        bad_pdf = client.post(
            "/api/admin/documents",
            files={"file": ("bad.txt", b"not a pdf", "text/plain")},
            data={"regulation": "R23", "doc_type": "circular", "title": "Bad"},
            headers=h_admin,
        )
        assert bad_pdf.status_code == 400
        assert bad_pdf.json()["code"] == "INVALID_FILE_TYPE"

        pdf_bytes = _make_sample_pdf_bytes(
            "[SECTION_ID: TEST_CIRC_99] Temporary test circular for R23."
        )
        up = client.post(
            "/api/admin/documents",
            files={"file": ("TEST_CIRC_99.pdf", pdf_bytes, "application/pdf")},
            data={
                "regulation": "R23",
                "doc_type": "circular",
                "title": "Test Circular 99",
                "doc_id": "TEST_CIRC_99",
            },
            headers=h_admin,
        )
        assert up.status_code == 201
        uploaded_row_id = up.json()["id"]

        docs_list = client.get("/api/admin/documents", headers=h_admin)
        assert docs_list.status_code == 200
        assert any(d["id"] == uploaded_row_id for d in docs_list.json())

        del_doc = client.delete(f"/api/admin/documents/{uploaded_row_id}", headers=h_admin)
        assert del_doc.status_code == 200
        assert del_doc.json()["deleted"] is True

        # 10. Admin Supersessions POST / GET / DELETE
        add_edge = client.post(
            "/api/admin/supersessions",
            json={
                "source_clause_id": "TEST_CIRC_99",
                "target_clause_id": "R23_SEC_7_1",
                "regulation": "R23",
                "source_title": "Test Circular 99",
                "reason": "Temporary test edge",
                "effective_date": "2026-12-01",
            },
            headers=h_admin,
        )
        assert add_edge.status_code == 201
        assert any(
            e["source"] == "TEST_CIRC_99" for e in add_edge.json()["edges"]
        )

        get_edges = client.get("/api/admin/supersessions", headers=h_admin)
        assert get_edges.status_code == 200

        del_edge = client.delete(
            "/api/admin/supersessions",
            params={"source": "TEST_CIRC_99", "target": "R23_SEC_7_1"},
            headers=h_admin,
        )
        assert del_edge.status_code == 200
        assert del_edge.json()["deleted"] is True
