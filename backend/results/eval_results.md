# AcadGuard AI Evaluation Results (retrieval-only (--no-llm))

| System | Cases | Leakage Rate (%) | Superseded Citation (%) | Keyword Acc (%) | Citation Precision (%) | Citation Recall (%) | Clarification Acc (%) | Mean Latency (ms) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Vanilla RAG | 64 | 67.86 | 0.0 | 100.0 | 25.0 | 71.43 | 87.5 | 175.9 |
| Cohort RAG (Gate 1) | 64 | 0.0 | 0.0 | 100.0 | 29.76 | 75.0 | 98.44 | 113.22 |
| Two-Gate RAG | 64 | 0.0 | 0.0 | 100.0 | 29.76 | 75.0 | 98.44 | 117.35 |
