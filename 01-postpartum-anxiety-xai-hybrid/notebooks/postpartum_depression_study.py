# %% plan
"""
Question: can questionnaire answers screen for probable postpartum depressive symptoms, with explanations and honest validation?
Label rule (fixed before modelling): probable depressive symptoms = at least 4 of 6 symptom items present.
Symptom items: sad or tearful, sleeping, concentration, appetite, guilt, bonding. Present = any answer except No / Not at all / No answer.
Features: age, irritability, anxiety, suicide-attempt item. The six symptom items are removed so the label is not copied.
H1: every model beats the majority-class baseline.
H2: the Hybrid Stack is not significantly better than the best single model.
H3: accuracy on unseen answer patterns (grouped CV) is not higher than on random folds.
Primary metric: accuracy (the rule gives balanced classes); balanced accuracy, F1, ROC-AUC and Brier are also reported.
Validation: stratified 80/20 split, 10-fold CV on training, grouped 5-fold CV by full answer pattern, test set used once.
"""

# %% import standard libraries
import time
from itertools import combinations
from pathlib import Path

# %% import data and plotting libraries
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

# %% import tuning and explanation libraries
import optuna
import shap
from lime.lime_tabular import LimeTabularExplainer

# %% import scikit-learn tools
from sklearn import metrics
from sklearn.calibration import calibration_curve
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier, StackingClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold, cross_val_predict, cross_val_score, train_test_split
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, OrdinalEncoder

# %% import boosting libraries
from catboost import CatBoostClassifier
from lightgbm import LGBMClassifier
from xgboost import XGBClassifier

# %% setting paths
DATA_FILE = "../data/raw/postpartum_depression.csv"
RESULTS = Path("../results")
RESULTS.mkdir(exist_ok=True)

# %% setting seed and sizes
SEED = 42
N_EXPLAIN = 100
HYBRID = "Hybrid Stack (proposed)"

# %% setting label rule
TARGET = "Probable depressive symptoms"
MIN_SYMPTOMS = 4
SYMPTOMS = ["Feeling sad or Tearful", "Trouble sleeping at night", "Problems concentrating or making decision",
            "Overeating or loss of appetite", "Feeling of guilt", "Problems of bonding with baby"]

# %% setting plot style
BLUE, ORANGE, GREY = "#2a78d6", "#eb6834", "#9aa0a6"
plt.rcParams.update({"figure.figsize": (7, 4), "figure.dpi": 110, "axes.spines.top": False,
                     "axes.spines.right": False, "savefig.bbox": "tight"})
optuna.logging.set_verbosity(optuna.logging.WARNING)

# %% load the raw file
raw = pd.read_csv(DATA_FILE)
print("Rows and columns:", raw.shape)
raw.head()

# %% list the possible answers
for column in raw.columns[1:]:
    print(f"{column:45s} -> {sorted(raw[column].dropna().unique())}")

# %% count missing answers
missing = raw.isna().sum()
print(missing[missing > 0])
print("Total missing cells:", missing.sum())

# %% count repeated answer patterns
answers = raw.drop(columns="Timestamp")
print("All responses           :", len(answers))
print("Unique answer patterns  :", len(answers.drop_duplicates()))
print("Repeated responses      :", answers.duplicated().sum())

# %% fill missing answers
data = answers.fillna("No answer")

# %% mark which symptoms are present
present = ~data[SYMPTOMS].isin(["No", "Not at all", "No answer"])
print("Symptoms present per person:", present.sum(axis=1).value_counts().sort_index().to_dict())

# %% build the label
data[TARGET] = np.where(present.sum(axis=1) >= MIN_SYMPTOMS, "Yes", "No")
print(data[TARGET].value_counts())

# %% choose the features
FEATURES = [c for c in data.columns if c not in SYMPTOMS + [TARGET]]
print("Features:", FEATURES)

# %% figure class balance
counts = data[TARGET].value_counts()
plt.bar(["No probable symptoms", "Probable symptoms"], [counts["No"], counts["Yes"]], color=[GREY, BLUE])
for i, v in enumerate([counts["No"], counts["Yes"]]):
    plt.text(i, v + 10, f"{v} ({v / len(data):.0%})", ha="center")
plt.ylabel("Responses")
plt.title("Class balance of the label")
plt.savefig(RESULTS / "fig01_class_balance.png")
plt.show()

# %% figure rate by anxiety answer
rate = (data[TARGET] == "Yes").groupby(data["Feeling anxious"]).mean() * 100
plt.bar(rate.index, rate.values, color=BLUE)
plt.ylabel("Probable depressive symptoms (%)")
plt.xlabel("Answer to 'Feeling anxious'")
plt.title("Probable depressive symptoms by answer to the anxiety question")
plt.savefig(RESULTS / "fig02_symptoms_by_anxiety.png")
plt.show()

# %% association function
def cramers_v(a, b):
    table = pd.crosstab(a, b)
    chi2 = stats.chi2_contingency(table)[0]
    return np.sqrt(chi2 / (table.values.sum() * (min(table.shape) - 1)))

# %% figure association
association = pd.Series({f: cramers_v(data[f], data[TARGET]) for f in FEATURES}).sort_values()
plt.barh(association.index, association.values, color=BLUE)
plt.xlabel(f"Cramér's V with '{TARGET}'")
plt.title("Association of each feature with the label")
plt.savefig(RESULTS / "fig03_cramers_v.png")
plt.show()

# %% encode answers as numbers
encoder = OrdinalEncoder()
X = pd.DataFrame(encoder.fit_transform(data[FEATURES]).astype(int), columns=FEATURES)
y = (data[TARGET] == "Yes").astype(int).to_numpy()
ANSWERS = {f: list(c) for f, c in zip(FEATURES, encoder.categories_)}
X.head()

# %% full answer pattern of each person
pattern_id = data.drop(columns=TARGET).astype(str).agg("-".join, axis=1)
print("Answer patterns of the 4 features:", X.drop_duplicates().shape[0])
print("Full answer patterns             :", pattern_id.nunique())

# %% split
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.20, stratify=y, random_state=SEED)
print("Train:", X_train.shape, " Test:", X_test.shape)
print("Positive share  train: %.3f  test: %.3f" % (y_train.mean(), y_test.mean()))

# %% pipeline helper
def with_onehot(model):
    return make_pipeline(OneHotEncoder(handle_unknown="ignore", sparse_output=False), model)

# %% majority baseline
baseline = DummyClassifier(strategy="most_frequent")

# %% empty model dictionary
models = {}

# %% model logistic regression
models["Logistic Regression"] = with_onehot(LogisticRegression(max_iter=2000))

# %% model random forest
models["Random Forest"] = with_onehot(RandomForestClassifier(n_estimators=300, random_state=SEED))

# %% xgboost search function
def xgb_objective(trial):
    model = with_onehot(XGBClassifier(
        n_estimators=trial.suggest_int("n_estimators", 100, 500),
        max_depth=trial.suggest_int("max_depth", 3, 10),
        learning_rate=trial.suggest_float("learning_rate", 0.02, 0.3, log=True),
        subsample=trial.suggest_float("subsample", 0.6, 1.0),
        colsample_bytree=trial.suggest_float("colsample_bytree", 0.6, 1.0),
        random_state=SEED))
    return cross_val_score(model, X_train, y_train, cv=3, scoring="accuracy").mean()

# %% xgboost search run
xgb_study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=SEED))
xgb_study.optimize(xgb_objective, n_trials=25)
print("Best CV accuracy:", round(xgb_study.best_value, 4))
print("Best settings   :", xgb_study.best_params)

# %% model xgboost
models["XGBoost"] = with_onehot(XGBClassifier(**xgb_study.best_params, random_state=SEED))

# %% lightgbm search function
def lgbm_objective(trial):
    model = with_onehot(LGBMClassifier(
        n_estimators=trial.suggest_int("n_estimators", 100, 500),
        num_leaves=trial.suggest_int("num_leaves", 8, 64),
        learning_rate=trial.suggest_float("learning_rate", 0.02, 0.3, log=True),
        min_child_samples=trial.suggest_int("min_child_samples", 1, 20),
        colsample_bytree=trial.suggest_float("colsample_bytree", 0.6, 1.0),
        random_state=SEED, verbose=-1))
    return cross_val_score(model, X_train, y_train, cv=3, scoring="accuracy").mean()

# %% lightgbm search run
lgbm_study = optuna.create_study(direction="maximize", sampler=optuna.samplers.TPESampler(seed=SEED))
lgbm_study.optimize(lgbm_objective, n_trials=25)
print("Best CV accuracy:", round(lgbm_study.best_value, 4))
print("Best settings   :", lgbm_study.best_params)

# %% model lightgbm
models["LightGBM"] = with_onehot(LGBMClassifier(**lgbm_study.best_params, random_state=SEED, verbose=-1))

# %% model catboost
models["CatBoost"] = with_onehot(CatBoostClassifier(iterations=400, depth=6, learning_rate=0.1,
                                                    random_seed=SEED, verbose=0, allow_writing_files=False))

# %% model mlp neural network
models["MLP Neural Net"] = with_onehot(MLPClassifier(hidden_layer_sizes=(64, 32), max_iter=1000, random_state=SEED))

# %% hybrid base models
base_models = [("catboost", models["CatBoost"]), ("xgboost", models["XGBoost"]),
               ("forest", models["Random Forest"]), ("mlp", models["MLP Neural Net"])]

# %% model hybrid stack
models[HYBRID] = StackingClassifier(estimators=base_models, final_estimator=LogisticRegression(max_iter=2000),
                                    stack_method="predict_proba", cv=5)

# %% list the competitors
for number, name in enumerate(models, start=1):
    print(number, name)

# %% figure optuna progress
for study, label, colour in [(xgb_study, "XGBoost", BLUE), (lgbm_study, "LightGBM", ORANGE)]:
    best_so_far = np.maximum.accumulate([t.value for t in study.trials])
    plt.plot(range(1, len(best_so_far) + 1), best_so_far * 100, label=label, color=colour)
plt.xlabel("Optuna trial")
plt.ylabel("Best 3-fold CV accuracy so far (%)")
plt.title("Hyper-parameter search progress")
plt.legend()
plt.savefig(RESULTS / "fig04_optuna_progress.png")
plt.show()

# %% cross-validation folds
folds = StratifiedKFold(n_splits=10, shuffle=True, random_state=SEED)

# %% cross-validation of every model
cv_scores = {}
for name, model in models.items():
    start = time.time()
    cv_scores[name] = cross_val_score(model, X_train, y_train, cv=folds, scoring="accuracy")
    print(f"{name:26s} {cv_scores[name].mean() * 100:.2f}%  ({time.time() - start:.0f}s)")
cv_scores = pd.DataFrame(cv_scores)

# %% cross-validation of the baseline
baseline_cv = cross_val_score(baseline, X_train, y_train, cv=folds, scoring="accuracy")
print(f"Majority baseline          {baseline_cv.mean() * 100:.2f}%")

# %% cross-validation table
cv_table = pd.DataFrame({"cv_accuracy_mean_%": cv_scores.mean() * 100,
                         "cv_accuracy_std_%": cv_scores.std() * 100}).round(2)
cv_table = cv_table.sort_values("cv_accuracy_mean_%", ascending=False)
cv_table.to_csv(RESULTS / "cv_results.csv")
cv_table

# %% figure cross-validation
plt.barh(cv_table.index[::-1], cv_table["cv_accuracy_mean_%"][::-1], xerr=cv_table["cv_accuracy_std_%"][::-1], color=BLUE)
plt.axvline(baseline_cv.mean() * 100, color=ORANGE, linestyle="--", label="Majority baseline")
plt.xlim(40, 100)
plt.xlabel("Mean accuracy over 10 folds (%), bar = standard deviation")
plt.title("10-fold cross-validation")
plt.legend(loc="upper left", bbox_to_anchor=(1.0, 1.0))
plt.savefig(RESULTS / "fig05_cv_accuracy.png")
plt.show()

# %% train every model
for name, model in models.items():
    model.fit(X_train, y_train)
print("All models trained.")

# %% train the baseline
baseline.fit(X_train, y_train)

# %% pick the hybrid model
hybrid = models[HYBRID]

# %% score function
def score(y_part, probability):
    predicted = (probability >= 0.5).astype(int)
    return {
        "accuracy": metrics.accuracy_score(y_part, predicted) * 100,
        "balanced_accuracy": metrics.balanced_accuracy_score(y_part, predicted) * 100,
        "precision": metrics.precision_score(y_part, predicted, zero_division=0) * 100,
        "recall": metrics.recall_score(y_part, predicted) * 100,
        "specificity": metrics.recall_score(y_part, predicted, pos_label=0) * 100,
        "f1": metrics.f1_score(y_part, predicted) * 100,
        "mcc": metrics.matthews_corrcoef(y_part, predicted),
        "roc_auc": metrics.roc_auc_score(y_part, probability),
        "brier": metrics.brier_score_loss(y_part, probability),
    }

# %% final test evaluation
test_prob = {name: model.predict_proba(X_test)[:, 1] for name, model in models.items()}
test_pred = {name: (p >= 0.5).astype(int) for name, p in test_prob.items()}
baseline_prob = baseline.predict_proba(X_test)[:, 1]
y_true, test_index, age_test = y_test, X_test.index, X_test["Age"]
explain_people = X_test.iloc[:N_EXPLAIN]
importance_by_model = pd.DataFrame({
    name: permutation_importance(model, X_test, y_test, n_repeats=5, random_state=SEED, scoring="accuracy").importances_mean
    for name, model in models.items()}, index=FEATURES) * 100
print("Test set evaluated once:", len(y_true), "people")

# %% test results table
test_table = pd.DataFrame({name: score(y_true, p) for name, p in test_prob.items()}).T
test_table = test_table.sort_values("accuracy", ascending=False)
test_table.round(3).to_csv(RESULTS / "test_results.csv")
test_table.round(3)

# %% majority baseline results
baseline_test = score(y_true, baseline_prob)
baseline_table = pd.DataFrame({"cv_accuracy_%": [baseline_cv.mean() * 100], "test_accuracy_%": [baseline_test["accuracy"]],
                               "test_balanced_accuracy_%": [baseline_test["balanced_accuracy"]]}, index=["Majority baseline"])
baseline_table.round(2).to_csv(RESULTS / "majority_baseline.csv")
baseline_table.round(2)

# %% figure test accuracy
ordered = test_table["accuracy"].sort_values()
plt.barh(ordered.index, ordered.values, color=[ORANGE if m == HYBRID else BLUE for m in ordered.index])
for i, v in enumerate(ordered.values):
    plt.text(v + 0.3, i, f"{v:.2f}%", va="center")
plt.axvline(baseline_test["accuracy"], color=GREY, linestyle="--", label="Majority baseline")
plt.xlim(40, 80)
plt.xlabel("Test accuracy (%)")
plt.title("Model comparison on the held-out test set")
plt.legend(loc="upper left", bbox_to_anchor=(1.0, 1.0))
plt.savefig(RESULTS / "fig06_test_accuracy.png")
plt.show()

# %% overfitting table
gap_table = pd.DataFrame({
    "train_accuracy": {n: metrics.accuracy_score(y_train, m.predict(X_train)) * 100 for n, m in models.items()},
    "test_accuracy": test_table["accuracy"]})
gap_table["gap"] = gap_table["train_accuracy"] - gap_table["test_accuracy"]
gap_table.round(2).to_csv(RESULTS / "train_vs_test.csv")
gap_table.round(2)

# %% figure train vs test
gap_table[["train_accuracy", "test_accuracy"]].plot.barh(color=[GREY, BLUE], figsize=(7, 4))
plt.xlim(40, 102)
plt.xlabel("Accuracy (%)")
plt.title("Train vs test accuracy")
plt.savefig(RESULTS / "fig07_train_vs_test.png")
plt.show()

# %% figure roc curves
for name, p in test_prob.items():
    fpr, tpr, _ = metrics.roc_curve(y_true, p)
    plt.plot(fpr, tpr, linewidth=2.5 if name == HYBRID else 1.2, label=f"{name} (AUC {test_table.loc[name, 'roc_auc']:.3f})")
plt.plot([0, 1], [0, 1], color=GREY, linestyle="--")
plt.xlabel("False positive rate")
plt.ylabel("True positive rate")
plt.title("ROC curves on the test set")
plt.legend(fontsize=8)
plt.savefig(RESULTS / "fig08_roc_curves.png")
plt.show()

# %% figure confusion matrix
metrics.ConfusionMatrixDisplay.from_predictions(y_true, test_pred[HYBRID], display_labels=["No probable symptoms", "Probable symptoms"],
                                                cmap="Blues", colorbar=False)
plt.title("Confusion matrix: " + HYBRID)
plt.savefig(RESULTS / "fig09_confusion_matrix.png")
plt.show()

# %% confusion table of every model
confusion_table = pd.DataFrame({name: metrics.confusion_matrix(y_true, p).ravel() for name, p in test_pred.items()},
                               index=["true_negative", "false_positive", "false_negative", "true_positive"]).T
confusion_table.to_csv(RESULTS / "confusion_matrices.csv")
confusion_table

# %% figure calibration
observed, predicted_mean = calibration_curve(y_true, test_prob[HYBRID], n_bins=8, strategy="quantile")
plt.plot(predicted_mean, observed, marker="o", color=BLUE, label=HYBRID)
plt.plot([0, 1], [0, 1], color=GREY, linestyle="--", label="Perfect calibration")
plt.xlabel("Predicted probability")
plt.ylabel("Observed rate of probable symptoms")
plt.title(f"Calibration (Brier score {test_table.loc[HYBRID, 'brier']:.3f})")
plt.legend()
plt.savefig(RESULTS / "fig10_calibration.png")
plt.show()

# %% friedman test
friedman = stats.friedmanchisquare(*[cv_scores[m] for m in cv_scores.columns])
print(f"Friedman test: chi2 = {friedman.statistic:.2f}, p = {friedman.pvalue:.2g}")

# %% wilcoxon tests with holm correction
rows = []
for name in cv_scores.columns.drop(HYBRID):
    difference = cv_scores[HYBRID] - cv_scores[name]
    p = 1.0 if (difference == 0).all() else stats.wilcoxon(cv_scores[HYBRID], cv_scores[name]).pvalue
    rows.append({"hybrid_vs": name, "mean_difference_points": difference.mean() * 100, "p_value": p})
stat_table = pd.DataFrame(rows).sort_values("p_value").reset_index(drop=True)
stat_table["p_holm"] = np.minimum(1, np.maximum.accumulate(stat_table["p_value"] * (len(stat_table) - stat_table.index)))
stat_table.round(4).to_csv(RESULTS / "statistical_tests.csv", index=False)
stat_table.round(4)

# %% mcnemar tests
hybrid_correct = test_pred[HYBRID] == y_true
rows = []
for name, predicted in test_pred.items():
    if name == HYBRID:
        continue
    only_hybrid = int((hybrid_correct & ~(predicted == y_true)).sum())
    only_other = int((~hybrid_correct & (predicted == y_true)).sum())
    p = stats.binomtest(only_hybrid, only_hybrid + only_other, 0.5).pvalue if only_hybrid + only_other else 1.0
    rows.append({"hybrid_vs": name, "only_hybrid_right": only_hybrid, "only_other_right": only_other, "p_value": round(p, 4)})
mcnemar_table = pd.DataFrame(rows)
mcnemar_table.to_csv(RESULTS / "mcnemar_tests.csv", index=False)
mcnemar_table

# %% bootstrap confidence interval
rng = np.random.default_rng(SEED)
boot = [hybrid_correct[rng.integers(0, len(y_true), len(y_true))].mean() * 100 for _ in range(2000)]
ci_low, ci_high = np.percentile(boot, [2.5, 97.5])
print(f"Hybrid Stack test accuracy: {hybrid_correct.mean() * 100:.2f}%  (95% bootstrap CI {ci_low:.2f}-{ci_high:.2f}%)")

# %% shap reference people
background = X_train.sample(30, random_state=SEED)

# %% prediction functions for the explainers
def predict_risk(values):
    return hybrid.predict_proba(pd.DataFrame(values, columns=FEATURES))[:, 1]

def predict_both(values):
    return hybrid.predict_proba(pd.DataFrame(values, columns=FEATURES))

# %% shap values
start = time.time()
shap_result = shap.Explainer(predict_risk, background)(explain_people)
shap_seconds = (time.time() - start) / N_EXPLAIN
shap_values = pd.DataFrame(shap_result.values, columns=FEATURES)
print(f"SHAP: {shap_seconds:.2f} seconds per person")

# %% figure shap importance
shap_importance = shap_values.abs().mean().sort_values()
plt.barh(shap_importance.index, shap_importance.values, color=BLUE)
plt.xlabel("Mean |SHAP value| (change in predicted probability)")
plt.title("SHAP: global importance of each feature")
plt.savefig(RESULTS / "fig11_shap_importance.png")
plt.show()

# %% figure shap top feature
top_question = shap_importance.index[-1]
answer_text = explain_people[top_question].map(lambda code: ANSWERS[top_question][code]).to_numpy()
effect = shap_values[top_question].groupby(answer_text).mean()
plt.bar(effect.index, effect.values, color=BLUE)
plt.axhline(0, color="black", linewidth=0.8)
plt.ylabel("Mean SHAP value (above 0 = towards probable symptoms)")
plt.xlabel(f"Answer to '{top_question}'")
plt.title("SHAP: effect of each answer to the most important feature")
plt.savefig(RESULTS / "fig12_shap_top_question.png")
plt.show()

# %% one-person plot function
PERSON = 0
labels = [f"{f} = {ANSWERS[f][explain_people.iloc[PERSON][f]]}" for f in FEATURES]

def plot_one_person(values, title, filename):
    order = np.argsort(np.abs(values))
    plt.barh([labels[i] for i in order], values[order], color=[ORANGE if v > 0 else BLUE for v in values[order]])
    plt.axvline(0, color="black", linewidth=0.8)
    plt.title(title)
    plt.savefig(RESULTS / filename)
    plt.show()

# %% shap check for one person
p = predict_risk(explain_people.iloc[[PERSON]])[0]
print(f"Predicted probability of probable symptoms: {p:.3f}")
print(f"SHAP check: base {shap_result.base_values[PERSON]:.3f} + contributions {shap_values.iloc[PERSON].sum():.3f} = {shap_result.base_values[PERSON] + shap_values.iloc[PERSON].sum():.3f}")

# %% figure shap one person
plot_one_person(shap_values.iloc[PERSON].to_numpy(), "SHAP: one person (orange = towards probable symptoms)", "fig13_shap_one_person.png")

# %% lime explainer
CLASS_NAMES = ["No probable symptoms", "Probable symptoms"]
lime_explainer = LimeTabularExplainer(
    X_train.to_numpy(), feature_names=FEATURES, class_names=CLASS_NAMES, categorical_features=list(range(len(FEATURES))),
    categorical_names={i: ANSWERS[f] for i, f in enumerate(FEATURES)}, random_state=SEED)

# %% lime function
def lime_for(person_row, explainer=lime_explainer):
    explanation = explainer.explain_instance(person_row.to_numpy(), predict_both, num_features=len(FEATURES), num_samples=1000)
    weights = dict(explanation.as_map()[1])
    return [weights[i] for i in range(len(FEATURES))]

# %% lime values
start = time.time()
lime_values = pd.DataFrame([lime_for(explain_people.iloc[i]) for i in range(N_EXPLAIN)], columns=FEATURES)
lime_seconds = (time.time() - start) / N_EXPLAIN
print(f"LIME: {lime_seconds:.2f} seconds per person")

# %% figure lime importance
lime_importance = lime_values.abs().mean().sort_values()
plt.barh(lime_importance.index, lime_importance.values, color=ORANGE)
plt.xlabel("Mean |LIME weight|")
plt.title("LIME: global importance of each feature")
plt.savefig(RESULTS / "fig14_lime_importance.png")
plt.show()

# %% figure lime one person
plot_one_person(lime_values.iloc[PERSON].to_numpy(), "LIME: the same person (orange = towards probable symptoms)", "fig15_lime_one_person.png")

# %% shap vs lime importance table
compare = pd.DataFrame({"SHAP_%": shap_importance / shap_importance.sum() * 100,
                        "LIME_%": lime_importance / lime_importance.sum() * 100}).sort_values("SHAP_%")
compare.round(2).to_csv(RESULTS / "shap_vs_lime_importance.csv")
compare.round(2)

# %% figure shap vs lime
compare.plot.barh(color=[BLUE, ORANGE], figsize=(7, 4))
plt.xlabel("Share of total importance (%)")
plt.title("SHAP vs LIME: global importance")
plt.savefig(RESULTS / "fig16_shap_vs_lime.png")
plt.show()

# %% agreement numbers
S, L = shap_values.to_numpy(), lime_values.to_numpy()
global_spearman = stats.spearmanr(compare["SHAP_%"], compare["LIME_%"]).statistic
person_spearman = np.mean([stats.spearmanr(np.abs(S[i]), np.abs(L[i])).statistic for i in range(N_EXPLAIN)])
same_top1 = np.mean(np.abs(S).argmax(axis=1) == np.abs(L).argmax(axis=1)) * 100
top2_overlap = np.mean([len(set(np.argsort(-np.abs(S[i]))[:2]) & set(np.argsort(-np.abs(L[i]))[:2])) / 2
                        for i in range(N_EXPLAIN)]) * 100
same_sign = np.mean(np.sign(S) == np.sign(L)) * 100

# %% agreement report
print(f"Global Spearman rank correlation : {global_spearman:.3f}")
print(f"Mean per-person Spearman         : {person_spearman:.3f}")
print(f"Same top feature                 : {same_top1:.1f}% of people")
print(f"Top-2 overlap                    : {top2_overlap:.1f}%")
print(f"Same direction (+/-)             : {same_sign:.1f}% of all contributions")

# %% faithfulness function
def change_after_removing(person_row, feature_numbers):
    changed = pd.concat([person_row.to_frame().T] * len(background), ignore_index=True)
    for j in feature_numbers:
        changed[FEATURES[j]] = background[FEATURES[j]].to_numpy()
    return abs(predict_risk(person_row.to_frame().T)[0] - predict_risk(changed).mean())

# %% faithfulness test
rng = np.random.default_rng(SEED)
rows = []
for k in [1, 2, 3]:
    by_shap, by_lime, by_random = [], [], []
    for i in range(N_EXPLAIN):
        row = explain_people.iloc[i]
        by_shap.append(change_after_removing(row, np.argsort(-np.abs(S[i]))[:k]))
        by_lime.append(change_after_removing(row, np.argsort(-np.abs(L[i]))[:k]))
        by_random.append(change_after_removing(row, rng.choice(len(FEATURES), k, replace=False)))
    rows.append({"questions_removed": k, "SHAP": np.mean(by_shap), "LIME": np.mean(by_lime), "Random": np.mean(by_random)})
faithfulness = pd.DataFrame(rows).set_index("questions_removed")

# %% faithfulness table
faithfulness.round(4).to_csv(RESULTS / "shap_vs_lime_faithfulness.csv")
faithfulness.round(4)

# %% figure faithfulness
faithfulness.plot.bar(color=[BLUE, ORANGE, GREY], rot=0)
plt.ylabel("Mean change in predicted probability")
plt.xlabel("Number of top features removed")
plt.title("Faithfulness: higher = the explanation found what really matters")
plt.savefig(RESULTS / "fig17_faithfulness.png")
plt.show()

# %% lime stability
N_STABLE = 20
lime_explainer_2 = LimeTabularExplainer(
    X_train.to_numpy(), feature_names=FEATURES, class_names=CLASS_NAMES, categorical_features=list(range(len(FEATURES))),
    categorical_names={i: ANSWERS[f] for i, f in enumerate(FEATURES)}, random_state=SEED + 1)
lime_again = np.array([lime_for(explain_people.iloc[i], lime_explainer_2) for i in range(N_STABLE)])
lime_stability = np.mean([stats.spearmanr(L[i], lime_again[i]).statistic for i in range(N_STABLE)])

# %% shap stability
shap_again = shap.Explainer(predict_risk, X_train.sample(30, random_state=SEED + 1))(explain_people.iloc[:N_STABLE]).values
shap_stability = np.mean([stats.spearmanr(S[i], shap_again[i]).statistic for i in range(N_STABLE)])
print(f"SHAP stability (new reference people): {shap_stability:.3f}")
print(f"LIME stability (new random seed)     : {lime_stability:.3f}")

# %% shap vs lime summary table
xai_summary = pd.DataFrame({
    "SHAP": {"Top feature": shap_importance.index[-1], "Top-2 features": ", ".join(shap_importance.index[::-1][:2]),
             "Faithfulness (top-1 removed)": round(faithfulness.loc[1, "SHAP"], 4),
             "Faithfulness (top-3 removed)": round(faithfulness.loc[3, "SHAP"], 4),
             "Stability (Spearman)": round(shap_stability, 3), "Seconds per person": round(shap_seconds, 2),
             "Adds up to the prediction": "Yes"},
    "LIME": {"Top feature": lime_importance.index[-1], "Top-2 features": ", ".join(lime_importance.index[::-1][:2]),
             "Faithfulness (top-1 removed)": round(faithfulness.loc[1, "LIME"], 4),
             "Faithfulness (top-3 removed)": round(faithfulness.loc[3, "LIME"], 4),
             "Stability (Spearman)": round(lime_stability, 3), "Seconds per person": round(lime_seconds, 2),
             "Adds up to the prediction": "No"}})
xai_summary.to_csv(RESULTS / "shap_vs_lime_summary.csv")
xai_summary

# %% agreement table
agreement = pd.Series({"Global Spearman": round(global_spearman, 3), "Per-person Spearman": round(person_spearman, 3),
                       "Same top feature (%)": round(same_top1, 1), "Top-2 overlap (%)": round(top2_overlap, 1),
                       "Same direction (%)": round(same_sign, 1)}, name="value")
agreement.to_csv(RESULTS / "shap_vs_lime_agreement.csv")
agreement

# %% permutation importance table
importance_by_model = importance_by_model.sort_values(HYBRID, ascending=False)
importance_by_model.round(2).to_csv(RESULTS / "permutation_importance_by_model.csv")
importance_by_model.round(1)

# %% conformal calibration scores
oof_probability = cross_val_predict(hybrid, X_train, y_train, cv=5, method="predict_proba")
calibration_scores = 1 - oof_probability[np.arange(len(y_train)), y_train]
test_probability = np.column_stack([1 - test_prob[HYBRID], test_prob[HYBRID]])

# %% conformal prediction sets
rows = []
for alpha in [0.10, 0.05, 0.01]:
    n = len(calibration_scores)
    threshold = np.quantile(calibration_scores, min(1, np.ceil((n + 1) * (1 - alpha)) / n))
    in_set = (1 - test_probability) <= threshold
    rows.append({"target_coverage_%": (1 - alpha) * 100, "actual_coverage_%": in_set[np.arange(len(y_true)), y_true].mean() * 100,
                 "average_set_size": in_set.sum(axis=1).mean(), "single_answer_%": (in_set.sum(axis=1) == 1).mean() * 100,
                 "uncertain_both_%": (in_set.sum(axis=1) == 2).mean() * 100, "empty_set_%": (in_set.sum(axis=1) == 0).mean() * 100})
conformal_table = pd.DataFrame(rows)

# %% conformal table
conformal_table.round(2).to_csv(RESULTS / "conformal_prediction.csv", index=False)
conformal_table.round(2)

# %% figure conformal
positions = np.arange(len(conformal_table))
plt.bar(positions - 0.2, conformal_table["target_coverage_%"], width=0.4, color=GREY, label="Promised coverage")
plt.bar(positions + 0.2, conformal_table["actual_coverage_%"], width=0.4, color=BLUE, label="Coverage on the test set")
plt.xticks(positions, [f"alpha = {1 - c / 100:.2f}" for c in conformal_table["target_coverage_%"]])
plt.ylim(80, 101)
plt.ylabel("Coverage (%)")
plt.title("Conformal prediction: promised vs actual coverage")
plt.legend(loc="lower right")
plt.savefig(RESULTS / "fig19_conformal_coverage.png")
plt.show()

# %% counterfactual setup
flag_probability = predict_risk(explain_people)
person_number = np.where(flag_probability >= 0.5)[0][0]
person_row = explain_people.iloc[person_number]
changeable = [f for f in FEATURES if f not in ("Age", "Suicide attempt")]

# %% counterfactual search
found = []
for size in [1, 2]:
    for chosen in combinations(changeable, size):
        for new_codes in np.array(np.meshgrid(*[range(len(ANSWERS[f])) for f in chosen])).T.reshape(-1, size):
            if any(new_codes[i] == person_row[f] for i, f in enumerate(chosen)):
                continue
            changed = person_row.copy()
            changed[list(chosen)] = new_codes
            probability = predict_risk(changed.to_frame().T)[0]
            if probability < 0.5:
                text = "; ".join(f"{f}: {ANSWERS[f][person_row[f]]} -> {ANSWERS[f][c]}" for f, c in zip(chosen, new_codes))
                found.append({"answers_changed": size, "change": text, "new_probability": round(probability, 3)})
    if found:
        break

# %% counterfactual table
print(f"Person {person_number}: probability of probable symptoms {flag_probability[person_number]:.3f}")
pd.set_option("display.max_colwidth", None)
counterfactuals = pd.DataFrame(found, columns=["answers_changed", "change", "new_probability"]).sort_values("new_probability").head(8).reset_index(drop=True)
counterfactuals.to_csv(RESULTS / "counterfactual_example.csv", index=False)
counterfactuals

# %% fairness by age table
age_text = age_test.map(lambda code: ANSWERS["Age"][code])
fairness = pd.DataFrame({"people": age_text.value_counts(),
                         "accuracy_%": pd.Series(hybrid_correct, index=test_index).groupby(age_text).mean() * 100}).sort_index()
fairness.round(2).to_csv(RESULTS / "fairness_by_age.csv")
fairness.round(2)

# %% figure fairness by age
plt.bar(fairness.index, fairness["accuracy_%"], color=BLUE)
plt.ylim(0, 100)
plt.xlabel("Age group")
plt.ylabel("Hybrid Stack accuracy (%)")
plt.title("Fairness: accuracy by age group")
plt.savefig(RESULTS / "fig20_fairness_by_age.png")
plt.show()

# %% twins in the test set
train_patterns = set(pattern_id.loc[X_train.index])
has_twin = pattern_id.loc[test_index].isin(train_patterns).to_numpy()
print(f"Test people whose full answer pattern also occurs in the training set: {has_twin.sum()} of {len(has_twin)} ({has_twin.mean():.1%})")

# %% accuracy with and without a twin
for label, mask in [("with a twin", has_twin), ("without a twin", ~has_twin)]:
    print(f"Hybrid Stack accuracy on test people {label:15s}: {hybrid_correct[mask].mean() * 100:.2f}%  (n = {mask.sum()})")

# %% grouped cross-validation folds
group_folds = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED)

# %% grouped cross-validation of every model
rows = {}
for name, model in models.items():
    predicted = cross_val_predict(model, X, y, cv=group_folds, groups=pattern_id)
    rows[name] = {"standard_cv_accuracy_%": cv_scores[name].mean() * 100,
                  "grouped_cv_accuracy_%": metrics.accuracy_score(y, predicted) * 100,
                  "grouped_cv_balanced_accuracy_%": metrics.balanced_accuracy_score(y, predicted) * 100}
robustness = pd.DataFrame(rows).T.sort_values("grouped_cv_accuracy_%", ascending=False)

# %% grouped cross-validation table
robustness.round(2).to_csv(RESULTS / "robustness_grouped_cv.csv")
robustness.round(2)

# %% figure grouped cross-validation
robustness[["standard_cv_accuracy_%", "grouped_cv_accuracy_%"]].iloc[::-1].plot.barh(color=[BLUE, ORANGE], figsize=(7, 4.5))
plt.xlim(40, 80)
plt.xlabel("Accuracy (%)")
plt.title("Standard CV vs duplicate-aware (grouped) CV")
plt.legend(["Standard 10-fold CV", "Grouped CV (unseen answer patterns)"], loc="upper left", bbox_to_anchor=(1.0, 1.0), fontsize=8)
plt.savefig(RESULTS / "fig21_standard_vs_grouped_cv.png")
plt.show()

# %% label rule sensitivity
sensitivity = []
for k in [3, 4, 5]:
    label = (present.sum(axis=1) >= k).astype(int).to_numpy()
    predicted = cross_val_predict(models["Random Forest"], X, label, cv=group_folds, groups=pattern_id)
    sensitivity.append({"min_symptoms": k, "positive_%": label.mean() * 100,
                        "majority_baseline_%": max(label.mean(), 1 - label.mean()) * 100,
                        "grouped_cv_accuracy_%": metrics.accuracy_score(label, predicted) * 100,
                        "grouped_cv_balanced_accuracy_%": metrics.balanced_accuracy_score(label, predicted) * 100})
sensitivity = pd.DataFrame(sensitivity).set_index("min_symptoms")

# %% label rule sensitivity table
sensitivity.round(2).to_csv(RESULTS / "label_rule_sensitivity.csv")
sensitivity.round(2)

# %% figure label rule sensitivity
sensitivity[["majority_baseline_%", "grouped_cv_accuracy_%", "grouped_cv_balanced_accuracy_%"]].plot.bar(color=[GREY, BLUE, ORANGE], rot=0)
plt.xlabel("Minimum number of symptoms for a positive label")
plt.ylabel("Random Forest, grouped CV (%)")
plt.title("Does the result depend on the label rule?")
plt.legend(["Majority baseline", "Accuracy", "Balanced accuracy"], fontsize=8)
plt.savefig(RESULTS / "fig22_label_rule_sensitivity.png")
plt.show()

# %% headline numbers
summary = pd.Series({
    "Best model on the test set": test_table.index[0],
    "Label positive share (%)": round(y.mean() * 100, 2),
    "Majority baseline test accuracy (%)": round(baseline_test["accuracy"], 2),
    "Hybrid Stack test accuracy (%)": round(test_table.loc[HYBRID, "accuracy"], 2),
    "Hybrid Stack 95% CI (%)": f"{ci_low:.2f}-{ci_high:.2f}",
    "Hybrid Stack F1 (%)": round(test_table.loc[HYBRID, "f1"], 2),
    "Hybrid Stack ROC-AUC": round(test_table.loc[HYBRID, "roc_auc"], 4),
    "Hybrid Stack 10-fold CV accuracy (%)": round(cv_scores[HYBRID].mean() * 100, 2),
    "Hybrid Stack grouped-CV accuracy (%)": round(robustness.loc[HYBRID, "grouped_cv_accuracy_%"], 2),
    "Top feature (SHAP)": shap_importance.index[-1],
    "Top feature (LIME)": lime_importance.index[-1],
    "SHAP-LIME global Spearman": round(global_spearman, 3),
    "Conformal coverage at 95% target (%)": round(conformal_table.loc[1, "actual_coverage_%"], 2),
}, name="value")

# %% headline table
summary.to_csv(RESULTS / "final_summary.csv")
summary.to_frame()
