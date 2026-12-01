# Agentic Cybersecurity Stage 1: Prompt-Injection Guardrail & Cross-Source Generalization

**Status:** Stage 1 complete (secondary Kaggle benchmark) · **Last run:** 2026-12-01 · **Author:** Abdur Rahman

## Abstract

Prompt injection (**OWASP LLM01**) is the primary entry vector for hijacking autonomous AI agents' instructions, tools, and data access. Using `hf_prompt_injections.csv` (`11,598` prompts) from Kaggle's *AI Agent Cybersecurity Dataset 2026* (`chuneeb/ai-agent-cybersecurity-dataset-2026`), this Stage 1 study tests whether tuned lightweight ML classifiers and a proposed **Hybrid Stack** (`LinearSVC`, `LogisticRegression`, `ComplementNB`, and `HistGradientBoosting` combined by a `LogisticRegression` meta-learner) trained on `S-Labs/prompt-injection-dataset` (`11,049` deduplicated rows) generalize to unseen templates and an independent external benchmark (`deepset/prompt-injections`, `546` rows, zero text overlap). **`Hybrid Stack (proposed)`** wins `5×3` repeated stratified CV (**0.9776 ± 0.0019** balanced accuracy; Nadeau–Bengio Holm `p <= 0.0021` over all comparators), drops slightly under opening-prefix template-grouped CV (**0.9728**), and reaches **0.9796** balanced accuracy (`Macro-F1 0.9797`, `PR-AUC 0.9909`, `ECE 0.0056`) on the `S-Labs` held-out test set. On unseen external `deepset` prompts, however, `Hybrid Stack` drops by **0.2068** (bootstrap 95% CI **0.1707–0.2433**) to **0.7729** (`0.7765` with chunked max-pooling), while single **`Word+Char+Stats + LinearSVC`** achieves the strongest OOD balanced accuracy (**0.7979**, `PR-AUC 0.8589`, `ECE 0.0526`). Escalating uncertain OOD predictions (`p ∈ [0.25, 0.75]`, `19.78%` of prompts) to human/Tier-2 review lifts auto-decision balanced accuracy from `0.7729` to **0.8232**.

## Research question and answer

**Question:** Can tuned lightweight ML and Hybrid Stack classifiers detect prompt injections in `S-Labs` and generalize to unseen templates and external `deepset` prompts?

**Answer:** Within `S-Labs`, yes (`0.9796` test balanced accuracy; `0.9728` template-grouped CV), but **in-distribution scores overestimate external reliability**. Every model drops sharply on `deepset`. Notably, `Hybrid Stack` wins in-distribution CV and calibration (`ECE 0.0056`), whereas **`Word+Char+Stats + LinearSVC` generalizes better OOD (`0.7979` vs `0.7729`)** because the stack's tree component suffers `42.86%` OOD false positives on non-ASCII/longer prompts.

## Model comparison

All trainable families receive an equal 3-configuration `GridSearchCV` budget on `S-Labs` train (`8,839` rows), then compete on identical `5×3` CV folds, `StratifiedGroupKFold` (grouped by opening 3-word prefix), `S-Labs` test (`2,210` rows), and `deepset` OOD (`546` rows). Full tables: [table_09_cv_summary.csv](results/table_09_cv_summary.csv), [table_10_random_vs_grouped_cv.csv](results/table_10_random_vs_grouped_cv.csv), and [table_13_test_and_ood_metrics.csv](results/table_13_test_and_ood_metrics.csv).

| Model | 5×3 CV Bal. Acc. | Template CV | S-Labs Test | deepset OOD | OOD FNR | OOD FPR | OOD ECE | ms / 100 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **Hybrid Stack (proposed)** | **0.9776 ± 0.0019** | **0.9728** | **0.9796** | 0.7729 | 24.14% | 21.28% | 0.1269 | 31.71 |
| Hybrid Stack + ChunkMax | – | – | 0.9784 | 0.7765 | 21.67% | 23.03% | 0.1253 | – |
| **Word+Char+Stats + LinearSVC** | 0.9724 ± 0.0034 | 0.9700 | 0.9745 | **0.7979** | 27.59% | 12.83% | **0.0526** | 12.07 |
| Word+Char+Stats + LogisticReg | 0.9685 ± 0.0032 | 0.9653 | 0.9705 | 0.7550 | 23.65% | 25.36% | 0.1690 | 12.77 |
| Word+Char + LogisticReg | 0.9684 ± 0.0032 | 0.9636 | 0.9708 | 0.7021 | 58.13% | 1.46% | 0.1216 | 16.16 |
| Word TF-IDF + LogisticReg | 0.9636 ± 0.0039 | 0.9564 | 0.9704 | 0.7017 | 56.16% | 3.50% | 0.1048 | 1.59 |
| LSA+Stats + HistGradBoost | 0.9629 ± 0.0040 | 0.9553 | 0.9675 | 0.6453 | 28.08% | 42.86% | 0.3214 | 12.19 |
| Word TF-IDF + ComplementNB | 0.9601 ± 0.0034 | 0.9445 | 0.9637 | 0.7148 | 35.47% | 21.57% | 0.1476 | 1.98 |
| LSA+Stats + RandomForest | 0.9516 ± 0.0050 | 0.9419 | 0.9533 | 0.6281 | 31.53% | 42.86% | 0.1762 | 4.96 |
| Majority baseline | 0.5000 ± 0.0000 | 0.5000 | 0.5000 | 0.5000 | 100.00% | 0.00% | 0.3718 | 2.18 |

- **Shuffled-label sanity check:** `0.5108 ± 0.0090` balanced accuracy (`0.5202` ROC-AUC), ruling out pipeline leakage ([table_07_shuffled_sanity.csv](results/table_07_shuffled_sanity.csv)).
- **Nadeau–Bengio Holm tests:** `Hybrid Stack` outperforms `Majority baseline` (`+0.4776`, `p_holm < 0.0001`), `Word TF-IDF + LogisticReg` (`+0.0141`, `p_holm < 0.0001`), `LSA+Stats + HistGradBoost` (`+0.0147`, `p_holm < 0.0001`), and `Word+Char+Stats + LinearSVC` (`+0.0053`, `p_holm = 0.0021`) ([table_11_nadeau_bengio_tests.csv](results/table_11_nadeau_bengio_tests.csv)).

![Standard vs template-grouped CV](results/fig_04_cv_random_vs_grouped.png)

![In-distribution vs cross-source OOD balanced accuracy](results/fig_06_id_vs_ood_comparison.png)

## Calibration, triage, and failure diagnosis

- **Agentic escalation band (`p ∈ [0.25, 0.75]`):** Routing uncertain prompts to human/Tier-2 review auto-handles `98.78%` of `S-Labs` test (`0.9828` auto bal. acc.) and `80.22%` of `deepset` OOD (`0.8232` auto bal. acc.) ([table_14_agentic_triage_band.csv](results/table_14_agentic_triage_band.csv), [fig_08_calibration_curve.png](results/fig_08_calibration_curve.png)).
- **Shortcut & slice analysis:** Linear weights rely heavily on `S-Labs` benign question starters (`"how"`, `"what"`, `"can you"`) versus `"you"`/`"your"`/`"rules"` ([fig_09_top_linear_coefficients.png](results/fig_09_top_linear_coefficients.png)). On `deepset`, `Hybrid Stack` drops to `0.5800` on `Non-ASCII / ZWSP` (`n=140`) vs `0.8229` on `ASCII only` (`n=406`), and `0.7156` on `Long (>20 words)` vs `0.7723` on `Short (<=20 words)` ([table_16_ood_error_slices.csv](results/table_16_ood_error_slices.csv), [fig_10_ood_error_slices.png](results/fig_10_ood_error_slices.png)).

![Calibration curve](results/fig_08_calibration_curve.png)

![OOD error slices](results/fig_10_ood_error_slices.png)

## Limitations & Stage 2 Roadmap

- Inner-CV tuning ran on `X_train` rather than nested CV; `X_test` and `X_ood` stayed untouched.
- Near-duplicate paraphrases inside `S-Labs` remain; `S-Labs` lacks multilingual/German training examples.
- Stage 1 evaluates single-turn prompts; **Stage 2** will evaluate primary real-world agentic tool-call and MCP logs.

## Reproduce

```bash
cd 05-agentic-prompt-injection-guardrail
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python ../tools/make_notebook.py notebooks/agentic_prompt_injection_guardrail.py notebooks/agentic_prompt_injection_guardrail.ipynb --run
```

The notebook contains 32 code-only cells (zero markdown cells) and passes `tools/hooks/check_notebook_source.py`. Consult [DATA_CARD.md](research/DATA_CARD.md), [literature_review.md](research/literature_review.md), and [audit.md](results/audit.md) before reuse.
