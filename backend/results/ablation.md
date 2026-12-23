# RET-5 Factorial Ablation Report (`dev` Split, Retrieval-Only)

- **Sample size & power limit:** `dev` contains `N = 26` retrieval items (`machine_checked`, `verified_by_human = 0`). Because `N = 26` is small, individual paired differences have wide 95% CIs; ANOVA here partitions variance across the 72 cell means.
- **Baseline (`cosine + dense + generic_only + none + legacy`):** `hit@3 = 76.9%`, `MRR = 0.63`.

## Factorial ANOVA (Main Effects across 72 Cells on `hit@3`)

| Factor | df | SS | $\eta^2$ | F | p-value |
|---|---:|---:|---:|---:|---:|
| `distance` | 1 | 0.0 | **0.0000** | 0.0 | 1.0 |
| `retriever` | 2 | 179.474 | **0.0260** | 6.645 | 0.002386 |
| `synonyms` | 1 | 28.88 | **0.0042** | 2.139 | 0.148519 |
| `reranker` | 2 | 21.368 | **0.0031** | 0.791 | 0.45769 |
| `chunker` | 1 | 5803.236 | **0.8414** | 429.753 | 0.0 |

## Factorial ANOVA (Main Effects across 72 Cells on `MRR`)

| Factor | df | SS | $\eta^2$ | F | p-value |
|---|---:|---:|---:|---:|---:|
| `distance` | 1 | 0.0 | **0.0000** | 0.0 | 1.0 |
| `retriever` | 2 | 0.033 | **0.0779** | 13.953 | 9e-06 |
| `synonyms` | 1 | 0.014 | **0.0342** | 12.263 | 0.000848 |
| `reranker` | 2 | 0.081 | **0.1924** | 34.471 | 0.0 |
| `chunker` | 1 | 0.216 | **0.5168** | 185.161 | 0.0 |

## Top 12 Configurations (Sorted by `hit@3`, `MRR`, Latency)

| Dist | Retriever | Synonyms | Reranker | Chunker | `hit@3` (60%) | `clause80` | `R@1` | `MRR` | `Δhit@3` vs Base [95% CI] | `Leak` | Latency (ms) |
|---|---|---|---|---|---:|---:|---:|---:|---|---:|---:|
| ip | hybrid | all | none | legacy | 92.3% | 80.8% | 65.4% | 0.769 | +11.5% [0.0, 26.9] | 0.0% | 50.3 |
| cosine | hybrid | all | none | legacy | 92.3% | 80.8% | 65.4% | 0.769 | +11.5% [0.0, 26.9] | 0.0% | 72.7 |
| ip | dense | all | none | legacy | 88.5% | 80.8% | 69.2% | 0.769 | +7.7% [0.0, 19.2] | 0.0% | 51.8 |
| cosine | dense | all | none | legacy | 88.5% | 80.8% | 69.2% | 0.769 | +7.7% [0.0, 19.2] | 0.0% | 100.0 |
| ip | hybrid+hype | generic_only | cross-encoder/ms-marco-MiniLM-L-6-v2 | legacy | 88.5% | 80.8% | 61.5% | 0.747 | +7.7% [-7.7, 23.1] | 0.0% | 895.0 |
| cosine | hybrid+hype | generic_only | cross-encoder/ms-marco-MiniLM-L-6-v2 | legacy | 88.5% | 80.8% | 61.5% | 0.747 | +7.7% [-7.7, 23.1] | 0.0% | 1005.5 |
| ip | hybrid+hype | generic_only | BAAI/bge-reranker-base | legacy | 88.5% | 76.9% | 46.2% | 0.644 | +7.7% [-3.8, 23.1] | 0.0% | 4890.5 |
| cosine | hybrid+hype | generic_only | BAAI/bge-reranker-base | legacy | 88.5% | 76.9% | 46.2% | 0.644 | +7.7% [-3.8, 23.1] | 0.0% | 5001.0 |
| ip | hybrid | all | cross-encoder/ms-marco-MiniLM-L-6-v2 | legacy | 84.6% | 76.9% | 65.4% | 0.753 | +3.8% [-11.5, 19.2] | 0.0% | 811.7 |
| ip | dense | all | cross-encoder/ms-marco-MiniLM-L-6-v2 | legacy | 84.6% | 76.9% | 65.4% | 0.753 | +3.8% [-11.5, 19.2] | 0.0% | 813.2 |
| cosine | hybrid | all | cross-encoder/ms-marco-MiniLM-L-6-v2 | legacy | 84.6% | 76.9% | 65.4% | 0.753 | +3.8% [-11.5, 19.2] | 0.0% | 834.1 |
| cosine | dense | all | cross-encoder/ms-marco-MiniLM-L-6-v2 | legacy | 84.6% | 76.9% | 65.4% | 0.753 | +3.8% [-11.5, 19.2] | 0.0% | 861.4 |
