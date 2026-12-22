# Retrieval Baseline Report (MACHINE_CHECKED)

- **Config**: `baseline_dense` (`top_k=3`, distance=`cosine`)
- **Split**: `dev` (note: the `test` split was viewed once during initial RET-0 setup and is locked until RET-5) | **Retrieval denominator (`not_in_pdf` & `ambiguous` excluded)**: `32` | **`machine_checked` (in split)**: `34` | **`needs_human`**: `4` | **`rejected` (total)**: `0` | **`verified_by_human`**: `0`
- **Project Gates (separate from retrieval metrics)**: Abstention Accuracy = `None%` (`n=0`) | Clarification Accuracy = `100.0%` (`n=2`)
- **Supersession Edges**: `0` real, `0` synthetic (`superseded_citation_rate` is **not yet meaningful** because 0 active circular supersession edges exist).

## Gold-Set Status per Regulation (Full Dataset)
| Regulation | machine_checked | needs_human | rejected | verified_by_human |
| :--- | :---: | :---: | :---: | :---: |
| AMBIGUOUS | 4 | 0 | 0 | 0 |
| R16 | 12 | 3 | 0 | 0 |
| R19 | 11 | 1 | 0 | 0 |
| R20 | 14 | 1 | 0 | 0 |
| R23 | 12 | 3 | 0 | 0 |

## Retrieval Metrics on `dev` (`N = 32`, with Bootstrap 95% CI)
| Metric | Mean | 95% CI |
| :--- | :---: | :---: |
| R@1 (%) | 40.6 | [25.0, 56.2] |
| hit@3 (%) | 50.0 | [31.2, 65.6] |
| hit@5 (%) | 50.0 | [31.2, 65.6] |
| MRR | 0.44 | [0.27, 0.6] |
| nDCG@1 | 0.41 | [0.25, 0.56] |
| Coverage@5 (%) | 50.0 | [31.2, 65.6] |
| Regulation Leakage (%) | 0.0 | [0.0, 0.0] |
| Superseded Citation (%) | 0.0 | [0.0, 0.0] |

## By Question Type (Retrieval Items Only)
| Type | N | R@1 (%) | hit@3 (%) | MRR | Leak (%) |
| :--- | :-: | :---: | :---: | :---: | :---: |
| follow-up | 8 | 62.5 | 75.0 | 0.67 | 0.0 |
| generic | 8 | 12.5 | 37.5 | 0.21 | 0.0 |
| specific | 12 | 50.0 | 50.0 | 0.5 | 0.0 |
| synonym | 4 | 25.0 | 25.0 | 0.25 | 0.0 |

## Failure Causes Summary
- **RETRIEVAL_MISS**: 11
- **RANKING**: 5

## Five Worst Questions & Traces
### G001 (R16 · generic · RETRIEVAL_MISS)
- **Question**: exam pattern
- **Gold**: `['R16_SEC_30']` | **Retrieved**: `['R16_SEC_30', 'R16_SEC_6']`
- **Top-5 Candidates**: `[('R16_SEC_30', 3, 0.7275), ('R16_SEC_6', 5, 0.7219), ('R16_SEC_30', 3, 0.7213), ('R16_SEC_4', 9, 0.6898), ('R16_SEC_2', 5, 0.6851)]`
### G008 (R16 · specific · RANKING)
- **Question**: Under R16, how are SGPA and CGPA computed?
- **Gold**: `['R16_SEC_7']` | **Retrieved**: `['R16_SEC_7', 'R16_SEC_2']`
- **Top-5 Candidates**: `[('R16_SEC_7', 5, 0.7906), ('R16_SEC_7', 5, 0.7792), ('R16_SEC_2', 6, 0.6419), ('R16_SEC_4', 8, 0.5996), ('R16_SEC_8', 6, 0.5947)]`
### G010 (R16 · synonym · RETRIEVAL_MISS)
- **Question**: Under R16, what is the CIE and SEE marks split for theory courses?
- **Gold**: `['R16_SEC_30']` | **Retrieved**: `['R16_SEC_2', 'R16_SEC_7']`
- **Top-5 Candidates**: `[('R16_SEC_2', 6, 0.6797), ('R16_SEC_7', 5, 0.6717), ('R16_SEC_7', 5, 0.6641), ('R16_SEC_30', 3, 0.6635), ('R16_SEC_30', 3, 0.6598)]`
### G013 (R16 · follow-up · RETRIEVAL_MISS)
- **Question**: And what if attendance is below 75%?
- **Gold**: `['R16_SEC_3']` | **Retrieved**: `['R16_SEC_2', 'R16_SEC_3', 'R16_SEC_6']`
- **Top-5 Candidates**: `[('R16_SEC_2', 4, 0.7624), ('R16_SEC_3', 4, 0.7309), ('R16_SEC_6', 4, 0.6721), ('R16_SEC_4', 4, 0.6691), ('R16_SEC_8', 4, 0.6447)]`
### G016 (R19 · generic · RETRIEVAL_MISS)
- **Question**: exam pattern
- **Gold**: `['R19_REGULATION_RULES_P2']` | **Retrieved**: `['R19_REGULATION_RULES_P2']`
- **Top-5 Candidates**: `[('R19_REGULATION_RULES_P2', 2, 0.7395), ('R19_REGULATION_RULES_P2', 2, 0.7388), ('R19_REGULATION_RULES_P2', 2, 0.7281), ('R19_SEC_6', 4, 0.7245), ('R19_REGULATION_RULES_P2', 2, 0.7158)]`