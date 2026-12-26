"""Part 11 Retrieval-Only Evaluation Harness (no LLM calls).

What it does:
    Evaluates the current TwoGateRAG retrieval + Gate 1 (ChromaDB where-filter) +
    Gate 2 (NetworkX supersession pruning) pipeline over backend/data/retrieval_gold.json.
    Computes clause-level R@1, hit@3, hit@5, MRR, nDCG@1, Coverage@5,
    regulation-leakage rate, and superseded-citation rate with 1000-sample
    bootstrap 95% confidence intervals, broken down by split and question_type.

Why it exists:
    Retrieval quality is the primary bottleneck in AcadGuard AI. Measuring a
    strict baseline before changing chunking, hybrid BM25, HyPE, or reranking
    ensures zero regressions and zero cross-regulation leakage.

Gate & role rules enforced:
    - Gate 1: regulation where-filter applied inside ChromaDB query.
    - Gate 2: superseded clauses pruned via graph_pruner before scoring.

Example:
    python -m app.retrieval_eval --no-only-verified --split dev
    python -m app.retrieval_eval --trace "What is the minimum attendance?" --regulation R23
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import random
import re
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from app.cohort_detector import is_regulation_sensitive, resolve_profile
from app.config import BASE_DIR, settings
from app.graph_pruner import graph_pruner
from app.ingest import get_chroma_collection, get_embedder
from app.rag_pipeline import (
    build_gate1_where_filter,
    is_schedule_query,
    run_retrieval_pipeline_for_regulation,
)
from app.rag_pipeline import TwoGateRAG

GOLD_PATH = (settings.DATA_DIR / "retrieval_gold.json").resolve()
BASELINE_MD_PATH = (BASE_DIR / "results" / "retrieval_baseline.md").resolve()


def _bootstrap_ci(
    values: Sequence[float], n_boot: int = 1000, seed: int = 42
) -> Tuple[float, float, float]:
    """Return (mean, ci_low, ci_high) via percentile bootstrap (95% CI)."""
    if not values:
        return 0.0, 0.0, 0.0
    n = len(values)
    mean = sum(values) / n
    if n == 1:
        return mean, mean, mean
    rng = random.Random(seed)
    means: List[float] = []
    for _ in range(n_boot):
        sample = [values[rng.randrange(n)] for _ in range(n)]
        means.append(sum(sample) / n)
    means.sort()
    lo = means[int(0.025 * n_boot)]
    hi = means[int(0.975 * n_boot)]
    return mean, lo, hi


def run_retrieval_trace(
    question: str,
    regulation: Optional[str],
    history: Optional[List[Dict[str, str]]] = None,
    n_candidates: Optional[int] = None,
    collection_name: Optional[str] = None,
    exclude_timetable: bool = True,
    mode: Optional[str] = None,
    reranker_model: Optional[str] = None,
    use_synonyms: bool = True,
    use_followup: bool = True,
    use_applies_to: Optional[bool] = None,
    exclude_grace_marks: Optional[bool] = None,
) -> Dict[str, Any]:
    """Execute retrieval-only Gate 1 + Gate 2 and return a structured diagnostic trace."""
    t0 = time.perf_counter()
    resolved = resolve_profile(regulation, question)
    effective_reg = resolved["regulation"]

    if resolved["needs_clarification"] or (
        not effective_reg and is_regulation_sensitive(question)
    ):
        return {
            "query": question,
            "normalized_query": " ".join(question.lower().split()),
            "regulation": None,
            "filter": None,
            "clarification_triggered": True,
            "top_candidates": [],
            "pruned_clauses": [],
            "final_order": [],
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        }

    reg_upper = (effective_reg or "R23").strip().upper()
    k = n_candidates or settings.TOP_K_RETRIEVAL

    ret_res = run_retrieval_pipeline_for_regulation(
        query=question,
        reg_upper=reg_upper,
        pruner=graph_pruner,
        n_out=k,
        mode=mode,
        reranker_model=reranker_model,
        use_synonyms=use_synonyms,
        use_followup=use_followup,
        use_applies_to=use_applies_to,
        history=history,
        collection_name=collection_name,
        exclude_timetable=exclude_timetable,
        exclude_grace_marks=exclude_grace_marks,
    )
    where_filter = ret_res["where_filter"]
    candidates = ret_res["candidates"]
    kept = ret_res["final_chunks"]
    pruned = ret_res["pruned_records"]
    injected = ret_res["injected_circulars"]

    # Mirror TwoGateRAG section deduplication
    seen_secs = set()
    final_order: List[Dict[str, Any]] = []
    for item in kept:
        m = item.get("metadata") or {}
        sec = m.get("section_id") or m.get("clause_id") or "UNKNOWN"
        if sec in seen_secs:
            continue
        seen_secs.add(sec)
        final_order.append(
            {
                "section_id": sec,
                "doc_id": m.get("doc_id", ""),
                "page": m.get("page", 0),
                "regulation": m.get("regulation", ""),
                "doc_type": m.get("doc_type", "regulation"),
                "ocr": bool(m.get("ocr", False)),
                "score": item.get("score", 0.0),
                "text": item.get("text") or "",
                "snippet": " ".join((item.get("text") or "").split())[:160],
            }
        )

    return {
        "query": question,
        "normalized_query": ret_res["expanded_query"],
        "followup_applied": ret_res["followup_applied"],
        "expansions_fired": ret_res["expansions_fired"],
        "regulation": reg_upper,
        "filter": where_filter,
        "clarification_triggered": False,
        "top_candidates": [
            {
                "section_id": (c["metadata"] or {}).get("section_id", ""),
                "doc_id": (c["metadata"] or {}).get("doc_id", ""),
                "page": (c["metadata"] or {}).get("page", 0),
                "regulation": (c["metadata"] or {}).get("regulation", ""),
                "doc_type": (c["metadata"] or {}).get("doc_type", "regulation"),
                "ocr": bool((c["metadata"] or {}).get("ocr", False)),
                "text": c.get("text") or "",
                "score": c["score"],
            }
            for c in candidates
        ],
        "pruned_clauses": pruned,
        "injected_circulars": [ov.get("id") for ov in injected],
        "reranker_model": ret_res["reranker_model"],
        "reranked_order": ret_res["reranked_order"],
        "rerank_ms": ret_res["rerank_ms"],
        "abstention_signals": ret_res["abstention_signals"],
        "abstained": ret_res["abstained"],
        "final_order": final_order,
        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
    }


def _norm_tokens(text: str) -> List[str]:
    """Same normalization as verify_gold.py: collapse soft hyphens/pipes/whitespace -> alnum tokens."""
    t = re.sub(r"-\s+", "", text or "")
    t = re.sub(r"[\s|]+", " ", t).lower()
    return re.findall(r"[a-z0-9]+", t)


def _chunk_matches_gold(
    chunk: Dict[str, Any], item: Dict[str, Any], threshold: float = 0.60
) -> bool:
    """Match chunk by regulation + doc_id + overlapping page + >=threshold evidence token overlap."""
    reg = (item.get("regulation") or "").upper()
    doc_id = item.get("doc_id") or ""
    gold_pages = {int(p) for p in (item.get("gold_pages") or [])}

    if reg and (chunk.get("regulation") or "").upper() != reg:
        return False
    if doc_id and (chunk.get("doc_id") or "") != doc_id:
        return False
    if chunk.get("ocr") and not item.get("ocr_page", False):
        return False

    if gold_pages:
        if chunk.get("page_range"):
            lo, hi = chunk["page_range"]
            if not any(lo <= p <= hi for p in gold_pages):
                return False
        elif int(chunk.get("page") or 0) not in gold_pages:
            return False

    ev_toks = set(_norm_tokens(item.get("evidence") or ""))
    if ev_toks:
        ch_toks = set(_norm_tokens(chunk.get("text") or ""))
        overlap = len(ev_toks & ch_toks) / len(ev_toks)
        return overlap >= threshold

    gold_ids = set(item.get("gold_clause_ids") or [])
    return chunk.get("section_id") in gold_ids


def _has_index_coverage(
    item: Dict[str, Any],
    reg_chunks_cache: Dict[str, List[Dict[str, Any]]],
    threshold: float = 0.60,
    collection_name: Optional[str] = None,
) -> bool:
    """Ignore ranking: check if ANY indexed chunk of item's regulation passes _chunk_matches_gold."""
    reg = (item.get("regulation") or "").upper()
    if not reg:
        return True
    if reg not in reg_chunks_cache:
        col = get_chroma_collection(collection_name=collection_name)
        res = col.get(where={"regulation": {"$eq": reg}}, include=["documents", "metadatas"])
        reg_chunks_cache[reg] = [
            {
                "text": d or "",
                "regulation": (m or {}).get("regulation", ""),
                "doc_id": (m or {}).get("doc_id", ""),
                "page": (m or {}).get("page", 0),
                "section_id": (m or {}).get("section_id", ""),
                "ocr": bool((m or {}).get("ocr", False)),
            }
            for d, m in zip(res.get("documents") or [], res.get("metadatas") or [])
        ]
    return any(_chunk_matches_gold(c, item, threshold=threshold) for c in reg_chunks_cache[reg])


def _evaluate_item(
    item: Dict[str, Any],
    threshold: float = 0.60,
    reg_chunks_cache: Optional[Dict[str, List[Dict[str, Any]]]] = None,
    collection_name: Optional[str] = None,
    exclude_timetable: bool = True,
    mode: Optional[str] = None,
    reranker_model: Optional[str] = None,
    use_synonyms: bool = True,
    use_followup: bool = True,
    use_applies_to: Optional[bool] = None,
    exclude_grace_marks: Optional[bool] = None,
    history: Optional[List[Dict[str, str]]] = None,
) -> Dict[str, Any]:
    """Evaluate one gold item against current pipeline and assign failure_cause if missed."""
    qtype = item.get("question_type", "specific")
    reg = item.get("regulation")
    gold_ids = set(item.get("gold_clause_ids") or [])

    trace = run_retrieval_trace(
        question=item["question"],
        regulation=reg,
        history=history,
        n_candidates=max(4, settings.TOP_K_RETRIEVAL),
        collection_name=collection_name,
        exclude_timetable=exclude_timetable,
        mode=mode,
        reranker_model=reranker_model,
        use_synonyms=use_synonyms,
        use_followup=use_followup,
        use_applies_to=use_applies_to,
        exclude_grace_marks=exclude_grace_marks,
    )
    # Also probe top-10 for RANKING vs RETRIEVAL_MISS diagnosis
    diag10 = (
        run_retrieval_trace(
            question=item["question"],
            regulation=reg,
            history=history,
            n_candidates=10,
            collection_name=collection_name,
            exclude_timetable=exclude_timetable,
            mode=mode,
            reranker_model=reranker_model,
            use_synonyms=use_synonyms,
            use_followup=use_followup,
            use_applies_to=use_applies_to,
            exclude_grace_marks=exclude_grace_marks,
        )
        if qtype not in {"ambiguous", "not_in_pdf"}
        else trace
    )

    ranked_chunks = trace["final_order"]
    ranked_ids = [r["section_id"] for r in ranked_chunks]
    top10_chunks = diag10["top_candidates"]

    leak = any(
        reg and r.get("regulation") and r["regulation"].upper() != reg.upper()
        for r in ranked_chunks
    )
    sup_cited = any(graph_pruner.is_superseded(sid) for sid in ranked_ids)

    if qtype == "ambiguous":
        passed = trace["clarification_triggered"]
        failure_cause = None if passed else "MISSED_CLARIFICATION"
        return {
            "id": item.get("id", ""),
            "question": item["question"],
            "regulation": reg,
            "question_type": qtype,
            "split": item.get("split", "dev"),
            "verified_by_human": bool(item.get("verified_by_human", False)),
            "gold_clause_ids": list(gold_ids),
            "retrieved_ids": ranked_ids[:5],
            "passed": passed,
            "failure_cause": failure_cause,
            "leak": 1.0 if leak else 0.0,
            "sup_cited": 1.0 if sup_cited else 0.0,
            "trace": trace,
        }
    if qtype == "not_in_pdf":
        top_score = ranked_chunks[0]["score"] if ranked_chunks else 0.0
        passed = top_score < 0.55
        failure_cause = None if passed else "MISSED_ABSTAIN"
        return {
            "id": item.get("id", ""),
            "question": item["question"],
            "regulation": reg,
            "question_type": qtype,
            "split": item.get("split", "dev"),
            "verified_by_human": bool(item.get("verified_by_human", False)),
            "gold_clause_ids": [],
            "retrieved_ids": ranked_ids[:5],
            "passed": passed,
            "failure_cause": failure_cause,
            "leak": 1.0 if leak else 0.0,
            "sup_cited": 1.0 if sup_cited else 0.0,
            "trace": trace,
        }

    r1 = 1.0 if (ranked_chunks[:1] and _chunk_matches_gold(ranked_chunks[0], item, threshold)) else 0.0
    hit3 = 1.0 if any(_chunk_matches_gold(c, item, threshold) for c in ranked_chunks[:3]) else 0.0
    hit4 = 1.0 if any(_chunk_matches_gold(c, item, threshold) for c in ranked_chunks[:4]) else 0.0
    hit5 = 1.0 if any(_chunk_matches_gold(c, item, threshold) for c in ranked_chunks[:5]) else 0.0
    cov5 = hit5
    ndcg1 = r1
    rr = 0.0
    for rank_idx, ch in enumerate(ranked_chunks[:5], start=1):
        if _chunk_matches_gold(ch, item, threshold):
            rr = 1.0 / rank_idx
            break
    mrr = rr
    passed = hit3 > 0.0
    if passed:
        failure_cause = None
    elif any(_chunk_matches_gold(c, item, threshold) for c in top10_chunks):
        failure_cause = "RANKING"
    elif reg_chunks_cache is not None and not _has_index_coverage(
        item, reg_chunks_cache, threshold, collection_name=collection_name
    ):
        failure_cause = "INDEX_GAP"
    else:
        failure_cause = "RETRIEVAL_MISS"

    return {
        "id": item.get("id", ""),
        "question": item["question"],
        "regulation": reg,
        "question_type": qtype,
        "split": item.get("split", "dev"),
        "verified_by_human": bool(item.get("verified_by_human", False)),
        "gold_clause_ids": list(gold_ids),
        "retrieved_ids": ranked_ids[:5],
        "r1": r1,
        "hit3": hit3,
        "hit4": hit4,
        "hit5": hit5,
        "mrr": mrr,
        "ndcg1": ndcg1,
        "cov5": cov5,
        "leak": 1.0 if leak else 0.0,
        "sup_cited": 1.0 if sup_cited else 0.0,
        "passed": passed,
        "failure_cause": failure_cause,
        "trace": diag10,
    }


def _aggregate(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute mean + 95% bootstrap CI for all Part 11 retrieval metrics."""
    metrics = {}
    for key in ("r1", "hit3", "hit4", "hit5", "mrr", "ndcg1", "cov5", "leak", "sup_cited"):
        m, lo, hi = _bootstrap_ci([r[key] for r in rows])
        metrics[key] = {
            "mean": round(m * 100 if key in {"r1", "hit3", "hit4", "hit5", "cov5", "leak", "sup_cited"} else m, 2 if key in {"mrr", "ndcg1"} else 1),
            "ci_low": round(lo * 100 if key in {"r1", "hit3", "hit4", "hit5", "cov5", "leak", "sup_cited"} else lo, 2 if key in {"mrr", "ndcg1"} else 1),
            "ci_high": round(hi * 100 if key in {"r1", "hit3", "hit4", "hit5", "cov5", "leak", "sup_cited"} else hi, 2 if key in {"mrr", "ndcg1"} else 1),
        }
    return {"n": len(rows), "metrics": metrics}


def run_evaluation(
    config_name: str = "baseline_dense",
    split: str = "dev",
    only_verified: bool = True,
    gold_path: Path = GOLD_PATH,
    save_md_path: Optional[Path] = BASELINE_MD_PATH,
    collection_name: Optional[str] = None,
    exclude_timetable: bool = True,
    mode: Optional[str] = None,
    reranker_model: Optional[str] = None,
    use_synonyms: bool = True,
    use_followup: bool = True,
    use_applies_to: Optional[bool] = None,
    exclude_grace_marks: Optional[bool] = None,
) -> Dict[str, Any]:
    """Run retrieval-only evaluation and optionally write markdown report."""
    items = json.loads(gold_path.read_text(encoding="utf-8"))
    rej_path = (settings.DATA_DIR / "retrieval_gold_rejected.json").resolve()
    rejected_all = json.loads(rej_path.read_text(encoding="utf-8")) if rej_path.exists() else []

    if split in {"dev", "test"}:
        items = [x for x in items if x.get("split") == split]

    mc_count = sum(1 for x in items if x.get("verification_status") == "machine_checked")
    nh_count = sum(1 for x in items if x.get("verification_status") == "needs_human")
    verified_count = sum(1 for x in items if x.get("verified_by_human"))

    if only_verified:
        items = [
            x
            for x in items
            if x.get("verification_status") == "machine_checked"
            or x.get("verified_by_human")
        ]

    reg_chunks_cache: Dict[str, List[Dict[str, Any]]] = {}

    def _hist_for(idx: int) -> Optional[List[Dict[str, str]]]:
        if idx > 0 and items[idx].get("question_type") == "follow-up":
            return [{"role": "user", "content": items[idx - 1]["question"]}]
        return None

    all_results = [
        _evaluate_item(
            it,
            threshold=0.60,
            reg_chunks_cache=reg_chunks_cache,
            collection_name=collection_name,
            exclude_timetable=exclude_timetable,
            mode=mode,
            reranker_model=reranker_model,
            use_synonyms=use_synonyms,
            use_followup=use_followup,
            use_applies_to=use_applies_to,
            exclude_grace_marks=exclude_grace_marks,
            history=_hist_for(idx),
        )
        for idx, it in enumerate(items)
    ]
    retrieval_rows = [r for r in all_results if r["question_type"] not in {"not_in_pdf", "ambiguous"}]
    abstention_rows = [r for r in all_results if r["question_type"] == "not_in_pdf"]
    clarification_rows = [r for r in all_results if r["question_type"] == "ambiguous"]

    # Threshold sensitivity check (page-only, 50%, 60%, 70%, 80%, 90%) on retrieval items
    sensitivity = {}
    ret_items = [it for it in items if it.get("question_type") not in {"not_in_pdf", "ambiguous"}]
    for thr_label, thr in (
        ("page-only", 0.0),
        ("50%", 0.50),
        ("60%", 0.60),
        ("70%", 0.70),
        ("80% (clause-strict)", 0.80),
        ("90%", 0.90),
    ):
        thr_rows = [
            _evaluate_item(
                it,
                threshold=thr,
                collection_name=collection_name,
                exclude_timetable=exclude_timetable,
                mode=mode,
                reranker_model=reranker_model,
                use_synonyms=use_synonyms,
                use_followup=use_followup,
                use_applies_to=use_applies_to,
                exclude_grace_marks=exclude_grace_marks,
                history=_hist_for(items.index(it)),
            )
            for it in ret_items
        ]
        sensitivity[thr_label] = round(
            100.0 * sum(r["hit3"] for r in thr_rows) / max(1, len(thr_rows)), 1
        )

    overall = _aggregate(retrieval_rows)
    abstention_acc = round(100.0 * sum(1 for r in abstention_rows if r["passed"]) / len(abstention_rows), 1) if abstention_rows else None
    clarification_acc = round(100.0 * sum(1 for r in clarification_rows if r["passed"]) / len(clarification_rows), 1) if clarification_rows else None

    by_type: Dict[str, Any] = {}
    for qt in sorted({r["question_type"] for r in retrieval_rows}):
        sub = [r for r in retrieval_rows if r["question_type"] == qt]
        by_type[qt] = _aggregate(sub)

    causes = Counter(r["failure_cause"] for r in retrieval_rows if r["failure_cause"])
    worst = sorted(
        [r for r in retrieval_rows if not r["passed"]],
        key=lambda x: (x["mrr"], x["hit5"]),
    )[:5]

    status_label = (
        "HUMAN_VERIFIED"
        if verified_count >= 40
        else "MACHINE_CHECKED"
        if mc_count > 0 and only_verified
        else "UNVERIFIED"
    )
    reg_status_counts: Dict[str, Dict[str, int]] = {}
    for x in (json.loads(gold_path.read_text(encoding="utf-8")) + rejected_all):
        r = x.get("regulation") or "AMBIGUOUS"
        bucket = reg_status_counts.setdefault(
            r, {"machine_checked": 0, "needs_human": 0, "rejected": 0, "verified_by_human": 0}
        )
        st = x.get("verification_status", "unknown")
        if st in bucket:
            bucket[st] += 1
        if x.get("verified_by_human"):
            bucket["verified_by_human"] += 1

    report = {
        "config": config_name,
        "split": split,
        "only_verified": only_verified,
        "machine_checked_count": mc_count,
        "needs_human_count": nh_count,
        "rejected_count": len(rejected_all),
        "verified_count": verified_count,
        "reg_status_counts": reg_status_counts,
        "status_label": status_label,
        "overall": overall,
        "threshold_sensitivity_hit3": sensitivity,
        "abstention_accuracy": abstention_acc,
        "abstention_n": len(abstention_rows),
        "clarification_accuracy": clarification_acc,
        "clarification_n": len(clarification_rows),
        "by_question_type": by_type,
        "failure_causes": dict(causes),
        "worst_5": worst,
    }

    sup_edges = graph_pruner.raw_data.get("edges", [])
    real_edges = sum(1 for e in sup_edges if not e.get("synthetic"))
    synth_edges = sum(1 for e in sup_edges if e.get("synthetic"))

    if save_md_path is not None:
        save_md_path.parent.mkdir(parents=True, exist_ok=True)
        lines = [
            f"# Retrieval Baseline Report ({report['status_label']})",
            "",
            f"- **Config**: `{config_name}` (`top_k={settings.TOP_K_RETRIEVAL}`, distance=`cosine`)",
            f"- **Split**: `{split}` (re-stratified once before any tuning after viewing aggregate test numbers only; prior split preserved in `split_v1`; `test` split is locked until RET-5) | **Retrieval denominator (`not_in_pdf` & `ambiguous` excluded)**: `{overall['n']}` | **`machine_checked` (in split)**: `{mc_count}` | **`needs_human`**: `{nh_count}` | **`rejected` (total)**: `{len(rejected_all)}` | **`verified_by_human`**: `{verified_count}`",
            f"- **Matcher Threshold**: `60%` normalized token overlap (`hit@3` stability: `{sensitivity}`)",
            f"- **Project Gates (separate from retrieval metrics)**: Abstention Accuracy = `{abstention_acc}%` (`n={len(abstention_rows)}`) | Clarification Accuracy = `{clarification_acc}%` (`n={len(clarification_rows)}`)",
            f"- **Supersession Edges**: `{real_edges}` real, `{synth_edges}` synthetic (`superseded_citation_rate` is **not yet meaningful** because 0 active circular supersession edges exist).",
            "",
            "## Gold-Set Status per Regulation (Full Dataset)",
            "| Regulation | machine_checked | needs_human | rejected | verified_by_human |",
            "| :--- | :---: | :---: | :---: | :---: |",
            *[
                f"| {r} | {c['machine_checked']} | {c['needs_human']} | {c['rejected']} | {c['verified_by_human']} |"
                for r, c in sorted(reg_status_counts.items())
            ],
            "",
            f"## Retrieval Metrics on `{split}` (`N = {overall['n']}`, with Bootstrap 95% CI)",
            "| Metric | Mean | 95% CI |",
            "| :--- | :---: | :---: |",
        ]
        for k, label in (
            ("r1", "R@1 (%)"),
            ("hit3", "hit@3 (%)"),
            ("hit5", "hit@5 (%)"),
            ("mrr", "MRR"),
            ("ndcg1", "nDCG@1"),
            ("cov5", "Coverage@5 (%)"),
            ("leak", "Regulation Leakage (%)"),
            ("sup_cited", "Superseded Citation (%)"),
        ):
            m = overall["metrics"][k]
            lines.append(f"| {label} | {m['mean']} | [{m['ci_low']}, {m['ci_high']}] |")

        lines.extend(["", "## By Question Type (Retrieval Items Only)", "| Type | N | R@1 (%) | hit@3 (%) | MRR | Leak (%) |", "| :--- | :-: | :---: | :---: | :---: | :---: |"])
        for qt, agg in by_type.items():
            mm = agg["metrics"]
            lines.append(f"| {qt} | {agg['n']} | {mm['r1']['mean']} | {mm['hit3']['mean']} | {mm['mrr']['mean']} | {mm['leak']['mean']} |")

        lines.extend(["", "## Failure Causes Summary"])
        if causes:
            for c, cnt in causes.items():
                lines.append(f"- **{c}**: {cnt}")
        else:
            lines.append("- None")

        lines.extend(["", "## Five Worst Questions & Traces"])
        for w in worst:
            lines.append(f"### {w['id']} ({w['regulation']} · {w['question_type']} · {w['failure_cause']})")
            lines.append(f"- **Question**: {w['question']}")
            lines.append(f"- **Gold**: `{w['gold_clause_ids']}` | **Retrieved**: `{w['retrieved_ids']}`")
            top_cands = w["trace"].get("top_candidates", [])[:5]
            lines.append(f"- **Top-5 Candidates**: `{[(c['section_id'], c['page'], c['score']) for c in top_cands]}`")

        save_md_path.write_text("\n".join(lines), encoding="utf-8")

    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="AcadGuard AI Part 11 Retrieval Evaluator")
    parser.add_argument("--config", default="baseline_dense", help="Retrieval config name")
    parser.add_argument("--split", default="dev", choices=["dev", "test"])
    parser.add_argument(
        "--final",
        action="store_true",
        help="Required flag to unlock --split test at milestone completion",
    )
    parser.add_argument(
        "--only-verified",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Evaluate only verified_by_human=true items (default: True)",
    )
    parser.add_argument("--trace", default=None, help="Print full retrieval trace for one question")
    parser.add_argument("--regulation", default="R23", help="Regulation for --trace")
    parser.add_argument("--collection", default=None, help="ChromaDB collection name override")
    parser.add_argument(
        "--exclude-timetable",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Exclude timetable doc_type for non-schedule queries (default: True)",
    )
    args = parser.parse_args()

    if args.trace:
        tr = run_retrieval_trace(
            args.trace,
            args.regulation,
            n_candidates=10,
            collection_name=args.collection,
            exclude_timetable=args.exclude_timetable,
        )
        print(json.dumps(tr, indent=2))
        return

    if args.split == "test" and not args.final:
        raise SystemExit(
            "Refusing to run --split test without --final. Tune on --split dev (default)."
        )
    if args.split == "test" and args.final:
        log_path = (BASE_DIR / "results" / "test_split_runs.log").resolve()
        log_path.parent.mkdir(parents=True, exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(f"TEST_SPLIT_RUN config={args.config} ts={time.strftime('%Y-%m-%d %H:%M:%S')}\n")

    rep = run_evaluation(
        config_name=args.config,
        split=args.split,
        only_verified=args.only_verified,
        collection_name=args.collection,
        exclude_timetable=args.exclude_timetable,
    )
    print(f"=== Retrieval Evaluation ({rep['status_label']}) | Split={rep['split']} | N_retrieval={rep['overall']['n']} ===")
    for k, m in rep["overall"]["metrics"].items():
        print(f"  {k:10s}: {m['mean']} (95% CI [{m['ci_low']}, {m['ci_high']}])")
    print("  hit@3 sensitivity:", rep["threshold_sensitivity_hit3"])
    print(f"  Abstention Acc    : {rep['abstention_accuracy']}% (n={rep['abstention_n']})")
    print(f"  Clarification Acc : {rep['clarification_accuracy']}% (n={rep['clarification_n']})")
    print("Failure causes (retrieval only):", rep["failure_causes"])
    print(f"Saved report -> {BASELINE_MD_PATH}")


if __name__ == "__main__":
    main()
