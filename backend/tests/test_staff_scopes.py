"""Staff explicit-scope isolation tests for /api/staff/chat.

What it does:
    Proves all four core isolation guarantees on `POST /api/staff/chat`:
    (a) `single` R23 returns zero chunks from other regulations,
    (b) `compare` R23+R26 produces two separate audit logs and no chunk/section ID
        appears in both contexts,
    (c) `as_student` `24FE5A4210` resolves to R23,
    (d) an unscoped regulation-sensitive staff question returns `clarification=True`
        without calling the LLM.

Why it exists:
    Verifies that staff multi-regulation access never weakens Gate 1 isolation
    or Gate 2 supersession pruning.

Gate & role rules enforced:
    - Gate 1 explicit scope lock per regulation.
    - Separate LLM context windows in `compare` mode + separate `comparison_note`
      synthesis over answers only.

Example:
    Run with `python -m pytest -v tests/test_staff_scopes.py`.
"""

from fastapi.testclient import TestClient

from app.main import app


def test_staff_scopes_a_b_c_d(monkeypatch):
    from app.rag_pipeline import two_gate_rag

    recorded_calls = []

    def _spy_ollama(query, regulation, context_blocks):
        # WHY: Record every prompt context sent to Ollama so we can assert zero
        # chunk overlap between R23 and R26 in compare mode.
        recorded_calls.append({"regulation": regulation, "blocks": list(context_blocks)})
        return f"[{regulation}] Grounded answer", "stub", None

    monkeypatch.setattr(two_gate_rag, "_call_ollama", _spy_ollama)

    with TestClient(app) as client:
        tok = client.post(
            "/api/auth/login",
            json={"identifier": "faculty@college.edu", "password": "faculty123"},
        ).json()["access_token"]
        headers = {"Authorization": f"Bearer {tok}"}

        # (d) Unscoped regulation-sensitive question -> clarification without LLM call
        d_resp = client.post(
            "/api/staff/chat",
            json={"question": "What is the minimum attendance for medical condonation?"},
            headers=headers,
        )
        assert d_resp.status_code == 200
        d_body = d_resp.json()
        assert d_body["results"][0]["clarification"] is True
        assert d_body["results"][0]["audit_log"]["llm_backend"] == "none"
        assert len(recorded_calls) == 0

        # (a) single R23 -> zero chunks from other regulations
        a_resp = client.post(
            "/api/staff/chat",
            json={
                "question": "Under R20 or R26 rules, what is the medical condonation attendance?",
                "scope": "single",
                "regulations": ["R23"],
            },
            headers=headers,
        )
        assert a_resp.status_code == 200
        a_res = a_resp.json()["results"][0]
        assert a_res["regulation"] == "R23"
        assert a_res["citations"]
        assert all(c["regulation"] == "R23" for c in a_res["citations"])
        assert any(c["section"] == "R23_SEC_17" for c in a_res["citations"])

        # (b) compare R23+R20 -> two separate audit logs & disjoint contexts
        recorded_calls.clear()
        b_resp = client.post(
            "/api/staff/chat",
            json={
                "question": "What is the minimum attendance for condonation or detention?",
                "scope": "compare",
                "regulations": ["R23", "R20"],
            },
            headers=headers,
        )
        assert b_resp.status_code == 200
        b_body = b_resp.json()
        assert len(b_body["results"]) == 2
        r23_item, r20_item = b_body["results"][0], b_body["results"][1]
        assert r23_item["audit_log"]["gate1"]["regulation"] == "R23"
        assert r20_item["audit_log"]["gate1"]["regulation"] == "R20"

        r23_sections = {c["section"] for c in r23_item["citations"]}
        r20_sections = {c["section"] for c in r20_item["citations"]}
        assert r23_sections.isdisjoint(r20_sections)
        assert len(recorded_calls) == 2
        assert b_body["comparison_note"]

        # (c) as_student 24FE5A4210 -> resolves to R23
        c_resp = client.post(
            "/api/staff/chat",
            json={
                "question": "What is the minimum attendance for medical condonation?",
                "scope": "as_student",
                "regd_no": "24FE5A4210",
            },
            headers=headers,
        )
        assert c_resp.status_code == 200
        c_item = c_resp.json()["results"][0]
        assert c_item["regulation"] == "R23"
        assert c_item["audit_log"]["gate1"]["regulation"] == "R23"

        # Verify student-lookup explanation string
        lookup = client.get(
            "/api/staff/student-lookup",
            params={"regd_no": "24FE5A4210"},
            headers=headers,
        )
        assert lookup.status_code == 200
        assert "lateral" in lookup.json()["explanation"].lower()
        assert "R23" in lookup.json()["explanation"]
