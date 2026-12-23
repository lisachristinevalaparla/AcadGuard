"""PyMuPDF extraction, section-aware chunking, CPU BGE embeddings, and ChromaDB ingestion."""

import hashlib
import json
import re
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import chromadb
import pymupdf
from sentence_transformers import SentenceTransformer
from sqlalchemy.orm import Session

from app.cohort_detector import add_supported_regulation
from app.config import settings
from app.database import Document, SessionLocal, init_db

SECTION_MARKER_RE = re.compile(r"\[SECTION_ID:\s*([A-Za-z0-9_\-]+)\]\s*")
FALLBACK_SECTION_RE = re.compile(
    r"(?:Section\s+(\d+(?:\.\d+)*)|(?:^|\s)(\d+(?:\.\d+){0,2})\.\s+([A-Z][A-Za-z0-9 &/\-]{3,50}))"
)

_embedder: Optional[SentenceTransformer] = None
_chroma_client: Optional[chromadb.PersistentClient] = None
_ocr_engine: Any = None


def get_ocr_engine() -> Any:
    """Lazy-load RapidOCR engine (pure pip, no Windows admin rights required)."""
    global _ocr_engine
    if _ocr_engine is None:
        from rapidocr_onnxruntime import RapidOCR

        _ocr_engine = RapidOCR()
    return _ocr_engine


def get_embedder() -> SentenceTransformer:
    """Lazy-load CPU SentenceTransformer embedder (BAAI/bge-small-en-v1.5)."""
    global _embedder
    if _embedder is None:
        _embedder = SentenceTransformer(settings.EMBEDDING_MODEL_NAME, device="cpu")
    return _embedder


def get_chroma_collection(collection_name: Optional[str] = None) -> chromadb.Collection:
    """Return persistent ChromaDB collection for academic regulation sections."""
    global _chroma_client
    if _chroma_client is None:
        settings.CHROMA_DIR.mkdir(parents=True, exist_ok=True)
        _chroma_client = chromadb.PersistentClient(path=str(settings.CHROMA_DIR))
    return _chroma_client.get_or_create_collection(
        name=collection_name or settings.CHROMA_COLLECTION_NAME,
        metadata={"hnsw:space": settings.CHROMA_DISTANCE_METRIC},
    )


def _load_node_statuses() -> Dict[str, str]:
    """Load node status map (active | superseded) from supersession_map.json."""
    if not settings.SUPERSESSION_MAP_PATH.exists():
        return {}
    with settings.SUPERSESSION_MAP_PATH.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    return {
        node_id: node_meta.get("status", "active")
        for node_id, node_meta in data.get("nodes", {}).items()
    }


def _clean_page_lines(raw_text: str) -> List[str]:
    """Strip standalone page numbers and repeated running headers/footers while keeping lines."""
    cleaned_lines: List[str] = []
    for line in (raw_text or "").splitlines():
        s = " ".join(line.split())
        if not s:
            continue
        if re.match(r"^(?:page\s*)?\d{1,3}(?:\s*(?:of|/)\s*\d{1,3})?$", s, re.IGNORECASE):
            continue
        if re.match(r"^JAWAHARLAL NEHRU TECHNOLOGICAL UNIVERSITY KAKINADA$", s, re.IGNORECASE):
            continue
        if re.match(r"^JNTUK\s*,?\s*KAKINADA$", s, re.IGNORECASE):
            continue
        cleaned_lines.append(s)
    return cleaned_lines


def _clean_page_text(raw_text: str) -> str:
    """Strip standalone page numbers and repeated running headers/footers."""
    return " ".join(_clean_page_lines(raw_text))


def _extract_tables_text(page: Any) -> str:
    """Extract tables via PyMuPDF find_tables() as pipe-delimited readable rows."""
    if not hasattr(page, "find_tables"):
        return ""
    rows_out: List[str] = []
    try:
        finder = page.find_tables()
        for tbl in getattr(finder, "tables", []):
            for row in tbl.extract():
                cells = [" ".join((c or "").split()) for c in row]
                if any(cells):
                    rows_out.append(" | ".join(cells))
    except Exception:
        return ""
    return "\n".join(rows_out)


_OCR_VOCAB: Optional[set] = None


def _get_ocr_vocab() -> set:
    """Build a lightweight English + academic-regulation word set for OCR word segmentation."""
    global _OCR_VOCAB
    if _OCR_VOCAB is not None:
        return _OCR_VOCAB
    base_words = {
        "a", "an", "and", "act", "academic", "adjustment", "affiliated", "all", "andhra",
        "annoyance", "any", "approved", "are", "as", "assembly", "at", "be", "by",
        "causes", "college", "colleges", "constituent", "curriculum", "date", "dismissal",
        "doing", "educational", "engineering", "entails", "established", "fear", "features",
        "fines", "for", "from", "government", "govt", "grace", "grams", "honors", "honours",
        "imprisonment", "in", "india", "institution", "institutions", "insult", "into",
        "invokes", "is", "jawaharlal", "jntuk", "kakinada", "legislative", "likely", "marks",
        "means", "meeting", "nehru", "no", "not", "of", "on", "or", "outside", "outsiders",
        "per", "planning", "pradesh", "proceedings", "prohibited", "prohibition", "punishment",
        "ragging", "registrar", "regular", "regulation", "regulations", "revoke", "rules",
        "salient", "senate", "suspension", "technological", "technology", "the", "to",
        "university", "which", "within", "without", "with", "year", "years", "23rd",
    }
    try:
        for pdf_path in settings.PDFS_DIR.glob("*.pdf"):
            d = pymupdf.open(str(pdf_path))
            for i in range(min(len(d), 25)):
                txt = d[i].get_text("text") or ""
                if len(txt.strip()) >= 80:
                    for w in re.findall(r"[A-Za-z]{2,18}", txt):
                        base_words.add(w.lower())
            d.close()
    except Exception:
        pass
    _OCR_VOCAB = base_words
    return _OCR_VOCAB


def _segment_joined_word(token: str, vocab: set) -> str:
    """Restore missing spaces in joined OCR tokens using DP word segmentation."""
    if len(token) < 8 or not token.isalpha():
        return token
    low = token.lower()
    if low in vocab:
        return token
    n = len(low)
    dp: List[Optional[Tuple[int, int]]] = [None] * (n + 1)
    dp[0] = (0, 0)
    short_ok = {"of", "to", "in", "by", "at", "no", "as", "is", "or", "an", "a"}
    for i in range(n):
        if dp[i] is None:
            continue
        cost, _ = dp[i]
        for j in range(i + 1, min(n, i + 18) + 1):
            sub = low[i:j]
            if sub in vocab and (len(sub) >= 3 or sub in short_ok):
                cand_cost = cost + (1 if len(sub) >= 3 else 2)
                if dp[j] is None or cand_cost < dp[j][0]:
                    dp[j] = (cand_cost, i)
    if dp[n] is None:
        return token
    parts: List[str] = []
    idx = n
    while idx > 0:
        prev = dp[idx][1]
        parts.append(token[prev:idx])
        idx = prev
    parts.reverse()
    return " ".join(parts)


def normalize_ocr_text(raw_ocr_text: str) -> str:
    """Normalize OCR text by separating joined letters/digits and segmenting joined words."""
    vocab = _get_ocr_vocab()
    # Separate letters stuck to digits or punctuation (e.g. '533003Andhra' -> '533003 Andhra')
    spaced = re.sub(r"(\d)([A-Za-z])", r"\1 \2", raw_ocr_text or "")
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", spaced)
    out_lines: List[str] = []
    for line in spaced.splitlines():
        tokens = re.findall(r"[A-Za-z]+|\d+|[^\w\s]|\s+", line)
        rebuilt = []
        for tok in tokens:
            if tok.isalpha() and len(tok) >= 8:
                rebuilt.append(_segment_joined_word(tok, vocab))
            else:
                rebuilt.append(tok)
        out_lines.append("".join(rebuilt))
    return "\n".join(out_lines)


def _ocr_page_text(page: Any) -> Tuple[str, float]:
    """Fallback OCR for scanned/image-only pages using RapidOCR; returns (text, elapsed_s)."""
    t0 = time.perf_counter()
    try:
        engine = get_ocr_engine()
        pix = page.get_pixmap(dpi=200)
        img_bytes = pix.tobytes("png")
        result, _ = engine(img_bytes)
        if not result:
            return "", round(time.perf_counter() - t0, 3)
        lines = [str(item[1]).strip() for item in result if len(item) >= 2 and str(item[1]).strip()]
        return "\n".join(lines), round(time.perf_counter() - t0, 3)
    except Exception:
        return "", round(time.perf_counter() - t0, 3)


CLAUSE_HEADING_RE = re.compile(
    r"^(?:Section\s+(\d+(?:\.\d+)*)\s*[:\-–]?\s*(.*)|(\d+(?:\.\d+){0,3})\.?\s+([A-Z][A-Za-z0-9 &/\-\(\),]{2,70}))$"
)
SUBJECT_MARKER_RE = re.compile(
    r"(?:\b[A-Z]{2,4}\d{3,4}\b|\bL\s*[- ]\s*T\s*[- ]\s*P\s*[- ]\s*C\b|\bSYLLABUS\b|\bUNIT\s*[-–:]?\s*(?:I|II|III|IV|V|1|2|3|4|5)\b)",
    re.IGNORECASE,
)


def _infer_applies_to(text: str, doc_type: str) -> str:
    """Tag chunk as subject-specific or general for Part 11 retrieval."""
    if doc_type in {"honours_scheme", "timetable"}:
        return "subject-specific" if SUBJECT_MARKER_RE.search(text) else "general"
    return "subject-specific" if SUBJECT_MARKER_RE.search(text) else "general"


def _split_clause_windows(
    text: str,
    section_id: str,
    section_title: str,
    section_path: str,
    doc_type: str,
    chunk_size: int,
    overlap: int,
) -> List[Dict[str, str]]:
    """Split a clause into bounded overlapping windows, preferring line/sentence breaks."""
    text = text.strip()
    if not text:
        return []
    if len(text) <= chunk_size:
        return [
            {
                "section_id": section_id,
                "section_title": section_title,
                "section_path": section_path,
                "applies_to": _infer_applies_to(text, doc_type),
                "text": text,
            }
        ]
    out: List[Dict[str, str]] = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        if end < len(text):
            # Prefer breaking at newline or sentence boundary in the last 25% of the window
            min_break = start + int(chunk_size * 0.65)
            nl_pos = text.rfind("\n", min_break, end)
            dot_pos = text.rfind(". ", min_break, end)
            best_break = max(nl_pos, dot_pos + 1 if dot_pos != -1 else -1)
            if best_break > min_break:
                end = best_break
        seg = text[start:end].strip()
        if seg:
            out.append(
                {
                    "section_id": section_id,
                    "section_title": section_title,
                    "section_path": section_path,
                    "applies_to": _infer_applies_to(seg, doc_type),
                    "text": seg,
                }
            )
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return out


def _split_page_into_clauses(
    raw_text: str,
    table_txt: str,
    doc_id: str,
    doc_type: str,
    page_num: int,
    chunk_size: int = 600,
    overlap: int = 150,
) -> List[Dict[str, str]]:
    """Clause-aware chunking preserving table rows and section hierarchy."""
    lines = _clean_page_lines(raw_text)
    if table_txt:
        lines.extend([ln.strip() for ln in table_txt.splitlines() if ln.strip()])
    if not lines:
        return []

    reg_prefix = doc_id.split("_")[0]
    blocks: List[Tuple[str, str, str, List[str]]] = []
    curr_sec_id = f"{doc_id}_P{page_num}"
    curr_title = f"Page {page_num}"
    curr_path = f"{doc_id} > Page {page_num}"
    curr_lines: List[str] = []

    for line in lines:
        m = CLAUSE_HEADING_RE.match(line)
        if m and "|" not in line:
            if curr_lines:
                blocks.append((curr_sec_id, curr_title, curr_path, curr_lines))
                curr_lines = []
            sec_num = (m.group(1) or m.group(3) or "").strip()
            sec_title = (m.group(2) or m.group(4) or line).strip()[:80]
            curr_sec_id = f"{reg_prefix}_SEC_{sec_num.replace('.', '_')}" if sec_num else curr_sec_id
            curr_title = sec_title
            curr_path = f"{doc_id} > {sec_num} {sec_title}".strip()
            curr_lines = [line]
        else:
            curr_lines.append(line)

    if curr_lines:
        blocks.append((curr_sec_id, curr_title, curr_path, curr_lines))

    chunks: List[Dict[str, str]] = []
    for sec_id, sec_title, sec_path, blk_lines in blocks:
        body = "\n".join(blk_lines).strip()
        if len(body) < 35 and len(blocks) > 1:
            continue
        chunks.extend(
            _split_clause_windows(
                body, sec_id, sec_title, sec_path, doc_type, chunk_size, overlap
            )
        )
    return chunks


def _window_chunk(text: str, section_id: str, chunk_size: int = 700, overlap: int = 100) -> List[Tuple[str, str]]:
    """Split a long section into overlapping windows within the 3B LLM context budget."""
    if len(text) <= chunk_size:
        return [(section_id, text)]
    chunks: List[Tuple[str, str]] = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        segment = text[start:end].strip()
        if segment:
            chunks.append((section_id, segment))
        if end == len(text):
            break
        start = max(end - overlap, start + 1)
    return chunks


def _split_page_into_sections(
    page_text: str, doc_id: str, page_num: int
) -> List[Tuple[str, str]]:
    """Split a PDF page into (section_id, text) chunks with bounded length."""
    matches = list(SECTION_MARKER_RE.finditer(page_text))
    if matches:
        sections: List[Tuple[str, str]] = []
        for idx, match in enumerate(matches):
            section_id = match.group(1).strip()
            start = match.end()
            end = matches[idx + 1].start() if idx + 1 < len(matches) else len(page_text)
            body = _clean_page_text(page_text[start:end])
            if body:
                sections.extend(_window_chunk(body, section_id))
        return sections

    cleaned = _clean_page_text(page_text)
    if not cleaned:
        return []

    sec_matches = list(FALLBACK_SECTION_RE.finditer(cleaned))
    if sec_matches:
        chunks: List[Tuple[str, str]] = []
        reg_prefix = doc_id.split("_")[0]
        for idx, match in enumerate(sec_matches):
            start = match.start()
            end = sec_matches[idx + 1].start() if idx + 1 < len(sec_matches) else len(cleaned)
            sec_num = (match.group(1) or match.group(2) or str(idx + 1)).replace(".", "_")
            section_id = f"{reg_prefix}_SEC_{sec_num}"
            body = cleaned[start:end].strip()
            if body and len(body) >= 35:
                chunks.extend(_window_chunk(body, section_id))
        if chunks:
            return chunks

    return _window_chunk(cleaned, f"{doc_id}_P{page_num}")


def ingest_pdf(
    pdf_path: Path,
    doc_id: str,
    title: str,
    regulation: str,
    doc_type: str,
    uploaded_by: str,
    db: Optional[Session],
    supersedes_clause_id: Optional[str] = None,
    collection_name: Optional[str] = None,
    chunker_mode: str = "legacy",
    doc_date: str = "",
    expired: bool = False,
    enable_ocr: bool = True,
    update_db: bool = True,
    ocr_log: Optional[List[Dict[str, Any]]] = None,
) -> Optional[Document]:
    """Extract PDF text with PyMuPDF (+ RapidOCR fallback), embed on CPU, and upsert to ChromaDB."""
    reg_upper = regulation.strip().upper()
    add_supported_regulation(reg_upper)
    node_statuses = _load_node_statuses()
    source_hash = hashlib.sha256(pdf_path.read_bytes()).hexdigest()[:16]

    doc = pymupdf.open(str(pdf_path))
    ids: List[str] = []
    documents: List[str] = []
    metadatas: List[Dict[str, Any]] = []
    seen_vector_ids: Dict[str, int] = {}

    try:
        for page_index in range(len(doc)):
            page = doc[page_index]
            page_num = page_index + 1
            raw_text = page.get_text("text") or ""
            used_ocr = False
            if enable_ocr and len(raw_text.strip()) < 80:
                raw_ocr_txt, ocr_sec = _ocr_page_text(page)
                norm_ocr_txt = normalize_ocr_text(raw_ocr_txt) if raw_ocr_txt.strip() else ""
                if ocr_log is not None:
                    ocr_log.append(
                        {
                            "doc_id": doc_id,
                            "filename": pdf_path.name,
                            "regulation": reg_upper,
                            "page": page_num,
                            "before_chars": len(raw_text.strip()),
                            "after_chars": len(norm_ocr_txt.strip()),
                            "ocr_seconds": ocr_sec,
                            "before_preview": raw_text.strip()[:250],
                            "raw_ocr_text": raw_ocr_txt.strip()[:400],
                            "after_preview": norm_ocr_txt.strip()[:400],
                        }
                    )
                if len(norm_ocr_txt.strip()) > len(raw_text.strip()):
                    raw_text = norm_ocr_txt
                    used_ocr = True

            if not raw_text.strip():
                continue

            table_txt = _extract_tables_text(page)
            if chunker_mode == "legacy":
                combined_text = f"{raw_text}\n{table_txt}" if table_txt else raw_text
                raw_chunks = [
                    {
                        "section_id": sec_id,
                        "section_title": sec_id,
                        "section_path": f"{doc_id} > {sec_id}",
                        "applies_to": _infer_applies_to(body, doc_type),
                        "text": body,
                    }
                    for sec_id, body in _split_page_into_sections(combined_text, doc_id, page_num)
                ]
            else:
                c_size = 600 if chunker_mode == "clause_600" else 1000
                c_overlap = 150 if chunker_mode == "clause_600" else 180
                raw_chunks = _split_page_into_clauses(
                    raw_text, table_txt, doc_id, doc_type, page_num, chunk_size=c_size, overlap=c_overlap
                )

            for chunk_idx, ch in enumerate(raw_chunks):
                section_id = ch["section_id"]
                body = ch["text"]
                effective_section_id = (
                    doc_id
                    if doc_type == "circular"
                    and page_num == 1
                    and chunk_idx == 0
                    and section_id.startswith(f"{doc_id}_")
                    else section_id
                )
                base_id = f"{reg_upper}_{doc_id}_{effective_section_id}_{page_num}"
                occ = seen_vector_ids.get(base_id, 0) + 1
                seen_vector_ids[base_id] = occ
                vector_id = base_id if occ == 1 else f"{base_id}_{occ}"
                status = node_statuses.get(effective_section_id, "active")
                ids.append(vector_id)
                documents.append(body)
                metadatas.append(
                    {
                        "regulation": reg_upper,
                        "doc_type": doc_type,
                        "doc_id": doc_id,
                        "section_id": effective_section_id,
                        "section_title": ch["section_title"],
                        "section_path": ch["section_path"],
                        "page": page_num,
                        "status": status,
                        "applies_to": ch["applies_to"],
                        "source_hash": source_hash,
                        "ocr": used_ocr,
                        "quarantined": False,
                        "doc_date": doc_date,
                        "expired": expired,
                        "title": title,
                    }
                )
    finally:
        doc.close()

    if ids:
        embedder = get_embedder()
        embeddings = embedder.encode(
            documents, batch_size=32, normalize_embeddings=True
        ).tolist()
        collection = get_chroma_collection(collection_name=collection_name)
        collection.delete(where={"doc_id": {"$eq": doc_id}})
        if collection_name is None:
            try:
                from app.hype import delete_hype_for_doc

                delete_hype_for_doc(doc_id)
            except Exception:
                pass
        collection.upsert(
            ids=ids,
            documents=documents,
            embeddings=embeddings,
            metadatas=metadatas,
        )

    if not update_db or db is None:
        return None

    existing = db.query(Document).filter(Document.doc_id == doc_id).first()
    if existing is not None:
        existing.title = title
        existing.regulation = reg_upper
        existing.doc_type = doc_type
        existing.filename = pdf_path.name
        existing.chunk_count = len(ids)
        existing.uploaded_by = uploaded_by
        record = existing
    else:
        record = Document(
            doc_id=doc_id,
            title=title,
            regulation=reg_upper,
            doc_type=doc_type,
            filename=pdf_path.name,
            chunk_count=len(ids),
            uploaded_by=uploaded_by,
        )
        db.add(record)

    db.commit()
    db.refresh(record)
    return record


def delete_document(doc_id: str) -> int:
    """Remove all ChromaDB chunks belonging to doc_id and return count removed."""
    collection = get_chroma_collection()
    existing = collection.get(where={"doc_id": {"$eq": doc_id}}, include=[])
    ids_to_delete = existing.get("ids") or []
    if ids_to_delete:
        collection.delete(ids=ids_to_delete)
    try:
        from app.hype import delete_hype_for_doc

        delete_hype_for_doc(doc_id)
    except Exception:
        pass
    return len(ids_to_delete)


def get_chunk_counts(collection_name: Optional[str] = None) -> Dict[str, Dict[str, int]]:
    """Return indexed ChromaDB chunk counts grouped by regulation and by doc_id."""
    collection = get_chroma_collection(collection_name=collection_name)
    all_meta = (collection.get(include=["metadatas"]).get("metadatas")) or []
    by_regulation: Dict[str, int] = {}
    by_doc_id: Dict[str, int] = {}
    for meta in all_meta:
        m = meta or {}
        reg = m.get("regulation", "UNKNOWN")
        did = m.get("doc_id", "UNKNOWN")
        by_regulation[reg] = by_regulation.get(reg, 0) + 1
        by_doc_id[did] = by_doc_id.get(did, 0) + 1
    return {
        "by_regulation": dict(sorted(by_regulation.items())),
        "by_doc_id": dict(sorted(by_doc_id.items())),
    }


def get_chunk_counts_by_regulation(collection_name: Optional[str] = None) -> Dict[str, int]:
    """Return total indexed ChromaDB chunks grouped by regulation."""
    return get_chunk_counts(collection_name=collection_name)["by_regulation"]


def discover_raw_pdfs() -> List[Dict[str, Any]]:
    """Discover actual PDFs in backend/data/raw_pdfs/ and infer regulation & doc_type metadata."""
    settings.PDFS_DIR.mkdir(parents=True, exist_ok=True)
    discovered: List[Dict[str, Any]] = []
    for pdf_path in sorted(settings.PDFS_DIR.glob("*.pdf")):
        stem_up = pdf_path.stem.upper()
        reg_match = re.search(r"R\d{2}", stem_up)
        regulation = reg_match.group(0) if reg_match else "R23"
        if any(kw in stem_up for kw in ("TIMETABLE", "EXAMINATION", "MID", "QUIZ")):
            doc_type = "timetable"
            doc_date = "2024-10"
            expired = True
        elif "HONOURS" in stem_up:
            doc_type = "honours_scheme"
            doc_date = ""
            expired = False
        elif "GRACE" in stem_up:
            doc_type = "grace_marks"
            doc_date = ""
            expired = False
        elif any(kw in stem_up for kw in ("CIRC", "NOTIFICATION")):
            doc_type = "circular"
            doc_date = ""
            expired = False
        elif any(kw in stem_up for kw in ("REGULATION", "RULES")) or re.fullmatch(r"R\d{2}", stem_up):
            doc_type = "regulation"
            doc_date = ""
            expired = False
        else:
            doc_type = "other"
            doc_date = ""
            expired = False
        doc_id = re.sub(r"[^A-Z0-9]+", "_", stem_up).strip("_")
        title = f"{regulation} {doc_type.replace('_', ' ').title()} ({pdf_path.stem})"
        discovered.append(
            {
                "path": str(pdf_path),
                "doc_id": doc_id,
                "title": title,
                "regulation": regulation,
                "doc_type": doc_type,
                "doc_date": doc_date,
                "expired": expired,
            }
        )
    return discovered


def ingest_raw_pdfs(
    collection_name: Optional[str] = None,
    chunker_mode: str = "legacy",
    enable_ocr: bool = True,
    update_db: bool = True,
    ocr_log: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, int]:
    """Idempotently ingest all actual PDFs in backend/data/raw_pdfs/ into ChromaDB & SQLite."""
    if update_db:
        init_db()
    specs = discover_raw_pdfs()

    collection = get_chroma_collection(collection_name=collection_name)
    valid_doc_ids = {s["doc_id"] for s in specs}
    existing = collection.get(include=["metadatas"])
    stale_ids = [
        vid
        for vid, meta in zip(
            existing.get("ids") or [], existing.get("metadatas") or []
        )
        if (meta or {}).get("doc_id") not in valid_doc_ids
    ]
    if stale_ids:
        collection.delete(ids=stale_ids)

    db = SessionLocal() if update_db else None
    try:
        if update_db and db is not None:
            db.query(Document).filter(~Document.doc_id.in_(valid_doc_ids)).delete(
                synchronize_session=False
            )
            db.commit()
        for spec in specs:
            ingest_pdf(
                pdf_path=Path(spec["path"]),
                doc_id=spec["doc_id"],
                title=spec["title"],
                regulation=spec["regulation"],
                doc_type=spec["doc_type"],
                uploaded_by="system@college.edu",
                db=db,
                collection_name=collection_name,
                chunker_mode=chunker_mode,
                doc_date=spec["doc_date"],
                expired=spec["expired"],
                enable_ocr=enable_ocr,
                update_db=update_db,
                ocr_log=ocr_log,
            )
    finally:
        if db is not None:
            db.close()

    return get_chunk_counts_by_regulation(collection_name=collection_name)


def ingest_all_sample_data() -> Dict[str, int]:
    """Backward-compatible entry point that ingests actual PDFs in raw_pdfs/."""
    return ingest_raw_pdfs()


if __name__ == "__main__":
    counts = ingest_raw_pdfs()
    print("Indexed chunks per regulation:", counts)
