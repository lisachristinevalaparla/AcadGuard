# AcadGuard AI — Staff Roles & Multi-Regulation Module (Viva Guide)

## 1. Why Staff Need Explicit Scope Locks (vs. Student Profile Locks)
Students belong to a single governing cohort resolved at signup via `parse_regd_no()` in `backend/app/cohort_detector.py` and stored in `User.regulation` (`backend/app/database.py`). On `/api/chat`, `_enforce_chat_regulation_override()` in `backend/app/main.py` locks students to their profile regulation and rejects cross-cohort `regulation_override` attempts with `403 REGULATION_LOCKED`.

Staff accounts (`faculty`, `hod`, `admin`) have `User.regulation = None` because they advise students across multiple batches (`R19`, `R20`, `R23`, `R26`, `R29+`). Rather than weakening Gate 1, `run_staff_query()` in `backend/app/staff_service.py` converts Gate 1 from a **profile lock** into an **explicit per-query scope lock**. If no scope is provided on a regulation-sensitive question, `TwoGateRAG.query()` triggers the Clarification Gate (`clarification = True`, `llm_backend = "none"`) without calling Ollama.

---

## 2. Role & Permission Matrix

Enforced server-side by `require_roles(*allowed_roles)` and `is_staff()` in `backend/app/auth.py` (never by frontend hiding alone):

| Endpoint / Capability | `student` | `faculty` | `hod` | `admin` |
| :--- | :---: | :---: | :---: | :---: |
| `POST /api/chat` (own profile regulation) | `200` | N/A | N/A | `200` |
| `POST /api/staff/chat` (`single`, `compare`, `as_student`) | `403` | `200` | `200` | `200` |
| `GET /api/staff/regulations`, `/documents`, `/supersessions` | `403` | `200` | `200` | `200` |
| `GET /api/staff/student-lookup?regd_no=` | `403` | `200` | `200` | `200` |
| `GET /api/staff/analytics`, `GET /api/staff/query-log` | `403` | `403` | `200` | `200` |
| `POST/DELETE /api/admin/documents`, `/admin/supersessions` | `403` | `403` | `403` | `200`/`4xx` |

---

## 3. The Three Staff Query Scopes (Worked Examples & Audit Log)

### Scope A: `single` (1 Regulation)
- **Example**: Faculty queries `"What is the minimum attendance for medical condonation?"` with `scope="single"`, `regulations=["R23"]`.
- **Audit Log Walkthrough** (`ScopedAnswer.audit_log`):
  - `gate1`: `{"status": "LOCKED", "regulation": "R23", "filter": {"regulation": {"$eq": "R23"}}, "chunks_retrieved": 6}` — ChromaDB only returns `R23` chunks.
  - `gate2`: `{"status": "PRUNED_AND_INJECTED", "blocked_clauses": ["R23_SEC_6_2"], "injected_circulars": [], "reason": ["Medical condonation minimum attendance lowered from 65% to 60%..."]}` — `SupersessionGraphPruner.prune_chunks()` removes `R23_SEC_6_2` and keeps `CIRC_2025_04`.
  - `llm_backend`: `"ollama:qwen2.5:3b"`, `latency_ms`: measured round-trip time.

### Scope B: `compare` (2 to 4 Regulations, Strictly Isolated)
- **Example**: HOD queries `"Minimum attendance for condonation or detention?"` with `scope="compare"`, `regulations=["R23", "R26"]`.
- **Why `compare` Never Merges Contexts**: Placing `R23` and `R26` chunks into a single LLM prompt risks cross-cohort conflation (e.g., applying `R26`'s `80%` lab rule to `R23`). In `run_staff_query()`, `TwoGateRAG.query()` is called **once per regulation in isolation**, producing two independent `ScopedAnswer` objects (`results[0]` for `R23` with its own `audit_log`, `results[1]` for `R26` with its own `audit_log`). Only *after* both answers are produced does `_generate_comparison_note()` make a separate LLM call using **only the already-produced answer texts** (never raw chunks).
- **Proof in Tests**: `test_staff_scopes_a_b_c_d()` in `backend/tests/test_staff_scopes.py` spies on `two_gate_rag._call_ollama()`, asserts two separate LLM calls occurred (`len(recorded_calls) == 2`), and verifies `r23_sections.isdisjoint(r26_sections)`.

### Scope C: `as_student` (Cohort Resolution by Regd. No.)
- **Example**: Faculty enters `regd_no="24FE5A4210"`. `parse_regd_no()` in `backend/app/cohort_detector.py` detects `5A` = lateral entry (joins 2nd year, admitted 2024) and maps prefix `24` via `lateral_prefix_to_reg` to **`R23`** (whereas regular `24FE1A...` also maps to `R23`, and `20FE5A...` maps to `R19`). `staff_student_lookup()` returns `"24FE5A = lateral entry, joins 2nd year (admitted 2024), therefore R23."`, and `run_staff_query()` executes `TwoGateRAG.query(..., regulation="R23")`.

---

## 4. Request Flow for `POST /api/staff/chat`

```text
Staff UI (StaffDashboard.jsx)
  │  POST /api/staff/chat {question, scope, regulations, regd_no, session_id}
  ▼
staff_routes.py :: staff_chat()
  ├─► auth.py :: require_roles("faculty", "hod", "admin")  ──[student]──► 403 Forbidden
  ├─► Check ChatSession ownership (if session_id provided) ──[not owner]─► 403 Forbidden
  ▼
staff_service.py :: run_staff_query()
  ├─► [scope is None] ──► TwoGateRAG.query(regulation=None) ──► Clarification Gate (no LLM)
  ├─► [_validate_regulations() against cohort_registry.json]
  ├─► Loop for EACH reg in target_regs (1 for single/as_student, 2..4 for compare):
  │     ├─► Gate 1: ChromaDB.query(where={"regulation": {"$eq": reg}})
  │     ├─► Gate 2: graph_pruner.prune_chunks() -> blocks superseded, injects active circulars
  │     └─► Ollama qwen2.5:3b (or extractive fallback) -> ScopedAnswer + TwoGateAuditLog
  ├─► [if compare] _generate_comparison_note(only answer texts)
  └─► Persist StaffQueryLog row in SQLite ──► Return StaffChatResponse
```

---

## 5. Security Model
- **Backend-Only Enforcement**: Every route uses `Depends(require_roles(...))` in `backend/app/auth.py` on JWTs validated by `get_current_user()`.
- **403 Behavior**: `test_role_route_rbac_matrix()` in `backend/tests/test_staff_rbac.py` tests all 4 roles × 11 routes (44 combinations), confirming students get `403` on every `/api/staff/*` and `/api/admin/*` route, `faculty` gets `403` on `/api/staff/analytics`, `/api/staff/query-log`, and all KB mutations, and `hod` gets `403` on all KB mutations (`POST/DELETE /api/admin/*`).
- **Session & Override Isolation**: `staff_chat()` verifies `ChatSession.user_id == current_user.id`; students cannot spoof `regulation_override` on `/api/chat`.

---

## 6. Viva Q&A Cheat Sheet

1. **Q: Why not let faculty use `/api/chat` with `regulation_override`?**
   **A:** `/api/chat` is locked to student profiles (`_enforce_chat_regulation_override` rejects mismatches with `403 REGULATION_LOCKED`). Giving staff a dedicated `/api/staff/chat` router (`staff_routes.py`) keeps student isolation strict while supporting `compare` and `as_student` scopes and logging to `StaffQueryLog`.
2. **Q: How do you guarantee `compare` mode never hallucinates a hybrid R23/R26 rule?**
   **A:** `run_staff_query()` invokes `two_gate_rag.query()` separately per regulation; each call uses its own ChromaDB `where` filter and LLM prompt. `_generate_comparison_note()` only sees the finished answers, never raw chunks (verified by `test_staff_scopes_a_b_c_d`).
3. **Q: What happens if a faculty member navigates to `/analytics` or calls `GET /api/staff/analytics`?**
   **A:** In the UI, `ProtectedRoute` in `App.jsx` redirects them to `/staff`; on the backend, `require_roles("hod", "admin")` in `staff_routes.py` returns HTTP `403 Forbidden`.
4. **Q: How does `as_student` handle lateral entry students like `24FE5A4210`?**
   **A:** `parse_regd_no()` in `cohort_detector.py` matches `5A` as `lateral` and looks up prefix `24` in `lateral_prefix_to_reg` (`cohort_registry.json`), resolving it to `R23` rather than treating it as a 1st-year `24` entrant.
5. **Q: How does SQLite migrate safely when `StaffQueryLog` is added to an existing database?**
   **A:** `ensure_schema()` in `backend/app/database.py` runs `Base.metadata.create_all()` for new tables and inspects `PRAGMA table_info()` to `ALTER TABLE ... ADD COLUMN` for any missing columns without dropping existing data.
