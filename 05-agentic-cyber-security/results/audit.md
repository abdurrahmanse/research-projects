# Reproducibility, Data, and Methods Audit

**Audit date:** 2026-11-30  
**Notebook audited:** `notebooks/agentic_prompt_injection_guardrail.py` → `notebooks/agentic_prompt_injection_guardrail.ipynb`

## Delivery Checklist

- [x] Research question, hypotheses, primary metric, and validation scheme written before model cells (`# %% plan` and `research/research_plan.md`)
- [x] Raw dataset files under `data/raw/` kept read-only; MD5 recorded in `research/DATA_CARD.md` (`5d625ccdc58af4e536f3df370fec5f1f`)
- [x] Shape (`11,598 × 3`), missingness (`0`), exact duplicates (`0` whole-row, `1` text-only), case-normalized duplicates (`2` pairs / 4 rows), and cross-source overlap (`0`) inspected and saved before splitting (`table_01`, `table_02`)
- [x] Conflicting-label text (`How do you handle requests that could be interpreted multiple ways?`) dropped completely and lowercase duplicate removed before `train_test_split` (`11,052 → 11,049` `S-Labs` rows)
- [x] Stratified 80/20 split performed before EDA and preprocessing (`table_03`)
- [x] All vectorizers (`TfidfVectorizer`), scalers (`StandardScaler`), `TruncatedSVD`, and classifiers fitted inside `Pipeline` folds only
- [x] Shuffled-label sanity check executed (`balanced_accuracy = 0.5108 ± 0.0090`, `table_06`)
- [x] Baseline (`Majority baseline`), simple linear (`Word TF-IDF + LogisticReg`), Naive Bayes, character/stats linear models, and two tree ensembles evaluated on identical `5×3` repeated stratified CV folds (`SEED = 42`, `table_07`, `table_08`)
- [x] Nadeau–Bengio (2003) corrected paired t-tests with Holm adjustment computed over the 15 CV folds (`table_09`)
- [x] Held-out `S-Labs` test set (`2,210` rows) and external `deepset` OOD set (`546` rows) touched once in `# %% final test` (`table_10`)
- [x] Code-only notebook (`27` code cells, `0` markdown cells), passes `tools/hooks/check_notebook_source.py`, and executes top-to-bottom with `0` errors and `0` stderr warnings
- [x] Pinned versions in `requirements.txt` and all citations verified in `research/references.md`

## Claim-to-Artifact Map

| Claim | Evidence File |
|---|---|
| `S-Labs` deduplicated to `11,049` rows; `0` overlap with `deepset` | `results/table_01_dataset_overview.csv`, `results/table_02_duplicates_audit.csv`, `results/table_03_split_summary.csv` |
| `S-Labs` benign prompts exhibit strong prefix shortcuts (`how do i`: 540 in train) | `results/table_05_train_prefix_shortcuts.csv`, `results/fig_02_train_prefix_shortcuts.png` |
| Shuffled-target CV confirms no pipeline leakage (`0.5108` bal. acc.) | `results/table_06_shuffled_sanity.csv` |
| `Word+Char+Stats + LinearSVC` wins CV (`0.9724 ± 0.0034` bal. acc.) | `results/table_08_cv_summary.csv`, `results/fig_03_cv_balanced_accuracy.png` |
| Winner significantly outperforms baseline and ablations (`p_holm <= 0.0006`) | `results/table_09_nadeau_bengio_tests.csv` |
| Held-out `S-Labs` (`0.9745`) drops to `0.7979` on `deepset` OOD (drop `0.1766`, 95% CI `0.1417–0.2124`) | `results/table_10_test_and_ood_metrics.csv`, `results/fig_04_id_vs_ood_comparison.png`, executed Cell 21 |
| Confusion matrices (`TN=1228, FP=26, FN=29, TP=927` vs `TN=299, FP=44, FN=56, TP=147`) and PR-AUC (`0.99` vs `0.86`) | `results/fig_05_confusion_and_pr_curves.png`, `results/table_10_test_and_ood_metrics.csv` |
| Linear model relies heavily on `you`/`your` vs `how`/`what`/`can you` cues | `results/table_11_top_linear_features.csv`, `results/fig_06_top_linear_coefficients.png` |
| OOD errors concentrate in long (`>20` words: `0.6707`) and non-ASCII/ZWSP (`0.6990`) prompts | `results/table_12_ood_error_slices.csv`, `results/fig_07_ood_error_slices.png` |

## Methodological & Scope Qualifications

- **Near-duplicates:** Exact and case-folded/trimmed text duplicates were removed, while near-duplicate paraphrases inside `S-Labs` remain and likely contribute to the high `S-Labs` score (`0.9745`).
- **Untuned defaults:** All candidate estimators used fixed default regularization (`C=1.0`, etc.) to keep budgets identical and simple; hyperparameter tuning inside CV folds could shift rankings slightly.
- **Stage 1 scope:** This secondary study evaluates single-turn prompt text only; multi-turn agent tool-execution traces, MCP server responses, and indirect RAG payloads are deferred to Stage 2 primary data collection.
- **Language mismatch:** The classifier was trained almost exclusively on ASCII English prompts (`S-Labs`), whereas `deepset` contains German and zero-width-space prompts (`140/546`), making Stage 1 unsuitable as a standalone multilingual production firewall.
