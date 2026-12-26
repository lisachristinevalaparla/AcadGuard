"""Build backend/data/verified_faq.json from real PDFs and export 20-item spot-check sheet.

Usage:
    cd acadguard-ai/backend
    .\\.venv\\Scripts\\python.exe -m scripts.build_verified_faq
"""

import json
from pathlib import Path
import random
import re
import sys
from typing import Any, Dict, List, Optional, Set, Tuple

import pymupdf

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings  # noqa: E402
from app.ingest import discover_raw_pdfs  # noqa: E402
from app.verified_faq import (  # noqa: E402
    get_pdf_page_text,
    save_faq_entries,
    verify_faq_entry,
)

TOPICS: List[Dict[str, Any]] = [
    {
        "key": "attendance",
        "question": "How much overall attendance is mandatory to sit for semester exams under {reg}?",
        "alt_phrasings": [
            "Minimum percentage of classes needed for {reg} end exams",
            "Required attendance threshold for {reg} students",
        ],
        "must_all": ["attendance"],
        "any_of": ["75%", "minimum", "eligible", "university examination"],
    },
    {
        "key": "condonation",
        "question": "When can a {reg} student apply for attendance condonation on medical grounds?",
        "alt_phrasings": [
            "Condonation eligibility range in {reg}",
            "Medical shortage of attendance rules for {reg}",
        ],
        "must_all": ["condonation"],
        "any_of": ["65%", "75%", "medical", "principal", "shortage"],
    },
    {
        "key": "detention",
        "question": "What happens if a {reg} student fails to meet the attendance requirement?",
        "alt_phrasings": [
            "Detained due to shortage of attendance in {reg}",
            "Consequences of attendance below 65% in {reg}",
        ],
        "must_all": ["detained"],
        "any_of": ["attendance", "re-register", "repeat", "semester"],
    },
    {
        "key": "promotion_credits",
        "question": "How many credits are needed for year-to-year promotion in {reg}?",
        "alt_phrasings": [
            "Credit promotion criteria for {reg} B.Tech",
            "Minimum credits to move to next year in {reg}",
        ],
        "must_all": ["credits"],
        "any_of": ["promoted", "promotion", "iii year", "iv year", "detained"],
    },
    {
        "key": "grading",
        "question": "What letter grades and grade points are used in {reg}?",
        "alt_phrasings": [
            "Grade point scale for {reg}",
            "Marks to letter grade mapping in {reg}",
        ],
        "must_all": ["grade"],
        "any_of": ["grade point", "letter grade", "outstanding", "excellent"],
    },
    {
        "key": "sgpa_cgpa",
        "question": "How are SGPA and CGPA computed in {reg}?",
        "alt_phrasings": [
            "SGPA CGPA calculation formula for {reg}",
            "Formula for semester and cumulative GPA in {reg}",
        ],
        "must_all": ["sgpa"],
        "any_of": ["cgpa", "grade point", "credits", "formula", "computed"],
    },
    {
        "key": "supplementary",
        "question": "How do supplementary examinations work for failed courses in {reg}?",
        "alt_phrasings": [
            "Rules for clearing failed subjects in {reg} supplementary exams",
            "Supplementary exam eligibility in {reg}",
        ],
        "must_all": ["supplementary"],
        "any_of": ["examination", "failed", "clear", "pass", "fee"],
    },
    {
        "key": "revaluation",
        "question": "Can a {reg} student apply for revaluation or recounting of answer scripts?",
        "alt_phrasings": [
            "Revaluation and recounting procedure in {reg}",
            "Answer script re-evaluation rules for {reg}",
        ],
        "must_all": ["revaluation"],
        "any_of": ["recounting", "marks", "fee", "script", "university"],
    },
    {
        "key": "exam_pattern",
        "question": "How are internal and external marks split for {reg} theory and lab courses?",
        "alt_phrasings": [
            "Internal vs semester end exam marks distribution in {reg}",
            "Assessment split for theory and practical subjects in {reg}",
        ],
        "must_all": ["internal"],
        "any_of": ["end-examination", "end examination", "semester end", "theory", "30", "70"],
    },
    {
        "key": "mid_marks",
        "question": "How are mid-semester examination marks evaluated in {reg}?",
        "alt_phrasings": [
            "Midterm test pattern and marks in {reg}",
            "Internal mid exam evaluation rules for {reg}",
        ],
        "must_all": ["mid"],
        "any_of": ["examination", "marks", "objective", "descriptive", "internal"],
    },
    {
        "key": "backlog_rules",
        "question": "What are the rules for clearing backlog subjects in {reg}?",
        "alt_phrasings": [
            "Backlog clearance rules for {reg}",
            "Maximum duration or rules for backlogs in {reg}",
        ],
        "must_all": ["backlog"],
        "any_of": ["credits", "supplementary", "clear", "subjects"],
    },
    {
        "key": "on_duty",
        "question": "Is on-duty attendance concession given for NSS, NCC, or co-curricular events in {reg}?",
        "alt_phrasings": [
            "Co-curricular or NSS attendance relaxation in {reg}",
            "On duty credit for sports or technical events in {reg}",
        ],
        "must_all": [],
        "any_of": ["on-duty", "on duty", "co-curricular", "nss", "ncc", "sports"],
    },
]


def _load_existing_eval_questions() -> List[str]:
    """Collect all questions from retrieval_gold.json, eval_dataset.json, and author sets."""
    qs: List[str] = []
    for fname in ("retrieval_gold.json", "eval_dataset.json"):
        p = settings.DATA_DIR / fname
        if p.exists():
            with p.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
            items = data if isinstance(data, list) else data.get("items", [])
            for it in items:
                if it.get("question"):
                    qs.append(it["question"])
    return qs


def _word_jaccard(a: str, b: str) -> float:
    ta = set(re.findall(r"[a-z0-9]+", a.lower()))
    tb = set(re.findall(r"[a-z0-9]+", b.lower()))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def _is_disjoint(candidate_q: str, existing_qs: List[str], threshold: float = 0.55) -> bool:
    return all(_word_jaccard(candidate_q, eq) < threshold for eq in existing_qs)


def _extract_best_snippet(page_text: str, must_all: List[str], any_of: List[str]) -> Optional[str]:
    """Extract a clean, verbatim multi-sentence rule snippet from page_text."""
    clean = " ".join((page_text or "").split())
    if len(clean) < 60:
        return None
    low = clean.lower()
    if any(m not in low for m in must_all):
        return None
    if any_of and not any(a in low for a in any_of):
        return None

    # Find the earliest keyword hit and grab a word-boundary window around it
    hit_pos = len(clean)
    for kw in must_all + any_of:
        idx = low.find(kw)
        if 0 <= idx < hit_pos:
            hit_pos = idx
    if hit_pos >= len(clean):
        return None

    start = max(0, hit_pos - 60)
    # Snap start back to sentence or word boundary
    while start > 0 and clean[start - 1] not in ".!?\n ":
        start -= 1
    end = min(len(clean), start + 420)
    while end < len(clean) and clean[end] not in ".!? ":
        end += 1
    snippet = clean[start:end].strip(" .;-")
    if len(snippet) < 40:
        return None
    return snippet + "."


def build_verified_faq() -> List[Dict[str, Any]]:
    """Scan real PDFs in raw_pdfs/, draft FAQs per regulation, verify, and export review sheet."""
    specs = discover_raw_pdfs()
    existing_eval_qs = _load_existing_eval_questions()

    # Group non-timetable real PDFs by regulation
    docs_by_reg: Dict[str, List[Path]] = {}
    for spec in specs:
        reg = str(spec["regulation"]).upper()
        if spec.get("doc_type") == "timetable":
            continue
        docs_by_reg.setdefault(reg, []).append(Path(spec["path"]))

    entries: List[Dict[str, Any]] = []
    counter = 1

    for reg in sorted(docs_by_reg.keys()):
        pdf_paths = docs_by_reg[reg]
        # Preload pages for this regulation
        pages: List[Tuple[str, int, str]] = []
        for p in pdf_paths:
            with pymupdf.open(str(p)) as doc:
                for idx in range(len(doc)):
                    txt = doc[idx].get_text("text") or ""
                    if len(txt.strip()) >= 60:
                        pages.append((p.name, idx + 1, txt))

        for topic in TOPICS:
            best_match: Optional[Tuple[int, str, int, str]] = None
            for doc_name, page_num, txt in pages:
                low = " ".join(txt.split()).lower()
                if any(m not in low for m in topic["must_all"]):
                    continue
                hits = sum(1 for a in topic["any_of"] if a in low)
                if topic["any_of"] and hits == 0:
                    continue
                # Prefer pages with numbers/percentages and higher keyword density
                has_num = 1 if re.search(r"\d+", txt) else 0
                score = hits * 10 + has_num * 3
                snippet = _extract_best_snippet(txt, topic["must_all"], topic["any_of"])
                if not snippet:
                    continue
                if best_match is None or score > best_match[0]:
                    best_match = (score, doc_name, page_num, snippet)

            if best_match is None:
                continue  # PDF has no answer for this topic -> create no entry

            _, doc_name, page_num, snippet = best_match
            q_text = topic["question"].format(reg=reg)
            alts = [a.format(reg=reg) for a in topic["alt_phrasings"]]

            # Ensure disjointness from gold & author sets
            if not _is_disjoint(q_text, existing_eval_qs):
                q_text = f"In {reg} B.Tech academics, what is the official rule regarding {topic['key'].replace('_', ' ')}?"
            alts = [a for a in alts if _is_disjoint(a, existing_eval_qs)]

            entry = {
                "id": f"FAQ_{reg}_{counter:03d}",
                "regulation": reg,
                "question": q_text,
                "alt_phrasings": alts,
                "answer": snippet,
                "quote": snippet,
                "source_clauses": [{"doc": doc_name, "page": page_num}],
                "status": "draft",
                "verified_by": None,
                "verified_on": None,
            }
            verified_entry = verify_faq_entry(entry)
            entries.append(verified_entry)
            counter += 1

    save_faq_entries(entries)
    _write_spot_check_sheet(entries)
    return entries


def _write_spot_check_sheet(entries: List[Dict[str, Any]], sample_size: int = 20) -> Path:
    """Create results/faq_review_sheet.md with a stratified 20-item sample for human review."""
    out_path = (BACKEND_DIR / "results" / "faq_review_sheet.md").resolve()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    mc_items = [e for e in entries if e.get("status") == "machine_checked"]
    rng = random.Random(42)
    by_reg: Dict[str, List[Dict[str, Any]]] = {}
    for e in mc_items:
        by_reg.setdefault(e["regulation"], []).append(e)
    for reg in by_reg:
        rng.shuffle(by_reg[reg])

    sampled: List[Dict[str, Any]] = []
    regs = sorted(by_reg.keys())
    while len(sampled) < min(sample_size, len(mc_items)) and regs:
        next_regs = []
        for r in regs:
            if by_reg[r] and len(sampled) < sample_size:
                sampled.append(by_reg[r].pop(0))
            if by_reg[r]:
                next_regs.append(r)
        regs = next_regs

    lines = [
        "# Verified FAQ Spot-Check Review Sheet",
        "",
        f"Total entries generated: **{len(entries)}** | `machine_checked`: **{len(mc_items)}** | Sampled for human review: **{len(sampled)}**",
        "",
        "> Only items confirmed by a human reviewer (or approved in the Admin UI) become `status = \"verified\"`.",
        "",
    ]
    for idx, item in enumerate(sampled, 1):
        sc = item["source_clauses"][0]
        page_txt = " ".join(get_pdf_page_text(sc["doc"], sc["page"]).split())
        surrounding = page_txt[:500] + ("..." if len(page_txt) > 500 else "")
        lines.extend(
            [
                f"## {idx}. `{item['id']}` ({item['regulation']}) — `{item['status']}`",
                f"- **Question:** {item['question']}",
                f"- **Alt phrasings:** {', '.join(item['alt_phrasings']) or '(none)'}",
                f"- **Answer:** {item['answer']}",
                f"- **Source:** `{sc['doc']}` · p.{sc['page']}",
                f"- **PDF Page Excerpt:** {surrounding}",
                "- **Human Decision:** `[ ] Approve (verified)`  `[ ] Edit`  `[ ] Reject`",
                "",
            ]
        )

    out_path.write_text("\n".join(lines), encoding="utf-8")
    return out_path


if __name__ == "__main__":
    items = build_verified_faq()
    by_status: Dict[str, int] = {}
    by_reg: Dict[str, int] = {}
    for it in items:
        by_status[it["status"]] = by_status.get(it["status"], 0) + 1
        by_reg[it["regulation"]] = by_reg.get(it["regulation"], 0) + 1
    print(f"Built {len(items)} FAQ entries -> {settings.VERIFIED_FAQ_PATH}")
    print("By regulation:", by_reg)
    print("By status:", by_status)
