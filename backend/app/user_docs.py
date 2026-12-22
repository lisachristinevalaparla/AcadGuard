"""Private temporary student document upload, extraction, and map-reduce Q&A service."""

from datetime import datetime, timedelta, timezone
import io
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple

import chromadb
from docx import Document as DocxDocument
from fastapi import HTTPException, status
import httpx
import pymupdf
from sqlalchemy.orm import Session

from app.config import settings
from app.database import UserUpload
from app.ingest import get_embedder
from app.schemas import CitationItem

_user_chroma_client: Optional[chromadb.PersistentClient] = None


def get_user_docs_collection() -> chromadb.Collection:
    """Return separate ChromaDB collection 'user_docs' (isolated from regulations)."""
    global _user_chroma_client
    if _user_chroma_client is None:
        settings.CHROMA_DIR.mkdir(parents=True, exist_ok=True)
        _user_chroma_client = chromadb.PersistentClient(path=str(settings.CHROMA_DIR))
    return _user_chroma_client.get_or_create_collection(
        name=settings.USER_DOCS_COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )


def _chunk_text(text: str, chunk_size: int = 550, overlap: int = 80) -> List[str]:
    """Split text into small chunks sized for a 3B local model."""
    cleaned = " ".join(text.split())
    if not cleaned:
        return []
    chunks: List[str] = []
    start = 0
    while start < len(cleaned):
        end = min(start + chunk_size, len(cleaned))
        seg = cleaned[start:end].strip()
        if seg:
            chunks.append(seg)
        if end == len(cleaned):
            break
        start = max(end - overlap, start + 1)
    return chunks


def _extract_pages(filename: str, content: bytes) -> Tuple[str, List[Tuple[int, str]]]:
    """Validate file content and return (file_type, [(page_num, text), ...])."""
    lower = filename.lower()

    if lower.endswith(".pdf"):
        if not content.startswith(b"%PDF-"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid PDF header.",
            )
        pages: List[Tuple[int, str]] = []
        doc = pymupdf.open(stream=content, filetype="pdf")
        try:
            for idx in range(len(doc)):
                txt = (doc[idx].get_text("text") or "").strip()
                if txt:
                    pages.append((idx + 1, txt))
        finally:
            doc.close()
        if not pages:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "This PDF appears to be scanned with no selectable text layer. "
                    "Please upload a text-based PDF, DOCX, or TXT file."
                ),
            )
        return "pdf", pages

    if lower.endswith(".docx"):
        if not content.startswith(b"PK"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid DOCX file content.",
            )
        try:
            doc = DocxDocument(io.BytesIO(content))
            full_text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Could not parse DOCX file: {exc}",
            ) from exc
        if not full_text.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="The uploaded DOCX file contains no readable text.",
            )
        return "docx", [(1, full_text)]

    if lower.endswith(".txt"):
        if b"\x00" in content:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Binary content is not allowed in a TXT upload.",
            )
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            text = content.decode("latin-1", errors="replace")
        if not text.strip():
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="The uploaded TXT file is empty.",
            )
        return "txt", [(1, text)]

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Only PDF, DOCX, and TXT files are supported.",
    )


def save_and_index_user_file(
    filename: str,
    content: bytes,
    user_id: int,
    session_id: int,
    db: Session,
) -> UserUpload:
    """Validate, save to user_uploads/{user_id}/{session_id}/, and index into user_docs."""
    cleanup_expired_uploads(db)

    if len(content) == 0 or len(content) > settings.USER_UPLOAD_MAX_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File size must be between 1 byte and 10 MB.",
        )

    existing_count = (
        db.query(UserUpload)
        .filter(UserUpload.user_id == user_id, UserUpload.session_id == session_id)
        .count()
    )
    if existing_count >= settings.USER_UPLOAD_MAX_FILES_PER_SESSION:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Maximum {settings.USER_UPLOAD_MAX_FILES_PER_SESSION} files allowed per session.",
        )

    file_type, pages = _extract_pages(filename, content)

    safe_name = re.sub(r"[^A-Za-z0-9._\-]", "_", Path(filename).name)
    target_dir = settings.USER_UPLOADS_DIR / str(user_id) / str(session_id)
    target_dir.mkdir(parents=True, exist_ok=True)
    target_path = target_dir / f"{int(datetime.now(timezone.utc).timestamp())}_{safe_name}"
    target_path.write_bytes(content)

    expires_at = datetime.now(timezone.utc) + timedelta(
        days=settings.USER_UPLOAD_TTL_DAYS
    )
    row = UserUpload(
        user_id=user_id,
        session_id=session_id,
        filename=safe_name,
        file_type=file_type,
        file_path=str(target_path),
        chunk_count=0,
        expires_at=expires_at,
    )
    db.add(row)
    db.flush()

    ids: List[str] = []
    docs: List[str] = []
    metas: List[Dict[str, Any]] = []
    for page_num, page_text in pages:
        for idx, chunk in enumerate(_chunk_text(page_text)):
            ids.append(f"u{user_id}_s{session_id}_f{row.id}_p{page_num}_c{idx}")
            docs.append(chunk)
            metas.append(
                {
                    "user_id": user_id,
                    "session_id": session_id,
                    "file_id": row.id,
                    "filename": safe_name,
                    "page": page_num,
                }
            )

    if docs:
        embedder = get_embedder()
        embeddings = embedder.encode(
            docs, batch_size=32, normalize_embeddings=True
        ).tolist()
        collection = get_user_docs_collection()
        collection.upsert(
            ids=ids, documents=docs, embeddings=embeddings, metadatas=metas
        )

    row.chunk_count = len(docs)
    db.commit()
    db.refresh(row)
    return row


def delete_user_file(row: UserUpload, db: Session) -> None:
    """Remove disk file, user_docs Chroma chunks, and SQLite row."""
    path = Path(row.file_path)
    if path.exists():
        path.unlink()

    collection = get_user_docs_collection()
    existing = collection.get(
        where={
            "$and": [
                {"user_id": {"$eq": row.user_id}},
                {"session_id": {"$eq": row.session_id}},
                {"file_id": {"$eq": row.id}},
            ]
        },
        include=[],
    )
    ids = existing.get("ids") or []
    if ids:
        collection.delete(ids=ids)

    db.delete(row)
    db.commit()


def delete_session_uploads(session_id: int, user_id: int, db: Session) -> int:
    """Delete all uploaded files and Chroma chunks belonging to a session."""
    rows = (
        db.query(UserUpload)
        .filter(UserUpload.session_id == session_id, UserUpload.user_id == user_id)
        .all()
    )
    count = len(rows)
    for r in rows:
        delete_user_file(r, db)
    return count


def cleanup_expired_uploads(db: Session) -> int:
    """Remove expired uploads past USER_UPLOAD_TTL_DAYS."""
    now = datetime.now(timezone.utc)
    expired = db.query(UserUpload).filter(UserUpload.expires_at < now).all()
    count = len(expired)
    for r in expired:
        delete_user_file(r, db)
    return count


def _ollama_generate_short(prompt: str, system: str, num_predict: int = 260) -> Tuple[Optional[str], Optional[str]]:
    """Call Ollama for document mode with 5s connect / 45s read / 90s total timeouts."""
    timeout = httpx.Timeout(
        connect=settings.OLLAMA_CONNECT_TIMEOUT,
        read=settings.OLLAMA_FIRST_TOKEN_TIMEOUT,
        write=10.0,
        pool=5.0,
    )
    try:
        with httpx.Client(
            timeout=timeout, transport=httpx.HTTPTransport(retries=0)
        ) as client:
            resp = client.post(
                f"{settings.OLLAMA_HOST}/api/chat",
                json={
                    "model": settings.OLLAMA_MODEL,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": prompt},
                    ],
                    "stream": False,
                    "keep_alive": settings.OLLAMA_KEEP_ALIVE,
                    "options": {
                        "temperature": 0.2,
                        "num_ctx": settings.OLLAMA_NUM_CTX,
                        "num_predict": num_predict,
                        "num_thread": settings.OLLAMA_NUM_THREAD,
                    },
                },
            )
            resp.raise_for_status()
            text = resp.json().get("message", {}).get("content", "").strip()
            return text or None, None
    except (httpx.HTTPError, ValueError) as exc:
        return None, str(exc)


def answer_document_query(
    query: str,
    user_id: int,
    session_id: int,
    detail_level: str,
    db: Session,
) -> Tuple[str, List[CitationItem], str, Optional[str]]:
    """Answer Q&A, summaries (map-reduce for long docs), key points, or quizzes from user_docs."""
    collection = get_user_docs_collection()
    owner_filter = {
        "$and": [
            {"user_id": {"$eq": user_id}},
            {"session_id": {"$eq": session_id}},
        ]
    }
    all_user_chunks = collection.get(where=owner_filter, include=["documents", "metadatas"])
    all_docs = all_user_chunks.get("documents") or []
    all_metas = all_user_chunks.get("metadatas") or []

    if not all_docs:
        return (
            "No uploaded document found in this session. Attach a PDF, DOCX, or TXT file first.",
            [],
            "none",
            None,
        )

    is_summary_like = any(
        kw in query.lower()
        for kw in ("summarize", "summary", "key points", "quiz", "flashcard", "overview")
    )

    citations: List[CitationItem] = []
    seen_cite: set = set()

    if is_summary_like and len(all_docs) > 4:
        # Map-reduce over batches of 3 small chunks for 3B model
        map_notes: List[str] = []
        sys_map = "Use simple English only. Extract 3 concise bullet points from these notes."
        for i in range(0, min(len(all_docs), 12), 3):
            batch = "\n".join(all_docs[i : i + 3])
            note, err = _ollama_generate_short(
                f"Document excerpt:\n{batch}", sys_map, num_predict=140
            )
            if err and not map_notes:
                return (
                    f"Local AI model `{settings.OLLAMA_MODEL}` is unreachable ({err}). Start `ollama serve` and retry.",
                    [],
                    "ollama-offline",
                    err,
                )
            if note:
                map_notes.append(note)

        sys_reduce = (
            "Use clear, simple English only. Combine these section notes to answer "
            "the student's request with clean Markdown headings and short bullets."
        )
        final_ans, err = _ollama_generate_short(
            f"Student request: {query}\n\nNotes:\n" + "\n".join(map_notes),
            sys_reduce,
            num_predict=360 if detail_level == "detailed" else 220,
        )
        for doc_text, meta in list(zip(all_docs, all_metas))[:4]:
            key = (meta.get("filename"), meta.get("page"))
            if key not in seen_cite:
                seen_cite.add(key)
                citations.append(
                    CitationItem(
                        doc=meta.get("filename", "document"),
                        section=f"p.{meta.get('page', 1)}",
                        page=int(meta.get("page", 1)),
                        snippet=doc_text[:220],
                        title=meta.get("filename", ""),
                        regulation="USER_DOC",
                        doc_type="user_document",
                        score=1.0,
                    )
                )
        if final_ans:
            return final_ans, citations, f"ollama:{settings.OLLAMA_MODEL}", None
        return "\n\n".join(map_notes), citations, "ollama-offline", err

    # Vector retrieval scoped strictly to user_id + session_id
    embedder = get_embedder()
    q_emb = embedder.encode([query], normalize_embeddings=True).tolist()
    res = collection.query(
        query_embeddings=q_emb,
        n_results=min(4, len(all_docs)),
        where=owner_filter,
    )
    docs = (res.get("documents") or [[]])[0]
    metas = (res.get("metadatas") or [[]])[0]
    dists = (res.get("distances") or [[]])[0]

    blocks: List[str] = []
    for doc_text, meta, dist in zip(docs, metas, dists):
        fname = meta.get("filename", "document")
        pg = int(meta.get("page", 1))
        blocks.append(f"[{fname} p.{pg}]: {doc_text[:settings.CHUNK_CHAR_BUDGET]}")
        key = (fname, pg)
        if key not in seen_cite:
            seen_cite.add(key)
            citations.append(
                CitationItem(
                    doc=fname,
                    section=f"p.{pg}",
                    page=pg,
                    snippet=doc_text[:220],
                    title=fname,
                    regulation="USER_DOC",
                    doc_type="user_document",
                    score=max(0.0, round(1.0 - float(dist), 4)),
                )
            )

    sys_qa = (
        "Use clear, simple English only. Answer the student's question using ONLY "
        "the provided document excerpts and cite page numbers like (p.1)."
    )
    ans, err = _ollama_generate_short(
        f"Excerpts:\n{chr(10).join(blocks)}\n\nQuestion: {query}",
        sys_qa,
        num_predict=360 if detail_level == "detailed" else 220,
    )
    if ans:
        return ans, citations, f"ollama:{settings.OLLAMA_MODEL}", None
    return (
        f"Local AI model `{settings.OLLAMA_MODEL}` is unreachable ({err}). Start `ollama serve` and retry.",
        citations,
        "ollama-offline",
        err,
    )
