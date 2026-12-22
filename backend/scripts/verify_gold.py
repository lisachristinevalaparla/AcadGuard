"""Deterministic Gold-Set Verifier & Spot-Check Sheet Generator (no LLM calls).

Reads backend/data/retrieval_gold.json, verifies every item against the real PDFs
in backend/data/raw_pdfs/, auto-repairs truncated snippets, moves rejected/duplicate
items to backend/data/retrieval_gold_rejected.json, and writes
backend/results/gold_review_sheet.md.
"""

from collections import Counter
from difflib import SequenceMatcher
import json
from pathlib import Path
import random
import re
from typing import Any, Dict, List, Tuple

import pymupdf

from app.config import BASE_DIR, settings
from app.ingest import discover_raw_pdfs

GOLD_PATH = (settings.DATA_DIR / "retrieval_gold.json").resolve()
REJECTED_PATH = (settings.DATA_DIR / "retrieval_gold_rejected.json").resolve()
REVIEW_SHEET_PATH = (BASE_DIR / "results" / "gold_review_sheet.md").resolve()

# Synonym/variant expansion using only terms found in the academic regulation PDFs
SYNONYMS = {
    "exam": ["examination", "examinations", "mid", "end"],
    "pattern": ["distribution", "weightage", "marks", "structure"],
    "cie": ["internal", "continuous", "mid-term"],
    "see": ["external", "end", "semester"],
    "backlog": ["supplementary", "reappear", "failed"],
    "supplementary": ["backlog", "reappear", "failed"],
    "condonation": ["shortage", "medical", "65%", "60%"],
    "credit": ["credits"],
    "credits": ["credit"],
    "promotion": ["promoted", "advance", "next"],
    "rules": ["rule", "requirements", "regulations"],
    "rule": ["rules", "requirements", "regulations"],
    "pass": ["minimum", "secure", "35%", "40%"],
    "computed": ["compute", "calculated", "procedure", "formula"],
    "weighted": ["weightage", "80%", "20%"],
    "attendance": ["attend", "75%", "40%", "50%"],
}

NOT_IN_PDF_VARIANTS = {
    "mess": ["mess fee", "mess refund", "mess charges", "hostel mess", "canteen fee", "dining"],
    "bus": ["bus pass", "bus fee", "transport pass", "college bus", "bus card"],
}

STOPWORDS = {
    "what", "is", "the", "in", "of", "for", "and", "to", "are", "how", "under",
    "on", "if", "below", "a", "an", "with", "be", "or", "by", "r16", "r19", "r20", "r23",
}


def _norm_table_tokens(text: str) -> List[str]:
    """Collapse whitespace, newlines, and pipes and return lowercase alphanumeric tokens."""
    cleaned = re.sub(r"[\s|]+", " ", re.sub(r"-\s+", "", text or "")).lower()
    return re.findall(r"[a-z0-9]+", cleaned)


def _evidence_match_with_fuzzy(ev_orig: str, raw_page: str) -> Tuple[bool, float, str]:
    """Exact substring match first; then token-sequence / fuzzy (>=0.90) match for tables."""
    norm_page = _norm(raw_page)
    ev_norm = _norm(ev_orig)
    if ev_norm and ev_norm.lower() in norm_page.lower():
        return True, 1.0, "exact_normalized"

    ev_toks = _norm_table_tokens(ev_orig)
    pg_toks = _norm_table_tokens(raw_page)
    if not ev_toks or len(pg_toks) < len(ev_toks):
        return False, 0.0, "too_short"

    # Slide window of len(ev_toks) across pg_toks to compute best SequenceMatcher ratio
    w = len(ev_toks)
    best_ratio = 0.0
    ev_str = " ".join(ev_toks)
    for start in range(0, len(pg_toks) - w + 1):
        cand = " ".join(pg_toks[start : start + w])
        if cand == ev_str:
            return True, 1.0, "exact_token_sequence"
        ratio = SequenceMatcher(None, ev_str, cand).ratio()
        if ratio > best_ratio:
            best_ratio = ratio
        if best_ratio >= 0.90:
            break
    return best_ratio >= 0.90, round(best_ratio, 4), f"fuzzy_token_ratio={round(best_ratio, 4)}"


def _norm(text: str) -> str:
    """Normalize soft hyphenation and whitespace."""
    t = re.sub(r"-\s+", "", text or "")
    return " ".join(t.split())


def _load_pdf_index() -> Tuple[Dict[str, Dict[int, str]], Dict[str, List[str]]]:
    """Load 1-indexed page text per doc_id and track scanned (0-text-page) PDFs per reg."""
    pages_by_doc: Dict[str, Dict[int, str]] = {}
    scanned_by_reg: Dict[str, List[str]] = {}
    docs_by_reg: Dict[str, List[Tuple[str, str, Dict[int, str]]]] = {}

    for spec in discover_raw_pdfs():
        doc_id = spec["doc_id"]
        reg = spec["regulation"]
        pdf_path = Path(spec["path"])
        doc = pymupdf.open(str(pdf_path))
        pg_map: Dict[int, str] = {}
        non_empty = 0
        for i in range(len(doc)):
            txt = doc[i].get_text("text") or ""
            pg_map[i + 1] = txt
            if txt.strip():
                non_empty += 1
        doc.close()
        pages_by_doc[doc_id] = pg_map
        docs_by_reg.setdefault(reg, []).append((doc_id, pdf_path.name, pg_map))
        if non_empty == 0:
            scanned_by_reg.setdefault(reg, []).append(pdf_path.name)

    return pages_by_doc, scanned_by_reg, docs_by_reg


def _repair_snippet(snippet: str, norm_page: str) -> Tuple[str, bool, str]:
    """Ensure snippet >= 80 chars and starts/ends on word boundaries using norm_page."""
    s = _norm(snippet)
    idx = norm_page.lower().find(s.lower())
    if idx == -1:
        return s, False, "not_found_for_repair"

    start = idx
    end = idx + len(s)
    # Extend left to word boundary
    while start > 0 and not norm_page[start - 1].isspace():
        start -= 1
    # Extend right to word boundary and at least 80 chars
    while end < len(norm_page) and (not norm_page[end].isspace() or (end - start) < 85):
        end += 1
    repaired = norm_page[start:end].strip()
    changed = repaired != s
    return repaired, changed, "extended_to_word_boundaries" if changed else "already_clean"


def _answers_question_score(question: str, norm_page: str) -> Tuple[float, str, List[str]]:
    """Strict deterministic term-overlap ratio after synonym expansion."""
    q_tokens = [
        t for t in re.findall(r"[a-z0-9%]+", question.lower())
        if len(t) >= 3 and t not in STOPWORDS
    ]
    if not q_tokens:
        return 1.0, "pass", []

    page_low = norm_page.lower()
    matched: List[str] = []
    for tok in q_tokens:
        variants = [tok] + SYNONYMS.get(tok, [])
        if any(v in page_low for v in variants):
            matched.append(tok)

    ratio = len(matched) / len(q_tokens)
    if ratio >= 0.5:
        return round(ratio, 2), "pass", matched
    if ratio >= 0.25:
        return round(ratio, 2), "weak", matched
    return round(ratio, 2), "fail", matched


def main() -> None:
    items: List[Dict[str, Any]] = json.loads(GOLD_PATH.read_text(encoding="utf-8"))
    if REJECTED_PATH.exists():
        # Re-check previously rejected items (including duplicates whose question differs)
        existing_ids = {x["id"] for x in items}
        for r in json.loads(REJECTED_PATH.read_text(encoding="utf-8")):
            if r["id"] not in existing_ids:
                r.pop("rejection_reason", None)
                items.append(r)
        items.sort(key=lambda x: x["id"])

    pages_by_doc, scanned_by_reg, docs_by_reg = _load_pdf_index()

    print("=== Page Numbering Examples (1-indexed PDF page vs Printed Page Number) ===")
    for reg in ("R16", "R19", "R20", "R23"):
        for doc_id, fname, pg_map in docs_by_reg.get(reg, []):
            if "HONOURS" in doc_id or "ONLINE_QUIZ" in doc_id or not any(pg_map.values()):
                continue
            sample_pg = 4 if 4 in pg_map else 1
            lines = [ln.strip() for ln in pg_map[sample_pg].splitlines() if ln.strip()]
            tail_num = next((ln for ln in reversed(lines[-4:]) if re.match(r"^(?:page\s*)?\d{1,3}$", ln, re.I)), "none_printed")
            print(f"  {reg} ({fname}): PDF page index={sample_pg} | Printed footer/page={tail_num}")
            break

    print("\n=== Scanned (0-text-page) PDFs by Regulation ===")
    for reg, fnames in scanned_by_reg.items():
        print(f"  {reg}: {fnames}")

    # Pairwise duplicate check: reject ONLY when evidence overlap > 0.80 AND question Jaccard >= 0.70
    seen_q_by_reg: Dict[str, str] = {}
    seen_ev_by_reg_page: Dict[Tuple[str, int], List[Tuple[str, set, set]]] = {}
    rejected_items: List[Dict[str, Any]] = []
    kept_items: List[Dict[str, Any]] = []
    repairs_log: List[Dict[str, Any]] = []
    aq_buckets = Counter()

    for it in items:
        reg = it.get("regulation") or "NONE"
        q_tok_set = set(re.findall(r"[a-z0-9]+", it["question"].lower()))
        q_norm = " ".join(re.findall(r"[a-z0-9]+", it["question"].lower()))
        dup_key = (reg, q_norm)
        if dup_key in seen_q_by_reg:
            orig_id = seen_q_by_reg[dup_key]
            it["verification_status"] = "rejected"
            it["rejection_reason"] = f"duplicate of {orig_id}"
            rejected_items.append(it)
            continue
        seen_q_by_reg[dup_key] = it["id"]

        pages = it.get("gold_pages") or []
        ev_tok_set = set(_norm_table_tokens(it.get("evidence", "")))
        ev_dup_id = None
        if pages and ev_tok_set:
            rp_key = (reg, int(pages[0]))
            for prev_id, prev_ev_set, prev_q_set in seen_ev_by_reg_page.get(rp_key, []):
                union = len(ev_tok_set | prev_ev_set)
                inter = len(ev_tok_set & prev_ev_set)
                ev_overlap = (inter / union) if union else 0.0
                q_union = len(q_tok_set | prev_q_set)
                q_jaccard = (len(q_tok_set & prev_q_set) / q_union) if q_union else 0.0
                if ev_overlap > 0.80 and q_jaccard >= 0.70:
                    ev_dup_id = prev_id
                    break
            if ev_dup_id:
                it["verification_status"] = "rejected"
                it["rejection_reason"] = f"duplicate of {ev_dup_id}"
                rejected_items.append(it)
                continue
            seen_ev_by_reg_page.setdefault(rp_key, []).append((it["id"], ev_tok_set, q_tok_set))

        qtype = it.get("question_type", "specific")
        checks: Dict[str, Any] = {
            "page_numbering": "1-indexed PDF page (matches ingest.py & citations)",
        }

        if qtype == "ambiguous":
            checks["evidence_on_page"] = True
            checks["snippet_clean"] = True
            checks["answers_question"] = "pass"
            it["checks"] = checks
            it["verification_status"] = "machine_checked"
            it["verified_by_human"] = False
            kept_items.append(it)
            aq_buckets["pass"] += 1
            continue

        if qtype == "not_in_pdf":
            q_low = it["question"].lower()
            variants = (
                NOT_IN_PDF_VARIANTS["mess"]
                if "mess" in q_low
                else NOT_IN_PDF_VARIANTS["bus"]
            )
            per_pdf_hits: Dict[str, Dict[str, int]] = {}
            total_hits = 0
            for _did, fname, pg_map in docs_by_reg.get(reg, []):
                full_txt = "\n".join(pg_map.values()).lower()
                hits = {v: full_txt.count(v) for v in variants}
                per_pdf_hits[fname] = hits
                total_hits += sum(hits.values())

            checks["not_in_pdf"] = {
                "terms": variants,
                "per_pdf_hits": per_pdf_hits,
                "total_hits": total_hits,
                "scanned_pdfs": scanned_by_reg.get(reg, []),
            }
            if total_hits > 0:
                it["checks"] = checks
                it["verification_status"] = "needs_human"
                it["needs_human_reason"] = f"not_in_pdf variant search had {total_hits} hits (check if false positive, e.g., dining etiquette)"
                it["verified_by_human"] = False
                kept_items.append(it)
            elif scanned_by_reg.get(reg):
                it["checks"] = checks
                it["verification_status"] = "needs_human"
                it["needs_human_reason"] = "scanned PDF not searchable"
                it["verified_by_human"] = False
                kept_items.append(it)
            else:
                it["checks"] = checks
                it["verification_status"] = "machine_checked"
                it["verified_by_human"] = False
                kept_items.append(it)
            continue

        # Standard PDF-backed item
        doc_id = it.get("doc_id", "")
        pages = it.get("gold_pages") or []
        pg_map = pages_by_doc.get(doc_id, {})
        raw_page = pg_map.get(pages[0], "") if pages else ""
        norm_page = _norm(raw_page)

        ev_orig = it.get("evidence", "")
        ev_ok, match_ratio, match_method = _evidence_match_with_fuzzy(ev_orig, raw_page)
        checks["evidence_on_page"] = ev_ok
        checks["evidence_match_ratio"] = match_ratio
        checks["evidence_match_method"] = match_method

        if not ev_ok:
            it["checks"] = checks
            it["verification_status"] = "needs_human"
            it["needs_human_reason"] = f"evidence_on_page failed ({match_method}) for {doc_id} p.{pages}"
            it["verified_by_human"] = False
            kept_items.append(it)
            continue

        # snippet_clean & auto-repair
        repaired, changed, repair_note = _repair_snippet(ev_orig, norm_page)
        if changed:
            repairs_log.append(
                {"id": it["id"], "original": ev_orig, "repaired": repaired, "note": repair_note}
            )
            it["evidence"] = repaired
            recheck_ok = _norm(repaired).lower() in norm_page.lower()
            checks["evidence_on_page_after_repair"] = recheck_ok
            if not recheck_ok:
                checks["snippet_clean"] = False
                it["checks"] = checks
                it["verification_status"] = "needs_human"
                it["needs_human_reason"] = "snippet auto-repair failed re-verification"
                it["verified_by_human"] = False
                kept_items.append(it)
                continue
        checks["snippet_clean"] = len(repaired) >= 80

        ratio, bucket, matched_terms = _answers_question_score(it["question"], norm_page)
        aq_buckets[bucket] += 1
        checks["answers_question"] = {
            "bucket": bucket,
            "overlap_ratio": ratio,
            "matched_terms": matched_terms,
        }
        it["checks"] = checks
        it["verified_by_human"] = False

        if bucket == "pass" and checks["snippet_clean"]:
            it["verification_status"] = "machine_checked"
        else:
            it["verification_status"] = "needs_human"
            it["needs_human_reason"] = f"answers_question={bucket} (overlap={ratio})"
        kept_items.append(it)

    # Enforce follow-up pair consistency
    rejected_ids = {x["id"] for x in rejected_items}
    final_items: List[Dict[str, Any]] = []
    for i, it in enumerate(kept_items):
        if it.get("question_type") == "follow-up":
            # Check if partner in same reg failed/rejected
            partner_missing = any(
                r.get("regulation") == it.get("regulation") and r.get("question_type") == "follow-up"
                for r in rejected_items
            )
            if partner_missing:
                it["verification_status"] = "rejected"
                it["rejection_reason"] = "follow-up pair partner rejected"
                rejected_items.append(it)
                continue
        final_items.append(it)

    # Re-stratify split by (regulation, question_type) 60% dev / 40% test, keeping follow-up pairs together
    for it in final_items:
        if "split_v1" not in it:
            it["split_v1"] = it.get("split", "dev")

    by_cell: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for it in final_items:
        if it.get("question_type") == "follow-up":
            continue
        by_cell.setdefault((it.get("regulation") or "AMBIGUOUS", it.get("question_type", "")), []).append(it)

    for cell_key, cell_items in sorted(by_cell.items()):
        # Assign 60% dev, 40% test deterministically per cell
        n_dev = max(1, round(len(cell_items) * 0.6)) if len(cell_items) > 1 else 1
        for j, ci in enumerate(cell_items):
            ci["split"] = "dev" if j < n_dev else "test"

    # Keep follow-up pairs together per regulation (alternate dev/test by regulation index)
    fu_regs = sorted({it.get("regulation") or "AMBIGUOUS" for it in final_items if it.get("question_type") == "follow-up"})
    for r_i, fr in enumerate(fu_regs):
        fu_split = "dev" if r_i % 2 == 0 else "test"
        for it in final_items:
            if (it.get("regulation") or "AMBIGUOUS") == fr and it.get("question_type") == "follow-up":
                it["split"] = fu_split

    GOLD_PATH.write_text(json.dumps(final_items, indent=2), encoding="utf-8")
    REJECTED_PATH.write_text(json.dumps(rejected_items, indent=2), encoding="utf-8")

    print("\n=== answers_question Buckets ===")
    print(" ", dict(aq_buckets))
    print(f"\n=== Auto-Repaired Snippets ({len(repairs_log)}) ===")
    for rep in repairs_log[:10]:
        print(f"  {rep['id']}: '{rep['original'][:45]}...' -> '{rep['repaired'][:55]}...'")

    print("\n=== Counts per Regulation, Split & Status ===")
    by_reg_status: Dict[str, Counter] = {}
    by_split_status: Dict[str, Counter] = {}
    for x in final_items + rejected_items:
        r = x.get("regulation") or "AMBIGUOUS"
        by_reg_status.setdefault(r, Counter())[x.get("verification_status", "unknown")] += 1
        if x.get("verification_status") != "rejected":
            by_split_status.setdefault(x.get("split", "dev"), Counter())[x.get("verification_status", "unknown")] += 1
    for r in sorted(by_reg_status):
        print(f"  {r:10s}: {dict(by_reg_status[r])}")
    print("  By split :", {sp: dict(c) for sp, c in sorted(by_split_status.items())})

    # Generate stratified sample of 20 ONLY from machine_checked + separate needs_human section
    mc_items = [x for x in final_items if x.get("verification_status") == "machine_checked"]
    nh_items = [x for x in final_items if x.get("verification_status") == "needs_human"]

    rng = random.Random(42)
    buckets: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for x in mc_items:
        buckets.setdefault((x.get("regulation") or "AMBIGUOUS", x.get("question_type", "")), []).append(x)
    sampled: List[Dict[str, Any]] = []
    # Round-robin stratified pick up to 20
    bucket_keys = sorted(buckets.keys())
    for k in bucket_keys:
        rng.shuffle(buckets[k])
    while len(sampled) < min(20, len(mc_items)):
        progressed = False
        for k in bucket_keys:
            if buckets[k] and len(sampled) < 20:
                sampled.append(buckets[k].pop(0))
                progressed = True
        if not progressed:
            break

    sheet_lines = [
        "# Gold Set Human Spot-Check Sheet",
        "",
        f"- **Random Seed**: `42` | **Sampled (`machine_checked` only)**: `{len(sampled)}` | **`needs_human` items**: `{len(nh_items)}`",
        f"- **Page Numbering Convention**: 1-indexed PDF page index (`ingest.py` & chat citations match).",
        "",
        "## Section A: Stratified Random Sample (20 `machine_checked` Items)",
    ]

    def _format_entry(it: Dict[str, Any]) -> List[str]:
        doc_id = it.get("doc_id") or ""
        pages = it.get("gold_pages") or []
        pg_txt = _norm(pages_by_doc.get(doc_id, {}).get(pages[0], "")) if (doc_id and pages) else ""
        ev = it.get("evidence", "")
        surrounding = ev
        if pg_txt and ev:
            pos = pg_txt.lower().find(ev.lower())
            if pos != -1:
                lo = max(0, pos - 200)
                hi = min(len(pg_txt), pos + len(ev) + 200)
                surrounding = pg_txt[lo:hi]
        out = [
            f"### {it['id']} ({it.get('regulation') or 'AMBIGUOUS'} · {it.get('question_type')} · {it.get('verification_status')})",
            f"- **Question**: {it['question']}",
            f"- **Document / Page**: `{doc_id or 'N/A'}` p.`{pages[0] if pages else 'N/A'}`",
        ]
        if it.get("needs_human_reason"):
            out.append(f"- **Needs Human Reason**: {it['needs_human_reason']}")
        out.append(f"- **Evidence (+200 chars context)**:\n> {surrounding}")
        out.append("")
        return out

    for s in sampled:
        sheet_lines.extend(_format_entry(s))

    sheet_lines.extend(["## Section B: All `needs_human` Items"])
    for nh in nh_items:
        sheet_lines.extend(_format_entry(nh))

    REVIEW_SHEET_PATH.parent.mkdir(parents=True, exist_ok=True)
    REVIEW_SHEET_PATH.write_text("\n".join(sheet_lines), encoding="utf-8")
    print(f"\nSaved review sheet -> {REVIEW_SHEET_PATH}")


if __name__ == "__main__":
    main()
