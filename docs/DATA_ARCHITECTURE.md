# AcadGuard AI — Data & Storage Architecture

## Overview
AcadGuard AI runs 100% locally on a CPU-only laptop using persistent local storage. **No model training or fine-tuning happens anywhere in this system** — the local LLM (`qwen2.5:3b` / `qwen2.5-coder:3b`) and embedding model (`BAAI/bge-small-en-v1.5`) are used strictly for inference and retrieval. **`backend/data/eval_dataset.json` is an evaluation/test set only** and is never used for training or retrieval.

All paths in `backend/app/config.py` are resolved as absolute paths derived from `backend/` (`BASE_DIR`), so the application always uses the same database and vector store regardless of the current working directory.

---

## Data Stores

| Store | Location | Contents | Why Chosen |
| :--- | :--- | :--- | :--- |
| **SQLite Database** | `backend/data/acadguard.db` | Users, roles, ChatSessions, ChatMessages (with JSON citations & audit logs), Document metadata, StaffQueryLogs, UserUploads, GeneratedArtifacts, MessageFeedback | Zero-config ACID relational store ideal for single-laptop deployment; schema auto-migrated via `ensure_schema()` |
| **ChromaDB (Regulations)** | `backend/data/chroma_db/` (collection `acadguard_clauses`) | Chunked text & 384-dim `BAAI/bge-small-en-v1.5` embeddings of official college PDFs with `{regulation, doc_type, doc_id, section_id, page, status}` metadata | Persistent local vector DB supporting native `where` metadata filters for Gate 1 cohort isolation |
| **ChromaDB (User Docs)** | `backend/data/chroma_db/` (collection `user_docs`) | Private student-uploaded PDF/DOCX/TXT chunks tagged with `{user_id, session_id, file_id}` | Completely isolated from `acadguard_clauses`; queried only with `user_id` + `session_id` filters |
| **Official PDFs** | `backend/data/raw_pdfs/` | College regulation and circular PDFs (`R16`, `R19`, `R20`, `R23`, plus admin uploads) | Immutable source of truth; protected from sample data overwrite |
| **Student Uploads** | `backend/data/user_uploads/{user_id}/{session_id}/` | Temporary private student attachments (10 MB max, 5 files/session, 7-day TTL) | File-level isolation + automatic expiry on TTL or session deletion |
| **Generated Artifacts** | `backend/data/generated/{user_id}/` | Expiring ReportLab PDFs and Matplotlib/Pillow PNGs (24-hour TTL) | Authenticated downloads with path-traversal protection |
| **JSON Registries** | `backend/data/*.json` | `cohort_registry.json`, `supersession_map.json`, `regulation_rules.json`, `placement/roles.json` | Human-readable, versionable rule maps and NetworkX Gate 2 graph |

---

## Password Hashing & Security
- Passwords are hashed using **bcrypt** via `passlib[bcrypt]` (`CryptContext(schemes=["bcrypt"], deprecated="auto")`) in `backend/app/auth.py`. Plaintext passwords are never stored.
- Authentication uses signed **JWT** tokens (`HS256`, configurable via `ACADGUARD_SECRET_KEY`).
- `.gitignore` excludes `.env`, `acadguard.db`, `chroma_db/`, `user_uploads/`, `generated/`, and `backups/`.

---

## Migrating to PostgreSQL Later
AcadGuard AI uses **SQLAlchemy 2.0 ORM** in `backend/app/database.py`. To move from SQLite to PostgreSQL:
1. Install a PostgreSQL driver (e.g., `pip install psycopg2-binary`).
2. Set the environment variable:
   ```bash
   ACADGUARD_DATABASE_URL=postgresql+psycopg2://user:password@localhost:5432/acadguard
   ```
3. Run the backend once; `Base.metadata.create_all(bind=engine)` inside `ensure_schema()` will create all tables in PostgreSQL automatically.
