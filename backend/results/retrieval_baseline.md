# Retrieval Baseline Report (MACHINE_CHECKED)

- **Config**: `baseline_dense` (`top_k=3`, distance=`cosine`)
- **Split**: `dev` (re-stratified once before any tuning after viewing aggregate test numbers only; prior split preserved in `split_v1`; `test` split is locked until RET-5) | **Retrieval denominator (`not_in_pdf` & `ambiguous` excluded)**: `26` | **`machine_checked` (in split)**: `30` | **`needs_human`**: `6` | **`rejected` (total)**: `0` | **`verified_by_human`**: `0`
- **Matcher Threshold**: `60%` normalized token overlap (`hit@3` stability: `{'page-only': 100.0, '50%': 92.3, '60%': 92.3, '70%': 92.3, '80% (clause-strict)': 80.8, '90%': 76.9}`)
- **Project Gates (separate from retrieval metrics)**: Abstention Accuracy = `0.0%` (`n=2`) | Clarification Accuracy = `100.0%` (`n=2`)
- **Supersession Edges**: `0` real, `0` synthetic (`superseded_citation_rate` is **not yet meaningful** because 0 active circular supersession edges exist).

## Gold-Set Status per Regulation (Full Dataset)
| Regulation | machine_checked | needs_human | rejected | verified_by_human |
| :--- | :---: | :---: | :---: | :---: |
| AMBIGUOUS | 4 | 0 | 0 | 0 |
| R16 | 12 | 3 | 0 | 0 |
| R19 | 11 | 1 | 0 | 0 |
| R20 | 14 | 1 | 0 | 0 |
| R23 | 12 | 3 | 0 | 0 |

## Retrieval Metrics on `dev` (`N = 26`, with Bootstrap 95% CI)
| Metric | Mean | 95% CI |
| :--- | :---: | :---: |
| R@1 (%) | 65.4 | [46.2, 84.6] |
| hit@3 (%) | 92.3 | [80.8, 100.0] |
| hit@5 (%) | 92.3 | [80.8, 100.0] |
| MRR | 0.77 | [0.64, 0.9] |
| nDCG@1 | 0.65 | [0.46, 0.85] |
| Coverage@5 (%) | 92.3 | [80.8, 100.0] |
| Regulation Leakage (%) | 0.0 | [0.0, 0.0] |
| Superseded Citation (%) | 0.0 | [0.0, 0.0] |

## By Question Type (Retrieval Items Only)
| Type | N | R@1 (%) | hit@3 (%) | MRR | Leak (%) |
| :--- | :-: | :---: | :---: | :---: | :---: |
| follow-up | 4 | 25.0 | 100.0 | 0.58 | 0.0 |
| generic | 8 | 50.0 | 75.0 | 0.6 | 0.0 |
| specific | 10 | 80.0 | 100.0 | 0.88 | 0.0 |
| synonym | 4 | 100.0 | 100.0 | 1.0 | 0.0 |

## Failure Causes Summary
- **RANKING**: 2

## Five Worst Questions & Traces
### G028 (R20 · generic · RANKING)
- **Question**: exam pattern
- **Gold**: `['R20_REGULATIONS_P7']` | **Retrieved**: `['R20_SEC_9', 'R20_REGULATIONS_P7']`
- **Top-5 Candidates**: `[('R20_SEC_9', 6, 0.8072), ('R20_REGULATIONS_P7', 7, 0.7987), ('R20_SEC_9', 6, 0.7875), ('R20_REGULATIONS_P7', 7, 0.7937), ('R20_REGULATIONS_P8', 8, 0.7787)]`
### G044 (R23 · generic · RANKING)
- **Question**: attendance rule
- **Gold**: `['R23_SEC_17']` | **Retrieved**: `['R23_SEC_17', 'R23_SEC_18']`
- **Top-5 Candidates**: `[('R23_SEC_17', 15, 0.7547), ('R23_SEC_17', 15, 0.752), ('R23_SEC_17', 15, 0.7464), ('R23_SEC_18', 16, 0.728), ('R23_P34', 34, 0.0156)]`