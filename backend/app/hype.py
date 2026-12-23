"""HyPE (Hypothetical Prompt Embeddings) index-time question generation & Gate 1 vector store.

What it does:
    Generates 2-3 student-style questions per eligible academic-regulation chunk using a local
    Ollama model (qwen2.5:1.5b), filters them with a strict concept-grounding check, caches
    progress atomically after every chunk in backend/data/hype_cache.json, and indexes question
    vectors into a separate ChromaDB collection (acadguard_hype) linked to parent_id.

Why it exists:
    Bridges student phrasing gaps at index time without adding an LLM call per query (unlike HyDE).

Gate & role rules enforced:
    - Gate 1: Every HyPE question vector copies its parent chunk's regulation, doc_type, status,
      and quarantined metadata so ChromaDB where-filters isolate cohorts identically to dense/BM25.
    - Never runs on quarantined, timetable, or grace_marks chunks.

Example:
    python -m app.hype --pilot 100 --model qwen2.5:1.5b
"""

from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import chromadb
import httpx

from app.config import settings
from app.ingest import get_chroma_collection, get_embedder

MAIN_REG_DOCS = {"R16_REGULATIONS", "R19_REGULATION_RULES", "R20_REGULATIONS", "R23"}

# Objective rule-signal pattern written BEFORE looking at any gold item or dev failure.
RULE_SIGNAL_RE = re.compile(
    r"\b(?:shall|must|minimum|maximum|eligible|required|marks|attendance|credits|condonation|detained|pass|fail|award)\b|%",
    re.IGNORECASE,
)

EXCLUDED_PAGE_RE = re.compile(
    r"(?:\bUNIT\s*[-–:]?\s*(?:I|1)\b|\bTEXT\s*BOOKS?\b|\bREFERENCE\s+BOOKS?\b|\bCOURSE\s+OUTCOMES\b|\bWEB\s+RESOURCES\b|\bL\s*[- ]\s*T\s*[- ]\s*P\s*[- ]\s*C\b|\bISBN\b|\bMcGraw\s+Hill\b|\bPvt\.\s*Ltd\b)",
    re.IGNORECASE,
)

COVER_BANNER_RE = re.compile(
    r"(?:ACADEMIC\s+REGULATIONS,\s+COURSE\s+STRUCTURE\s+AND\s+DETAILED\s+SYLLABUS|ENGINEERING\s+CURRICULUM\s+2023)",
    re.IGNORECASE,
)

HYPE_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "what", "when", "where", "which", "who", "whom", "how", "why", "can", "could",
    "would", "should", "will", "shall", "does", "did", "have", "has", "had",
    "into", "onto", "upon", "about", "there", "their", "they", "them", "these",
    "those", "such", "under", "each", "both", "more", "most", "many", "some",
    "only", "than", "then", "also", "been", "being", "student", "students",
    "course", "courses", "text", "according", "mentioned", "stated", "provided",
}

HYPE_PROMPT_TMPL = (
    "Write 2-3 short student-style questions that THIS chunk answers directly using ONLY facts "
    "and words in the chunk. Never ask about anything the chunk does not state (deadlines, "
    "locations, fees, dates, or procedures not in the text). If the chunk contains no academic "
    "rule or policy, output ONLY: NONE.\n"
    "Output ONLY the questions, one per line, no numbering or bullets.\n\n"
    "Text ({reg} {sec}):\n{text}\n\nQuestions:"
)

_chroma_client_hype: Optional[chromadb.PersistentClient] = None


def get_hype_collection(collection_name: Optional[str] = None) -> chromadb.Collection:
    """Return persistent ChromaDB collection for HyPE question vectors."""
    global _chroma_client_hype
    if _chroma_client_hype is None:
        settings.CHROMA_DIR.mkdir(parents=True, exist_ok=True)
        _chroma_client_hype = chromadb.PersistentClient(path=str(settings.CHROMA_DIR))
    return _chroma_client_hype.get_or_create_collection(
        name=collection_name or settings.HYPE_COLLECTION_NAME,
        metadata={"hnsw:space": settings.CHROMA_DISTANCE_METRIC},
    )


def _atomic_write_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
        os.replace(tmp, path)
    except Exception:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def _load_synonym_vocab() -> Set[str]:
    vocab: Set[str] = set()
    if settings.SYNONYMS_PATH.exists():
        data = json.loads(settings.SYNONYMS_PATH.read_text(encoding="utf-8"))
        for grp in data.get("groups", []):
            for t in grp.get("triggers", []) + grp.get("expansions", []):
                vocab.update(re.findall(r"[a-z0-9]+", t.lower()))
    return vocab


def filter_hype_questions(
    questions: List[str],
    parent_text: str,
    synonym_vocab: Optional[Set[str]] = None,
) -> Tuple[List[str], List[Dict[str, str]]]:
    """Apply quality & >=70% concept-grounding filter to generated HyPE questions."""
    p_low = (parent_text or "").lower()
    p_tokens = set(re.findall(r"[a-z0-9]+", p_low))
    syn_tokens = synonym_vocab if synonym_vocab is not None else _load_synonym_vocab()
    allowed_tokens = p_tokens | syn_tokens

    p_nums = set(re.findall(r"\d+(?:\.\d+)?", p_low))
    p_caps = set(re.findall(r"\b[A-Z][A-Za-z0-9\-]{2,}\b", parent_text or ""))

    kept: List[str] = []
    dropped: List[Dict[str, str]] = []
    seen_toks: List[Set[str]] = []

    for q in questions:
        q_clean = " ".join((q or "").split())
        if not q_clean or q_clean.upper() == "NONE":
            continue
        words = q_clean.split()
        if len(words) < 5:
            dropped.append({"question": q_clean, "reason": "too_short(<5w)"})
            continue
        q_nums = set(re.findall(r"\d+(?:\.\d+)?", q_clean))
        if not q_nums.issubset(p_nums):
            dropped.append({"question": q_clean, "reason": f"ungrounded_number:{sorted(q_nums - p_nums)}"})
            continue
        q_caps = set(re.findall(r"(?<!^)\b[A-Z][A-Za-z0-9\-]{2,}\b", q_clean))
        ungrounded_caps = {c for c in q_caps if c.lower() not in p_low and c not in p_caps}
        if ungrounded_caps:
            dropped.append({"question": q_clean, "reason": f"ungrounded_proper_noun:{sorted(ungrounded_caps)}"})
            continue

        content_words = [
            tok for tok in re.findall(r"[a-z0-9]+", q_clean.lower())
            if len(tok) >= 3 and tok not in HYPE_STOPWORDS
        ]
        if content_words:
            grounded_cnt = sum(1 for tok in content_words if tok in allowed_tokens)
            cov = grounded_cnt / len(content_words)
            if cov < 0.70:
                dropped.append({"question": q_clean, "reason": f"low_concept_grounding({cov:.2f}<0.70)"})
                continue

        q_toks = set(re.findall(r"[a-z0-9]+", q_clean.lower()))
        if any(len(q_toks & s) / max(1, len(q_toks | s)) >= 0.75 for s in seen_toks):
            dropped.append({"question": q_clean, "reason": "near_duplicate"})
            continue
        seen_toks.append(q_toks)
        kept.append(q_clean)

    return kept, dropped


def select_hype_pilot_chunks(
    max_chunks: int = 100,
    collection_name: Optional[str] = None,
) -> Tuple[List[Tuple[str, str, Dict[str, Any]]], Dict[str, int]]:
    """Select rule-bearing regulation chunks objectively (no gold/dev leakage)."""
    col = get_chroma_collection(collection_name=collection_name)
    all_data = col.get(include=["documents", "metadatas"])

    # Identify pages with course-tables/textbook lists regardless of page number
    excluded_doc_pages: Set[Tuple[str, int]] = set()
    for doc, meta in zip(all_data["documents"], all_data["metadatas"]):
        m = meta or {}
        did = m.get("doc_id", "")
        pg = int(m.get("page") or 0)
        if did in MAIN_REG_DOCS and EXCLUDED_PAGE_RE.search(doc or ""):
            excluded_doc_pages.add((did, pg))

    by_doc: Dict[str, List[Tuple[str, str, Dict[str, Any]]]] = {d: [] for d in sorted(MAIN_REG_DOCS)}
    for cid, doc, meta in zip(all_data["ids"], all_data["documents"], all_data["metadatas"]):
        m = meta or {}
        did = m.get("doc_id", "")
        pg = int(m.get("page") or 0)
        txt = (doc or "").strip()
        if did not in MAIN_REG_DOCS:
            continue
        if m.get("quarantined") is True or m.get("doc_type") in {"timetable", "grace_marks"}:
            continue
        if len(txt) < 100 or pg <= 1:
            continue
        if (did, pg) in excluded_doc_pages:
            continue
        if COVER_BANNER_RE.search(txt) and not RULE_SIGNAL_RE.search(txt):
            continue
        # Require explicit rule signals
        if not RULE_SIGNAL_RE.search(txt):
            continue
        # Exclude dense pipe-table rows that lack rule sentences
        if txt.count("|") >= 4 and len(RULE_SIGNAL_RE.findall(txt)) < 2:
            continue
        by_doc[did].append((cid, txt, m))

    counts_per_doc = {d: len(v) for d, v in by_doc.items()}
    all_eligible = [x for d in sorted(by_doc) for x in by_doc[d]]
    if len(all_eligible) <= max_chunks:
        return all_eligible, counts_per_doc

    # Uniformly stride per document proportionally to max_chunks
    total = len(all_eligible)
    selected: List[Tuple[str, str, Dict[str, Any]]] = []
    for d in sorted(by_doc):
        items = by_doc[d]
        quota = max(1, round(max_chunks * len(items) / total))
        step = max(1, len(items) // quota)
        selected.extend(items[::step][:quota])
    return selected[:max_chunks], counts_per_doc


def generate_hype_pilot(
    max_chunks: int = 100,
    model: str = "qwen2.5:1.5b",
    cache_path: Path = settings.HYPE_CACHE_PATH,
) -> Dict[str, Any]:
    """Generate and cache HyPE questions resumably, printing progress & ETA every 10 chunks."""
    selected, counts_per_doc = select_hype_pilot_chunks(max_chunks=max_chunks)
    print(f"Rule-signal pattern: {RULE_SIGNAL_RE.pattern}", flush=True)
    print(f"Eligible rule chunks per doc: {counts_per_doc} (total={sum(counts_per_doc.values())})", flush=True)
    print(f"Selected PILOT chunks: {len(selected)} (cap={max_chunks}) | model={model}", flush=True)

    cache: Dict[str, Any] = {}
    if cache_path.exists():
        cache = json.loads(cache_path.read_text(encoding="utf-8"))
        if not isinstance(cache, dict):
            cache = {}

    syn_vocab = _load_synonym_vocab()
    # Warm up model once
    with httpx.Client(timeout=60.0) as client:
        client.post(
            f"{settings.OLLAMA_HOST}/api/generate",
            json={
                "model": model,
                "prompt": "Say ok.",
                "stream": False,
                "keep_alive": "15m",
                "options": {"num_predict": 4, "num_thread": settings.OLLAMA_NUM_THREAD},
            },
        )

    total_kept = 0
    total_dropped = 0
    dropped_examples: List[Dict[str, str]] = []
    gen_times: List[float] = []
    processed_now = 0

    for idx, (cid, txt, meta) in enumerate(selected, 1):
        src_hash = meta.get("source_hash") or "nohash"
        cache_key = f"{src_hash}::{cid}"
        if cache_key in cache and cache[cache_key].get("model") == model:
            entry = cache[cache_key]
            total_kept += len(entry.get("questions", []))
            total_dropped += len(entry.get("dropped", []))
            for d in entry.get("dropped", []):
                if len(dropped_examples) < 10:
                    dropped_examples.append({"chunk_id": cid, **d})
            continue

        prompt = HYPE_PROMPT_TMPL.format(
            reg=meta.get("regulation", ""),
            sec=meta.get("section_id", ""),
            text=txt[:650],
        )
        t0 = time.perf_counter()
        with httpx.Client(timeout=90.0) as client:
            resp = client.post(
                f"{settings.OLLAMA_HOST}/api/generate",
                json={
                    "model": model,
                    "prompt": prompt,
                    "stream": False,
                    "keep_alive": "15m",
                    "options": {
                        "temperature": 0.2,
                        "num_ctx": 1024,
                        "num_predict": 110,
                        "num_thread": settings.OLLAMA_NUM_THREAD,
                    },
                },
            )
            resp.raise_for_status()
            raw = resp.json().get("response", "")
        dt = time.perf_counter() - t0
        gen_times.append(dt)
        processed_now += 1

        if raw.strip().upper() == "NONE":
            raw_qs = []
        else:
            raw_qs = [ln.strip("0123456789.-•) \t") for ln in raw.splitlines() if "?" in ln][:3]

        kept, dropped = filter_hype_questions(raw_qs, txt, synonym_vocab=syn_vocab)
        total_kept += len(kept)
        total_dropped += len(dropped)
        for d in dropped:
            if len(dropped_examples) < 10:
                dropped_examples.append({"chunk_id": cid, **d})

        # WHY: Flush after every chunk so laptop sleep or interruption loses zero progress.
        cache[cache_key] = {
            "cache_key": cache_key,
            "parent_id": cid,
            "source_hash": src_hash,
            "model": model,
            "regulation": meta.get("regulation", ""),
            "doc_type": meta.get("doc_type", "regulation"),
            "doc_id": meta.get("doc_id", ""),
            "section_id": meta.get("section_id", ""),
            "page": meta.get("page", 0),
            "status": meta.get("status", "active"),
            "quarantined": bool(meta.get("quarantined", False)),
            "machine_generated": True,
            "questions": kept,
            "dropped": dropped,
        }
        _atomic_write_json(cache_path, cache)

        if idx % 10 == 0 or idx == len(selected):
            mean_dt = sum(gen_times) / max(1, len(gen_times))
            rem = len(selected) - idx
            eta_min = round((rem * mean_dt) / 60.0, 1)
            print(
                f"  Progress: {idx}/{len(selected)} | avg={mean_dt:.2f}s/chunk | ETA={eta_min} min | kept={total_kept} dropped={total_dropped}",
                flush=True,
            )

    return {
        "counts_per_doc": counts_per_doc,
        "pilot_chunks": len(selected),
        "processed_now": processed_now,
        "total_kept": total_kept,
        "total_dropped": total_dropped,
        "dropped_examples": dropped_examples,
        "selected_ids": [x[0] for x in selected],
    }


def index_hype_from_cache(
    cache_path: Path = settings.HYPE_CACHE_PATH,
    collection_name: Optional[str] = None,
) -> int:
    """Embed cached HyPE questions into acadguard_hype with parent Gate 1 metadata."""
    if not cache_path.exists():
        return 0
    cache = json.loads(cache_path.read_text(encoding="utf-8"))
    ids: List[str] = []
    docs: List[str] = []
    metas: List[Dict[str, Any]] = []
    for entry in cache.values():
        if entry.get("quarantined") or entry.get("doc_type") in {"timetable", "grace_marks"}:
            continue
        for q_idx, q in enumerate(entry.get("questions", []), 1):
            ids.append(f"HYPE_{entry['parent_id']}_Q{q_idx}")
            docs.append(q)
            metas.append(
                {
                    "regulation": entry.get("regulation", ""),
                    "doc_type": entry.get("doc_type", "regulation"),
                    "doc_id": entry.get("doc_id", ""),
                    "section_id": entry.get("section_id", ""),
                    "page": int(entry.get("page") or 0),
                    "status": entry.get("status", "active"),
                    "quarantined": bool(entry.get("quarantined", False)),
                    "parent_id": entry["parent_id"],
                    "source_hash": entry.get("source_hash", ""),
                    "machine_generated": True,
                }
            )
    col = get_hype_collection(collection_name=collection_name)
    existing = col.get(include=[])
    if existing.get("ids"):
        col.delete(ids=existing["ids"])
    if ids:
        embedder = get_embedder()
        embs = embedder.encode(docs, batch_size=32, normalize_embeddings=True).tolist()
        col.upsert(ids=ids, documents=docs, embeddings=embs, metadatas=metas)
    return len(ids)


def delete_hype_for_doc(doc_id: str, collection_name: Optional[str] = None) -> int:
    """Remove all HyPE question vectors belonging to doc_id."""
    col = get_hype_collection(collection_name=collection_name)
    existing = col.get(where={"doc_id": {"$eq": doc_id}}, include=[])
    ids_to_del = existing.get("ids") or []
    if ids_to_del:
        col.delete(ids=ids_to_del)
    return len(ids_to_del)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="RET-4 HyPE resumable question generator")
    parser.add_argument("--pilot", type=int, default=100, help="Max chunks for pilot")
    parser.add_argument("--model", default="qwen2.5:1.5b", help="Ollama model for HyPE")
    parser.add_argument("--index", action="store_true", help="Also index cached questions into Chroma")
    args = parser.parse_args()
    summary = generate_hype_pilot(max_chunks=args.pilot, model=args.model)
    print(json.dumps({k: v for k, v in summary.items() if k != "selected_ids"}, indent=2))
    if args.index:
        n_vec = index_hype_from_cache()
        print(f"Indexed {n_vec} HyPE question vectors into {settings.HYPE_COLLECTION_NAME}")
