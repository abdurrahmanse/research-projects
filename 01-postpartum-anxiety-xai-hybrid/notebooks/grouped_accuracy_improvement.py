# %% plan
"""
Question: Can group-aware threshold selection improve accuracy on unseen answer patterns?
Hypothesis: An inner-fold threshold may improve outer-fold accuracy over the default 0.5.
Primary metric: accuracy; balanced accuracy, F1, sensitivity, and specificity are secondary.
Validation: repeated 5-fold StratifiedGroupKFold; inner grouped CV tunes RF settings and threshold.
Groups are identical feature-answer patterns; preprocessing is fitted inside each training fold.
The previously reused random test split is not used in this evaluation.
"""

# %% imports
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, balanced_accuracy_score, confusion_matrix, f1_score
from sklearn.model_selection import GridSearchCV, StratifiedGroupKFold, cross_val_predict
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

# %% settings
DATA_FILE = "../data/raw/postpartum_depression.csv"
RESULTS = Path("../results")
TARGET = "Feeling anxious"
SEED = 42
OUTER_SPLITS = 5
REPEATS = 3
INNER_SPLITS = 3
RESULTS.mkdir(exist_ok=True)

# %% inspect data
raw = pd.read_csv(DATA_FILE)
print("Rows and columns:", raw.shape)
print("Columns:", raw.columns.tolist())
print("Target counts, including missing:\n", raw[TARGET].value_counts(dropna=False))
print("Missing target rows:", raw[TARGET].isna().sum())
print("Repeated complete rows:", raw.duplicated().sum())

# %% prepare features and groups
data = raw.loc[raw[TARGET].notna()].copy()
y = data[TARGET].map({"No": 0, "Yes": 1}).to_numpy()
X = data.drop(columns=["Timestamp", TARGET]).fillna("No answer")
groups = pd.MultiIndex.from_frame(X.astype(str)).factorize()[0]
print("Unique feature patterns:", np.unique(groups).size)

# %% inspect grouped labels
group_labels = pd.DataFrame({"group": groups, "target": y}).groupby("group")["target"].nunique()
print("Patterns with conflicting target labels:", (group_labels > 1).sum())
print("Duplicate rows excluded from cross-fold overlap:", len(X) - group_labels.size)

# %% scoring helper
def score_predictions(y_true, y_pred):
    tn, fp, fn, tp = confusion_matrix(y_true, y_pred, labels=[0, 1]).ravel()
    return {
        "accuracy": accuracy_score(y_true, y_pred),
        "balanced_accuracy": balanced_accuracy_score(y_true, y_pred),
        "f1": f1_score(y_true, y_pred, zero_division=0),
        "sensitivity": tp / (tp + fn),
        "specificity": tn / (tn + fp),
    }

# %% define model and search settings
classifiers = {
    "Majority baseline": DummyClassifier(strategy="most_frequent"),
    "Logistic regression": LogisticRegression(max_iter=2000),
    "HistGradientBoosting": HistGradientBoostingClassifier(
        max_iter=200, l2_regularization=1, early_stopping=False, random_state=SEED
    ),
    "Random forest (default)": RandomForestClassifier(n_estimators=300, random_state=SEED),
}
search_grid = {
    "model__min_samples_leaf": [1, 2, 4],
    "model__max_features": ["sqrt", 0.5],
}

# %% nested repeated grouped evaluation
records = []
for repeat in range(REPEATS):
    outer = StratifiedGroupKFold(OUTER_SPLITS, shuffle=True, random_state=SEED + repeat)
    for fold, (train_idx, test_idx) in enumerate(outer.split(X, y, groups), start=1):
        X_train, X_test = X.iloc[train_idx], X.iloc[test_idx]
        y_train, y_test = y[train_idx], y[test_idx]
        train_groups = groups[train_idx]
        inner = StratifiedGroupKFold(INNER_SPLITS, shuffle=True, random_state=SEED + 100 * repeat + fold)
        fitted = {}
        for name, classifier in classifiers.items():
            fitted[name] = Pipeline([
                ("encode", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
                ("model", classifier),
            ])
            fitted[name].fit(X_train, y_train)
        tuned = GridSearchCV(
            Pipeline([
                ("encode", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
                ("model", RandomForestClassifier(n_estimators=300, random_state=SEED)),
            ]),
            search_grid, scoring="accuracy", cv=inner, n_jobs=1, refit=True,
        )
        tuned.fit(X_train, y_train, groups=train_groups)
        fitted["Random forest (tuned)"] = tuned.best_estimator_
        print(f"Repeat {repeat + 1}, fold {fold}: {tuned.best_params_}")
        for name, model in fitted.items():
            prediction = model.predict(X_test)
            records.append({
                "repeat": repeat + 1, "fold": fold, "model": name,
                **score_predictions(y_test, prediction),
                "n_train": len(train_idx), "n_test": len(test_idx),
                "best_params": str(tuned.best_params_) if name == "Random forest (tuned)" else "",
                "threshold": 0.5,
            })
        inner_probabilities = cross_val_predict(
            Pipeline([
                ("encode", OneHotEncoder(handle_unknown="ignore", sparse_output=False)),
                ("model", RandomForestClassifier(n_estimators=300, random_state=SEED)),
            ]),
            X_train, y_train, groups=train_groups, cv=inner, method="predict_proba",
        )[:, 1]
        thresholds = np.arange(0.30, 0.71, 0.01)
        inner_accuracies = [accuracy_score(y_train, inner_probabilities >= t) for t in thresholds]
        best_accuracy = max(inner_accuracies)
        threshold = min(
            (t for t, score in zip(thresholds, inner_accuracies) if score == best_accuracy),
            key=lambda t: abs(t - 0.5),
        )
        test_probabilities = fitted["Random forest (default)"].predict_proba(X_test)[:, 1]
        threshold_prediction = (test_probabilities >= threshold).astype(int)
        records.append({
            "repeat": repeat + 1, "fold": fold, "model": "Random forest (threshold-tuned)",
            **score_predictions(y_test, threshold_prediction),
            "n_train": len(train_idx), "n_test": len(test_idx),
            "best_params": "", "threshold": threshold,
        })

# %% save fold-level results
fold_results = pd.DataFrame(records)
fold_results.to_csv(RESULTS / "grouped_accuracy_improvement_folds.csv", index=False)
fold_results.groupby("model")["accuracy"].agg(["mean", "std"]).sort_values("mean", ascending=False)

# %% calculate corrected confidence intervals
def corrected_interval(values, ratios):
    values = np.asarray(values)
    correction = 1 / len(values) + np.mean(ratios)
    standard_error = np.sqrt(correction * values.var(ddof=1))
    margin = stats.t.ppf(0.975, len(values) - 1) * standard_error
    return values.mean(), values.std(ddof=1), values.mean() - margin, values.mean() + margin

# %% summarize repeated grouped CV
fold_sizes = fold_results[fold_results["model"] == "Majority baseline"]
ratios = fold_sizes["n_test"].to_numpy() / fold_sizes["n_train"].to_numpy()
summary = []
for name, frame in fold_results.groupby("model", sort=False):
    row = {"model": name}
    for metric in ["accuracy", "balanced_accuracy", "f1", "sensitivity", "specificity"]:
        mean, spread, low, high = corrected_interval(frame[metric], ratios)
        row.update({
            f"{metric}_mean_%": mean * 100,
            f"{metric}_std_%": spread * 100,
            f"{metric}_ci95_low_%": max(0, low * 100),
            f"{metric}_ci95_high_%": min(100, high * 100),
        })
    summary.append(row)
summary = pd.DataFrame(summary).sort_values("accuracy_mean_%", ascending=False)
summary.to_csv(RESULTS / "grouped_accuracy_improvement_summary.csv", index=False)

# %% compare tuned and default random forests
paired = fold_results.pivot(index=["repeat", "fold"], columns="model", values="accuracy")
comparisons = []
for candidate in ["Random forest (tuned)", "Random forest (threshold-tuned)"]:
    difference = paired[candidate] - paired["Random forest (default)"]
    mean, spread, low, high = corrected_interval(difference, ratios)
    standard_error = np.sqrt((1 / len(difference) + ratios.mean()) * difference.var(ddof=1))
    t_statistic = mean / standard_error
    p_value = 2 * stats.t.sf(abs(t_statistic), df=len(difference) - 1)
    comparisons.append({
        "comparison": f"{candidate} minus default random forest",
        "accuracy_difference_mean_pp": mean * 100,
        "accuracy_difference_ci95_low_pp": low * 100,
        "accuracy_difference_ci95_high_pp": high * 100,
        "corrected_p_value": p_value,
    })

# %% save and display paired comparison
comparison = pd.DataFrame(comparisons)
comparison.to_csv(RESULTS / "grouped_accuracy_improvement_comparison.csv", index=False)
print(summary.round(2).to_string(index=False))
print(comparison.round(4).to_string(index=False))
