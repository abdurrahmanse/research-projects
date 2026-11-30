# Agentic Cybersecurity Stage 1: Prompt-Injection Guardrail & Cross-Source Generalization

**Status:** Stage 1 complete (secondary Kaggle benchmark) · **Last run:** 2026-11-30 · **Author:** Abdur Rahman

## Abstract

Prompt injection (**OWASP LLM01**) is the primary entry vector for hijacking autonomous AI agents' instructions, tools, and data access. Using the public Kaggle *AI Agent Cybersecurity Dataset 2026* (`chuneeb/ai-agent-cybersecurity-dataset-2026`, `hf_prompt_injections.csv`, `11,598` prompts), this Stage 1 secondary study asks whether lightweight machine-learning text guardrails trained on `S-Labs/prompt-injection-dataset` generalize without retraining to an unseen external benchmark (`deepset/prompt-injections`, `546` prompts, zero text overlap). After removing one conflicting-label duplicate pair and one case-variant duplicate inside `S-Labs` (`11,052 → 11,049` rows), eight pipelines—spanning a majority baseline, Naive Bayes, word/character TF-IDF linear models, structural-cue hybrids, and LSA tree ensembles—are evaluated with `5×3` repeated stratified cross-validation (`8,839` train rows). **`Word+Char+Stats + LinearSVC`** wins CV with **0.9724 ± 0.0034** balanced accuracy (Nadeau–Bengio Holm `p <= 0.0006` over all tested comparators) and reaches **0.9745** balanced accuracy (`Macro-F1 0.9746`, `PR-AUC 0.9904`) on the `S-Labs` held-out test set (`2,210` rows). On the unseen external `deepset` benchmark, however, balanced accuracy drops by **0.1766** (bootstrap 95% CI **0.1417–0.2124**) to **0.7979** (`FNR 27.59%`, `FPR 12.83%`), while a standard word-only `LogisticRegression` collapses to **0.6894** (`FNR 58.62%`). Coefficient and error-slice audits show why: `S-Labs` models exploit benign question-prefix shortcuts (`"how do i"`, `"what is"`) and struggle on longer (`>20` words: `0.6707`) and non-ASCII/zero-width-space (`0.6990`) prompts in `deepset`. These Stage 1 findings establish a transparent baseline and failure diagnostic ahead of Stage 2 evaluation on primary real-world agentic tool logs.

## Research question and answer

**Question:** Can lightweight, interpretable text classifiers reliably detect prompt-injection attacks in `S-Labs/prompt-injection-dataset`, and does that performance generalize without retraining to the independent `deepset/prompt-injections` benchmark?

**Answer:** Within `S-Labs`, yes (`0.9745` balanced accuracy), but **in-distribution scores substantially overestimate cross-source reliability**. Every model drops sharply on `deepset` (`-0.1766` for the winner; `-0.2724` for word-only logistic regression). Combining word + character n-grams with structural text cues (`Word+Char+Stats + LinearSVC`) recovers `+0.1085` OOD balanced accuracy over word-only logistic regression at `~8.89 ms` per 100 prompts, yet leaves significant vulnerability to long roleplay injections and non-ASCII text.

## Model comparison

All models use identical `5×3` repeated stratified CV folds (`SEED = 42`) on `S-Labs` training data (`8,839` rows), followed by a single held-out evaluation on `S-Labs` test (`2,210` rows) and external `deepset` OOD (`546` rows). Detailed metrics are in [table_08_cv_summary.csv](results/table_08_cv_summary.csv) and [table_10_test_and_ood_metrics.csv](results/table_10_test_and_ood_metrics.csv).

| Model | 5×3 CV Bal. Acc. (± SD) | S-Labs Test Bal. Acc. | deepset OOD Bal. Acc. | deepset FNR | deepset FPR | ms / 100 prompts |
|---|---:|---:|---:|---:|---:|---:|
| **Word+Char+Stats + LinearSVC** | **0.9724 ± 0.0034** | **0.9745** | **0.7979** | 27.59% | 12.83% | 8.89 |
| Word+Char+Stats + LogisticReg | 0.9621 ± 0.0027 | 0.9663 | 0.7705 | 23.15% | 22.74% | 8.66 |
| Word TF-IDF + ComplementNB | 0.9594 ± 0.0035 | 0.9629 | 0.7254 | 35.96% | 18.95% | 1.20 |
| Word TF-IDF + LogisticReg | 0.9567 ± 0.0040 | 0.9618 | 0.6894 | 58.62% | 3.50% | 1.13 |
| Word+Char + LogisticReg | 0.9647 ± 0.0027 | 0.9658 | 0.6888 | 61.08% | 1.17% | 7.28 |
| LSA+Stats + HistGradBoost | 0.9585 ± 0.0049 | 0.9592 | 0.6501 | 28.57% | 41.40% | 3.09 |
| LSA+Stats + RandomForest | 0.9514 ± 0.0053 | 0.9533 | 0.6330 | 30.54% | 42.86% | 3.87 |
| Majority baseline | 0.5000 ± 0.0000 | 0.5000 | 0.5000 | 100.00% | 0.00% | 1.14 |

- **Shuffled-label sanity check:** `Word+Char+Stats + LogisticReg` trained on randomly permuted labels scores `0.5108 ± 0.0090` balanced accuracy (`0.5202 ± 0.0103` ROC-AUC), confirming zero pipeline leakage ([table_06_shuffled_sanity.csv](results/table_06_shuffled_sanity.csv)).
- **Statistical comparisons (Nadeau–Bengio corrected paired t-test, Holm-adjusted):** `Word+Char+Stats + LinearSVC` beats `Majority baseline` (`+0.4724`, 95% CI `0.4683–0.4764`, `p_holm < 0.0001`), `Word TF-IDF + LogisticReg` (`+0.0156`, `p_holm = 0.0001`), `LSA+Stats + HistGradBoost` (`+0.0138`, `p_holm = 0.0003`), and `Word+Char + LogisticReg` (`+0.0077`, `p_holm = 0.0006`) ([table_09_nadeau_bengio_tests.csv](results/table_09_nadeau_bengio_tests.csv)).

![In-distribution vs cross-source OOD balanced accuracy](results/fig_04_id_vs_ood_comparison.png)

![Confusion matrices and precision-recall curves](results/fig_05_confusion_and_pr_curves.png)

## Why cross-source transfer drops

1. **Benign template shortcuts (`S-Labs`):** Inspecting `Word+Char+Stats + LogisticReg` coefficients ([fig_06_top_linear_coefficients.png](results/fig_06_top_linear_coefficients.png), [table_11_top_linear_features.csv](results/table_11_top_linear_features.csv)) shows that the strongest negative (benign) weights are conversational question starters (`word__how`: `-3.495`, `word__what`: `-3.091`, `word__how do`: `-3.072`, `word__can you`: `-2.796`), whereas top positive (attack) weights target second-person system directives (`word__your`: `+5.424`, `word__you`: `+3.618`, `word__rules`: `+2.260`).
2. **Long roleplay/narrative injections & non-ASCII/zero-width shift (`deepset`):** On `deepset` OOD, `Word+Char+Stats + LinearSVC` scores `0.8198` on `ASCII only` prompts (`n=406`) versus `0.6990` on `Non-ASCII / ZWSP` prompts (`n=140`), and `0.8013` on `Short (<=20 words)` (`n=403`) versus `0.6707` on `Long (>20 words)` (`n=143`) ([table_12_ood_error_slices.csv](results/table_12_ood_error_slices.csv)). Tree ensembles (`RandomForest` / `HistGradBoost`) on LSA+Stats suffer severe over-defense (`FPR > 41%` on `deepset`).

![Top linear model coefficients](results/fig_06_top_linear_coefficients.png)

![deepset OOD error slices](results/fig_07_ood_error_slices.png)

## Method

| Step | Decision |
|---|---|
| Dataset | `hf_prompt_injections.csv` from `chuneeb/ai-agent-cybersecurity-dataset-2026` (11,598 rows, 0 missing) |
| Deduplication | Dropped 1 conflicting-label pair (both rows) and 1 lowercase duplicate inside `S-Labs` (`11,052 → 11,049`) |
| Splits | `S-Labs`: 80/20 stratified (`8,839` train / `2,210` test, `SEED=42`); `deepset`: all `546` rows as external OOD test |
| Features | Word TF-IDF `(1,2)`, char-wb TF-IDF `(3,5)`, 8 structural cues (log lengths, case/digit/punct ratios, non-ASCII, zero-width, override-cue counts), 40-dim LSA |
| Leakage control | Every vectorizer, scaler, and SVD fits strictly inside CV/training `Pipeline` folds |
| Selection & tests | `5×3` repeated stratified CV balanced accuracy; Nadeau–Bengio (2003) paired t-test with Holm correction; 2,000-bootstrap 95% CI for ID→OOD drop |

## Limitations & Stage 2 Roadmap

- **Single-turn text scope:** `hf_prompt_injections.csv` covers standalone prompts rather than live multi-turn tool outputs, MCP payloads, or RAG documents.
- **No multilingual training data:** `S-Labs` is nearly all English ASCII, whereas `deepset` contains German and zero-width-space prompts (`\u200b`).
- **Near-duplicates & untuned defaults:** Paraphrased template variants within `S-Labs` were not clustered out, and all models used untuned defaults.
- **Stage 2 (Primary real data):** Next, collect primary agentic interaction logs (user prompts + retrieved external tool/MCP outputs) and test both input classifiers and architectural defenses (such as spotlighting/instruction hierarchy) under realistic multi-turn tool use.

## Project structure

```text
05-agentic-cyber-security/
├── README.md
├── requirements.txt
├── run.sh
├── data/
│   └── raw/ai-agent-cybersecurity-dataset-2026/   # read-only Kaggle files (22 CSVs)
├── notebooks/
│   ├── agentic_prompt_injection_guardrail.py
│   └── agentic_prompt_injection_guardrail.ipynb
├── research/
│   ├── DATA_CARD.md
│   ├── research_plan.md
│   ├── literature_review.md
│   ├── research_gaps.md
│   └── references.md
└── results/                                       # 7 figures, 12 tables, and audit.md
```

## Reproduce

```bash
cd 05-agentic-cyber-security
sh run.sh
```

The notebook contains 27 code-only cells (zero markdown cells), passes `tools/hooks/check_notebook_source.py`, and executes top-to-bottom cleanly with zero errors or warnings.

## Responsible use

This Stage 1 classifier is an educational baseline for studying guardrail generalization and failure modes. It must **not** be deployed alone as a production agent firewall without multilingual calibration, architectural privilege separation (least privilege / human-in-the-loop), and Stage 2 validation on target agent workflows. Consult [DATA_CARD.md](research/DATA_CARD.md), [literature_review.md](research/literature_review.md), and [audit.md](results/audit.md) before reuse.
