"""Phase 2 Persistence Tests: absolute paths, schema safety, restart & cross-CWD persistence."""

import os
from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient

from app.config import BASE_DIR, settings
from app.database import ChatMessage, ChatSession, SessionLocal, User, UserUpload, ensure_schema
from app.main import app


def test_all_storage_paths_are_absolute():
    """Every path in config.py must be absolute and derived from backend/."""
    for p in (
        settings.DATA_DIR,
        settings.SQLITE_DB_PATH,
        settings.PDFS_DIR,
        settings.USER_UPLOADS_DIR,
        settings.GENERATED_DIR,
        settings.CHROMA_DIR,
    ):
        assert p.is_absolute(), f"Path not absolute: {p}"
        assert str(p).startswith(str(BASE_DIR.resolve()))


def test_signup_chat_upload_persists_across_restart_and_different_cwd():
    """Sign up user, create chat, upload doc, then verify from a different CWD subprocess."""
    regd_no = "23FE1A0599"
    with TestClient(app) as client:
        # Clean up if leftover from previous run
        db = SessionLocal()
        existing = db.query(User).filter(User.regd_no == regd_no).first()
        if existing:
            db.query(UserUpload).filter(UserUpload.user_id == existing.id).delete()
            sids = [s.id for s in db.query(ChatSession).filter(ChatSession.user_id == existing.id).all()]
            if sids:
                db.query(ChatMessage).filter(ChatMessage.session_id.in_(sids)).delete(synchronize_session=False)
                db.query(ChatSession).filter(ChatSession.user_id == existing.id).delete(synchronize_session=False)
            db.delete(existing)
            db.commit()
        db.close()

        signup = client.post(
            "/api/auth/signup",
            json={
                "regd_no": regd_no,
                "full_name": "Persistence Test Student",
                "password": "Password123!",
            },
        )
        assert signup.status_code == 201, signup.text
        tok = signup.json()["access_token"]
        headers = {"Authorization": f"Bearer {tok}"}

        sess = client.post(
            "/api/chat/sessions",
            json={"title": "Persistence Session"},
            headers=headers,
        )
        assert sess.status_code == 201
        sess_id = sess.json()["id"]

        # Persist a chat message via /api/chat (clarification or offline-safe)
        chat = client.post(
            "/api/chat",
            json={"question": "What is the minimum attendance required?", "session_id": sess_id, "mode": "regulation"},
            headers=headers,
        )
        assert chat.status_code == 200

        up = client.post(
            "/api/files/upload",
            headers=headers,
            data={"session_id": str(sess_id)},
            files={"file": ("persist_test.txt", b"Persistent upload content 12345.", "text/plain")},
        )
        assert up.status_code == 201
        file_id = up.json()["id"]

    # Re-run ensure_schema() and verify it preserves data
    ensure_schema()

    # Spawn fresh Python from a completely different working directory (temp parent)
    other_cwd = str(Path(os.environ.get("TEMP", "C:/Windows/Temp")).resolve())
    env = os.environ.copy()
    env["PYTHONPATH"] = str(BASE_DIR.resolve())
    check_code = (
        "from app.config import settings; "
        "from app.database import SessionLocal, User, ChatSession, ChatMessage, UserUpload; "
        "db = SessionLocal(); "
        f"u = db.query(User).filter(User.regd_no=='{regd_no}').first(); "
        "assert u is not None, 'User missing'; "
        f"s = db.query(ChatSession).filter(ChatSession.id=={sess_id}, ChatSession.user_id==u.id).first(); "
        "assert s is not None, 'Session missing'; "
        f"msgs = db.query(ChatMessage).filter(ChatMessage.session_id=={sess_id}).all(); "
        "assert len(msgs) >= 2, 'Messages missing'; "
        f"f = db.query(UserUpload).filter(UserUpload.id=={file_id}, UserUpload.user_id==u.id).first(); "
        "assert f is not None, 'Upload missing'; "
        "print('CROSS_CWD_OK', settings.SQLITE_DB_PATH)"
    )
    proc = subprocess.run(
        [sys.executable, "-c", check_code],
        cwd=other_cwd,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "CROSS_CWD_OK" in proc.stdout

    # Cleanup test user & uploaded file
    with TestClient(app) as client:
        tok = client.post(
            "/api/auth/login",
            json={"identifier": regd_no, "password": "Password123!"},
        ).json()["access_token"]
        client.delete(f"/api/files/{file_id}", headers={"Authorization": f"Bearer {tok}"})
        client.delete(f"/api/chat/sessions/{sess_id}", headers={"Authorization": f"Bearer {tok}"})
    db = SessionLocal()
    u = db.query(User).filter(User.regd_no == regd_no).first()
    if u:
        db.delete(u)
        db.commit()
    db.close()
