# %% plan
"""
QUESTION  Can a neuro-symbolic head (network -> cell concepts -> logic rules -> class) classify
          blood-cell images about as well as an ordinary neural head, while showing its reasons?
DATA      BloodMNIST 128 px, 8 classes. Official train + val = development pool; official test = final.
METRIC    Balanced accuracy (primary); macro-F1 and accuracy (secondary).
CV        Stratified 5-fold x 3 repeats on the pool; corrected 95% CI (Nadeau & Bengio, 2003).
TRAINING  Every trained model: 20 epochs, fixed in advance, no early stopping.
CURVES    Official train -> official val, per epoch; for monitoring only, never to pick settings.
H1        Each frozen pretrained backbone beats raw pixels (neural head): CI of difference > 0.
H2        Per backbone, neuro-symbolic is non-inferior to neural: CI lower bound > -0.02.
H3        DINOv3 ViT-S beats supervised ViT-S (neural head): CI of difference > 0.
RULES     No tuning: every head gets the same fixed settings. All models are reported.
          CIs are not adjusted for multiple comparisons.
"""

# %% imports
import hashlib
import sys

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import sklearn
import timm
import torch
import torch.nn.functional as F
from scipy import stats
from sklearn.metrics import ConfusionMatrixDisplay, accuracy_score, balanced_accuracy_score, f1_score, recall_score
from sklearn.model_selection import RepeatedStratifiedKFold
from torch import nn

# %% settings
SEED = 42
EPOCHS = 20
DEVICE = "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"
DATA_PATH = "../data/raw/bloodmnist_128.npz"
CLASSES = ["basophil", "eosinophil", "erythroblast", "immature granulocyte",
           "lymphocyte", "monocyte", "neutrophil", "platelet"]
print(DEVICE)

# %% load data
with open(DATA_PATH, "rb") as f:
    assert hashlib.md5(f.read()).hexdigest() == "adace1e0ed228fccda1f39692059dd4c"
npz = np.load(DATA_PATH)
for key in npz.files:
    print(key, npz[key].shape, npz[key].dtype)

# %% combine arrays
parts = ["train", "val", "test"]
images = np.concatenate([npz[f"{p}_images"] for p in parts])
labels = np.concatenate([npz[f"{p}_labels"] for p in parts]).ravel()
n_pool = len(npz["train_labels"]) + len(npz["val_labels"])
pool_idx = np.arange(n_pool)
test_idx = np.arange(n_pool, len(labels))
print("development pool:", len(pool_idx), " final test:", len(test_idx))

# %% duplicates
hashes = pd.Series([hashlib.md5(img.tobytes()).hexdigest() for img in images])
print("duplicate images inside pool:", hashes[pool_idx].duplicated().sum())
overlap = hashes[test_idx].isin(set(hashes[pool_idx])).to_numpy()
print("test images also found in pool:", overlap.sum())

# %% class balance
counts = pd.Series(labels[pool_idx]).value_counts().sort_index()
counts.index = CLASSES
counts.plot.barh()
plt.xlabel("images in development pool")
plt.savefig("../results/class_counts.png", dpi=150, bbox_inches="tight")
plt.show()

# %% sample images
fig, axes = plt.subplots(2, 4, figsize=(10, 5.5))
for c, ax in enumerate(axes.flat):
    ax.imshow(images[pool_idx][labels[pool_idx] == c][0])
    ax.set_title(CLASSES[c])
    ax.axis("off")
plt.savefig("../results/sample_images.png", dpi=150, bbox_inches="tight")
plt.show()

# %% knowledge base: concepts
CONCEPTS = {
    "nucleus": ["absent", "round", "indented", "lobed"],
    "granules": ["none", "fine", "red-orange", "dark-blue"],
    "size": ["tiny", "small", "medium", "large"],
    "haemoglobin": ["no", "yes"],
}

# %% knowledge base: rules
# "a|b" means a OR b. Sources and assumptions: research/knowledge_base.md
RULES = pd.DataFrame([
    ["lobed", "dark-blue", "medium", "no"],
    ["lobed", "red-orange", "medium", "no"],
    ["round", "none", "small", "yes"],
    ["round|indented", "fine", "large", "no"],
    ["round|indented", "none", "small|medium", "no"],
    ["indented", "none", "large", "no"],
    ["lobed", "fine", "medium", "no"],
    ["absent", "none|fine|red-orange|dark-blue", "tiny", "no"],
], index=CLASSES, columns=list(CONCEPTS))
RULES.to_csv("../results/knowledge_base.csv")
RULES

# %% rules to tensors
masks = {
    name: torch.tensor([[v in rule.split("|") for v in values] for rule in RULES[name]], device=DEVICE)
    for name, values in CONCEPTS.items()
}
sizes = [len(v) for v in CONCEPTS.values()]
signature = torch.cat(list(masks.values()), dim=1)
print("concept outputs:", sum(sizes), " distinct class rules:", len(signature.unique(dim=0)))

# %% symbolic layer
def rule_scores(concept_logits):
    # score of a class = sum over concepts of log P(an allowed value)
    scores = 0
    for logits, mask in zip(concept_logits.split(sizes, dim=1), masks.values()):
        log_p = logits.log_softmax(dim=1).unsqueeze(1)
        scores = scores + log_p.masked_fill(~mask, -torch.inf).logsumexp(dim=2)
    return scores

# %% losses
def neural_loss(output, y):
    return F.cross_entropy(output, y)


def nesy_loss(output, y):
    # second term: make the concepts of the true class likely
    scores = rule_scores(output)
    return F.cross_entropy(scores, y) - scores[torch.arange(len(y)), y].mean()


HEADS = {"neural": (len(CLASSES), neural_loss), "neurosymbolic": (sum(sizes), nesy_loss)}

# %% training loop
def train(model, x, y, loss_fn, after_epoch=None):
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-2)
    for _ in range(EPOCHS):
        model.train()
        losses = []
        for batch in torch.randperm(len(y)).split(256):
            loss = loss_fn(model(x[batch].to(DEVICE)), y[batch].to(DEVICE))
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            losses.append(loss.item())
        if after_epoch:
            after_epoch(model.eval(), np.mean(losses))
    return model.eval()

# %% prediction
@torch.no_grad()
def forward_all(model, x):
    return torch.cat([model(batch.to(DEVICE)) for batch in x.split(512)])

# %% backbones
BACKBONES = {
    "ResNet-18 (CNN)": "resnet18.a1_in1k",
    "ConvNeXt V2-T (CNN)": "convnextv2_tiny.fcmae_ft_in22k_in1k",
    "ViT-S (Transformer)": "vit_small_patch16_224.augreg_in21k_ft_in1k",
    "Swin-T (Transformer)": "swin_tiny_patch4_window7_224.ms_in1k",
    "MambaOut-T (2024)": "mambaout_tiny.in1k",
    "DINOv3 ViT-S (2025)": "vit_small_patch16_dinov3.lvd1689m",
    "SigLIP 2 ViT-B (2025)": "vit_base_patch16_siglip_224.v2_webli",
}

# %% feature extractor
params_millions = {}


@torch.no_grad()
def extract_features(model_name):
    net = timm.create_model(model_name, pretrained=True, num_classes=0).to(DEVICE).eval()
    cfg = timm.data.resolve_model_data_config(net)
    mean, std = (torch.tensor(cfg[k], device=DEVICE).view(1, 3, 1, 1) for k in ("mean", "std"))
    out = []
    for start in range(0, len(images), 64):
        x = torch.from_numpy(images[start:start + 64]).to(DEVICE).permute(0, 3, 1, 2) / 255
        x = F.interpolate(x, size=224, mode="bicubic", antialias=True)
        out.append(net((x - mean) / std).cpu())
    params_millions[model_name] = sum(p.numel() for p in net.parameters()) / 1e6
    return torch.cat(out)

# %% extract features
# frozen pretrained weights: nothing is fitted on our data here
features = {name: extract_features(model_name) for name, model_name in BACKBONES.items()}
{name: tuple(f.shape) for name, f in features.items()}

# %% simple inputs
pixels = torch.from_numpy(images).permute(0, 3, 1, 2) / 255
features["Raw pixels"] = F.adaptive_avg_pool2d(pixels, 28).flatten(1)
small_images = F.adaptive_avg_pool2d(pixels, 64) - 0.5
y_all = torch.from_numpy(labels).long()
print(features["Raw pixels"].shape, small_images.shape)

# %% small CNN
def small_cnn(n_out):
    layers, channels = [], 3
    for width in [32, 64, 128]:
        layers += [nn.Conv2d(channels, width, 3, padding=1), nn.BatchNorm2d(width), nn.ReLU(), nn.MaxPool2d(2)]
        channels = width
    return nn.Sequential(*layers, nn.Flatten(), nn.Linear(128 * 8 * 8, n_out))

# %% model inputs
SOURCES = ["Raw pixels", "Small CNN (scratch)", *BACKBONES]


def prepare(source, n_out, train_ids, eval_ids):
    if source == "Small CNN (scratch)":
        return small_cnn(n_out).to(DEVICE), small_images[train_ids], small_images[eval_ids]
    x = features[source]
    # scaling statistics come from the training rows only
    mean, std = x[train_ids].mean(0), x[train_ids].std(0) + 1e-6
    model = nn.Linear(x.shape[1], n_out).to(DEVICE)
    return model, (x[train_ids] - mean) / std, (x[eval_ids] - mean) / std

# %% metrics
def to_classes(output, head):
    scores = output if head == "neural" else rule_scores(output.to(DEVICE)).cpu()
    return scores.argmax(1).numpy()


def metrics(y_true, y_hat):
    return {"balanced_accuracy": balanced_accuracy_score(y_true, y_hat),
            "macro_f1": f1_score(y_true, y_hat, average="macro"),
            "accuracy": accuracy_score(y_true, y_hat)}

# %% fit one model
def fit_predict(source, head, train_ids, eval_ids, history=None):
    torch.manual_seed(SEED)
    n_out, loss_fn = HEADS[head]
    model, x_train, x_eval = prepare(source, n_out, train_ids, eval_ids)

    def record(net, train_loss):
        output = forward_all(net, x_eval)
        history.append({"source": source, "head": head, "train_loss": train_loss,
                        "val_loss": loss_fn(output, y_all[eval_ids].to(DEVICE)).item(),
                        "val_bal_acc": balanced_accuracy_score(labels[eval_ids], to_classes(output.cpu(), head))})

    train(model, x_train, y_all[train_ids], loss_fn, None if history is None else record)
    return forward_all(model, x_eval).cpu()

# %% train 20 epochs
train_ids = np.arange(len(npz["train_labels"]))
val_ids = np.arange(len(train_ids), n_pool)
history = []
for source in SOURCES:
    for head in HEADS:
        fit_predict(source, head, train_ids, val_ids, history)
curves = pd.DataFrame(history)
curves["epoch"] = curves.groupby(["source", "head"]).cumcount() + 1
curves.to_csv("../results/training_history.csv", index=False)

# %% accuracy curves
fig, axes = plt.subplots(1, 2, figsize=(13, 4.5), sharey=True)
for ax, head in zip(axes, HEADS):
    part = curves[curves["head"] == head].pivot(index="epoch", columns="source", values="val_bal_acc")[SOURCES]
    for source, style in zip(SOURCES, ["-", "--", "-.", ":", "-", "--", "-.", ":", "-"]):
        ax.plot(part.index, part[source], style, label=source)
    ax.set(title=f"{head} head", xlabel="epoch", ylabel="validation balanced accuracy")
axes[1].legend(bbox_to_anchor=(1.02, 1), loc="upper left")
plt.savefig("../results/accuracy_curves.png", dpi=150, bbox_inches="tight")
plt.show()

# %% loss curves
# the two heads use different losses, so compare lines within one panel only
for head in HEADS:
    fig, axes = plt.subplots(3, 3, figsize=(11, 8), sharex=True)
    for ax, source in zip(axes.flat, SOURCES):
        part = curves[(curves["head"] == head) & (curves["source"] == source)]
        ax.plot(part["epoch"], part["train_loss"], label="train")
        ax.plot(part["epoch"], part["val_loss"], "--", label="validation")
        ax.set_title(source, fontsize=9)
    axes[0, 0].legend()
    fig.suptitle(f"{head} head: loss per epoch")
    fig.tight_layout()
    fig.savefig(f"../results/loss_curves_{head}.png", dpi=150)
    plt.show()

# %% cross-validation
cv = RepeatedStratifiedKFold(n_splits=5, n_repeats=3, random_state=SEED)
rows = []
for fold, (tr, va) in enumerate(cv.split(pool_idx, labels[pool_idx])):
    majority = np.full(len(va), np.bincount(labels[tr]).argmax())
    rows.append({"source": "Majority class", "head": "baseline", "fold": fold, **metrics(labels[va], majority)})
    for source in SOURCES:
        for head in HEADS:
            y_hat = to_classes(fit_predict(source, head, tr, va), head)
            rows.append({"source": source, "head": head, "fold": fold, **metrics(labels[va], y_hat)})
    print("finished fold", fold + 1, "of", cv.get_n_splits())
cv_scores = pd.DataFrame(rows)
cv_scores.to_csv("../results/cv_scores.csv", index=False)

# %% corrected interval
def corrected_ci(values):
    # variance is inflated because CV training sets overlap (1/4 = test/train ratio)
    values = np.asarray(values)
    half = stats.t.ppf(0.975, len(values) - 1) * np.sqrt((1 / len(values) + 1 / 4) * values.var(ddof=1))
    return values.mean(), values.mean() - half, values.mean() + half

# %% CV summary
summary = pd.DataFrame(
    [[source, head, *corrected_ci(g["balanced_accuracy"]), g["macro_f1"].mean(), g["accuracy"].mean()]
     for (source, head), g in cv_scores.groupby(["source", "head"], sort=False)],
    columns=["source", "head", "bal_acc", "ci_low", "ci_high", "macro_f1", "accuracy"],
)
summary.to_csv("../results/cv_summary.csv", index=False)
summary.sort_values("bal_acc", ascending=False).round(4)

# %% CV comparison plot
table = summary[summary["head"] != "baseline"].pivot(index="source", columns="head", values="bal_acc").loc[SOURCES]
table.plot.barh(figsize=(8, 6))
plt.xlabel("balanced accuracy (mean of 15 CV folds)")
plt.legend(loc="lower left")
plt.savefig("../results/cv_comparison.png", dpi=150, bbox_inches="tight")
plt.show()

# %% paired differences
wide = cv_scores.pivot(index="fold", columns=["source", "head"], values="balanced_accuracy")


def compare(label, a, b, threshold):
    mean, low, high = corrected_ci(wide[a] - wide[b])
    return {"test": label, "difference": mean, "ci_low": low, "ci_high": high, "supported": low > threshold}

# %% hypothesis tests
tests = [compare(f"H1 {s} - raw pixels", (s, "neural"), ("Raw pixels", "neural"), 0) for s in BACKBONES]
tests += [compare(f"H2 {s}: NeSy - neural", (s, "neurosymbolic"), (s, "neural"), -0.02) for s in BACKBONES]
tests.append(compare("H3 DINOv3 - supervised ViT-S", ("DINOv3 ViT-S (2025)", "neural"),
                     ("ViT-S (Transformer)", "neural"), 0))
tests = pd.DataFrame(tests)
tests.to_csv("../results/hypothesis_tests.csv", index=False)
tests.round(4)

# %% final test
y_test = labels[test_idx]
outputs, preds, test_rows = {}, {}, []
for source in SOURCES:
    for head in HEADS:
        outputs[source, head] = fit_predict(source, head, pool_idx, test_idx)
        preds[source, head] = to_classes(outputs[source, head], head)
        clean = balanced_accuracy_score(y_test[~overlap], preds[source, head][~overlap])
        test_rows.append({"source": source, "head": head, **metrics(y_test, preds[source, head]),
                          "bal_acc_without_overlap": clean})
y_true, test_table = y_test, pd.DataFrame(test_rows)

# %% test results
test_table.to_csv("../results/test_results.csv", index=False)
test_table.sort_values("balanced_accuracy", ascending=False).round(4)

# %% choose by CV
ranked = summary.sort_values("bal_acc", ascending=False)
best = {head: ranked[ranked["head"] == head]["source"].iloc[0] for head in HEADS}
best

# %% confusion matrices
fig, axes = plt.subplots(1, 2, figsize=(16, 6))
for ax, (head, source) in zip(axes, best.items()):
    ConfusionMatrixDisplay.from_predictions(
        y_true, preds[source, head], display_labels=CLASSES, xticks_rotation=90, ax=ax, colorbar=False)
    ax.set_title(f"{source} | {head}")
plt.tight_layout()
plt.savefig("../results/confusion_matrices.png", dpi=150, bbox_inches="tight")
plt.show()

# %% per-class recall
recall = pd.DataFrame(
    {f"{head}: {source}": recall_score(y_true, preds[source, head], average=None) for head, source in best.items()},
    index=CLASSES)
recall.to_csv("../results/per_class_recall.csv")
recall.plot.barh(figsize=(8, 5))
plt.xlabel("test recall")
plt.legend(loc="lower left")
plt.savefig("../results/per_class_recall.png", dpi=150, bbox_inches="tight")
plt.show()

# %% read the concepts
nesy_source = best["neurosymbolic"]
concept_logits = outputs[nesy_source, "neurosymbolic"]
probs = {name: part.softmax(1) for name, part in zip(CONCEPTS, concept_logits.split(sizes, dim=1))}


def explain(i):
    return "\n".join(f"{name} = {CONCEPTS[name][p[i].argmax()]} ({p[i].max().item():.2f})" for name, p in probs.items())

# %% explanations
y_nesy = preds[nesy_source, "neurosymbolic"]
wrong = np.flatnonzero(y_nesy != y_true)
right = np.flatnonzero(y_nesy == y_true)
rng = np.random.default_rng(SEED)
chosen = [*rng.choice(right, 4, replace=False), *rng.choice(wrong, min(4, len(wrong)), replace=False)]
fig, axes = plt.subplots(2, 4, figsize=(14, 8))
for ax, i in zip(axes.flat, chosen):
    ax.imshow(images[test_idx[i]])
    ax.set_title(f"true: {CLASSES[y_true[i]]}\nrule says: {CLASSES[y_nesy[i]]}\n{explain(i)}", fontsize=8)
    ax.axis("off")
plt.tight_layout()
plt.savefig("../results/explanations.png", dpi=150, bbox_inches="tight")
plt.show()

# %% model comparison
report = summary.merge(test_table, on=["source", "head"], how="left", suffixes=("_cv", "_test"))
report["backbone_params_M"] = report["source"].map(
    {name: round(params_millions[m], 1) for name, m in BACKBONES.items()})
report = report.sort_values("bal_acc", ascending=False)
report.to_csv("../results/model_comparison.csv", index=False)
report.round(4)

# %% versions
for lib in [torch, timm, sklearn, np, pd]:
    print(lib.__name__, lib.__version__)
print("python", sys.version.split()[0], "| device", DEVICE)
