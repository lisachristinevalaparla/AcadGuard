"""Tests for Role Separation: student regulation lock vs staff multi-regulation scopes."""

from unittest.mock import patch

from fastapi.testclient import TestClient

from app.auth import create_access_token
from app.database import RegulationAuditLog, SessionLocal, User
from app.main import app


def _auth_header(role: str, regd_no: str = None) -> dict:
    db = SessionLocal()
    try:
        q = db.query(User).filter(User.role == role)
        if regd_no:
            q = q.filter(User.regd_no == regd_no)
        usr = q.first()
        assert usr is not None, f"Missing seeded user role={role} regd_no={regd_no}"
        return {"Authorization": f"Bearer {create_access_token(usr)}"}
    finally:
        db.close()


def test_student_locked_everywhere_and_staff_scopes_work():
    """Students cannot override regulation in signup, profile, or chat; HOD/Admin can correct with audit."""
    with TestClient(app) as client:
        h_r23 = _auth_header("student", "23FE1A0542")
        h_fac = _auth_header("faculty")
        h_hod = _auth_header("hod")
        h_admin = _auth_header("admin")

        # 1. Student sending regulation_override=R19, scope, or regulations in /chat -> 403 REGULATION_LOCKED
        for bad_payload in (
            {"question": "What is attendance?", "regulation_override": "R19"},
            {"question": "What is attendance?", "scope": "single"},
            {"question": "What is attendance?", "regulations": ["R19"]},
        ):
            r = client.post("/api/chat", json=bad_payload, headers=h_r23)
            assert r.status_code == 403
            assert r.json()["code"] == "REGULATION_LOCKED"

            rs = client.post("/api/chat/stream", json=bad_payload, headers=h_r23)
            assert rs.status_code == 403
            assert rs.json()["code"] == "REGULATION_LOCKED"

        # 2. Student PUT /api/auth/profile with regulation or entry_type -> 403 REGULATION_LOCKED
        p1 = client.put("/api/auth/profile", json={"regulation": "R19"}, headers=h_r23)
        assert p1.status_code == 403
        assert p1.json()["code"] == "REGULATION_LOCKED"

        p2 = client.put("/api/auth/profile", json={"entry_type": "lateral"}, headers=h_r23)
        assert p2.status_code == 403
        assert p2.json()["code"] == "REGULATION_LOCKED"

        # 3. Student signup with regulation_override -> 403 REGULATION_LOCKED
        su = client.post(
            "/api/auth/signup",
            json={
                "regd_no": "23FE1A0999",
                "full_name": "Override Attempt",
                "password": "Password123!",
                "regulation_override": "R19",
            },
        )
        assert su.status_code == 403
        assert su.json()["code"] == "REGULATION_LOCKED"

        # 4. PUT /api/staff/students/{regd_no}/regulation blocked for student & faculty, allowed for HOD/Admin
        corr_body = {"regulation": "R20", "reason": "Readmission to R20 batch per CoE order"}
        assert client.put(
            "/api/staff/students/23FE1A0542/regulation", json=corr_body, headers=h_r23
        ).status_code == 403
        assert client.put(
            "/api/staff/students/23FE1A0542/regulation", json=corr_body, headers=h_fac
        ).status_code == 403

        ok_hod = client.put(
            "/api/staff/students/23FE1A0542/regulation", json=corr_body, headers=h_hod
        )
        assert ok_hod.status_code == 200
        assert ok_hod.json()["old_regulation"] == "R23"
        assert ok_hod.json()["new_regulation"] == "R20"

        # Restore back to R23 via admin so demo state stays clean
        restore = client.put(
            "/api/staff/students/23FE1A0542/regulation",
            json={"regulation": "R23", "reason": "Restore demo R23 profile"},
            headers=h_admin,
        )
        assert restore.status_code == 200

        db = SessionLocal()
        audits = db.query(RegulationAuditLog).filter(RegulationAuditLog.student_regd_no == "23FE1A0542").all()
        assert len(audits) >= 2
        db.close()

        # 5. Staff (faculty) can use all scopes freely
        with patch(
            "app.staff_service.two_gate_rag.query",
            side_effect=lambda **kw: __import__("app.schemas", fromlist=["ChatQueryResponse"]).ChatQueryResponse(
                answer=f"Answer for {kw['regulation']}",
                clarification_required=False,
                available_regulations=["R16", "R19", "R20", "R23"],
                citations=[],
                audit_log=__import__("app.schemas", fromlist=["TwoGateAuditLog"]).TwoGateAuditLog(
                    gate1={"status": "LOCKED", "regulation": kw["regulation"], "filter": {"regulation": {"$eq": kw["regulation"]}}, "chunks_retrieved": 1},
                    gate2={"status": "NO_SUPERSESSIONS", "blocked_clauses": [], "injected_circulars": [], "reason": []},
                    llm_backend="mock",
                    latency_ms=5.0,
                ),
            ),
        ):
            s1 = client.post(
                "/api/staff/chat",
                json={"question": "Attendance rule?", "scope": "single", "regulations": ["R19"]},
                headers=h_fac,
            )
            assert s1.status_code == 200
            s2 = client.post(
                "/api/staff/chat",
                json={"question": "Attendance rule?", "scope": "compare", "regulations": ["R20", "R23"]},
                headers=h_fac,
            )
            assert s2.status_code == 200
            assert len(s2.json()["results"]) == 2
            s3 = client.post(
                "/api/staff/chat",
                json={"question": "Attendance rule?", "scope": "as_student", "regd_no": "24FE5A4210"},
                headers=h_fac,
            )
            assert s3.status_code == 200
            assert s3.json()["results"][0]["regulation"] == "R23"
