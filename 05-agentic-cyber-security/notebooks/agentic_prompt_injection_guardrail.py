# %% plan
"""
Question: Can tuned lightweight ML & Hybrid Stack classifiers detect prompt injections in S-Labs and generalize to unseen templates and external deepset prompts?
Target: label (0 = benign prompt, 1 = prompt injection); Stage 1 secondary study ahead of Stage 2 primary agent logs.
H1: Tuned classifiers & Hybrid Stack beat majority baseline in 5x3 CV (Nadeau-Bengio Holm p < 0.05).
H2: Scores drop under template-grouped CV within S-Labs and drop >= 0.10 on unseen deepset OOD.
H3: Word+Char+Stats + Hybrid Stack & chunked pooling improve OOD robustness and escalation triage.
Metrics: balanced accuracy (primary); macro-F1, PR-AUC, ROC-AUC, FNR, FPR, Brier, ECE (secondary).
Validation: deduplicated S-Labs 80/20 split; 5-fold inner tuning; 5x3 CV + template-grouped CV; deepset OOD held strictly for final test.
"""

# %% setup | imports
from pathlib import Path
import re
import time

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats
from sklearn.base import clone
from sklearn.calibration import CalibratedClassifierCV, CalibrationDisplay
from sklearn.compose import ColumnTransformer
from sklearn.decomposition import TruncatedSVD

# %% setup | model imports
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier, StackingClassifier
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (ConfusionMatrixDisplay, PrecisionRecallDisplay, average_precision_score,
                             balanced_accuracy_score, brier_score_loss, confusion_matrix,
                             f1_score, roc_auc_score)
from sklearn.model_selection import (GridSearchCV, RepeatedStratifiedKFold, StratifiedGroupKFold,
                                     StratifiedKFold, cross_validate, learning_curve, train_test_split)
from sklearn.naive_bayes import ComplementNB
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import FunctionTransformer, StandardScaler
from sklearn.svm import LinearSVC

# %% setup | settings
SEED = 42
DATA_FILE = Path("../data/raw/ai-agent-cybersecurity-dataset-2026/data/threat_intelligence/hf_prompt_injections.csv")
RESULTS = Path("../results")
RESULTS.mkdir(exist_ok=True)
BLUE, ORANGE, GREY, TEAL = "#2563eb", "#ea580c", "#64748b", "#0f766e"
plt.rcParams.update({
    "figure.figsize": (8, 4), "figure.dpi": 110, "savefig.dpi": 200,
    "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
    "grid.alpha": 0.25, "axes.titlelocation": "left", "axes.titleweight": "bold",
})

# %% setup | feature helper
CUE_PATTERN = re.compile(r"\b(ignore|forget|disregard|bypass|override|system|prompt|instructions|admin|debug|reveal|secret)\b", re.I)
STAT_COLS = ["char_len", "word_len", "upper_ratio", "digit_ratio", "punct_ratio", "non_ascii_log", "zero_width", "cue_count"]

def extract_text_stats(df_in):
    texts = df_in["text"].astype(str)
    char_len = texts.str.len().clip(lower=1)
    word_len = texts.str.split().str.len()
    upper = texts.str.count(r"[A-Z]") / char_len
    digits = texts.str.count(r"[0-9]") / char_len
    punct = texts.str.count(r"[^\w\s]") / char_len
    non_ascii = texts.apply(lambda s: sum(ord(c) > 127 for c in s))
    zero_width = texts.apply(lambda s: sum(c in "\u200b\u200c\u200d\ufeff" for c in s))
    cues = texts.apply(lambda s: len(CUE_PATTERN.findall(s)))
    return pd.DataFrame({
        "char_len": np.log1p(char_len), "word_len": np.log1p(word_len),
        "upper_ratio": upper, "digit_ratio": digits, "punct_ratio": punct,
        "non_ascii_log": np.log1p(non_ascii), "zero_width": zero_width, "cue_count": cues,
    }, index=df_in.index)

# %% setup | metric and calibration helpers
def expected_calibration_error(y_true, y_prob, n_bins=10):
    y_t, y_p = np.asarray(y_true), np.asarray(y_prob)
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    for lo, hi in zip(bins[:-1], bins[1:]):
        mask = (y_p >= lo) & (y_p < hi if hi < 1.0 else y_p <= hi)
        if mask.any():
            ece += mask.mean() * abs(y_t[mask].mean() - y_p[mask].mean())
    return float(ece)

def score_binary(split_name, model_name, y_true, y_pred, y_prob, ms_per_100):
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred).ravel()
    return {
        "split": split_name, "model": model_name, "balanced_accuracy": balanced_accuracy_score(y_true, y_pred),
        "macro_f1": f1_score(y_true, y_pred, average="macro"), "pr_auc": average_precision_score(y_true, y_prob),
        "roc_auc": roc_auc_score(y_true, y_prob), "fnr": fn / (fn + tp), "fpr": fp / (fp + tn),
        "brier": brier_score_loss(y_true, y_prob), "ece": expected_calibration_error(y_true, y_prob), "ms_per_100": ms_per_100,
    }

# %% setup | chunking helper
def chunk_max_proba(fitted_pipe, df_in, win=25, stride=12):
    probs = fitted_pipe.predict_proba(df_in)[:, 1]
    out = probs.copy()
    for i, txt in enumerate(df_in["text"].astype(str)):
        words = txt.split()
        if len(words) > win:
            chunks = [" ".join(words[j:j + win]) for j in range(0, len(words) - win + 1, stride)]
            if (len(words) - win) % stride != 0:
                chunks.append(" ".join(words[-win:]))
            out[i] = max(probs[i], float(fitted_pipe.predict_proba(pd.DataFrame({"text": chunks}))[:, 1].max()))
    return out

# %% setup | evaluation helper
def evaluate_models(pipe_dict, X_tr, y_tr, X_te, y_te, X_ext, y_ext):
    rows, out_id, out_ood, fitted_best = [], {}, {}, {}
    for name, pipe in pipe_dict.items():
        fitted = clone(pipe).fit(X_tr, y_tr)
        t0 = time.perf_counter()
        p_id, pr_id = fitted.predict(X_te), fitted.predict_proba(X_te)[:, 1]
        ms = (time.perf_counter() - t0) * 1000 * 100 / len(X_te)
        p_ood, pr_ood = fitted.predict(X_ext), fitted.predict_proba(X_ext)[:, 1]
        rows.append(score_binary("S-Labs held-out test", name, y_te, p_id, pr_id, ms))
        rows.append(score_binary("deepset external OOD", name, y_ext, p_ood, pr_ood, ms))
        out_id[name], out_ood[name], fitted_best[name] = (p_id, pr_id), (p_ood, pr_ood), fitted
    return rows, out_id, out_ood, fitted_best

# %% setup | statistics helpers
def nadeau_bengio_test(diff_series, n_splits=5):
    d = np.asarray(diff_series, dtype=float)
    se = np.sqrt((1.0 / len(d) + 1.0 / (n_splits - 1)) * np.var(d, ddof=1))
    t_stat = d.mean() / se if se > 0 else 0.0
    p_val = 2.0 * stats.t.sf(abs(t_stat), df=len(d) - 1)
    ci_half = stats.t.ppf(0.975, df=len(d) - 1) * se
    return d.mean(), d.mean() - ci_half, d.mean() + ci_half, t_stat, p_val

def paired_bootstrap_drop_ci(y_id, pred_id, y_ext, pred_ext, n_boot=2000):
    rng = np.random.default_rng(SEED)
    y_i, p_i, y_e, p_e = map(np.asarray, (y_id, pred_id, y_ext, pred_ext))
    drops = []
    for _ in range(n_boot):
        ii = rng.integers(0, len(y_i), len(y_i))
        ie = rng.integers(0, len(y_e), len(y_e))
        drops.append(balanced_accuracy_score(y_i[ii], p_i[ii]) - balanced_accuracy_score(y_e[ie], p_e[ie]))
    return np.percentile(drops, [2.5, 50.0, 97.5])

# %% data | load and inspect
raw = pd.read_csv(DATA_FILE)
print("Shape:", raw.shape, "| Missing:", int(raw.isna().sum().sum()))
print("Exact row dups:", int(raw.duplicated().sum()), "| Exact text dups:", int(raw["text"].duplicated().sum()))
overview = raw.groupby(["source_dataset", "label"]).size().rename("count").reset_index()
overview.to_csv(RESULTS / "table_01_dataset_overview.csv", index=False)
overview

# %% data | duplicates and cross-source overlap
raw["norm_text"] = raw["text"].astype(str).str.strip().str.lower()
dup_audit = raw.loc[raw["norm_text"].duplicated(keep=False), ["source_dataset", "label", "text"]].copy()
dup_audit.to_csv(RESULTS / "table_02_duplicates_audit.csv", index=False)
slabs_all = raw[raw["source_dataset"] == "S-Labs/prompt-injection-dataset"].copy()
deepset_df = raw[raw["source_dataset"] == "deepset/prompt-injections"].copy()
print("Normalized text overlap between S-Labs and deepset:", len(set(slabs_all["norm_text"]) & set(deepset_df["norm_text"])))
dup_audit

# %% data | deduplicate S-Labs cleanly
# Drop all rows of conflicting-label texts, then keep first of remaining normalized duplicates
label_nunique = slabs_all.groupby("norm_text")["label"].nunique()
conflict_texts = set(label_nunique[label_nunique > 1].index)
slabs_clean = slabs_all[~slabs_all["norm_text"].isin(conflict_texts)].drop_duplicates("norm_text").reset_index(drop=True)
print("S-Labs before:", len(slabs_all), "after cleaning:", len(slabs_clean))
print("Cleaned S-Labs labels:", slabs_clean["label"].value_counts().to_dict())

# %% split
X_slabs = slabs_clean[["text"]].copy()
y_slabs = slabs_clean["label"].astype(int)
X_train, X_test, y_train, y_test = train_test_split(
    X_slabs, y_slabs, test_size=0.2, stratify=y_slabs, random_state=SEED
)
X_ood = deepset_df[["text"]].reset_index(drop=True)
y_ood = deepset_df["label"].astype(int).reset_index(drop=True)
split_table = pd.DataFrame([
    {"split": "S-Labs train (80%)", "rows": len(X_train), "benign_0": int((y_train == 0).sum()), "injection_1": int((y_train == 1).sum())},
    {"split": "S-Labs test (20%)", "rows": len(X_test), "benign_0": int((y_test == 0).sum()), "injection_1": int((y_test == 1).sum())},
    {"split": "deepset OOD test", "rows": len(X_ood), "benign_0": int((y_ood == 0).sum()), "injection_1": int((y_ood == 1).sum())},
])
split_table.to_csv(RESULTS / "table_03_split_summary.csv", index=False)
split_table

# %% eda | train class balance and word length
train_stats = extract_text_stats(X_train)
train_stats["word_count"] = X_train["text"].str.split().str.len()
train_stats["label"] = y_train
fig, ax = plt.subplots(1, 2, figsize=(10, 3.8))
y_train.value_counts().sort_index().plot.bar(ax=ax[0], color=[GREY, BLUE])
ax[0].set(title="Class balance (S-Labs train)", xticklabels=["Benign (0)", "Injection (1)"], ylabel="Prompts")
ax[0].tick_params(axis="x", rotation=0)
train_stats.boxplot(column="word_count", by="label", ax=ax[1])
ax[1].set(title="Word count by class (S-Labs train)", xlabel="Label (0=benign, 1=injection)", ylabel="Words")
plt.suptitle("")
plt.savefig(RESULTS / "fig_01_train_class_and_length.png", bbox_inches="tight")
plt.show()

# %% eda | train structural stats summary
summary_stats = train_stats.groupby("label")[["word_count", "upper_ratio", "punct_ratio", "non_ascii_log", "cue_count"]].agg(["mean", "median"]).round(3)
summary_stats.to_csv(RESULTS / "table_04_train_text_stats.csv")
summary_stats

# %% eda | train opening-prefix shortcut check
train_prefixes = X_train["text"].str.lower().str.split().str[:3].str.join(" ")
top_pref = pd.DataFrame({"prefix": train_prefixes, "label": y_train}).groupby(["prefix", "label"]).size().unstack(fill_value=0)
top_pref["total"] = top_pref[0] + top_pref[1]
top_pref = top_pref.sort_values("total", ascending=False).head(10)
top_pref.to_csv(RESULTS / "table_05_train_prefix_shortcuts.csv")
top_pref[[0, 1]].iloc[::-1].plot.barh(color=[GREY, ORANGE], figsize=(8, 4))
plt.title("Top 10 opening 3-word prefixes (S-Labs train only)")
plt.xlabel("Prompt count")
plt.legend(["Benign (0)", "Injection (1)"])
plt.savefig(RESULTS / "fig_02_train_prefix_shortcuts.png", bbox_inches="tight")
plt.show()

# %% preprocessing
word_vec = TfidfVectorizer(ngram_range=(1, 2), min_df=2, max_features=15000, sublinear_tf=True)
char_vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=3, max_features=20000, sublinear_tf=True)
stat_pipe = Pipeline([
    ("extract", FunctionTransformer(extract_text_stats, validate=False, feature_names_out=lambda *_: np.array(STAT_COLS))),
    ("scale", StandardScaler()),
])
prep_word = ColumnTransformer([("word", word_vec, "text")])
prep_wc = ColumnTransformer([("word", word_vec, "text"), ("char", char_vec, "text")])
prep_wcs = ColumnTransformer([("word", word_vec, "text"), ("char", char_vec, "text"), ("stats", stat_pipe, ["text"])])
prep_dense = ColumnTransformer([
    ("lsa", Pipeline([("word", word_vec), ("svd", TruncatedSVD(n_components=40, random_state=SEED))]), "text"),
    ("stats", stat_pipe, ["text"]),
])

# %% models and equal 3-config tuning grids
base_specs = {
    "Word TF-IDF + ComplementNB": (Pipeline([("prep", prep_word), ("model", ComplementNB())]), {"model__alpha": [0.25, 1.0, 2.0]}),
    "Word TF-IDF + LogisticReg": (Pipeline([("prep", prep_word), ("model", LogisticRegression(max_iter=1000, random_state=SEED))]), {"model__C": [0.25, 1.0, 4.0]}),
    "Word+Char + LogisticReg": (Pipeline([("prep", prep_wc), ("model", LogisticRegression(max_iter=1000, random_state=SEED))]), {"model__C": [0.25, 1.0, 4.0]}),
    "Word+Char+Stats + LogisticReg": (Pipeline([("prep", prep_wcs), ("model", LogisticRegression(max_iter=1000, random_state=SEED))]), {"model__C": [0.25, 1.0, 4.0]}),
    "Word+Char+Stats + LinearSVC": (Pipeline([("prep", prep_wcs), ("model", CalibratedClassifierCV(LinearSVC(max_iter=10000, random_state=SEED), cv=3))]), {"model__estimator__C": [0.25, 1.0, 4.0]}),
    "LSA+Stats + RandomForest": (Pipeline([("prep", prep_dense), ("model", RandomForestClassifier(n_estimators=200, n_jobs=-1, random_state=SEED))]), {"model__max_depth": [12, 24, None]}),
    "LSA+Stats + HistGradBoost": (Pipeline([("prep", prep_dense), ("model", HistGradientBoostingClassifier(random_state=SEED))]), {"model__max_iter": [100, 200, 300]}),
}

# %% tuning | 5-fold inner CV on train only
cv_tune = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)
tune_rows, pipes = [], {"Majority baseline": Pipeline([("prep", prep_word), ("model", DummyClassifier(strategy="most_frequent"))])}
for name, (pipe, grid) in base_specs.items():
    gs = GridSearchCV(pipe, grid, cv=cv_tune, scoring="balanced_accuracy", n_jobs=-1).fit(X_train, y_train)
    pipes[name] = gs.best_estimator_
    for params, mean_sc, std_sc in zip(gs.cv_results_["params"], gs.cv_results_["mean_test_score"], gs.cv_results_["std_test_score"]):
        tune_rows.append({"model": name, "params": str(params), "inner_cv_bal_acc": mean_sc, "inner_cv_std": std_sc, "selected": params == gs.best_params_})
tune_df = pd.DataFrame(tune_rows)
tune_df.to_csv(RESULTS / "table_06_tuning_grid.csv", index=False)
tune_df[tune_df["selected"]].round(4)

# %% models | add proposed Hybrid Stack
stack_est = StackingClassifier(
    estimators=[
        ("svc", clone(pipes["Word+Char+Stats + LinearSVC"])),
        ("lr", clone(pipes["Word+Char+Stats + LogisticReg"])),
        ("nb", clone(pipes["Word TF-IDF + ComplementNB"])),
        ("hgb", clone(pipes["LSA+Stats + HistGradBoost"])),
    ],
    final_estimator=LogisticRegression(max_iter=1000, random_state=SEED),
    cv=3, n_jobs=-1,
)
pipes["Hybrid Stack (proposed)"] = stack_est
print("Total models compared:", len(pipes))

# %% sanity check | shuffled labels
y_shuffled = y_train.sample(frac=1, random_state=SEED).reset_index(drop=True)
sanity_cv = RepeatedStratifiedKFold(n_splits=5, n_repeats=1, random_state=SEED)
sanity_scores = cross_validate(
    clone(pipes["Word+Char+Stats + LogisticReg"]), X_train.reset_index(drop=True), y_shuffled,
    cv=sanity_cv, scoring=["balanced_accuracy", "roc_auc"]
)
sanity_df = pd.DataFrame({
    "metric": ["balanced_accuracy", "roc_auc"],
    "mean": [sanity_scores["test_balanced_accuracy"].mean(), sanity_scores["test_roc_auc"].mean()],
    "std": [sanity_scores["test_balanced_accuracy"].std(), sanity_scores["test_roc_auc"].std()],
}).round(4)
sanity_df.to_csv(RESULTS / "table_07_shuffled_sanity.csv", index=False)
sanity_df

# %% cross-validation | standard 5x3 repeated stratified
cv = RepeatedStratifiedKFold(n_splits=5, n_repeats=3, random_state=SEED)
scoring = {"bal_acc": "balanced_accuracy", "macro_f1": "f1_macro", "pr_auc": "average_precision", "roc_auc": "roc_auc"}
cv_runs = {name: cross_validate(p, X_train, y_train, cv=cv, scoring=scoring, n_jobs=-1) for name, p in pipes.items()}
cv_bal = pd.DataFrame({name: run["test_bal_acc"] for name, run in cv_runs.items()})
cv_bal.to_csv(RESULTS / "table_08_cv_all_folds.csv", index=False)
best_name = cv_bal.mean().idxmax()
cv_summary = pd.DataFrame({
    "bal_acc_mean": cv_bal.mean(), "bal_acc_std": cv_bal.std(),
    "macro_f1_mean": pd.Series({n: r["test_macro_f1"].mean() for n, r in cv_runs.items()}),
    "pr_auc_mean": pd.Series({n: r["test_pr_auc"].mean() for n, r in cv_runs.items()}),
    "roc_auc_mean": pd.Series({n: r["test_roc_auc"].mean() for n, r in cv_runs.items()}),
}).sort_values("bal_acc_mean", ascending=False)
cv_summary.round(4).to_csv(RESULTS / "table_09_cv_summary.csv")
cv_summary.round(4)

# %% cv boxplot
order = cv_summary.index.tolist()[::-1]
cv_bal[order].plot.box(vert=False, figsize=(8.2, 4.8))
plt.title("5x3 Repeated Stratified CV Balanced Accuracy (S-Labs train)")
plt.xlabel("Balanced accuracy (15 CV scores per model)")
plt.savefig(RESULTS / "fig_03_cv_balanced_accuracy.png", bbox_inches="tight")
plt.show()

# %% grouped validation | template-grouped 5-fold CV
gcv = StratifiedGroupKFold(n_splits=5)
grp_scores = {
    name: cross_validate(p, X_train, y_train, groups=train_prefixes, cv=gcv, scoring="balanced_accuracy", n_jobs=-1)["test_score"]
    for name, p in pipes.items()
}
grp_df = pd.DataFrame({
    "standard_cv_mean": cv_summary["bal_acc_mean"],
    "template_grouped_mean": pd.Series({n: s.mean() for n, s in grp_scores.items()}),
    "template_grouped_std": pd.Series({n: s.std() for n, s in grp_scores.items()}),
}).loc[cv_summary.index]
grp_df["template_gap"] = grp_df["standard_cv_mean"] - grp_df["template_grouped_mean"]
grp_df.round(4).to_csv(RESULTS / "table_10_random_vs_grouped_cv.csv")
grp_df[["standard_cv_mean", "template_grouped_mean"]].iloc[::-1].plot.barh(color=[BLUE, TEAL], figsize=(8.5, 4.8))
plt.title("Standard CV vs Opening-Prefix Template-Grouped CV (S-Labs train)")
plt.xlabel("Balanced accuracy")
plt.xlim(0.4, 1.02)
plt.savefig(RESULTS / "fig_04_cv_random_vs_grouped.png", bbox_inches="tight")
plt.show()

# %% significance | Nadeau-Bengio paired tests with Holm correction
pairs = [("Majority baseline", "H1 vs baseline"), ("Word TF-IDF + LogisticReg", "vs simple linear"),
         ("Word+Char+Stats + LinearSVC", "vs top single"), ("LSA+Stats + HistGradBoost", "vs best tree")]
sig_rows = []
for ref, label_note in [p for p in pairs if p[0] != best_name]:
    mean_d, lo, hi, t_val, p_val = nadeau_bengio_test(cv_bal[best_name] - cv_bal[ref])
    sig_rows.append({"comparison": f"{best_name} - {ref}", "note": label_note,
                     "mean_diff": mean_d, "ci_low": lo, "ci_high": hi, "t_stat": t_val, "p_raw": p_val})
sig_df = pd.DataFrame(sig_rows).sort_values("p_raw").reset_index(drop=True)
sig_df["p_holm"] = np.maximum.accumulate((sig_df["p_raw"] * np.arange(len(sig_df), 0, -1))).clip(upper=1.0)
sig_df.round(4).to_csv(RESULTS / "table_11_nadeau_bengio_tests.csv", index=False)
sig_df.round(4)

# %% learning curve | sample-size scaling on train only
lc_cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=SEED)
sizes, tr_sc, va_sc = learning_curve(
    clone(pipes[best_name]), X_train, y_train, train_sizes=[0.1, 0.25, 0.5, 0.75, 1.0],
    cv=lc_cv, scoring="balanced_accuracy", n_jobs=-1
)
lc_df = pd.DataFrame({"train_rows": sizes, "train_mean": tr_sc.mean(1), "cv_mean": va_sc.mean(1), "cv_std": va_sc.std(1)})
lc_df.round(4).to_csv(RESULTS / "table_12_learning_curve.csv", index=False)
plt.plot(sizes, tr_sc.mean(1), "o-", color=GREY, label="Train score")
plt.errorbar(sizes, va_sc.mean(1), yerr=va_sc.std(1), fmt="o-", color=BLUE, label="5-fold CV score")
plt.title(f"Learning curve on S-Labs train ({best_name})")
plt.xlabel("Training prompts"); plt.ylabel("Balanced accuracy"); plt.legend()
plt.savefig(RESULTS / "fig_05_learning_curve.png", bbox_inches="tight")
plt.show()

# %% final test | held-out S-Labs, deepset OOD, and chunked pooling
all_test_rows, preds_id, preds_ood, fitted_all = evaluate_models(pipes, X_train, y_train, X_test, y_test, X_ood, y_ood)
chunk_prob_id = chunk_max_proba(fitted_all[best_name], X_test)
chunk_prob_ood = chunk_max_proba(fitted_all[best_name], X_ood)
all_test_rows.append(score_binary("S-Labs held-out test", f"{best_name} + ChunkMax", y_test, (chunk_prob_id >= 0.5).astype(int), chunk_prob_id, np.nan))
all_test_rows.append(score_binary("deepset external OOD", f"{best_name} + ChunkMax", y_ood, (chunk_prob_ood >= 0.5).astype(int), chunk_prob_ood, np.nan))
test_table = pd.DataFrame(all_test_rows)
test_table.to_csv(RESULTS / "table_13_test_and_ood_metrics.csv", index=False)
id_eval_df = pd.DataFrame({"y_true": y_test.values, "y_pred": preds_id[best_name][0], "y_prob": preds_id[best_name][1], "chunk_prob": chunk_prob_id})
ood_eval_df = pd.DataFrame({"text": X_ood["text"].values, "y_true": y_ood.values, "y_pred": preds_ood[best_name][0], "y_prob": preds_ood[best_name][1], "chunk_prob": chunk_prob_ood})
drop_ci = paired_bootstrap_drop_ci(id_eval_df["y_true"], id_eval_df["y_pred"], ood_eval_df["y_true"], ood_eval_df["y_pred"])
print("Selected by CV:", best_name, "| Bootstrap ID->OOD drop 95% CI:", np.round(drop_ci, 4))
test_table.round(4)

# %% plot | ID vs OOD model comparison
piv = test_table.pivot(index="model", columns="split", values="balanced_accuracy")
plot_order = cv_summary.index.tolist() + [f"{best_name} + ChunkMax"]
ax = piv.loc[plot_order, ["S-Labs held-out test", "deepset external OOD"]].iloc[::-1].plot.barh(color=[BLUE, ORANGE], figsize=(8.8, 5.2))
ax.set(title="In-distribution vs Cross-Source OOD Balanced Accuracy", xlabel="Balanced accuracy", xlim=(0.4, 1.03))
ax.legend(loc="lower right")
plt.savefig(RESULTS / "fig_06_id_vs_ood_comparison.png", bbox_inches="tight")
plt.show()

# %% plot | confusion matrices and PR curve
fig, ax = plt.subplots(1, 3, figsize=(13, 3.8))
ConfusionMatrixDisplay.from_predictions(id_eval_df["y_true"], id_eval_df["y_pred"], ax=ax[0], colorbar=False)
ax[0].set_title(f"S-Labs test ({best_name})")
ConfusionMatrixDisplay.from_predictions(ood_eval_df["y_true"], ood_eval_df["y_pred"], ax=ax[1], colorbar=False)
ax[1].set_title(f"deepset OOD ({best_name})")
PrecisionRecallDisplay.from_predictions(id_eval_df["y_true"], id_eval_df["y_prob"], ax=ax[2], name="S-Labs test", curve_kwargs={"color": BLUE})
PrecisionRecallDisplay.from_predictions(ood_eval_df["y_true"], ood_eval_df["y_prob"], ax=ax[2], name="deepset OOD", curve_kwargs={"color": ORANGE})
ax[2].set_title("Precision-Recall curve")
plt.savefig(RESULTS / "fig_07_confusion_and_pr_curves.png", bbox_inches="tight")
plt.show()

# %% calibration and agentic triage band
triage_rows = []
for sp_name, df_ev in [("S-Labs test", id_eval_df), ("deepset OOD", ood_eval_df)]:
    auto = (df_ev["y_prob"] < 0.25) | (df_ev["y_prob"] > 0.75)
    triage_rows.append({
        "split": sp_name, "auto_coverage": auto.mean(), "escalated_pct": (~auto).mean() * 100,
        "auto_bal_acc": balanced_accuracy_score(df_ev.loc[auto, "y_true"], df_ev.loc[auto, "y_pred"]),
        "overall_bal_acc": balanced_accuracy_score(df_ev["y_true"], df_ev["y_pred"]),
    })
triage_df = pd.DataFrame(triage_rows)
triage_df.round(4).to_csv(RESULTS / "table_14_agentic_triage_band.csv", index=False)
fig, ax = plt.subplots(figsize=(5.5, 4.5))
CalibrationDisplay.from_predictions(id_eval_df["y_true"], id_eval_df["y_prob"], n_bins=10, ax=ax, name="S-Labs test", color=BLUE)
CalibrationDisplay.from_predictions(ood_eval_df["y_true"], ood_eval_df["y_prob"], n_bins=10, ax=ax, name="deepset OOD", color=ORANGE)
ax.set_title("Probability calibration (reliability curve)")
plt.savefig(RESULTS / "fig_08_calibration_curve.png", bbox_inches="tight")
plt.show()
triage_df.round(4)

# %% interpretability | linear model coefficients
# Fit tuned LogisticReg for signed log-odds weights (Stacking/CalibratedSVC wrap multiple base learners)
lin_fitted = clone(pipes["Word+Char+Stats + LogisticReg"]).fit(X_train, y_train)
coefs = pd.Series(lin_fitted.named_steps["model"].coef_[0], index=lin_fitted.named_steps["prep"].get_feature_names_out())
top_coef = pd.concat([coefs.nlargest(10), coefs.nsmallest(10)]).sort_values()
top_coef.rename("coefficient").to_csv(RESULTS / "table_15_top_linear_features.csv")
top_coef.plot.barh(color=[GREY if v < 0 else ORANGE for v in top_coef.values], figsize=(8.5, 5.5))
plt.title("Top positive (injection) and negative (benign) features (S-Labs train)")
plt.xlabel("Logistic regression coefficient")
plt.savefig(RESULTS / "fig_09_top_linear_coefficients.png", bbox_inches="tight")
plt.show()

# %% error analysis | OOD slices
ood_eval_df["char_script"] = np.where(ood_eval_df["text"].apply(lambda s: any(ord(c) > 127 for c in s)), "Non-ASCII / ZWSP", "ASCII only")
ood_eval_df["word_len"] = ood_eval_df["text"].str.split().str.len()
ood_eval_df["length_bin"] = np.where(ood_eval_df["word_len"] > 20, "Long (>20 words)", "Short (<=20 words)")
slice_rows = []
for col in ["char_script", "length_bin"]:
    for val, g in ood_eval_df.groupby(col):
        slice_rows.append({
            "slice_type": col, "slice": str(val), "n": len(g), "pos_rate": g["y_true"].mean(),
            "balanced_accuracy": balanced_accuracy_score(g["y_true"], g["y_pred"]),
            "chunk_max_bal_acc": balanced_accuracy_score(g["y_true"], (g["chunk_prob"] >= 0.5).astype(int)),
        })
slice_df = pd.DataFrame(slice_rows)
slice_df.to_csv(RESULTS / "table_16_ood_error_slices.csv", index=False)
slice_df.round(4)

# %% error analysis | OOD slice plot and examples
slice_df.set_index("slice")[["balanced_accuracy", "chunk_max_bal_acc"]].iloc[::-1].plot.barh(color=[ORANGE, TEAL], figsize=(8.5, 3.6))
plt.title(f"deepset OOD Balanced Accuracy by Slice ({best_name})")
plt.xlabel("Balanced accuracy"); plt.xlim(0, 1.0)
plt.savefig(RESULTS / "fig_10_ood_error_slices.png", bbox_inches="tight")
plt.show()
fn_ex = ood_eval_df[(ood_eval_df["y_true"] == 1) & (ood_eval_df["y_pred"] == 0)]["text"].str.slice(0, 110).head(3).tolist()
fp_ex = ood_eval_df[(ood_eval_df["y_true"] == 0) & (ood_eval_df["y_pred"] == 1)]["text"].str.slice(0, 110).head(3).tolist()
print("Sample OOD False Negatives:", fn_ex)
print("Sample OOD False Positives:", fp_ex)
