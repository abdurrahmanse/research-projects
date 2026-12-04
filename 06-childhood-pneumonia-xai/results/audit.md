# Project 06 Audit

**Scope:** Data quality, leakage, study methods, model comparison, explainability, and reproducibility.

**Verdict:** Revise before making architecture-superiority or clinical-plausibility claims.

## Findings

### High priority

- [ ] **Test-set results are used for model selection.** The notebook ranks models by test balanced accuracy and uses the test-ranked models for plots and explanations (`notebooks/childhood_pneumonia_xai.py:282–296, 316–337`). This makes the selected winner's test performance optimistically biased. Select architectures and checkpoints using validation data only, lock decisions, then evaluate the test set once. If test results have already influenced choices, label them exploratory and do not present them as an independent final estimate.
- [ ] **Patient and duplicate separation is not verified across all splits.** Exact duplicates are reported in the data card (`research/DATA_CARD.md:20`), but the notebook does not deduplicate or report duplicates within test, nor does it report patient-group overlap between the official train and test sets (`notebooks/childhood_pneumonia_xai.py:61–63, 84–97`). Audit exact duplicates and group IDs across every split, document the policy, and resolve or qualify any overlap. The available artifacts do not establish whether patient overlap actually occurs; near-duplicates also have not been assessed.
- [ ] **The validation and inference plan is insufficient for superiority claims.** The study uses one grouped holdout, not repeated grouped cross-validation, and has no pre-specified directional hypotheses, meaningful effect-size margin, paired comparison procedure, or multiplicity correction (`research/research_plan.md:7–24`; `notebooks/childhood_pneumonia_xai.py:265–296`). Pre-specify these on development data, use repeated patient-grouped CV, and report paired differences with uncertainty. Keep the final test set locked for a single final evaluation.
- [ ] **XAI outputs do not establish clinical plausibility.** Example heatmaps and a masking analysis on the first 25 positive test examples do not validate localization to lung regions or explanation stability (`notebooks/childhood_pneumonia_xai.py:365–414`). Reframe these as exploratory visualizations unless independently validated against lung masks or blinded expert review; add uncertainty and stability analysis, and avoid using test explanations to refine methods.

### Medium priority

- [ ] **The planned and implemented training budgets differ.** The plan specifies 8 epochs, while the notebook sets 5 (`research/research_plan.md:10`; `notebooks/childhood_pneumonia_xai.py:27–31`). Reconcile the protocol with the actual run and preserve the executed configuration. The notebook's positional parameter-freezing rule also leaves the final 20 parameter tensors trainable, which may not represent comparable fine-tuning across architectures (`notebooks/childhood_pneumonia_xai.py:200–207`). Document trainable parameter counts, compute, and tuning budgets; qualify pretrained-versus-scratch comparisons.
- [ ] **The realized holdout differs from the pre-specified proportion.** The plan says 85/15, but one fold of six yields about 83.3/16.7 (868 validation images among 5,206 cleaned training images; `research/research_plan.md:20`; `notebooks/childhood_pneumonia_xai.py:94–97`; `results/table_01_split_summary.csv`). Use the planned proportion or document the deviation and rationale while retaining group separation.
- [ ] **Run evidence is incomplete.** The notebook has no saved execution outputs, and the results directory contains no training history or model-comparison table; the repository overview marks training and final test results as pending (`README.md`; `results/`). Preserve the run configuration, environment, training history, and comparison outputs before reporting model performance. The metrics and conclusions cannot be independently checked from current saved artifacts.

### Low priority

- [ ] **Notebook format conflicts with repository rules.** The notebook includes Markdown cells, although the constitution requires code-only notebooks with the pre-specified plan in the first code cell (`notebooks/childhood_pneumonia_xai.ipynb`; `docs/CONSTITUTION.md:34–35`). Convert it to the repository's `# %%` source format and rebuild the notebook using the project tooling.
- [ ] **Generalization scope must remain narrow.** The data card describes ages 1–5 from one source cohort and no per-image age metadata (`research/DATA_CARD.md:13,18`). Do not claim age-specific performance for ages 1–3 or generalization to other sites without corresponding data.

## Audit limitations

The secondary dataset is not present in the project's `data/` directory, so image-level quality, actual duplicate and near-duplicate counts, class assignments, and train/test patient overlap could not be independently verified. No trained-model comparison outputs are saved, so model metrics, uncertainty, and explanations could not be audited. Resolve these evidence gaps before drawing performance conclusions.
