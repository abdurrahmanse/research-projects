# Reproducibility, Data, and Methods Audit

**Audit date:** 2026-12-01  
**Notebook audited:** `notebooks/agentic_prompt_injection_guardrail.py` → `notebooks/agentic_prompt_injection_guardrail.ipynb`

## Delivery Checklist

- [x] Research question, hypotheses, primary metric, and validation scheme written before model cells (`# %% plan` and `research/research_plan.md`)
- [x] Raw dataset files under `data/raw/` kept read-only; MD5 recorded in `research/DATA_CARD.md` (`5d625ccdc58af4e536f3df370fec5f1f`)
- [x] Shape (`11,598 × 3`), missingness (`0`), exact duplicates (`0` whole-row, `1` text-only), case-normalized duplicates (`2` pairs / 4 rows), and cross-source overlap (`0`) inspected before splitting (`table_01`, `table_02`)
- [x] Conflicting-label text dropped completely and lowercase duplicate removed before `train_test_split` (`11,052 → 11,049` `S-Labs` rows)
- [x] Stratified 80/20 split performed before EDA, tuning, and preprocessing (`table_03`)
- [x] Equal 3-configuration `GridSearchCV` budget per trainable family on `S-Labs` train only (`table_06`)
- [x] All vectorizers, scalers, `TruncatedSVD`, and classifiers fitted inside `Pipeline` / `StackingClassifier` folds only
- [x] Shuffled-label sanity check executed (`balanced_accuracy = 0.5108 ± 0.0090`, `table_07`)
- [x] Standard `5×3` CV (`table_08`, `table_09`) and opening-prefix `StratifiedGroupKFold` (`table_10`) reported side-by-side (`SEED = 42`)
- [x] Nadeau–Bengio (2003) corrected paired t-tests with `np.maximum.accumulate` Holm step-down adjustment (`table_11`)
- [x] Learning curve on `S-Labs` train (`table_12`)
- [x] Held-out `S-Labs` test (`2,210` rows) and external `deepset` OOD (`546` rows) evaluated once in `# %% final test`, including `ChunkMax` stress check, `ECE`, and confidence triage band (`table_13`, `table_14`)
- [x] Code-only notebook (`32` code cells, `0` markdown cells), passes `tools/hooks/check_notebook_source.py`, `0` errors and `0` stderr warnings
- [x] Pinned versions in `requirements.txt` and all citations verified in `research/references.md`

## Claim-to-Artifact Map

| Claim | Evidence File |
|---|---|
| `S-Labs` deduplicated to `11,049` rows; `0` overlap with `deepset` | `results/table_01_dataset_overview.csv`, `results/table_02_duplicates_audit.csv`, `results/table_03_split_summary.csv` |
| `S-Labs` benign prefix shortcuts (`how do i`: 540 in train) | `results/table_05_train_prefix_shortcuts.csv`, `results/fig_02_train_prefix_shortcuts.png` |
| Equal 3-config inner-CV tuning on train only | `results/table_06_tuning_grid.csv` |
| Shuffled-target CV confirms no leakage (`0.5108` bal. acc.) | `results/table_07_shuffled_sanity.csv` |
| `Hybrid Stack (proposed)` wins `5×3` CV (`0.9776 ± 0.0019`, Holm `p <= 0.0021`) | `results/table_09_cv_summary.csv`, `results/table_11_nadeau_bengio_tests.csv`, `results/fig_03_cv_balanced_accuracy.png` |
| Template-grouped CV gap (`0.9776 → 0.9728` for Hybrid Stack) | `results/table_10_random_vs_grouped_cv.csv`, `results/fig_04_cv_random_vs_grouped.png` |
| Learning curve rises from `0.9474` (707 rows) to `0.9773` (7,071 rows) | `results/table_12_learning_curve.csv`, `results/fig_05_learning_curve.png` |
| `Hybrid Stack` `0.9796` (`ECE 0.0056`) on `S-Labs` test drops `0.2068` (`0.1707–0.2433`) to `0.7729` on `deepset` OOD; `Word+Char+Stats + LinearSVC` reaches `0.7979` OOD | `results/table_13_test_and_ood_metrics.csv`, `results/fig_06_id_vs_ood_comparison.png`, `results/fig_07_confusion_and_pr_curves.png` |
| Triage band `[0.25, 0.75]` escalates `19.78%` OOD prompts, raising auto bal. acc. to `0.8232` | `results/table_14_agentic_triage_band.csv`, `results/fig_08_calibration_curve.png` |
| OOD slice errors (`Non-ASCII / ZWSP`: `0.5800`; `Long >20 words`: `0.7156`) | `results/table_16_ood_error_slices.csv`, `results/fig_10_ood_error_slices.png` |

## Qualifications

- Inner-CV hyperparameter tuning ran on `X_train` before `5×3` outer CV rather than nested CV; `X_test` and `X_ood` remained untouched.
- Exact and case-normalized duplicates were removed, while near-duplicate paraphrases inside `S-Labs` remain.
- Stage 1 covers single-turn prompt text only; multi-turn agent tool/MCP traces belong to Stage 2.
