"""Pytest suite for Intent Router (classify_intent) and TwoGateRAG safety rules."""

from app.rag_pipeline import TwoGateRAG
from app.router import classify_intent


def test_classify_intent_keywords_and_mixed_split():
    assert classify_intent("What is the R23 attendance condonation rule?")["intent"] == "regulation"
    assert classify_intent("Debug this Python binary search function")["intent"] == "code"
    assert classify_intent("Give me a 3-month DSA placement roadmap")["intent"] == "placement"
    assert classify_intent("Summarize my uploaded pdf", has_attachment=True)["intent"] == "document"
    assert classify_intent("Hello!")["intent"] == "general"

    mixed = classify_intent(
        "What is the R23 attendance condonation rule, and also give me a DSA placement roadmap?"
    )
    assert mixed["intent"] == "regulation"
    assert mixed["secondary_intent"] == "placement"
    assert mixed["split_parts"]["regulation_part"] is not None
    assert mixed["split_parts"]["general_part"] is not None


def test_safety_rule_overrides_non_regulation_mode_chip(monkeypatch):
    """Rules/exam questions MUST go through TwoGateRAG even when mode='placement'."""
    rag = TwoGateRAG()
    monkeypatch.setattr(
        rag,
        "_call_ollama_sync",
        lambda messages, temperature, num_predict: (
            "Minimum attendance is 60% [CIRC_2025_04].",
            None,
            10.0,
            15.0,
        ),
    )

    resp = rag.query(
        query="What is the minimum attendance for medical condonation?",
        regulation="R23",
        user_identifier="23FE1A0542",
        mode="placement",
    )
    assert resp.audit_log.gate1.status == "LOCKED"
    assert resp.audit_log.gate1.regulation == "R23"
    assert any(c.section == "R23_SEC_17" for c in resp.citations)


def test_mixed_message_splits_regulation_and_general(monkeypatch):
    rag = TwoGateRAG()
    monkeypatch.setattr(
        rag,
        "_call_ollama_sync",
        lambda messages, temperature, num_predict: (
            "60% attendance [CIRC_2025_04]."
            if "Regulation:" in messages[-1]["content"]
            else "Practice 2 DSA problems daily.",
            None,
            10.0,
            15.0,
        ),
    )

    resp = rag.query(
        query="What is the R23 attendance condonation rule, and also give me a DSA placement roadmap?",
        regulation="R23",
        user_identifier="23FE1A0542",
        mode="auto",
    )
    assert "College Regulation Answer" in resp.answer
    assert "General Guidance" in resp.answer
    assert resp.audit_log.gate1.status == "LOCKED"
