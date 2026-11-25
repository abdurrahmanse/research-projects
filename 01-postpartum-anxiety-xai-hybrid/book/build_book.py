"""Build the project book (PDF) from the notebook's result files.

Every number in the book is read from ../results/*.csv, the raw data file or the
printed output of the executed notebook, so the book always matches the last run.

Requirements:  pip install jinja2 pandas pymupdf      and Google Chrome installed.
Run:           python build_book.py
Output:        book/Postpartum_Depression_Screening_Book.pdf
"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import pandas as pd
import pymupdf
from jinja2 import Environment, FileSystemLoader, StrictUndefined

BOOK = Path(__file__).resolve().parent
PROJECT = BOOK.parent
RESULTS = PROJECT / "results"
NOTEBOOK = PROJECT / "notebooks" / "postpartum_depression_study.ipynb"
RAW = PROJECT / "data" / "raw" / "postpartum_depression.csv"
OUTPUT = BOOK / "Postpartum_Depression_Screening_Book.pdf"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"

TARGET = "Probable depressive symptoms"
HYBRID = "Hybrid Stack (proposed)"
MIN_SYMPTOMS = 4          # label rule, fixed before modelling (see research/label_definition.md)
SYMPTOMS = ["Feeling sad or Tearful", "Trouble sleeping at night", "Problems concentrating or making decision",
            "Overeating or loss of appetite", "Feeling of guilt", "Problems of bonding with baby"]


def table(name, **kwargs):
    return pd.read_csv(RESULTS / name, **kwargs)


def notebook_outputs():
    """Printed text of every code cell, as a list of (source, text) pairs."""
    cells = json.loads(NOTEBOOK.read_text())["cells"]
    outputs = []
    for cell in cells:
        if cell["cell_type"] != "code":
            continue
        text = "".join("".join(o["text"]) for o in cell.get("outputs", [])
                       if o.get("output_type") == "stream" and o.get("name") == "stdout")
        outputs.append(("".join(cell["source"]), text))
    return outputs


def cell_text(outputs, snippet):
    """Printed text of the first code cell whose source contains the snippet."""
    for source, text in outputs:
        if snippet in source:
            return text
    sys.exit(f"No notebook cell contains {snippet!r}. Run the notebook first.")


def find(pattern, text, cast=float):
    match = re.search(pattern, text)
    if not match:
        sys.exit(f"Could not find {pattern!r} in the notebook output. Run the notebook first.")
    return cast(match.group(1))


def load_context():
    out = notebook_outputs()
    nb_meta = json.loads(NOTEBOOK.read_text())["metadata"]

    # ---- result tables -------------------------------------------------
    cv = table("cv_results.csv", index_col=0)
    cv.columns = ["mean", "std"]
    test = table("test_results.csv", index_col=0)
    gap = table("train_vs_test.csv", index_col=0)
    confusion = table("confusion_matrices.csv", index_col=0)
    confusion.columns = ["tn", "fp", "fn", "tp"]
    wilcoxon = table("statistical_tests.csv")
    mcnemar = table("mcnemar_tests.csv")
    robust = table("robustness_grouped_cv.csv", index_col=0)
    robust.columns = ["standard", "grouped", "grouped_balanced"]
    conformal = table("conformal_prediction.csv")
    conformal.columns = ["target", "actual", "size", "single", "both", "empty"]
    fairness = table("fairness_by_age.csv", index_col=0)
    fairness.columns = ["people", "accuracy"]
    counterfactual = table("counterfactual_example.csv")
    sensitivity = table("label_rule_sensitivity.csv", index_col=0)
    sensitivity.columns = ["positive", "majority", "grouped", "grouped_balanced"]
    baseline = table("majority_baseline.csv", index_col=0).iloc[0]
    importance = table("shap_vs_lime_importance.csv", index_col=0)
    importance.columns = ["shap", "lime"]
    importance = importance.sort_values("shap", ascending=False)
    faith = table("shap_vs_lime_faithfulness.csv", index_col=0)
    agreement = table("shap_vs_lime_agreement.csv", index_col=0)["value"]
    xai = table("shap_vs_lime_summary.csv", index_col=0)
    permutation = table("permutation_importance_by_model.csv", index_col=0)
    summary = table("final_summary.csv", index_col=0)["value"]

    model_order = list(test.index)                       # best test accuracy first
    tree_and_net = [m for m in model_order if m != "Logistic Regression"]

    # ---- raw data facts --------------------------------------------------
    raw = pd.read_csv(RAW)
    data = raw.drop(columns="Timestamp").fillna("No answer")
    present = ~data[SYMPTOMS].isin(["No", "Not at all", "No answer"])
    data[TARGET] = (present.sum(axis=1) >= MIN_SYMPTOMS).map({True: "Yes", False: "No"})
    features = [c for c in data.columns if c not in SYMPTOMS + [TARGET]]
    positive = data[TARGET] == "Yes"
    assert abs(positive.mean() * 100 - float(summary["Label positive share (%)"])) < 0.01, "label rule differs from the notebook"
    stamps = pd.to_datetime(raw["Timestamp"], format="%m/%d/%Y %H:%M")

    def question_rows(names):
        rows = []
        for f in names:
            counts = data[f].value_counts()
            rate = positive.groupby(data[f]).mean() * 100
            rows.append({"name": f, "answers": [{"text": a, "n": int(counts[a]), "share": counts[a] / len(data) * 100,
                                                 "rate": rate[a]} for a in counts.index]})
        return rows

    feature_rows, symptom_rows = question_rows(features), question_rows(SYMPTOMS)
    all_items = [c for c in data.columns if c != TARGET]
    pattern_sizes = data.groupby(all_items).size()
    feature_pattern_labels = data.groupby(features)[TARGET].agg(["nunique", "size"])
    missing = raw.isna().sum()
    symptom_counts = present.sum(axis=1).value_counts().sort_index()

    # ---- numbers printed by the notebook ----------------------------------
    twin_text = cell_text(out, "Test people whose full answer pattern")
    twin_acc_text = cell_text(out, "Hybrid Stack accuracy on test people")
    split_text = cell_text(out, "Positive share")
    xgb_text, lgbm_text = cell_text(out, "xgb_study.optimize"), cell_text(out, "lgbm_study.optimize")
    shap_text = cell_text(out, "SHAP check")
    friedman_text = cell_text(out, "friedmanchisquare")
    cf_text = cell_text(out, "counterfactual_example.csv")
    facts = {
        "rows": len(raw), "columns": raw.shape[1], "features": len(features), "feature_names": features,
        "positive": int(positive.sum()), "negative": int((~positive).sum()),
        "positive_share": positive.mean() * 100,
        "missing_cells": int(missing.sum()),
        "missing": {k: int(v) for k, v in missing[missing > 0].items()},
        "symptom_counts": {int(k): int(v) for k, v in symptom_counts.items()},
        "unique_patterns": int(len(pattern_sizes)),
        "repeated_rows": int(len(raw) - len(pattern_sizes)),
        "feature_patterns": int(len(feature_pattern_labels)),
        "largest_pattern": int(pattern_sizes.max()),
        "first_stamp": stamps.min().strftime("%d %B %Y, %H:%M"),
        "last_stamp": stamps.max().strftime("%d %B %Y, %H:%M"),
        "collection_hours": (stamps.max() - stamps.min()).total_seconds() / 3600,
        "train_n": find(r"Train: \((\d+)", split_text, int),
        "test_n": find(r"Test: \((\d+)", split_text, int),
        "xgb_best_cv": find(r"Best CV accuracy: ([\d.]+)", xgb_text) * 100,
        "xgb_params": eval(find(r"Best settings\s+: (\{.*\})", xgb_text, str)),
        "lgbm_best_cv": find(r"Best CV accuracy: ([\d.]+)", lgbm_text) * 100,
        "lgbm_params": eval(find(r"Best settings\s+: (\{.*\})", lgbm_text, str)),
        "friedman_chi2": find(r"chi2 = ([\d.]+)", friedman_text),
        "friedman_p": find(r"p = ([\d.e+-]+)", friedman_text),
        "ci": summary["Hybrid Stack 95% CI (%)"].replace("-", "–"),
        "person_probability": find(r"Predicted probability of probable symptoms: ([\d.]+)", shap_text),
        "shap_base": find(r"base ([\d.]+)", shap_text),
        "shap_sum": find(r"contributions (-?[\d.]+)", shap_text),
        "cf_person": find(r"Person (\d+):", cf_text, int),
        "cf_probability": find(r"probable symptoms ([\d.]+)", cf_text),
        "twins": find(r"training set: (\d+) of", twin_text, int),
        "twin_share": find(r"\(([\d.]+)%\)", twin_text),
        "twin_accuracy": find(r"with a twin\s*: ([\d.]+)%", twin_acc_text),
        "no_twin_accuracy": find(r"without a twin\s*: ([\d.]+)%", twin_acc_text),
        "no_twin_n": find(r"without a twin\s*: [\d.]+%\s+\(n = (\d+)\)", twin_acc_text, int),
        "python": nb_meta["language_info"]["version"],
        "baseline_cv": float(baseline["cv_accuracy_%"]), "baseline_test": float(baseline["test_accuracy_%"]),
        "baseline_bal": float(baseline["test_balanced_accuracy_%"]),
    }
    facts["friedman_p"] = "p < 0.001" if facts["friedman_p"] < 0.001 else f"p = {facts['friedman_p']:.3f}"
    facts["max_gap"] = gap.loc[tree_and_net, "gap"].max()
    facts["train_min"] = gap.loc[tree_and_net, "train_accuracy"].min()
    facts["train_max"] = gap.loc[tree_and_net, "train_accuracy"].max()
    facts["auc_low"], facts["auc_high"] = test["roc_auc"].min(), test["roc_auc"].max()
    facts["hybrid_errors"] = int(confusion.loc[HYBRID, ["fn", "fp"]].sum())
    facts["test_neg"] = int(confusion.loc[HYBRID, ["tn", "fp"]].sum())
    facts["test_pos"] = int(confusion.loc[HYBRID, ["fn", "tp"]].sum())
    facts["no_twin_right"] = round(facts["no_twin_accuracy"] / 100 * facts["no_twin_n"])
    facts["above_baseline"] = int((test["accuracy"] > facts["baseline_test"]).sum())
    facts["grouped_low"], facts["grouped_high"] = robust["grouped"].min(), robust["grouped"].max()
    facts["grouped_best"] = robust["grouped"].idxmax()
    facts["cv_low"], facts["cv_high"] = cv["mean"].min(), cv["mean"].max()

    requirements = [line.strip() for line in (PROJECT / "requirements.txt").read_text().splitlines()
                    if "==" in line]
    stages = []
    for line in (PROJECT / "notebooks" / "postpartum_depression_study.py").read_text().splitlines():
        if line.startswith("# %% "):
            stages.append(line[5:].strip())
    facts["task_count"] = len(stages)

    return {
        "n": facts, "H": HYBRID, "models": model_order,
        "cv": cv.to_dict("index"), "test": test.to_dict("index"), "gap": gap.to_dict("index"),
        "confusion": confusion.to_dict("index"), "robust": robust.to_dict("index"),
        "robust_order": list(robust.index),
        "wilcoxon": wilcoxon.to_dict("records"), "mcnemar": mcnemar.to_dict("records"),
        "conformal": conformal.to_dict("records"),
        "fairness": [{"age": a, **row} for a, row in fairness.to_dict("index").items()],
        "counterfactual": counterfactual.to_dict("records"),
        "sensitivity": [{"k": k, **row} for k, row in sensitivity.to_dict("index").items()],
        "feature_rows": feature_rows, "symptom_rows": symptom_rows, "stages": stages,
        "importance": [{"question": q, **row} for q, row in importance.to_dict("index").items()],
        "faith": [{"k": k, **row} for k, row in faith.to_dict("index").items()],
        "agreement": agreement.to_dict(), "xai": xai.to_dict("index"),
        "permutation": [{"question": q, **row} for q, row in permutation.to_dict("index").items()],
        "permutation_max": float(permutation.to_numpy().max()),
        "requirements": requirements,
        "fig": lambda name: (RESULTS / name).as_uri(),
        "css": (BOOK / "style.css").read_text(),
    }


def render_pdf(html, pdf_path, work):
    html_path = work / "book.html"
    html_path.write_text(html, encoding="utf-8")
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                    "--generate-pdf-document-outline", f"--print-to-pdf={pdf_path}", html_path.as_uri()],
                   check=True, capture_output=True, timeout=300)


def main():
    env = Environment(loader=FileSystemLoader(BOOK), undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)
    env.filters["f1"] = lambda v: f"{float(v):.1f}"
    env.filters["f2"] = lambda v: f"{float(v):.2f}"
    env.filters["f3"] = lambda v: f"{float(v):.3f}"
    env.filters["p"] = lambda v: "< 0.001" if float(v) < 0.001 else f"{float(v):.3f}"
    template = env.get_template("book.html.j2")
    context = load_context()

    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        # Pass 1: lay the book out, then read which page every heading landed on.
        first = work / "pass1.pdf"
        render_pdf(template.render(**context, pages={}), first, work)
        with pymupdf.open(first) as doc:
            pages = {name: dest["page"] + 1 for name, dest in doc.resolve_names().items() if dest.get("page", -1) >= 0}
        # Pass 2: the same layout with the page numbers written into the contents.
        render_pdf(template.render(**context, pages=pages), OUTPUT, work)

    with pymupdf.open(OUTPUT) as doc:
        doc.set_metadata({**doc.metadata, "author": "Abdur Rahman", "creator": "build_book.py",
                          "subject": "Project book: explainable ensemble learning for postpartum depression symptom screening",
                          "keywords": "postpartum depression, stacking ensemble, SHAP, LIME, conformal prediction, duplicate-aware validation"})
        doc.saveIncr()
        print(f"Wrote {OUTPUT.name}: {doc.page_count} pages, {OUTPUT.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
