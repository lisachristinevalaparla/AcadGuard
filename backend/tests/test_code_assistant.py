"""Tests for Phase 6: Code Assistant (model fallback, hint/full mode, safety rule)."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx

from app.config import settings
from app.main import ChatEndpointRequest
from app.rag_pipeline import TwoGateRAG, _is_assignment_like, _resolve_code_model


def test_resolve_code_model_prefers_coder_when_pulled():
    """Return CODE_MODEL and short keep_alive when qwen2.5-coder:3b is in /api/tags."""
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "models": [
            {"name": settings.CODE_MODEL},
            {"name": "qwen2.5-coder:3b"},
            {"name": "qwen2.5:3b"},
        ]
    }

    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.get.return_value = mock_resp

    with patch("app.rag_pipeline.httpx.Client", return_value=mock_client):
        model, ka = _resolve_code_model()

    assert model == settings.CODE_MODEL
    assert ka == settings.CODE_MODEL_KEEP_ALIVE
    assert ka == "2m"


def test_resolve_code_model_falls_back_to_ollama_model():
    """Fall back to OLLAMA_MODEL when CODE_MODEL is not pulled or Ollama is offline."""
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"models": [{"name": "qwen2.5:3b"}]}

    mock_client = MagicMock()
    mock_client.__enter__.return_value = mock_client
    mock_client.get.return_value = mock_resp

    with patch("app.rag_pipeline.httpx.Client", return_value=mock_client):
        model, ka = _resolve_code_model()
    assert model == settings.OLLAMA_MODEL
    assert ka == settings.OLLAMA_KEEP_ALIVE

    with patch("app.rag_pipeline.httpx.Client", side_effect=httpx.ConnectError("offline")):
        model_off, ka_off = _resolve_code_model()
    assert model_off == settings.OLLAMA_MODEL
    assert ka_off == settings.OLLAMA_KEEP_ALIVE


def test_assignment_like_defaults_to_hint_and_respects_full_override():
    """Assignment-like coding queries default to hint mode unless 'full' is requested."""
    q = "Write a program for my lab assignment to reverse a linked list"
    assert _is_assignment_like(q) is True

    msgs_auto, _, resolved_auto = TwoGateRAG._code_prompts(q, [], "short", "auto")
    assert resolved_auto == "hint"
    assert "HINT-ONLY MODE" in msgs_auto[0]["content"]
    assert "Never claim to have executed the code." in msgs_auto[0]["content"]

    msgs_full, _, resolved_full = TwoGateRAG._code_prompts(q, [], "detailed", "full")
    assert resolved_full == "full"
    assert "FULL-SOLUTION MODE" in msgs_full[0]["content"]
    assert "Time & Space complexity" in msgs_full[0]["content"]
    assert "Sample Input and Sample Output" in msgs_full[0]["content"]


def test_code_mode_safety_rule_still_routes_regulation_questions_to_twogate():
    """Even when UI mode='code', a regulation question MUST go through TwoGateRAG."""
    rag = TwoGateRAG()
    student = SimpleNamespace(
        id=1,
        regd_no="23FE1A0542",
        regulation="R23",
        entry_type="regular",
        role="student",
    )
    with patch.object(
        rag,
        "_call_ollama_sync",
        return_value=("75% minimum attendance [CIRC_2025_04].", None, 10.0, 20.0),
    ):
        resp = rag.query(
            query="What is the minimum attendance required under R23?",
            user=student,
            mode="code",
            code_solution_mode="full",
        )

    assert resp.audit_log.gate1.status == "LOCKED"
    assert resp.audit_log.gate1.regulation == "R23"
    assert len(resp.citations) > 0


def test_code_mode_static_prompt_and_schema():
    """ChatEndpointRequest accepts code_solution_mode and code mode uses resolved code model."""
    req = ChatEndpointRequest(
        question="Explain binary search time complexity",
        mode="code",
        code_solution_mode="hint",
    )
    assert req.code_solution_mode == "hint"

    rag = TwoGateRAG()
    student = SimpleNamespace(
        id=1,
        regd_no="23FE1A0542",
        regulation="R23",
        entry_type="regular",
        role="student",
    )
    with (
        patch("app.rag_pipeline._resolve_code_model", return_value=("qwen2.5-coder:3b", "2m")),
        patch.object(
            rag,
            "_call_ollama_sync",
            return_value=("Use two pointers: left and right.", None, 12.0, 30.0),
        ) as mock_llm,
    ):
        resp = rag.query(
            query="Explain binary search time complexity",
            user=student,
            mode="code",
            code_solution_mode="hint",
        )

    assert resp.audit_log.gate1.status == "GENERAL_MENTOR"
    assert resp.audit_log.llm_backend == "ollama:qwen2.5-coder:3b"
    assert mock_llm.call_args.kwargs["model_name"] == "qwen2.5-coder:3b"
    assert mock_llm.call_args.kwargs["keep_alive"] == "2m"
    assert "HINT-ONLY MODE" in mock_llm.call_args.args[0][0]["content"]
