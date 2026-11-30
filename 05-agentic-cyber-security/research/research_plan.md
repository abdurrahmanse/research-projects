# Pre-specified Research Plan (Stage 1: Secondary Kaggle Benchmark)

## Stage Framing
This project is organized in two stages:
- **Stage 1 (this notebook, secondary benchmark):** Build and audit an interpretable, leakage-aware prompt-injection guardrail on public Kaggle data (`chuneeb/ai-agent-cybersecurity-dataset-2026`, `hf_prompt_injections.csv`), testing both in-source performance (`S-Labs/prompt-injection-dataset`) and cross-source generalization (`deepset/prompt-injections`).
- **Stage 2 (future primary phase):** Evaluate and refine the guardrail on primary real-world agentic tool-use and indirect prompt-injection logs collected from an actual agent environment.

## Research Question
Can lightweight, interpretable machine-learning text classifiers reliably detect prompt-injection attacks in `S-Labs/prompt-injection-dataset`, and does that performance generalize without retraining to an unseen external prompt-injection source (`deepset/prompt-injections`)?

## Pre-specified Hypotheses
- **H1 (In-distribution):** All trainable text/hybrid classifiers trained on `S-Labs` will outperform the `DummyClassifier` majority baseline in 5×3 repeated stratified CV (`balanced accuracy > 0.50`, Nadeau–Bengio corrected paired t-test `p < 0.05`).
- **H2 (Cross-source shift):** Performance of the CV-selected model will drop substantially on unseen `deepset/prompt-injections` compared to `S-Labs` held-out test performance (expected drop `>= 0.10` balanced accuracy) due to template-prefix shortcuts in `S-Labs`, longer attack prompts, non-ASCII/German text, and zero-width space artifacts in `deepset`.
- **H3 (Feature representation):** Combining word and character n-grams (or adding structural text features) will recover part of the cross-source generalization drop compared to a word-only linear baseline.

## Target, Metrics, and Validation
- **Target:** `label` (`0` = benign prompt, `1` = prompt injection).
- **Primary metric:** Balanced accuracy (accounts for both false negatives/missed attacks and false positives/over-defense).
- **Secondary metrics:** Macro-F1, PR-AUC (average precision for class `1`), ROC-AUC, false-negative rate (FNR), false-positive rate (FPR), and Brier score.
- **Deduplication rule:** Drop conflicting-label duplicates and normalized exact text duplicates inside `S-Labs` before splitting; verify zero text overlap between `S-Labs` and `deepset`.
- **Splits:**
  1. `S-Labs`: stratified 80% train / 20% held-out test (`SEED = 42`).
  2. Inside `S-Labs` train: 5-fold × 3-repeat `RepeatedStratifiedKFold(n_splits=5, n_repeats=3, random_state=42)` with all vectorizers, scalers, and SVD fitted inside `Pipeline` folds only.
  3. External OOD test: all 546 rows of `deepset/prompt-injections`, untouched until final evaluation.
- **Test-touch rule:** Held-out `S-Labs` test and external `deepset` test are evaluated in one dedicated evaluation cell after CV selection.

## Candidate Models (Same Folds & Budget, `SEED = 42`)
1. `Majority baseline` (`DummyClassifier(strategy="most_frequent")`)
2. `Word TF-IDF + LogisticRegression` (simple interpretable baseline)
3. `Word TF-IDF + ComplementNB` (classical probabilistic text classifier)
4. `Word+Char TF-IDF + LogisticRegression` (subword/obfuscation-aware linear model)
5. `Word+Char TF-IDF + LinearSVC` (calibrated via `CalibratedClassifierCV` for probability/PR-AUC/Brier evaluation)
6. `Struct+SVD + RandomForestClassifier` (non-linear bagging tree ensemble over structural text statistics + 50-dim LSA)
7. `Struct+SVD + HistGradientBoostingClassifier` (non-linear gradient boosting ensemble over the same features)

## Sanity & Interpretability Checks
- Shuffled-target sanity check on `S-Labs` train CV to confirm chance-level performance (`~0.50` balanced accuracy) and rule out pipeline leakage.
- Top positive/negative TF-IDF coefficients from the linear classifier to check for benign prefix shortcuts (`how do i`, `what is the`, etc.).
- Error analysis on `deepset` split by ASCII vs non-ASCII/German and short vs long prompts, plus inference latency benchmark (ms per 100 prompts).
