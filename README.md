# AcadGuard AI — Two-Gate Academic Regulation & Exam Circular Portal

AcadGuard AI prevents academic rule mix-ups across student cohorts (`R19`, `R20`, `R23`, `R26`, and admin-uploaded `R29+`) using a **Two-Gate RAG** architecture running 100% locally on CPU with zero paid APIs.

- **Gate 1 (Cohort Metadata Lock)**: Parses student Regd. No. (`YY + FE + 1A/5A + 4 chars`) and locks ChromaDB retrieval via `where={"regulation": ...}` (triggering a Clarification Gate without calling the LLM if regulation is unknown).
- **Gate 2 (Supersession Graph Pruning)**: Traverses a directed NetworkX graph (`backend/data/supersession_map.json`) to block obsolete regulation sections and inject active Exam Branch circulars (e.g., `CIRC_2025_04 --SUPERSEDES--> R23_SEC_6_2`).

---

## Tech Stack (CPU-Only, 8–16 GB RAM)
- **Backend**: Python 3.10+, FastAPI, Uvicorn, Pydantic v2, SQLAlchemy + SQLite, `passlib[bcrypt]` (`bcrypt==4.0.1`), PyJWT, Ollama (`qwen2.5:3b`), `BAAI/bge-small-en-v1.5`, persistent ChromaDB, NetworkX, PyMuPDF, ReportLab.
- **Frontend**: React 18, Vite, React Router v6, Tailwind CSS, `lucide-react`, Axios.

---

## Quick Start

### 1. Install Ollama & Pull `qwen2.5:3b`
Download and install Ollama from https://ollama.com/download, then run:
```bash
ollama pull qwen2.5:3b
```
*(Optional for retrieval-only testing: if Ollama is offline, AcadGuard AI automatically uses a grounded extractive fallback without crashing.)*

### 2. One-Command Launch
- **Windows**:
  ```bat
  run.bat
  ```
- **Linux / macOS**:
  ```bash
  chmod +x run.sh
  ./run.sh
  ```

### 3. Manual Setup (if preferred)
**Backend (Port 8000):**
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate   |   Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python -m app.sample_data_generator
python -m app.ingest
uvicorn app.main:app --port 8000
```

**Frontend (Port 5173):**
```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173** in your browser.

---

## Pre-Seeded Demo Accounts

| Role | Identifier | Password | Cohort |
| :--- | :--- | :--- | :--- |
| **R23 Student** | `23FE1A0542` | `student123` | `R23` (`regular`) |
| **R26 Student** | `26FE1A0501` | `student123` | `R26` (`regular`) |
| **Exam Branch Admin** | `admin@college.edu` | `admin123` | Admin RBAC |

---

## 5-Minute Live Demo Script (HOD / Principal)

1. **Same Attendance Question Across Cohorts (Gate 1 + Gate 2)**:
   - Open `/login` and click **R23 Student** (`23FE1A0542`).
   - Ask: *"What is the minimum attendance required for medical condonation?"*
   - Show the cited `CIRC_2025_04` answer (**60%**, College Medical Board) and expand **Two-Gate Audit Log** (`Gate 1: LOCKED R23`, `Gate 2: PRUNED_AND_INJECTED`, blocked `R23_SEC_6_2`).
   - Click **Logout**, click **R26 Student** (`26FE1A0501`), and ask the exact same question. Show that R26 receives only R26 rules (`R26_SEC_2_1` / `R26_SEC_6_2`) with zero cross-cohort leakage.
2. **Unprofiled User Hits the Clarification Gate**:
   - Query `/api/chat` (or run `python -m app.evaluate --no-llm`) with `regulation=null` on an attendance/credit question.
   - Show `clarification_required: true`, selectable regulation buttons, and `llm_backend: "none"` (LLM skipped).
3. **Lateral Entry Auto-Detection (`24FE5A4210` -> `R23`)**:
   - Open `/signup` and type `24FE5A4210` into **University Regd. No.**.
   - Show live auto-detection displaying `LATERAL` + `R23` badges (because `5A` lateral entry joins 2nd year, mapping `24` to `R23` instead of `R24`).
4. **Admin Circular Override & Live Audit Drawer Update**:
   - Log in as **Admin** (`admin@college.edu`), open `/admin`.
   - Upload a new circular PDF (or add a supersession edge in **Gate 2 Supersession Manager**, e.g., `CIRC_2026_09 --SUPERSEDES--> R23_SEC_7_1`).
   - Log back in as `23FE1A0542`, ask about supplementary exams, and open **Two-Gate Audit Log** to show `R23_SEC_7_1` blocked and the new circular injected immediately.
5. **Faculty Compare Mode (`R23` vs `R26` Side-by-Side)**:
   - Log in as **Faculty** (`faculty@college.edu` / `faculty123`) on `/login`, landing on `/staff`.
   - Select **Compare** in `ScopeSelector`, pick `R23` and `R26`, and ask: *"What is the minimum attendance required for condonation or detention?"*
   - Show the **Key Differences** note on top and the two isolated side-by-side columns (`R23` vs `R26`), each with its own citations and **Two-Gate Audit Log**.
6. **Faculty `As student` Lookup (`24FE5A4210` Lateral Entry)**:
   - Switch `ScopeSelector` to **As student** and enter `24FE5A4210`.
   - Show the live resolution explanation: *"24FE5A = lateral entry, joins 2nd year (admitted 2024), therefore R23."* and run a query under that resolved cohort.
7. **HOD Analytics & Query Audit Log**:
   - Log out and sign in as **HOD CSE** (`hod.cse@college.edu` / `hod123`).
   - Click **Analytics** in the Navbar (`/analytics`) to inspect summary cards (total queries, clarification rate, Gate 2 blocked clauses, mean latency), queries per regulation, and the filterable **Staff Query Audit Log** table.
8. **RBAC Guard Verification (Faculty Blocked from Analytics)**:
   - Log back in as **Faculty** (`faculty@college.edu`) and navigate directly to `http://localhost:5173/analytics` (or call `GET /api/staff/analytics`).
   - Show that the frontend `ProtectedRoute` redirects back to `/staff` and the backend enforces `403 Forbidden`.

---

## Testing & Evaluation
```bash
cd backend
# Unit & API tests (22 tests across cohort_detector, two_gate_rag, leakage, and FastAPI endpoints)
python -m pytest -v tests/

# 3-way research benchmark (Vanilla RAG vs Cohort RAG vs Two-Gate RAG)
python -m app.evaluate --no-llm
```
Results are saved to `backend/results/eval_results.csv` and `backend/results/eval_results.md`.

---

## Troubleshooting

- **Ollama offline**: If `ollama serve` is not running or `qwen2.5:3b` is not pulled, `/api/health` reports `"ollama": "offline"` and `TwoGateRAG` automatically serves a grounded extractive fallback with a notice banner. Start Ollama (`ollama serve`) and run `ollama pull qwen2.5:3b` to enable full LLM synthesis.
- **Slow first model download**: The first run downloads `BAAI/bge-small-en-v1.5` (~130 MB) from Hugging Face and `qwen2.5:3b` (~1.9 GB) via Ollama. Subsequent startups use the local cache.
- **Port conflicts (`8000` or `5173` in use)**:
  - Windows: `netstat -ano | findstr :8000` then `taskkill /PID <pid> /F`
  - Linux/macOS: `lsof -ti:8000 | xargs kill -9`
- **`bcrypt` / `passlib` version error (`AttributeError: module 'bcrypt' has no attribute '__about__'`)**: `backend/requirements.txt` pins `bcrypt==4.0.1` for compatibility with `passlib`. Re-run `pip install -r requirements.txt` if a newer `bcrypt` was installed globally.
- **ChromaDB SQLite lock (`database is locked`)**: Ensure only one `uvicorn` process is running against `backend/data/chroma_db/` (do not use `--workers > 1` with local persistent ChromaDB).
