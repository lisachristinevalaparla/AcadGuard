"""Tests for Verified FAQ: Gate 1 isolation, Gate 2 supersession, badges, disjointness, and Admin RBAC."""

import json
from pathlib import Path
import re
import sys
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings  # noqa: E402
from app.graph_pruner import SupersessionGraphPruner  # noqa: E402
from app.main import app  # noqa: E402
from app.rag_pipeline import TwoGateRAG  # noqa: E402
from app.verified_faq import (  # noqa: E402
    _FAQ_QUERY_CACHE,
    clear_faq_caches,
    load_faq_entries,
    match_verified_faq,
    save_faq_entries,
    verify_faq_entry,
)


def _jaccard(a: str, b: str) -> float:
    ta = set(re.findall(r"[a-z0-9]+", a.lower()))
    tb = set(re.findall(r"[a-z0-9]+", b.lower()))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def test_verified_faq_disjoint_from_gold_and_eval():
    entries = load_faq_entries()
    assert len(entries) >= 20, "Expected real-PDF FAQ entries in verified_faq.json"
    eval_qs = []
    for fname in ("retrieval_gold.json", "eval_dataset.json"):
        p = settings.DATA_DIR / fname
        if p.exists():
            data = json.loads(p.read_text(encoding="utf-8"))
            items = data if isinstance(data, list) else data.get("items", [])
            eval_qs.extend(it["question"] for it in items if it.get("question"))

    for e in entries:
        for q in [e["question"]] + list(e.get("alt_phrasings") or []):
            for eq in eval_qs:
                assert _jaccard(q, eq) < 0.55, f"FAQ overlaps gold/eval question: {q!r} vs {eq!r}"


def test_faq_gate1_isolation_and_badges(tmp_path, monkeypatch):
    faq_file = tmp_path / "verified_faq.json"
    monkeypatch.setattr(settings, "VERIFIED_FAQ_PATH", faq_file)
    clear_faq_caches()

    entries = [
        {
            "id": "FAQ_R23_T1",
            "regulation": "R23",
            "question": "How much overall attendance is mandatory to sit for semester exams under R23?",
            "alt_phrasings": ["Required attendance threshold for R23 students"],
            "answer": "75% attendance is mandatory in aggregate across all subjects.",
            "source_clauses": [{"doc": "R23.pdf", "page": 15, "clause_id": "R23_SEC_17"}],
            "status": "machine_checked",
            "verified_by": None,
            "verified_on": None,
        },
        {
            "id": "FAQ_R23_T2",
            "regulation": "R23",
            "question": "When can a R23 student apply for attendance condonation on medical grounds?",
            "alt_phrasings": [],
            "answer": "Condonation between 65% and 75% may be granted by the Principal on medical grounds.",
            "source_clauses": [{"doc": "R23.pdf", "page": 15, "clause_id": "R23_SEC_17_COND"}],
            "status": "verified",
            "verified_by": "admin@college.edu",
            "verified_on": "2026-12-24",
        },
    ]
    save_faq_entries(entries)

    rag = TwoGateRAG()
    llm_calls = []
    monkeypatch.setattr(rag, "_call_ollama_sync", lambda *a, **kw: llm_calls.append(1))

    # Machine-checked hit -> zero LLM calls + "Checked against the regulation"
    r_mc = rag.query(
        "Required attendance threshold for R23 students",
        user=SimpleNamespace(role="student", regd_no="23FE1A0542", regulation="R23"),
    )
    assert r_mc.faq_badge == "Checked against the regulation"
    assert r_mc.audit_log.llm_backend == "verified-faq"
    assert r_mc.audit_log.gate1.regulation == "R23"
    assert llm_calls == []

    # Human-verified hit -> "Verified by Exam Branch"
    r_v = rag.query(
        "When can a R23 student apply for attendance condonation on medical grounds?",
        user=SimpleNamespace(role="student", regd_no="23FE1A0542", regulation="R23"),
    )
    assert r_v.faq_badge == "Verified by Exam Branch"
    assert llm_calls == []

    # Gate 1 isolation: R20 user asking the R23 FAQ phrasing must NOT get the R23 FAQ
    hit_r20 = match_verified_faq("Required attendance threshold for R23 students", "R20", rag.pruner)
    assert hit_r20 is None

    # Cache keys include regulation + graph_version + config_hash
    for k in _FAQ_QUERY_CACHE.keys():
        assert len(k) == 4 and k[1] in {"R23", "R20"}


def test_faq_gate2_supersession_blocks_and_flags_needs_review(tmp_path, monkeypatch):
    faq_file = tmp_path / "verified_faq.json"
    monkeypatch.setattr(settings, "VERIFIED_FAQ_PATH", faq_file)
    clear_faq_caches()

    save_faq_entries(
        [
            {
                "id": "FAQ_R23_SUP",
                "regulation": "R23",
                "question": "What is the R23 attendance condonation rule?",
                "alt_phrasings": [],
                "answer": "Condonation between 65% and 75% is allowed.",
                "source_clauses": [{"doc": "R23.pdf", "page": 15, "clause_id": "R23_SEC_17"}],
                "status": "verified",
                "verified_by": "admin@college.edu",
                "verified_on": "2026-12-24",
            }
        ]
    )

    pruner = SupersessionGraphPruner()
    pruner.graph.add_node(
        "CIRC_TEST_01",
        id="CIRC_TEST_01",
        regulation="R23",
        type="circular",
        status="active",
    )
    pruner.graph.add_node("R23_SEC_17", id="R23_SEC_17", regulation="R23", status="superseded")
    pruner.graph.add_edge("CIRC_TEST_01", "R23_SEC_17", relation="SUPERSEDES")
    pruner.version += 1

    hit = match_verified_faq("What is the R23 attendance condonation rule?", "R23", pruner)
    assert hit is None, "Superseded FAQ must NOT be served"

    updated = load_faq_entries()
    assert updated[0]["status"] == "needs_review"


def test_admin_faq_rbac_and_approve_edit_reject(tmp_path, monkeypatch):
    faq_file = tmp_path / "verified_faq.json"
    monkeypatch.setattr(settings, "VERIFIED_FAQ_PATH", faq_file)
    clear_faq_caches()

    # Seed one machine_checked entry from real R23.pdf p.15
    checked = verify_faq_entry(
        {
            "id": "FAQ_R23_ADM",
            "regulation": "R23",
            "question": "What is the R23 minimum attendance requirement?",
            "alt_phrasings": [],
            "answer": "A student shall be eligible to appear for the University examination if he acquires a minimum of 75% of attendance in aggregate.",
            "source_clauses": [{"doc": "R23.pdf", "page": 15}],
            "status": "draft",
        }
    )
    save_faq_entries([checked])

    with TestClient(app) as client:
        stu_tok = client.post(
            "/api/auth/login", json={"identifier": "23FE1A0542", "password": "student123"}
        ).json()["access_token"]
        fac_tok = client.post(
            "/api/auth/login", json={"identifier": "faculty@college.edu", "password": "faculty123"}
        ).json()["access_token"]
        adm_tok = client.post(
            "/api/auth/login", json={"identifier": "admin@college.edu", "password": "admin123"}
        ).json()["access_token"]

        assert client.get("/api/admin/faq", headers={"Authorization": f"Bearer {stu_tok}"}).status_code == 403
        assert client.get("/api/admin/faq", headers={"Authorization": f"Bearer {fac_tok}"}).status_code == 403

        adm_hdr = {"Authorization": f"Bearer {adm_tok}"}
        assert client.get("/api/admin/faq", headers=adm_hdr).status_code == 200

        # Approve -> status="verified"
        r_app = client.put("/api/admin/faq/FAQ_R23_ADM", json={"action": "approve"}, headers=adm_hdr)
        assert r_app.status_code == 200
        assert r_app.json()["status"] == "verified"
        assert r_app.json()["verified_by"] == "admin@college.edu"

        # Reject -> status="rejected"
        r_rej = client.put("/api/admin/faq/FAQ_R23_ADM", json={"action": "reject"}, headers=adm_hdr)
        assert r_rej.status_code == 200
        assert r_rej.json()["status"] == "rejected"
