# AcadGuard AI Evaluation Results (retrieval-only (--no-llm))

| System | Cases | Leakage Rate (%) | Superseded Citation (%) | Keyword Acc (%) | Citation Precision (%) | Citation Recall (%) | Clarification Acc (%) | Mean Latency (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Vanilla RAG | 64 | 69.64 | 0.0 | 100.0 | 20.09 | 76.79 | 87.5 | 174.71 |
| Cohort RAG (Gate 1) | 64 | 0.0 | 0.0 | 100.0 | 22.92 | 78.57 | 98.44 | 72.51 |
| Two-Gate RAG | 64 | 0.0 | 0.0 | 100.0 | 22.92 | 78.57 | 98.44 | 65.04 |
