"""Pytest suite for Gate 1 isolation, Gate 2 supersession pruning, and Clarification Gate."""

import json

from app.config import settings
from app.graph_pruner import SupersessionGraphPruner
from app.rag_pipeline import TwoGateRAG


def test_graph_pruner_supersession_and_active_status(tmp_path, monkeypatch):
    """Test Gate 2 supersession pruning with an isolated temporary supersession map."""
    tmp_map = tmp_path / "sup.json"
    tmp_map.write_text(
        json.dumps(
            {
                "nodes": {
                    "R23_SEC_17": {
                        "id": "R23_SEC_17",
                        "title": "R23 Attendance",
                        "regulation": "R23",
                        "type": "regulation",
                        "effective_date": "2023-07-01",
                        "status": "superseded",
                    },
                    "DEMO_CIRC_01": {
                        "id": "DEMO_CIRC_01",
                        "title": "Demo Circular 01",
                        "regulation": "R23",
                        "type": "circular",
                        "effective_date": "2025-02-10",
                        "status": "active",
                    },
                },
                "edges": [
                    {
                        "source": "DEMO_CIRC_01",
                        "target": "R23_SEC_17",
                        "relation": "SUPERSEDES",
                        "reason": "Demo override for unit test",
                        "effective_date": "2025-02-10",
                        "synthetic": True,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(settings, "SUPERSESSION_MAP_PATH", tmp_map)
    pruner = SupersessionGraphPruner()
    assert pruner.is_superseded("R23_SEC_17") is True
    assert pruner.is_superseded("DEMO_CIRC_01") is False

    r23_overrides = pruner.get_overriding_circulars("R23_SEC_17", regulation="R23")
    assert [ov["id"] for ov in r23_overrides] == ["DEMO_CIRC_01"]
    assert all(ov["status"] == "active" for ov in r23_overrides)

    # Cross-regulation query must not return R23 circulars for R20
    assert pruner.get_overriding_circulars("R23_SEC_17", regulation="R20") == []

    # Pruning removes superseded R23_SEC_17 and injects DEMO_CIRC_01
    fake_chunks = [
        {"text": "Old attendance clause", "metadata": {"section_id": "R23_SEC_17", "regulation": "R23"}},
        {"text": "Other clause", "metadata": {"section_id": "R23_SEC_18", "regulation": "R23"}},
    ]
    kept, blocked, injected = pruner.prune_chunks(fake_chunks, regulation="R23")
    assert [c["metadata"]["section_id"] for c in kept] == ["R23_SEC_18"]
    assert blocked[0]["section_id"] == "R23_SEC_17"
    assert blocked[0]["replaced_by"] == ["DEMO_CIRC_01"]


def test_r23_and_r20_get_different_answers_for_same_attendance_question(monkeypatch):
    """R23 and R20 retrieve isolated regulation-specific attendance clauses."""
    rag = TwoGateRAG()
    monkeypatch.setattr(
        rag,
        "_call_ollama_sync",
        lambda messages, temperature, num_predict, **kw: (
            f"Answer based on: {messages[-1]['content'][:120]}",
            None,
            10.0,
            15.0,
        ),
    )
    question = "What is the minimum attendance required for university examinations?"

    r23_resp = rag.query(query=question, regulation="R23", user_identifier="23FE1A0542")
    r20_resp = rag.query(query=question, regulation="R20", user_identifier="20FE1A0501")

    assert r23_resp.clarification_required is False
    assert r20_resp.clarification_required is False
    assert r23_resp.answer != r20_resp.answer

    r23_sections = {c.section for c in r23_resp.citations}
    r20_sections = {c.section for c in r20_resp.citations}

    assert all(c.regulation == "R23" for c in r23_resp.citations)
    assert all(c.regulation == "R20" for c in r20_resp.citations)
    assert r23_sections.isdisjoint(r20_sections)
    assert "R23_SEC_17" in r23_sections
    assert "R20_SEC_8" in r20_sections


def test_clarification_gate_skips_llm_when_regulation_missing():
    rag = TwoGateRAG()
    resp = rag.query(
        query="What is the minimum attendance required for condonation?",
        regulation=None,
        user_identifier="anonymous",
    )

    assert resp.clarification_required is True
    assert "R23" in resp.available_regulations
    assert "R20" in resp.available_regulations
    assert resp.audit_log.gate1.status == "CLARIFICATION_REQUIRED"
    assert resp.audit_log.gate2.status == "SKIPPED"
    assert resp.audit_log.llm_backend == "none"
    assert resp.citations == []


def test_leakage_hardening_r23_user_asking_about_r20_and_r16():
    """R23 user must NEVER receive R20 or R16 chunks even when query mentions them."""
    rag = TwoGateRAG()
    resp = rag.query(
        query="Under R20 or R16 rules, what is the attendance condonation and credit promotion policy?",
        regulation="R23",
        user_identifier="23FE1A0542",
    )
    assert resp.citations, "Expected R23 citations"
    assert all(c.regulation == "R23" for c in resp.citations)
    from app.rag_pipeline import build_gate1_where_filter

    assert resp.audit_log.gate1.filter == build_gate1_where_filter("R23", exclude_grace_marks=True)


def test_leakage_hardening_r20_user_asking_about_r19_and_r23():
    """R20 user must NEVER receive R19 or R23 chunks even when query mentions them."""
    rag = TwoGateRAG()
    resp = rag.query(
        query="Under R19 or R23 rules, what are the internal marks and attendance rules?",
        regulation="R20",
        user_identifier="20FE1A0501",
    )
    assert resp.citations, "Expected R20 citations"
    assert all(c.regulation == "R20" for c in resp.citations)
    from app.rag_pipeline import build_gate1_where_filter

    assert resp.audit_log.gate1.filter == build_gate1_where_filter("R20", exclude_grace_marks=True)


def test_friendly_mentor_mode_for_placements_and_roadmaps(monkeypatch):
    """Non-regulation placement/roadmap queries use friendly Mentor Mode without 'not found'."""
    rag = TwoGateRAG()
    monkeypatch.setattr(
        rag,
        "_call_ollama_sync",
        lambda messages, temperature, num_predict, **kw: (
            "Here is a 3-month DSA and project roadmap for placements!",
            None,
            10.0,
            15.0,
        ),
    )
    resp = rag.query(
        query="Give me a 3-month placement roadmap for DSA and projects",
        regulation="R23",
        user_identifier="23FE1A0542",
    )
    assert resp.clarification_required is False
    assert resp.citations == []
    assert resp.audit_log.gate1.status == "GENERAL_MENTOR"
    assert resp.audit_log.gate2.status == "SKIPPED"
    assert "roadmap" in resp.answer.lower()


def test_bm25_per_regulation_zero_leakage():
    """Per-regulation BM25 must NEVER return chunks from another regulation even when named."""
    from app.rag_pipeline import _BM25_MANAGER

    r23_hits = _BM25_MANAGER.query(
        "Under R20 or R16 rules, what is the attendance condonation and credit promotion policy?",
        reg_upper="R23",
        n_results=10,
    )
    assert r23_hits, "Expected R23 BM25 results"
    assert all((h["metadata"] or {}).get("regulation") == "R23" for h in r23_hits)

    r20_hits = _BM25_MANAGER.query(
        "Under R19 or R23 rules, what is the minimum attendance and supplementary policy?",
        reg_upper="R20",
        n_results=10,
    )
    assert r20_hits, "Expected R20 BM25 results"
    assert all((h["metadata"] or {}).get("regulation") == "R20" for h in r20_hits)


def test_bm25_excludes_timetable_for_non_schedule_queries():
    """BM25 applies the same Gate 1 doc_type filter: timetable excluded unless schedule query."""
    from app.rag_pipeline import _BM25_MANAGER

    reg_hits = _BM25_MANAGER.query(
        "mid online quiz examination attendance",
        reg_upper="R23",
        n_results=10,
        include_timetable=False,
    )
    assert all((h["metadata"] or {}).get("doc_type") != "timetable" for h in reg_hits)

    sched_hits = _BM25_MANAGER.query(
        "mid exam dates",
        reg_upper="R23",
        n_results=5,
        include_timetable=True,
    )
    assert any((h["metadata"] or {}).get("doc_type") == "timetable" for h in sched_hits)


def test_reranker_never_reintroduces_pruned_or_other_regulation_chunks(monkeypatch):
    """Reranking runs strictly AFTER Gate 1 & Gate 2 and can never reintroduce pruned or other-reg chunks."""
    import app.rag_pipeline as rp

    class _MockReranker:
        def predict(self, pairs):
            # Return descending scores; any pruned/other-reg chunk would have been filtered before here
            return [float(len(pairs) - i) for i in range(len(pairs))]

    monkeypatch.setattr(rp, "get_reranker", lambda name=None: _MockReranker())

    pruner = SupersessionGraphPruner()
    # Force one R23 chunk to be superseded if retrieved
    res = rp.run_retrieval_pipeline_for_regulation(
        query="Under R20 or R16 rules, what is the attendance rule?",
        reg_upper="R23",
        pruner=pruner,
        n_out=4,
        reranker_model="mock-reranker",
    )
    assert res["final_chunks"], "Expected surviving R23 chunks"
    assert all((c["metadata"] or {}).get("regulation") == "R23" for c in res["final_chunks"])
    pruned_ids = {p.get("clause_id") for p in res["pruned_records"]}
    final_ids = {(c["metadata"] or {}).get("section_id") for c in res["final_chunks"]}
    assert not (pruned_ids & final_ids)


def test_hype_vectors_zero_cross_regulation_leakage():
    """HyPE vectors never return another regulation's chunks even when query names another reg."""
    from app.rag_pipeline import build_gate1_where_filter, retrieve_hype_parents
    from app.ingest import get_embedder

    emb = get_embedder().encode(["Under R20 or R16 rules, what is the minimum attendance and credits?"], normalize_embeddings=True).tolist()
    wf = build_gate1_where_filter("R23")
    hits = retrieve_hype_parents(emb, wf, reg_upper="R23", n_results=10)
    assert all((h["metadata"] or {}).get("regulation") == "R23" for h in hits)


def test_hype_vectors_exclude_quarantined_and_delete_on_doc_removal():
    """Quarantined HyPE vectors never appear, and deleting a doc removes its HyPE vectors."""
    from app.hype import delete_hype_for_doc, get_hype_collection
    from app.rag_pipeline import build_gate1_where_filter, retrieve_hype_parents
    from app.ingest import get_embedder

    test_col = "acadguard_hype_unit_test"
    hcol = get_hype_collection(test_col)
    emb = get_embedder().encode(["dummy test question for R23"], normalize_embeddings=True).tolist()
    hcol.upsert(
        ids=["HYPE_TEST_DOC_Q1", "HYPE_TEST_DOC_Q2"],
        documents=["dummy test question for R23", "quarantined test question for R23"],
        embeddings=emb + emb,
        metadatas=[
            {"regulation": "R23", "doc_type": "regulation", "doc_id": "TEST_HYPE_DOC", "section_id": "S1", "page": 1, "status": "active", "quarantined": False, "parent_id": "P1", "machine_generated": True},
            {"regulation": "R23", "doc_type": "regulation", "doc_id": "TEST_HYPE_DOC", "section_id": "S2", "page": 2, "status": "active", "quarantined": True, "parent_id": "P2", "machine_generated": True},
        ],
    )
    wf = build_gate1_where_filter("R23")
    raw = hcol.query(query_embeddings=emb, n_results=5, where=wf, include=["metadatas"])
    metas = (raw.get("metadatas") or [[]])[0]
    assert all(m.get("quarantined") is False for m in metas)

    removed = delete_hype_for_doc("TEST_HYPE_DOC", collection_name=test_col)
    assert removed == 2
    assert hcol.count() == 0


def test_missing_regulation_r26_returns_not_uploaded_message():
    """Any regulation with 0 indexed chunks (e.g. R26) returns the exact not-uploaded message."""
    rag = TwoGateRAG()
    resp = rag.query(
        query="What is the minimum attendance required?",
        regulation="R26",
        user_identifier="26FE1A0501",
    )
    assert resp.answer == "The R26 regulation has not been uploaded yet. Please contact the Exam Branch."
    assert resp.citations == []
    assert resp.audit_log.gate1.status == "NOT_UPLOADED"
    assert resp.audit_log.gate1.chunks_retrieved == 0
