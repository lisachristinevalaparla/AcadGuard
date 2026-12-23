# Final Retrieval Evaluation Report (RET-5)

## 1. Locked Production Configuration (`backend/app/config.py`)
- **Distance Metric:** `CHROMA_DISTANCE_METRIC = "cosine"` (with L2-normalized `BAAI/bge-small-en-v1.5` embeddings)
- **Chunker:** `CHUNKING_STRATEGY = "legacy"`
- **Retriever:** `RETRIEVAL_MODE = "hybrid"` (Dense + per-regulation BM25 fused via RRF `k=60`, rule-based synonym expansion, rule-based follow-up resolution, `USE_APPLIES_TO_PREFERENCE = False`, `timetable` & `grace_marks` doc-type guards)
- **Reranker:** `RERANKER_MODEL = "none"`
- **Abstention Gate:** `ABSTENTION_ENABLED = False`

---

## 2. Factorial ANOVA Summary (`dev`, 72 Cells, `N = 26` Retrieval Items)
*(Sample size limit: `dev` has `N = 26` `machine_checked` retrieval items and `0` `verified_by_human` items.)*

| Factor | Levels | `hit@3` $\eta^2$ | `F` | `p`-value |
|---|---|---:|---:|---:|
| **`chunker`** | `legacy`, `clause_600` | **0.8414** | 429.753 | 0.000000 |
| **`retriever`** | `dense`, `hybrid`, `hybrid+hype` | **0.0260** | 6.645 | 0.002386 |
| `synonyms` | `generic_only`, `all` | 0.0042 | 2.139 | 0.148519 |
| `reranker` | `none`, `MiniLM`, `bge` | 0.0031 | 0.791 | 0.457690 |
| `distance` | `cosine`, `ip` | 0.0000 | 0.000 | 1.000000 |

Full 72-cell table: `backend/results/ablation.csv` and `backend/results/ablation.md`.

---

## 3. `dev` vs `test` (`--final`) Side-by-Side Comparison

| Split / Variant | `N` | Clause `hit@3` (80%) | `hit@3` (60%) [95% CI] | Page `hit@3` | `R@1` | `MRR` | `Leak` | `Sup Cited` |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `dev` (all synonyms) | 26 | 80.8% | 92.3% `[80.8, 100.0]` | 100.0% | 65.4% | 0.77 | 0.0% | 0.0% |
| `dev` (generic synonyms only) | 26 | 73.1% | 84.6% | — | — | 0.65 | 0.0% | 0.0% |
| **`test` (`--final`, all synonyms)** | **18** | **61.1%** | **72.2%** `[50.0, 94.4]` | **83.3%** | **50.0%** | **0.59** | **0.0%** | **0.0%** |
| **`test` (generic synonyms only)** | **18** | **61.1%** | **72.2%** `[50.0, 94.4]` | **83.3%** | **50.0%** | **0.59** | **0.0%** | **0.0%** |

- **Honest `dev -> test` Drop:** `hit@3 (60%)` dropped from `92.3%` on `dev` to `72.2%` on `test` (`-20.1` points; `84.6% -> 72.2%` with generic-only synonyms), and `MRR` dropped from `0.77` to `0.59`. On `test`, `all` vs `generic_only` synonyms gave identical `72.2%` `hit@3`, confirming that the 4 dev-targeted synonym rules did not generalize to `test`. Test failure causes (`N=18`): `RANKING: 3`, `RETRIEVAL_MISS: 2`.
- **Project Gates on `test`:** Cross-regulation leakage = **`0.0%`**; Superseded-clause citation = **`0.0%`** (0 real circular edges exist); Clarification accuracy = **`100.0%`** (`n=2`); `author_written` held-out set = **not yet provided** (`0` items).

---

## 4. Abstention Validation on `test`
- Testing the `dev`-observed rule (`key_term_coverage < 0.50`) on `test`:
  - `not_in_pdf` (`n=3`): `3/3` (`100%`) true abstains (`cov = [0.0, 0.0, 0.2]`).
  - `answerable` (`n=18`): **1 false abstain** (`G011`, `cov = 0.3333`), which would hurt answerable recall (`-5.6%`).
- **Decision:** Keep **`ABSTENTION_ENABLED = False`** per the regression gate (do not enable if it hurts answerable recall); `key_term_coverage < 0.30` remains a candidate for calibration once `backend/data/abstention_calibration.txt` is supplied.

---

## 5. Comparison with Elkiran & Rasheed (IEEE Access, vol. 14, 2026)
- **What agreed:** Retriever strategy (`hybrid` RRF vs `dense`) had a statistically significant effect (`p = 0.0024`), and `cosine` vs `ip` performed identically (`eta^2 = 0.0000`) when embeddings are unit-normalized.
- **What differed on our domain data:**
  1. **Chunking dominated ($\eta^2 = 0.8414$):** Unlike general Wikipedia QA, academic regulation PDFs contain dense clause numbering and tables where splitting into smaller `clause_600` windows broke evidence boundaries (`legacy` beat `clause_600` consistently).
  2. **Cross-encoder rerankers did not help ($\eta^2 = 0.0031, p = 0.46$):** Neither `ms-marco-MiniLM-L-6-v2` nor `bge-reranker-base` beat `hybrid` RRF on `dev`, and `bge-reranker-base` violated the 1 s CPU latency budget (`4.76 s` median).
  3. **Index-time HyPE lowered `hit@3`:** Small-model (`1.5b`) generated questions diluted RRF rankings even on `dev`.
