<div align="center">

# Research Portfolio

**Interpretable machine learning · robust evaluation · responsible data science**

Research by [Abdur Rahman](https://github.com/abdurrahmanse)

</div>

---

## Profile

My research explores how machine-learning systems can be evaluated and interpreted responsibly across health, public-sector, and emerging technology applications. The projects below focus on meaningful validation, generalization beyond familiar data, and clear communication of uncertainty and limitations.

## Selected research

### 1. [Explainable machine learning for postpartum anxiety screening](01-postpartum-anxiety-xai-hybrid/)

Examines whether survey responses can predict a self-reported anxiety answer and whether SHAP and LIME provide consistent explanations. Performance is high on a conventional random split, but falls to **84.7%** on previously unseen answer patterns. This difference highlights the importance of duplicate-aware evaluation. The model is not a clinical diagnostic tool.

### 2. [Geographic variation in VA disability compensation](02-va-disability-county-severity/)

Studies how county-level shares of recipients with high disability ratings vary, and whether demographic composition predicts those shares in unseen areas. Predictive performance falls from **R² 0.41** with random folds to **0.34** when entire states are held out; performance is weaker still for held-out regions. The source and year of the underlying data remain unconfirmed, so findings are descriptive and provisional.

### 3. [Monthly crime-report forecasting for LAPD areas](03-lapd-area-crime-forecasting/)

Tests whether historical monthly incident reports can forecast future reported counts across LAPD areas. A transparent three-month average outperformed the machine-learning candidates, with a 2023 mean absolute error of **48.98 incidents per area-month**. A 2024 reporting-system transition limits comparisons over time; the forecasts are not intended for policing decisions.

### 4. [Neuro-symbolic blood-cell classification](04-neurosymbolic-blood-cell-classification/)

Explores whether a model that reasons through interpretable cell concepts can classify blood-cell images while making its decisions easier to inspect. The research plan and initial technical checks are in place; evaluation on real data and final results are still pending.

### 5. [Prompt-injection detection and cross-source generalization](05-agentic-prompt-injection-guardrail/)

Evaluates whether lightweight classifiers can identify prompt-injection attempts and generalize to a separate data source. The proposed Hybrid Stack reaches **97.96%** balanced accuracy on the in-source test set but **77.29%** on the external benchmark, demonstrating a substantial generalization gap. This is a research study, not a production security safeguard.

### 6. [Explainable childhood-pneumonia classification](06-childhood-pneumonia-xai/)

Investigates image-based pneumonia classification with patient-level evaluation and interpretable model outputs. Data preparation is complete; model training and final evaluation results have not yet been reported.

## Research themes

- **Reliable generalization:** evaluating models across new people, response patterns, locations, time periods, and data sources.
- **Interpretability:** examining whether explanations are stable, faithful, and useful—not merely visually persuasive.
- **Appropriate comparisons:** including simple baselines and reporting when more complex models do not improve performance.
- **Transparent uncertainty:** distinguishing exploratory findings from robust evidence and documenting known limitations.

## Responsible interpretation

These studies are intended for research and education. Their results should not be used on their own for clinical diagnosis, disability decisions, policing, or production security decisions. Please consult each project's data documentation and limitations before interpreting or reusing its findings.

## Contact

Visit [my GitHub profile](https://github.com/abdurrahmanse) to learn more about these projects.
