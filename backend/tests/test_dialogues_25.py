"""
25 scripted dialogues verifying conversational persona, safety routing,
edge-input handling, staff tone, 2 rule-based follow-up chips, zero non-Latin
characters, and zero regulation answers without retrieved context.
"""

from types import SimpleNamespace
import re
import sys
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.rag_pipeline import two_gate_rag  # noqa: E402

_NON_LATIN_RE = re.compile(
    r"[\u0900-\u097F\u0C00-\u0C7F\u0B80-\u0BFF\u0C80-\u0CFF\u0D00-\u0D7F\u0600-\u06FF\u4E00-\u9FFF]"
)


def _assert_clean_english(text: str) -> None:
    assert text and text.strip(), "Response text must not be empty"
    assert not _NON_LATIN_RE.search(text), f"Non-Latin script leaked into reply: {text!r}"


def _student(regd_no: str = "23FE1A0542", reg: str = "R23"):
    return SimpleNamespace(role="student", regd_no=regd_no, regulation=reg)


def _staff(role: str = "faculty"):
    return SimpleNamespace(role=role, regd_no=None, regulation=None)


@pytest.fixture
def fast_llm(monkeypatch):
    """Stub _call_ollama_sync so 25 dialogues run deterministically without slow CPU LLM calls."""
    calls = []

    def _fake_ollama(messages, temperature, num_predict, model_name=None, keep_alive=None):
        calls.append({"messages": messages, "model": model_name})
        sys_msg = messages[0]["content"]
        if "Verified Context:" in messages[-1]["content"]:
            return (
                "Direct answer: Based on your regulation, 75% attendance is required.\n"
                "- Minimum 75% overall attendance is needed.\n"
                "- Condonation applies between 65% and 75% for valid medical reasons.\n"
                "What to do next: Check your attendance portal.",
                None,
                10,
                25,
            )
        return (
            "Here is a clear, step-by-step plan for you.\n"
            "- Start with arrays, strings, and recursion.\n"
            "- Practice 2 problems daily.\n"
            "What to do next: Pick one topic and begin today.",
            None,
            10,
            20,
        )

    monkeypatch.setattr(two_gate_rag, "_call_ollama_sync", _fake_ollama)
    return calls


# --- Small talk, menu, and edge inputs (no retrieval, no audit log) ---

def test_01_greeting_hi():
    r = two_gate_rag.query("Hi!", user=_student())
    _assert_clean_english(r.answer)
    assert r.audit_log is None
    assert len(r.follow_ups) == 2


def test_02_greeting_good_morning():
    r = two_gate_rag.query("Good morning", user=_student())
    _assert_clean_english(r.answer)
    assert r.audit_log is None
    assert len(r.follow_ups) == 2


def test_03_thanks():
    r = two_gate_rag.query("Thanks a lot!", user=_student())
    _assert_clean_english(r.answer)
    assert r.audit_log is None
    assert len(r.follow_ups) == 2


def test_04_study_stress():
    r = two_gate_rag.query("I am really stressed about my exams", user=_student())
    _assert_clean_english(r.answer)
    assert r.audit_log is None
    assert "breathe" in r.answer.lower() or "step" in r.answer.lower()
    assert len(r.follow_ups) == 2


def test_05_what_can_you_do_menu():
    r = two_gate_rag.query("What can you do?", user=_student())
    _assert_clean_english(r.answer)
    assert r.audit_log is None
    assert "regulations" in r.answer.lower()
    assert "placements" in r.answer.lower()
    assert len(r.follow_ups) >= 2


def test_06_empty_input():
    r = two_gate_rag.query("", user=_student())
    _assert_clean_english(r.answer)
    assert r.audit_log is None
    assert len(r.follow_ups) == 2


def test_07_whitespace_input():
    r = two_gate_rag.query("   \n\t  ", user=_student())
    _assert_clean_english(r.answer)
    assert r.audit_log is None
    assert len(r.follow_ups) == 2


def test_08_i_dont_know():
    r = two_gate_rag.query("I don't know", user=_student())
    _assert_clean_english(r.answer)
    assert r.audit_log is None
    assert len(r.follow_ups) == 2


def test_09_very_long_input(fast_llm):
    long_q = "What is the minimum attendance rule for exams? " + ("extra words " * 250)
    r = two_gate_rag.query(long_q, user=_student())
    _assert_clean_english(r.answer)
    assert r.audit_log is not None
    assert r.audit_log.gate1.status == "LOCKED"
    assert len(r.follow_ups) == 2


def test_10_telugu_input():
    r = two_gate_rag.query("హాజరు నియమం ఏమిటి?", user=_student())
    _assert_clean_english(r.answer)
    assert r.audit_log is None
    assert "english" in r.answer.lower()
    assert "simplify" in r.answer.lower()
    assert len(r.follow_ups) == 2


def test_11_hinglish_input(fast_llm):
    # General Hinglish -> clear English template offering to simplify
    r_gen = two_gate_rag.query("bhai placement ke liye kya padhna chahiye", user=_student())
    _assert_clean_english(r_gen.answer)
    assert r_gen.audit_log is None
    assert "english" in r_gen.answer.lower()
    assert "simplify" in r_gen.answer.lower()
    assert len(r_gen.follow_ups) == 2

    # Regulation Hinglish -> MUST still go through TwoGateRAG (safety rule) and reply in clean English
    r_reg = two_gate_rag.query("bhai attendance kitna chahiye exam ke liye", user=_student())
    _assert_clean_english(r_reg.answer)
    assert r_reg.audit_log is not None
    assert r_reg.audit_log.gate1.status == "LOCKED"


# --- Regulation safety routing (MUST go through TwoGateRAG) ---

def test_12_attendance_rule_r23(fast_llm):
    r = two_gate_rag.query("What is the minimum attendance percentage?", user=_student())
    _assert_clean_english(r.answer)
    assert r.audit_log is not None
    assert r.audit_log.gate1.status == "LOCKED"
    assert r.audit_log.gate1.regulation == "R23"
    assert len(r.follow_ups) == 2


def test_13_credits_rule_r23(fast_llm):
    r = two_gate_rag.query("How many credits are required for promotion?", user=_student())
    _assert_clean_english(r.answer)
    assert r.audit_log is not None
    assert r.audit_log.gate1.status == "LOCKED"


def test_14_exam_pattern_r23(fast_llm):
    r = two_gate_rag.query("What is the exam pattern?", user=_student())
    _assert_clean_english(r.answer)
    assert r.audit_log is not None
    assert r.audit_log.gate1.status == "LOCKED"
    assert any("warm, patient student advisor" in c["messages"][0]["content"] for c in fast_llm)


def test_15_grading_rule_r23(fast_llm):
    r = two_gate_rag.query("How are grades and SGPA calculated?", user=_student())
    _assert_clean_english(r.answer)
    assert r.audit_log is not None
    assert r.audit_log.gate1.status == "LOCKED"


def test_16_fees_rule_r23(fast_llm):
    r = two_gate_rag.query("What is the condonation fee and exam fees rule?", user=_student())
    _assert_clean_english(r.answer)
    assert r.audit_log is not None
    assert r.audit_log.gate1.status == "LOCKED"


def test_17_circulars_rule_r23(fast_llm):
    r = two_gate_rag.query("Are there any exam circulars for R23?", user=_student())
    _assert_clean_english(r.answer)
    assert r.audit_log is not None
    assert r.audit_log.gate1.status == "LOCKED"


def test_18_missing_regulation_r26():
    r = two_gate_rag.query("What is the attendance rule?", user=_student("26FE1A0501", "R26"))
    _assert_clean_english(r.answer)
    assert "not been uploaded yet" in r.answer.lower()
    assert r.audit_log is not None
    assert r.audit_log.gate1.status == "NOT_UPLOADED"


def test_19_no_regulation_answer_without_context(monkeypatch):
    monkeypatch.setattr(
        "app.rag_pipeline.run_retrieval_pipeline_for_regulation",
        lambda **kwargs: {
            "where_filter": {"regulation": "R23"},
            "candidates": [],
            "embed_ms": 1.0,
            "chroma_ms": 1.0,
            "gate2_ms": 0.1,
            "rerank_ms": 0.0,
            "pruned_records": [],
            "injected_circulars": [],
            "final_chunks": [],
            "reranker_model": "none",
            "reranked_order": [],
            "abstained": False,
        },
    )
    called = []
    monkeypatch.setattr(two_gate_rag, "_call_ollama_sync", lambda *a, **kw: called.append(1))
    r = two_gate_rag.query("What is the attendance rule?", user=_student())
    _assert_clean_english(r.answer)
    assert "not found" in r.answer.lower()
    assert "exam branch" in r.answer.lower()
    assert called == [], "LLM must NOT be called when retrieved context is empty"


def test_20_clarification_gate_unprofiled():
    r = two_gate_rag.query("What is the attendance rule?", user=None)
    _assert_clean_english(r.answer)
    assert r.clarification_required is True
    assert r.audit_log is not None
    assert r.audit_log.gate1.status == "CLARIFICATION_REQUIRED"


# --- Non-regulation modes (Placement, Code, General) ---

def test_21_placement_roadmap(fast_llm):
    r = two_gate_rag.query("Give me a 4-week DSA roadmap for placements", user=_student())
    _assert_clean_english(r.answer)
    assert r.audit_log is not None
    assert r.audit_log.gate1.status == "GENERAL_MENTOR"
    assert r.audit_log.gate2.status == "SKIPPED"
    assert len(r.follow_ups) == 2


def test_22_code_assistant(fast_llm):
    r = two_gate_rag.query("Write a binary search function in Python", user=_student())
    _assert_clean_english(r.answer)
    assert r.audit_log is not None
    assert r.audit_log.gate1.status == "GENERAL_MENTOR"
    assert len(r.follow_ups) == 2


def test_23_general_study_tips(fast_llm):
    r = two_gate_rag.query("How should I organize my study notes?", user=_student())
    _assert_clean_english(r.answer)
    assert r.audit_log is not None
    assert r.audit_log.gate1.status == "GENERAL_MENTOR"
    assert len(r.follow_ups) == 2


# --- Staff concise tone & prompt token budget ---

def test_24_staff_concise_tone(fast_llm):
    r = two_gate_rag.query(
        "What is the minimum attendance rule?",
        regulation="R23",
        user=_staff("faculty"),
    )
    _assert_clean_english(r.answer)
    assert r.audit_log is not None
    assert r.audit_log.gate1.status == "LOCKED"
    sys_prompt = fast_llm[0]["messages"][0]["content"]
    assert "concise, direct, and professional" in sys_prompt


def test_25_system_prompts_under_200_tokens():
    reg_s, _ = two_gate_rag._regulation_prompts("exam pattern", "R23", ["ctx"], "short", is_staff=False)
    staff_s, _ = two_gate_rag._regulation_prompts("exam pattern", "R23", ["ctx"], "short", is_staff=True)
    mentor_s, _ = two_gate_rag._mentor_prompts("placement roadmap", "R23", [], "short", intent="placement")
    code_s, _, _ = two_gate_rag._code_prompts("binary search", [], "short")
    for msgs in (reg_s, staff_s, mentor_s, code_s):
        word_count = len(msgs[0]["content"].split())
        assert word_count < 150, f"System prompt too long ({word_count} words): {msgs[0]['content']}"
