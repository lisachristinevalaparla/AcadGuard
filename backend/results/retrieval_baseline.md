# Retrieval Baseline Report (MACHINE_CHECKED)

- **Config**: `baseline_dense` (`top_k=3`, distance=`cosine`)
- **Split**: `dev` (re-stratified once before any tuning after viewing aggregate test numbers only; prior split preserved in `split_v1`; `test` split is locked until RET-5) | **Retrieval denominator (`not_in_pdf` & `ambiguous` excluded)**: `26` | **`machine_checked` (in split)**: `30` | **`needs_human`**: `6` | **`rejected` (total)**: `0` | **`verified_by_human`**: `0`
- **Matcher Threshold**: `60%` normalized token overlap (`hit@3` stability: `{'page-only': 88.5, '50%': 76.9, '60%': 76.9, '70%': 76.9, '80% (clause-strict)': 69.2, '90%': 69.2}`)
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
| R@1 (%) | 53.8 | [34.6, 73.1] |
| hit@3 (%) | 76.9 | [61.5, 92.3] |
| hit@5 (%) | 76.9 | [61.5, 92.3] |
| MRR | 0.63 | [0.48, 0.79] |
| nDCG@1 | 0.54 | [0.35, 0.73] |
| Coverage@5 (%) | 76.9 | [61.5, 92.3] |
| Regulation Leakage (%) | 0.0 | [0.0, 0.0] |
| Superseded Citation (%) | 0.0 | [0.0, 0.0] |

## By Question Type (Retrieval Items Only)
| Type | N | R@1 (%) | hit@3 (%) | MRR | Leak (%) |
| :--- | :-: | :---: | :---: | :---: | :---: |
| follow-up | 4 | 50.0 | 100.0 | 0.71 | 0.0 |
| generic | 8 | 25.0 | 50.0 | 0.33 | 0.0 |
| specific | 10 | 70.0 | 90.0 | 0.8 | 0.0 |
| synonym | 4 | 75.0 | 75.0 | 0.75 | 0.0 |

## Failure Causes Summary
- **RANKING**: 5
- **RETRIEVAL_MISS**: 1

## Five Worst Questions & Traces
### G010 (R16 · synonym · RANKING)
- **Question**: Under R16, what is the CIE and SEE marks split for theory courses?
- **Gold**: `['R16_SEC_30']` | **Retrieved**: `['R16_SEC_2', 'R16_SEC_7']`
- **Top-5 Candidates**: `[('R16_SEC_2', 6, 0.6797), ('R16_SEC_7', 5, 0.6717), ('R16_SEC_7', 5, 0.6641), ('R16_SEC_30', 3, 0.6635), ('R16_SEC_30', 3, 0.6598)]`
### G016 (R19 · generic · RANKING)
- **Question**: exam pattern
- **Gold**: `['R19_REGULATION_RULES_P2']` | **Retrieved**: `['R19_REGULATION_RULES_P2']`
- **Top-5 Candidates**: `[('R19_REGULATION_RULES_P2', 2, 0.7395), ('R19_REGULATION_RULES_P2', 2, 0.7388), ('R19_REGULATION_RULES_P2', 2, 0.7281), ('R19_SEC_6', 4, 0.7245), ('R19_REGULATION_RULES_P2', 2, 0.7158)]`
### G028 (R20 · generic · RETRIEVAL_MISS)
- **Question**: exam pattern
- **Gold**: `['R20_REGULATIONS_P7']` | **Retrieved**: `['R20_SEC_15', 'R20_REGULATIONS_P7', 'R20_SEC_9']`
- **Top-5 Candidates**: `[('R20_SEC_15', 9, 0.752), ('R20_REGULATIONS_P7', 7, 0.7354), ('R20_SEC_9', 6, 0.7344), ('R20_REGULATIONS_P7', 7, 0.7218), ('R20_REGULATIONS_P7', 7, 0.7131)]`
### G043 (R23 · generic · RANKING)
- **Question**: exam pattern
- **Gold**: `['R23_P7']` | **Retrieved**: `['R23_SEC_10', 'R23_P9', 'R23_SEC_2']`
- **Top-5 Candidates**: `[('R23_SEC_10', 10, 0.7853), ('R23_P9', 9, 0.7753), ('R23_SEC_2', 58, 0.7654), ('R23_SEC_4', 21, 0.7538), ('R23_P8', 8, 0.7484)]`
### G044 (R23 · generic · RANKING)
- **Question**: attendance rule
- **Gold**: `['R23_SEC_17']` | **Retrieved**: `['R23_SEC_17']`
- **Top-5 Candidates**: `[('R23_SEC_17', 15, 0.7547), ('R23_SEC_17', 15, 0.752), ('R23_SEC_17', 15, 0.7464), ('R23_SEC_18', 16, 0.728), ('R23_SEC_10', 10, 0.7)]`