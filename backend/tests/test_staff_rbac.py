"""Table-driven RBAC matrix tests for student, faculty, hod, and admin roles.

What it does:
    Tests every role (`student`, `faculty`, `hod`, `admin`) against every
    `/api/staff/*` route and `/api/admin/*` write route in a parameterized matrix.

Why it exists:
    Guarantees server-side RBAC enforcement via `require_roles(*roles)` so no
    endpoint leaks privileges or relies on frontend hiding.

Gate & role rules enforced:
    - `student`: 403 on every `/api/staff/*` and `/api/admin/*` route.
    - `faculty`: 200 on `/api/staff/chat`, `regulations`, `documents`,
      `supersessions`, `student-lookup`; 403 on `analytics`, `query-log`, and
      all `/api/admin/*` write routes.
    - `hod`: 200 on all `/api/staff/*` routes including `analytics` and
      `query-log`; 403 on all `/api/admin/*` write routes.
    - `admin`: allowed on all `/api/staff/*` and `/api/admin/*` write routes.

Example:
    Run with `python -m pytest -v tests/test_staff_rbac.py`.
"""

from fastapi.testclient import TestClient
import pytest

from app.main import app

DEMO_CREDENTIALS = {
    "student": ("23FE1A0542", "student123"),
    "faculty": ("faculty@college.edu", "faculty123"),
    "hod": ("hod.cse@college.edu", "hod123"),
    "admin": ("admin@college.edu", "admin123"),
}

# (method, path, role -> expected_status_set)
RBAC_MATRIX = [
    (
        "POST",
        "/api/staff/chat",
        {"student": {403}, "faculty": {200}, "hod": {200}, "admin": {200}},
    ),
    (
        "GET",
        "/api/staff/regulations",
        {"student": {403}, "faculty": {200}, "hod": {200}, "admin": {200}},
    ),
    (
        "GET",
        "/api/staff/documents",
        {"student": {403}, "faculty": {200}, "hod": {200}, "admin": {200}},
    ),
    (
        "GET",
        "/api/staff/supersessions",
        {"student": {403}, "faculty": {200}, "hod": {200}, "admin": {200}},
    ),
    (
        "GET",
        "/api/staff/student-lookup?regd_no=24FE5A4210",
        {"student": {403}, "faculty": {200}, "hod": {200}, "admin": {200}},
    ),
    (
        "GET",
        "/api/staff/analytics",
        {"student": {403}, "faculty": {403}, "hod": {200}, "admin": {200}},
    ),
    (
        "GET",
        "/api/staff/query-log",
        {"student": {403}, "faculty": {403}, "hod": {200}, "admin": {200}},
    ),
    (
        "POST",
        "/api/admin/documents",
        {"student": {403}, "faculty": {403}, "hod": {403}, "admin": {400}},
    ),
    (
        "DELETE",
        "/api/admin/documents/99999",
        {"student": {403}, "faculty": {403}, "hod": {403}, "admin": {404}},
    ),
    (
        "POST",
        "/api/admin/supersessions",
        {"student": {403}, "faculty": {403}, "hod": {403}, "admin": {422}},
    ),
    (
        "DELETE",
        "/api/admin/supersessions?source=NONE&target=NONE",
        {"student": {403}, "faculty": {403}, "hod": {403}, "admin": {404}},
    ),
]


@pytest.mark.parametrize("role", ["student", "faculty", "hod", "admin"])
@pytest.mark.parametrize("method,path,expected_map", RBAC_MATRIX)
def test_role_route_rbac_matrix(monkeypatch, role, method, path, expected_map):
    from app.rag_pipeline import two_gate_rag

    # WHY: Stub Ollama so table-driven RBAC runs quickly without CPU LLM latency.
    monkeypatch.setattr(
        two_gate_rag,
        "_call_ollama",
        lambda query, regulation, context_blocks: (
            f"Stubbed {regulation} answer",
            "stub",
            None,
        ),
    )

    ident, pw = DEMO_CREDENTIALS[role]
    with TestClient(app) as client:
        tok = client.post(
            "/api/auth/login", json={"identifier": ident, "password": pw}
        ).json()["access_token"]
        headers = {"Authorization": f"Bearer {tok}"}

        if method == "POST" and path == "/api/staff/chat":
            resp = client.post(
                path,
                json={
                    "question": "What is the minimum attendance for medical condonation?",
                    "scope": "single",
                    "regulations": ["R23"],
                },
                headers=headers,
            )
        elif method == "POST" and path == "/api/admin/documents":
            resp = client.post(
                path,
                files={"file": ("bad.txt", b"x", "text/plain")},
                data={"regulation": "R23", "doc_type": "circular", "title": "T"},
                headers=headers,
            )
        elif method == "POST":
            resp = client.post(path, json={}, headers=headers)
        elif method == "DELETE":
            resp = client.delete(path, headers=headers)
        else:
            resp = client.get(path, headers=headers)

        assert resp.status_code in expected_map[role], (
            f"{role} {method} {path} -> {resp.status_code} "
            f"(expected {expected_map[role]}): {resp.text}"
        )
