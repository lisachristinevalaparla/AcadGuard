"""3-way evaluation CLI comparing Vanilla RAG, Cohort RAG (Gate 1), and Two-Gate RAG."""

import argparse
import csv
import json
import random
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from app.cohort_detector import (
    get_supported_regulations,
    is_regulation_sensitive,
    parse_regd_no,
    resolve_profile,
)
from app.config import BASE_DIR, settings
from app.graph_pruner import graph_pruner
from app.ingest import get_chroma_collection, get_embedder
from app.rag_pipeline import TwoGateRAG


def _extractive_text(chunks: List[Dict[str, Any]], limit: int = 4) -> str:
    """Build deterministic extractive answer text from top retrieved chunks."""
    parts = [
        f"[{c['metadata'].get('section_id', 'UNKNOWN')}] {c['text']}"
        for c in chunks[:limit]
    ]
    return "\n\n".join(parts)


def _run_vanilla_rag(
    question: str,
    no_llm: bool,
    rag: TwoGateRAG,
) -> Dict[str, Any]:
    """(A) Vanilla RAG: global ChromaDB search with no Gate 1 filter and no Gate 2 pruning."""
    t0 = time.perf_counter()
    embedder = get_embedder()
    collection = get_chroma_collection()
    emb = embedder.encode([question], normalize_embeddings=True).tolist()
    res = collection.query(query_embeddings=emb, n_results=settings.TOP_K_RETRIEVAL)

    docs = (res.get("documents") or [[]])[0]
    metas = (res.get("metadatas") or [[]])[0]
    chunks = [{"text": d, "metadata": m} for d, m in zip(docs, metas)][:4]

    if no_llm:
        answer = _extractive_text(chunks)
    else:
        blocks = [
            f"[{c['metadata'].get('section_id', 'UNKNOWN')}]: {c['text']}"
            for c in chunks
        ]
        answer, _, _ = rag._call_ollama(question, "ALL", blocks)

    latency_ms = round((time.perf_counter() - t0) * 1000, 2)
    return {
        "answer": answer,
        "clarification_required": False,
        "cited_sections": [c["metadata"].get("section_id", "") for c in chunks],
        "cited_regulations": [c["metadata"].get("regulation", "") for c in chunks],
        "latency_ms": latency_ms,
    }


def _run_cohort_rag(
    question: str,
    regulation: Optional[str],
    no_llm: bool,
    rag: TwoGateRAG,
) -> Dict[str, Any]:
    """(B) Cohort RAG (Gate 1 only): metadata lock + Clarification Gate, no Gate 2 pruning."""
    t0 = time.perf_counter()
    resolved = resolve_profile(regulation, question)
    effective_reg = resolved["regulation"]

    if resolved["needs_clarification"] or (
        not effective_reg and is_regulation_sensitive(question)
    ):
        return {
            "answer": "Please confirm your academic regulation.",
            "clarification_required": True,
            "cited_sections": [],
            "cited_regulations": [],
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        }

    reg_upper = (effective_reg or "R23").strip().upper()
    embedder = get_embedder()
    collection = get_chroma_collection()
    emb = embedder.encode([question], normalize_embeddings=True).tolist()
    res = collection.query(
        query_embeddings=emb,
        n_results=settings.TOP_K_RETRIEVAL,
        where={"regulation": {"$eq": reg_upper}},
    )

    docs = (res.get("documents") or [[]])[0]
    metas = (res.get("metadatas") or [[]])[0]
    chunks = [{"text": d, "metadata": m} for d, m in zip(docs, metas)][:4]

    if no_llm:
        answer = _extractive_text(chunks)
    else:
        blocks = [
            f"[{c['metadata'].get('section_id', 'UNKNOWN')}]: {c['text']}"
            for c in chunks
        ]
        answer, _, _ = rag._call_ollama(question, reg_upper, blocks)

    latency_ms = round((time.perf_counter() - t0) * 1000, 2)
    return {
        "answer": answer,
        "clarification_required": False,
        "cited_sections": [c["metadata"].get("section_id", "") for c in chunks],
        "cited_regulations": [c["metadata"].get("regulation", "") for c in chunks],
        "latency_ms": latency_ms,
    }


def _run_two_gate_rag(
    question: str,
    regulation: Optional[str],
    no_llm: bool,
    rag: TwoGateRAG,
) -> Dict[str, Any]:
    """(C) Two-Gate RAG: Gate 1 metadata lock + Gate 2 NetworkX supersession pruning."""
    if not no_llm:
        resp = rag.query(query=question, regulation=regulation, user_identifier="eval")
        return {
            "answer": resp.answer,
            "clarification_required": resp.clarification_required,
            "cited_sections": [c.section for c in resp.citations],
            "cited_regulations": [c.regulation for c in resp.citations],
            "latency_ms": resp.audit_log.latency_ms,
        }

    t0 = time.perf_counter()
    resolved = resolve_profile(regulation, question)
    effective_reg = resolved["regulation"]
    if resolved["needs_clarification"] or (
        not effective_reg and is_regulation_sensitive(question)
    ):
        return {
            "answer": "Please confirm your academic regulation.",
            "clarification_required": True,
            "cited_sections": [],
            "cited_regulations": [],
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        }

    reg_upper = (effective_reg or "R23").strip().upper()
    embedder = get_embedder()
    collection = get_chroma_collection()
    emb = embedder.encode([question], normalize_embeddings=True).tolist()
    res = collection.query(
        query_embeddings=emb,
        n_results=settings.TOP_K_RETRIEVAL,
        where={"regulation": {"$eq": reg_upper}},
    )
    docs = (res.get("documents") or [[]])[0]
    metas = (res.get("metadatas") or [[]])[0]
    candidates = [{"text": d, "metadata": m, "score": 0.9} for d, m in zip(docs, metas)]

    kept, _, injected = graph_pruner.prune_chunks(candidates, reg_upper, collection)
    final_chunks = (injected + kept)[:4]

    latency_ms = round((time.perf_counter() - t0) * 1000, 2)
    return {
        "answer": _extractive_text(final_chunks),
        "clarification_required": False,
        "cited_sections": [c["metadata"].get("section_id", "") for c in final_chunks],
        "cited_regulations": [c["metadata"].get("regulation", "") for c in final_chunks],
        "latency_ms": latency_ms,
    }


def _evaluate_system(
    name: str,
    runner,
    cases: List[Dict[str, Any]],
    no_llm: bool,
    rag: TwoGateRAG,
) -> Dict[str, Any]:
    """Compute all 7 research metrics across the evaluation dataset."""
    profiled_count = 0
    leakage_count = 0
    supersession_cases = 0
    superseded_cited_count = 0
    keyword_scores: List[float] = []
    precisions: List[float] = []
    recalls: List[float] = []
    clarification_correct = 0
    latencies: List[float] = []

    for case in cases:
        reg = case.get("regulation")
        if not reg and case.get("regd_no"):
            reg = parse_regd_no(case["regd_no"]).get("regulation")

        if runner is _run_vanilla_rag:
            out = runner(case["question"], no_llm, rag)
        else:
            out = runner(case["question"], reg, no_llm, rag)

        latencies.append(out["latency_ms"])
        expects_clarify = bool(case.get("expects_clarification"))
        if out["clarification_required"] == expects_clarify:
            clarification_correct += 1

        if not expects_clarify:
            profiled_count += 1
            cited_regs = [r for r in out["cited_regulations"] if r]
            if any(r != reg for r in cited_regs):
                leakage_count += 1

            blocked_ids = set(case.get("should_be_blocked_ids", []))
            cited_ids = set(out["cited_sections"])
            if blocked_ids:
                supersession_cases += 1
                if blocked_ids & cited_ids:
                    superseded_cited_count += 1

            expected_ids = set(case.get("expected_source_ids", []))
            if expected_ids:
                tp = len(expected_ids & cited_ids)
                precisions.append(tp / max(len(cited_ids), 1))
                recalls.append(tp / len(expected_ids))

            kws = case.get("expected_answer_keywords", [])
            if kws:
                ans_lower = out["answer"].lower()
                hits = sum(1 for kw in kws if kw.lower() in ans_lower)
                keyword_scores.append(hits / len(kws))

    total = max(len(cases), 1)
    return {
        "system": name,
        "cases": len(cases),
        "leakage_rate_pct": round((leakage_count / max(profiled_count, 1)) * 100, 2),
        "superseded_citation_rate_pct": round(
            (superseded_cited_count / max(supersession_cases, 1)) * 100, 2
        ),
        "keyword_accuracy_pct": round(
            (sum(keyword_scores) / max(len(keyword_scores), 1)) * 100, 2
        ),
        "citation_precision_pct": round(
            (sum(precisions) / max(len(precisions), 1)) * 100, 2
        ),
        "citation_recall_pct": round(
            (sum(recalls) / max(len(recalls), 1)) * 100, 2
        ),
        "clarification_accuracy_pct": round((clarification_correct / total) * 100, 2),
        "mean_latency_ms": round(sum(latencies) / total, 2),
    }


def _write_outputs(rows: List[Dict[str, Any]], mode_label: str) -> None:
    """Write eval_results.csv and eval_results.md into backend/results/."""
    results_dir = BASE_DIR / "results"
    results_dir.mkdir(parents=True, exist_ok=True)

    csv_path = results_dir / "eval_results.csv"
    fieldnames = list(rows[0].keys())
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    md_path = results_dir / "eval_results.md"
    lines = [
        f"# AcadGuard AI Evaluation Results ({mode_label})",
        "",
        "| System | Cases | Leakage Rate (%) | Superseded Citation (%) | Keyword Acc (%) | Citation Precision (%) | Citation Recall (%) | Clarification Acc (%) | Mean Latency (ms) |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in rows:
        lines.append(
            f"| {r['system']} | {r['cases']} | {r['leakage_rate_pct']} | "
            f"{r['superseded_clause_citation_rate_pct'] if 'superseded_clause_citation_rate_pct' in r else r['superseded_citation_rate_pct']} | "
            f"{r['keyword_accuracy_pct']} | {r['citation_precision_pct']} | "
            f"{r['citation_recall_pct']} | {r['clarification_accuracy_pct']} | "
            f"{r['mean_latency_ms']} |"
        )
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="AcadGuard AI 3-Way RAG Evaluator")
    parser.add_argument(
        "--no-llm",
        action="store_true",
        help="Run retrieval-only evaluation without calling Ollama.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Evaluate at most N questions from eval_dataset.json.",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="Random seed for deterministic ordering.",
    )
    args = parser.parse_args()
    random.seed(args.seed)

    with settings.EVAL_DATASET_PATH.open("r", encoding="utf-8") as fh:
        cases: List[Dict[str, Any]] = json.load(fh)

    if args.limit is not None and args.limit > 0:
        cases = cases[: args.limit]

    rag = TwoGateRAG()
    rows = [
        _evaluate_system("Vanilla RAG", _run_vanilla_rag, cases, args.no_llm, rag),
        _evaluate_system("Cohort RAG (Gate 1)", _run_cohort_rag, cases, args.no_llm, rag),
        _evaluate_system("Two-Gate RAG", _run_two_gate_rag, cases, args.no_llm, rag),
    ]

    mode_label = "retrieval-only (--no-llm)" if args.no_llm else f"full (Ollama {settings.OLLAMA_MODEL})"
    _write_outputs(rows, mode_label)

    print(f"\n=== AcadGuard AI 3-Way Evaluation ({len(cases)} cases, {mode_label}) ===")
    header = (
        f"{'System':<22} {'Leak%':>7} {'SupCite%':>9} {'KwAcc%':>8} "
        f"{'Prec%':>7} {'Rec%':>7} {'Clar%':>7} {'Lat(ms)':>9}"
    )
    print(header)
    print("-" * len(header))
    for r in rows:
        print(
            f"{r['system']:<22} "
            f"{r['leakage_rate_pct']:>7.2f} "
            f"{r['superseded_citation_rate_pct']:>9.2f} "
            f"{r['keyword_accuracy_pct']:>8.2f} "
            f"{r['citation_precision_pct']:>7.2f} "
            f"{r['citation_recall_pct']:>7.2f} "
            f"{r['clarification_accuracy_pct']:>7.2f} "
            f"{r['mean_latency_ms']:>9.2f}"
        )
    print("\nSaved: backend/results/eval_results.csv and backend/results/eval_results.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
