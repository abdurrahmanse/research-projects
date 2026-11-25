# %% 00 plan
"""
QUESTION  Can a neuro-symbolic head (network -> cell concepts -> logic rules -> class) classify
          blood-cell images about as well as an ordinary neural head, while showing its reasons?
DATA      BloodMNIST. Official train + val = development pool; official test = final.
METRIC    Balanced accuracy (primary); macro-F1 and accuracy (secondary).
CV        Repeated stratified k-fold on the pool; corrected CI (Nadeau & Bengio, 2003).
TRAINING  Fixed number of epochs set in advance, no early stopping, no tuning.
CURVES    Official train -> official val, per epoch; for monitoring only.
H1        Each frozen pretrained backbone beats raw pixels (neural head): CI of difference > 0.
H2        Per backbone, neuro-symbolic is non-inferior to neural: CI lower bound > -margin.
H3        DINOv3 ViT-S beats supervised ViT-S (neural head): CI of difference > 0.
H4        Flip/rotation augmentation improves the small CNN (neural head): CI of difference > 0.
CLEANING  From the development pool only: drop blank images, exact copies of a test image and
          repeated exact duplicates. The test set is never changed. Near-duplicates: report only.
EDA       Development pool only.
REPORT    All models are reported. CIs are not adjusted for multiple comparisons.
"""

# %% 01 setup | imports
# Load the libraries
import hashlib
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import sklearn
import timm
import torch
import torch.nn.functional as F
from medmnist import INFO
from scipy import stats
from sklearn.decomposition import PCA
from sklearn.metrics import (ConfusionMatrixDisplay, accuracy_score, balanced_accuracy_score,
                             classification_report, confusion_matrix, f1_score, recall_score)
from sklearn.model_selection import RepeatedStratifiedKFold
from torch import nn

# %% 01 setup | general settings
# Seed, GPU device and output folder
SEED = 42
DEVICE = "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"
RESULTS_DIR = Path("../results")
RESULTS_DIR.mkdir(exist_ok=True)
FIGURE_DPI = 150
plt.rcParams["font.family"] = "DejaVu Sans"
print("device:", DEVICE)

# %% 01 setup | data settings
# Dataset name, image size and file paths
DATASET = "bloodmnist"
IMAGE_SIZE = 128
DATA_PATH = Path("../data/raw") / f"{DATASET}_{IMAGE_SIZE}.npz"
RULES_PATH = Path("../research/knowledge_base_rules.csv")
SPLITS = ["train", "val", "test"]

# %% 01 setup | training settings
# Epochs, batch size and learning rate
EPOCHS = 20
BATCH_SIZE = 256
LEARNING_RATE = 1e-3
WEIGHT_DECAY = 1e-2
EVAL_BATCH_SIZE = 512
FEATURE_BATCH_SIZE = 64

# %% 01 setup | model settings
# Input sizes and the pretrained models to compare
BACKBONE_IMAGE_SIZE = 224
CNN_IMAGE_SIZE = 64
CNN_CHANNELS = [32, 64, 128]
PIXEL_IMAGE_SIZE = 28
PRETRAINED_MODELS = {
    "CNN": ["resnet18.a1_in1k", "convnextv2_tiny.fcmae_ft_in22k_in1k"],
    "Transformer": ["vit_small_patch16_224.augreg_in21k_ft_in1k", "swin_tiny_patch4_window7_224.ms_in1k"],
    "Recent": ["mambaout_tiny.in1k", "vit_small_patch16_dinov3.lvd1689m", "vit_base_patch16_siglip_224.v2_webli"],
}

# %% 01 setup | evaluation settings
# Cross-validation and hypothesis-test settings
N_FOLDS = 5
N_REPEATS = 3
CONFIDENCE = 0.95
NI_MARGIN = 0.02
H3_NEW, H3_REFERENCE = "vit_small_patch16_dinov3", "vit_small_patch16_224"
N_EXAMPLES = 4

# %% 01 setup | settings table
# Show all main settings in one table
setting_names = ["SEED", "DEVICE", "IMAGE_SIZE", "EPOCHS", "BATCH_SIZE", "LEARNING_RATE", "WEIGHT_DECAY",
                 "EVAL_BATCH_SIZE", "FEATURE_BATCH_SIZE", "BACKBONE_IMAGE_SIZE", "CNN_IMAGE_SIZE", "CNN_CHANNELS",
                 "PIXEL_IMAGE_SIZE", "N_FOLDS", "N_REPEATS", "CONFIDENCE", "NI_MARGIN"]
settings = pd.DataFrame({"setting": setting_names, "value": [str(globals()[n]) for n in setting_names]})
settings.to_csv(RESULTS_DIR / "settings.csv", index=False)
settings

# %% 01 setup | helpers
# Save a figure to the results folder and show it
def save_figure(name):
    plt.savefig(RESULTS_DIR / f"{name}.png", dpi=FIGURE_DPI, bbox_inches="tight")
    plt.show()

# %% 02 data | official metadata
# Read class names and split sizes from the official package
info = INFO[DATASET]
CLASSES = [info["label"][str(i)].split("(")[0] for i in range(len(info["label"]))]
N_CLASSES = len(CLASSES)
print(info["license"], info["n_samples"])
print(N_CLASSES, "classes:", CLASSES)

# %% 02 data | load and verify
# Check the file checksum and list its arrays
with open(DATA_PATH, "rb") as f:
    assert hashlib.md5(f.read()).hexdigest() == info[f"MD5_{IMAGE_SIZE}"], "file differs from the official one"
npz = np.load(DATA_PATH)
for key in npz.files:
    print(key, npz[key].shape, npz[key].dtype)

# %% 02 data | combine and index
# Join the splits and keep the row numbers of each split
images = np.concatenate([npz[f"{s}_images"] for s in SPLITS])
labels = np.concatenate([npz[f"{s}_labels"] for s in SPLITS]).ravel()
n_train, n_val, n_test = (len(npz[f"{s}_labels"]) for s in SPLITS)
train_ids = np.arange(n_train)
val_ids = np.arange(n_train, n_train + n_val)
pool_idx = np.arange(n_train + n_val)
test_idx = np.arange(n_train + n_val, len(labels))
print(f"train {n_train} | val {n_val} | development pool {len(pool_idx)} | test {n_test}")

# %% 03 audit | integrity checks
# Check data type, pixel range, label range and blank images
pixel_std = np.array([img.std() for img in images])
BLANK_STD = 1.0
blank = pixel_std < BLANK_STD
integrity = pd.Series({
    "dtype": str(images.dtype), "pixel min": int(images.min()), "pixel max": int(images.max()),
    "labels outside range": int((~np.isin(labels, range(N_CLASSES))).sum()),
    "blank images (pool)": int(blank[pool_idx].sum()), "blank images (test)": int(blank[test_idx].sum())})
integrity.to_frame("result")

# %% 03 audit | exact duplicates
# Find pixel-identical images, and identical images that carry different labels
hashes = pd.Series([hashlib.md5(img.tobytes()).hexdigest() for img in images])
repeated = hashes.iloc[pool_idx].duplicated().to_numpy()
in_test = hashes.iloc[pool_idx].isin(set(hashes.iloc[test_idx])).to_numpy()
labels_per_hash = pd.Series(labels[pool_idx]).groupby(hashes.iloc[pool_idx].to_numpy()).nunique()
print("repeated copies inside pool:", repeated.sum())
print("pool images identical to a test image:", in_test.sum())
print("identical pool images with different labels:", (labels_per_hash > 1).sum())

# %% 03 audit | near-duplicates (report only)
# Difference hash: images with the same 64-bit pattern look alike, but may still be different cells
HASH_SIDE = 8
gray = torch.from_numpy(images).float().mean(dim=3).unsqueeze(1)
tiny = F.adaptive_avg_pool2d(gray, (HASH_SIDE, HASH_SIDE + 1)).squeeze(1)
dhash = pd.Series([bits.tobytes() for bits in (tiny[:, :, 1:] > tiny[:, :, :-1]).numpy()])
print("pool images sharing a hash with another pool image:", dhash.iloc[pool_idx].duplicated(keep=False).sum())
print("test images sharing a hash with a pool image:", dhash.iloc[test_idx].isin(set(dhash.iloc[pool_idx])).sum())

# %% 03 audit | apply cleaning rules
# Remove flagged images from the development pool; the test set stays as released
drop = blank[pool_idx] | repeated | in_test
cleaning = pd.Series({"pool before": len(pool_idx), "blank": int(blank[pool_idx].sum()),
                      "repeated copies": int(repeated.sum()), "identical to test": int(in_test.sum()),
                      "pool after": int((~drop).sum()), "test (unchanged)": len(test_idx)})
pool_idx = pool_idx[~drop]
train_ids, val_ids = np.intersect1d(train_ids, pool_idx), np.intersect1d(val_ids, pool_idx)
cleaning.to_csv(RESULTS_DIR / "cleaning_report.csv", header=["images"])
cleaning.to_frame("images")

# %% 04 EDA | class counts per split
# Count images of each class in cleaned train and validation data
counts = pd.DataFrame({
    "train": np.bincount(labels[train_ids], minlength=N_CLASSES),
    "val": np.bincount(labels[val_ids], minlength=N_CLASSES)}, index=CLASSES)
counts["total"] = counts.sum(axis=1)
counts["share"] = (counts["total"] / counts["total"].sum()).round(3)
counts.to_csv(RESULTS_DIR / "class_counts.csv")
print("imbalance ratio (largest / smallest class):", round(counts["total"].max() / counts["total"].min(), 2))
counts

# %% 04 EDA | class balance plot
# Show the class imbalance as a bar chart
counts[["train", "val"]].plot.barh(stacked=True)
plt.xlabel("images in cleaned development pool")
save_figure("class_counts")

# %% 04 EDA | sample images
# Show several random images from every class
N_SAMPLES = 6
sample_rng = np.random.default_rng(SEED)
fig, axes = plt.subplots(N_CLASSES, N_SAMPLES, figsize=(1.8 * N_SAMPLES, 1.8 * N_CLASSES))
for c in range(N_CLASSES):
    picks = sample_rng.choice(pool_idx[labels[pool_idx] == c], N_SAMPLES, replace=False)
    for ax, i in zip(axes[c], picks):
        ax.imshow(images[i])
        ax.set_xticks([])
        ax.set_yticks([])
    axes[c, 0].set_ylabel(CLASSES[c], rotation=0, ha="right")
save_figure("sample_images")

# %% 04 EDA | mean image per class
# Average all images of a class to see typical shape and colour
n_columns = 4
n_rows = int(np.ceil(N_CLASSES / n_columns))
fig, axes = plt.subplots(n_rows, n_columns, figsize=(10, 2.75 * n_rows))
for c, ax in enumerate(axes.flat):
    ax.imshow(images[pool_idx[labels[pool_idx] == c]].mean(axis=0) / 255)
    ax.set_title(CLASSES[c])
    ax.axis("off")
save_figure("mean_images")

# %% 04 EDA | image statistics table
# Measure brightness, contrast and colour of every pool image
channel_means = np.array([images[i].mean(axis=(0, 1)) for i in pool_idx])
image_stats = pd.DataFrame(channel_means, columns=["red", "green", "blue"])
image_stats["brightness"] = channel_means.mean(axis=1)
image_stats["contrast"] = pixel_std[pool_idx]
image_stats["class"] = [CLASSES[c] for c in labels[pool_idx]]
class_stats = image_stats.groupby("class").mean().round(1)
class_stats.to_csv(RESULTS_DIR / "image_statistics.csv")
class_stats

# %% 04 EDA | brightness and contrast plot
# Compare the spread of brightness and contrast between classes
fig, axes = plt.subplots(1, 2, figsize=(13, 4.5), sharey=True)
for ax, column in zip(axes, ["brightness", "contrast"]):
    ax.boxplot([image_stats.loc[image_stats["class"] == c, column] for c in CLASSES],
               tick_labels=CLASSES, orientation="horizontal")
    ax.set_xlabel(f"{column} (0-255 pixel scale)")
save_figure("brightness_contrast")

# %% 04 EDA | colour distribution
# Pixel histograms of the red, green and blue channels
sample_ids = sample_rng.choice(pool_idx, 500, replace=False)
for channel, (colour, style) in enumerate(zip(["red", "green", "blue"], ["-", "--", ":"])):
    plt.hist(images[sample_ids][..., channel].ravel(), bins=64, histtype="step", density=True,
             color=colour, linestyle=style, label=colour)
plt.xlabel("pixel value (500 random pool images)")
plt.ylabel("density")
plt.legend()
save_figure("colour_histograms")

# %% 04 EDA | 2D view of raw pixels
# PCA of small raw images: do classes already separate without a network?
flat = F.adaptive_avg_pool2d(torch.from_numpy(images[pool_idx]).permute(0, 3, 1, 2).float() / 255, 16).flatten(1)
points = PCA(n_components=2, random_state=SEED).fit_transform(flat.numpy())
fig, axes = plt.subplots(2, 4, figsize=(14, 6.5), sharex=True, sharey=True)
for c, ax in enumerate(axes.flat):
    ax.scatter(*points.T, s=2, color="lightgray")
    ax.scatter(*points[labels[pool_idx] == c].T, s=2, color="tab:blue")
    ax.set_title(CLASSES[c])
fig.supxlabel("principal component 1")
fig.supylabel("principal component 2")
save_figure("pca_raw_pixels")

# %% 05 knowledge base | rules from file
# domain knowledge written by hand in a CSV; sources and assumptions: research/knowledge_base.md
RULES = pd.read_csv(RULES_PATH, index_col="class").loc[CLASSES]
RULES

# %% 05 knowledge base | concepts from rules
# Collect the possible values of every concept
CONCEPTS = {
    name: sorted({v for rule in RULES[name] for v in rule.split("|") if v != "any"})
    for name in RULES.columns
}
CONCEPT_SIZES = [len(values) for values in CONCEPTS.values()]
CONCEPTS

# %% 05 knowledge base | rules to tensors
# Turn rules into masks and check every class rule is unique
masks = {
    name: torch.tensor([[rule == "any" or v in rule.split("|") for v in values] for rule in RULES[name]],
                       device=DEVICE)
    for name, values in CONCEPTS.items()
}
signature = torch.cat(list(masks.values()), dim=1)
n_distinct = len(signature.unique(dim=0))
assert n_distinct == N_CLASSES, "two classes share the same rule"
print("concept outputs:", sum(CONCEPT_SIZES), "| distinct class rules:", n_distinct)

# %% 05 neuro-symbolic | rule layer
# The symbolic layer: concept probabilities -> class scores
def rule_scores(concept_logits):
    # score of a class = sum over concepts of log P(an allowed value)
    scores = 0
    for logits, mask in zip(concept_logits.split(CONCEPT_SIZES, dim=1), masks.values()):
        log_p = logits.log_softmax(dim=1).unsqueeze(1)
        scores = scores + log_p.masked_fill(~mask, -torch.inf).logsumexp(dim=2)
    return scores

# %% 05 neuro-symbolic | losses and heads
# One loss per head; both heads share the same training loop
def neural_loss(output, y):
    return F.cross_entropy(output, y)


def nesy_loss(output, y):
    # second term: make the concepts of the true class likely
    scores = rule_scores(output)
    return F.cross_entropy(scores, y) - scores[torch.arange(len(y)), y].mean()


HEADS = {"neural": (N_CLASSES, neural_loss), "neurosymbolic": (sum(CONCEPT_SIZES), nesy_loss)}

# %% 06 training | augmentation
# Random flips and 90-degree turns: a blood cell has no fixed "up" direction
def augment(x):
    for change in (lambda t: t.flip(3), lambda t: t.flip(2), lambda t: t.transpose(2, 3)):
        pick = torch.rand(len(x), 1, 1, 1, device=x.device) < 0.5
        x = torch.where(pick, change(x), x)
    return x

# %% 06 training | training loop
# Train one model for the fixed number of epochs
def train(model, x, y, loss_fn, transform=None, after_epoch=None):
    optimizer = torch.optim.AdamW(model.parameters(), lr=LEARNING_RATE, weight_decay=WEIGHT_DECAY)
    for _ in range(EPOCHS):
        model.train()
        losses = []
        for batch in torch.randperm(len(y)).split(BATCH_SIZE):
            inputs = x[batch].to(DEVICE)
            if transform:
                inputs = transform(inputs)
            loss = loss_fn(model(inputs), y[batch].to(DEVICE))
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            losses.append(loss.item())
        if after_epoch:
            after_epoch(model.eval(), np.mean(losses))
    return model.eval()

# %% 06 training | prediction
# Predict in batches and turn outputs into class numbers
@torch.no_grad()
def forward_all(model, x):
    return torch.cat([model(batch.to(DEVICE)) for batch in x.split(EVAL_BATCH_SIZE)])


def to_classes(output, head):
    scores = output if head == "neural" else rule_scores(output.to(DEVICE)).cpu()
    return scores.argmax(1).numpy()

# %% 07 models | model names
# Build short model names and families from the settings
BACKBONES = {name.split(".")[0]: name for names in PRETRAINED_MODELS.values() for name in names}
FAMILY = {name.split(".")[0]: family for family, names in PRETRAINED_MODELS.items() for name in names}
PIXELS, SCRATCH, SCRATCH_AUG = "raw_pixels", "small_cnn", "small_cnn_augmented"
SOURCES = [PIXELS, SCRATCH, SCRATCH_AUG, *BACKBONES]
FAMILY.update({PIXELS: "Simple", SCRATCH: "CNN from scratch", SCRATCH_AUG: "CNN from scratch"})
pd.DataFrame({"model": SOURCES, "family": [FAMILY[s] for s in SOURCES]})

# %% 07 models | feature extractor
# Turn all images into feature vectors with one frozen backbone
params_millions = {}


@torch.no_grad()
def extract_features(short_name, model_name):
    net = timm.create_model(model_name, pretrained=True, num_classes=0).to(DEVICE).eval()
    cfg = timm.data.resolve_model_data_config(net)
    mean, std = (torch.tensor(cfg[k], device=DEVICE).view(1, 3, 1, 1) for k in ("mean", "std"))
    out = []
    for start in range(0, len(images), FEATURE_BATCH_SIZE):
        x = torch.from_numpy(images[start:start + FEATURE_BATCH_SIZE]).to(DEVICE).permute(0, 3, 1, 2) / 255
        x = F.interpolate(x, size=BACKBONE_IMAGE_SIZE, mode="bicubic", antialias=True)
        out.append(net((x - mean) / std).cpu())
    params_millions[short_name] = sum(p.numel() for p in net.parameters()) / 1e6
    return torch.cat(out)

# %% 07 models | extract features
# frozen pretrained weights: nothing is fitted on our data here
features = {}
for short_name, model_name in BACKBONES.items():
    features[short_name] = extract_features(short_name, model_name)
    print(f"{short_name}: features {tuple(features[short_name].shape)}, {params_millions[short_name]:.1f} M parameters")

# %% 07 models | simple inputs
# Prepare raw-pixel and small-CNN inputs
pixels = torch.from_numpy(images).permute(0, 3, 1, 2) / 255
features[PIXELS] = F.adaptive_avg_pool2d(pixels, PIXEL_IMAGE_SIZE).flatten(1)
small_images = F.adaptive_avg_pool2d(pixels, CNN_IMAGE_SIZE) - 0.5
y_all = torch.from_numpy(labels).long()
print(features[PIXELS].shape, small_images.shape)

# %% 07 models | small CNN
# Define a small CNN that is trained from scratch
def small_cnn(n_out):
    layers, channels = [], 3
    for width in CNN_CHANNELS:
        layers += [nn.Conv2d(channels, width, 3, padding=1), nn.BatchNorm2d(width), nn.ReLU(), nn.MaxPool2d(2)]
        channels = width
    final_size = CNN_IMAGE_SIZE // 2 ** len(CNN_CHANNELS)
    return nn.Sequential(*layers, nn.Flatten(), nn.Linear(channels * final_size ** 2, n_out))

# %% 07 models | augmentation preview
# One training image and random augmented versions of it
torch.manual_seed(SEED)
copies = augment(small_images[train_ids[:1]].repeat(6, 1, 1, 1))
fig, axes = plt.subplots(1, 7, figsize=(14, 2.3))
for ax, picture, title in zip(axes, [small_images[train_ids[0]], *copies], ["original"] + ["augmented"] * 6):
    ax.imshow((picture + 0.5).permute(1, 2, 0))
    ax.set_title(title)
    ax.axis("off")
save_figure("augmentation_preview")

# %% 07 models | inputs per model
# Give each model its inputs; scale with training rows only
def prepare(source, n_out, fit_ids, eval_ids):
    if source in (SCRATCH, SCRATCH_AUG):
        return small_cnn(n_out).to(DEVICE), small_images[fit_ids], small_images[eval_ids]
    x = features[source]
    # scaling statistics come from the training rows only
    mean, std = x[fit_ids].mean(0), x[fit_ids].std(0) + 1e-6
    model = nn.Linear(x.shape[1], n_out).to(DEVICE)
    return model, (x[fit_ids] - mean) / std, (x[eval_ids] - mean) / std

# %% 07 models | fit and predict
# Train one model and predict the evaluation rows
def fit_predict(source, head, fit_ids, eval_ids, history=None):
    torch.manual_seed(SEED)
    n_out, loss_fn = HEADS[head]
    model, x_fit, x_eval = prepare(source, n_out, fit_ids, eval_ids)

    def record(net, train_loss):
        output = forward_all(net, x_eval)
        history.append({"source": source, "head": head, "learning_rate": LEARNING_RATE, "train_loss": train_loss,
                        "val_loss": loss_fn(output, y_all[eval_ids].to(DEVICE)).item(),
                        "val_bal_acc": balanced_accuracy_score(labels[eval_ids], to_classes(output.cpu(), head))})

    transform = augment if source == SCRATCH_AUG else None
    train(model, x_fit, y_all[fit_ids], loss_fn, transform, None if history is None else record)
    return forward_all(model, x_eval).cpu()

# %% 08 train | all models
# Train every model on train and watch validation each epoch
history = []
for source in SOURCES:
    for head in HEADS:
        fit_predict(source, head, train_ids, val_ids, history)
        last = history[-1]
        print(f"{source:30s} {head:14s} epoch {EPOCHS}: train loss {last['train_loss']:.3f} | "
              f"val loss {last['val_loss']:.3f} | val balanced acc {last['val_bal_acc']:.3f}")

# %% 08 train | history table
# Per-epoch loss and validation score
curves = pd.DataFrame(history)
curves.insert(2, "epoch", curves.groupby(["source", "head"]).cumcount() + 1)
curves.to_csv(RESULTS_DIR / "training_history.csv", index=False)
curves

# %% 08 train | accuracy curves
# Validation score over the epochs
fig, axes = plt.subplots(1, len(HEADS), figsize=(13, 4.5), sharey=True)
for ax, head in zip(axes, HEADS):
    part = curves[curves["head"] == head].pivot(index="epoch", columns="source", values="val_bal_acc")[SOURCES]
    for i, source in enumerate(SOURCES):
        ax.plot(part.index, part[source], ["-", "--", "-.", ":"][i % 4], label=source)
    ax.set(title=f"{head} head", xlabel="epoch", ylabel="validation balanced accuracy")
axes[-1].legend(bbox_to_anchor=(1.02, 1), loc="upper left")
save_figure("accuracy_curves")

# %% 08 train | loss curves
# the two heads use different losses, so compare lines within one head only
grid = int(np.ceil(np.sqrt(len(SOURCES))))
for head in HEADS:
    fig, axes = plt.subplots(grid, grid, figsize=(11, 2.7 * grid), sharex=True)
    for ax, source in zip(axes.flat, SOURCES):
        part = curves[(curves["head"] == head) & (curves["source"] == source)]
        ax.plot(part["epoch"], part["train_loss"], label="train")
        ax.plot(part["epoch"], part["val_loss"], "--", label="validation")
        ax.set_title(source, fontsize=9)
    axes[0, 0].legend()
    fig.suptitle(f"{head} head: loss per epoch")
    fig.tight_layout()
    save_figure(f"loss_curves_{head}")

# %% 09 cross-validation | metrics
# The three scores used everywhere
def metrics(y_true, y_hat):
    return {"balanced_accuracy": balanced_accuracy_score(y_true, y_hat),
            "macro_f1": f1_score(y_true, y_hat, average="macro"),
            "accuracy": accuracy_score(y_true, y_hat)}

# %% 09 cross-validation | run
# Repeated cross-validation on the cleaned development pool
cv = RepeatedStratifiedKFold(n_splits=N_FOLDS, n_repeats=N_REPEATS, random_state=SEED)
rows = []
for fold, (tr, va) in enumerate(cv.split(pool_idx, labels[pool_idx])):
    tr, va = pool_idx[tr], pool_idx[va]
    majority = np.full(len(va), np.bincount(labels[tr]).argmax())
    rows.append({"source": "majority_class", "head": "baseline", "fold": fold, **metrics(labels[va], majority)})
    for source in SOURCES:
        for head in HEADS:
            y_hat = to_classes(fit_predict(source, head, tr, va), head)
            rows.append({"source": source, "head": head, "fold": fold, **metrics(labels[va], y_hat)})
    print("finished fold", fold + 1, "of", cv.get_n_splits())
cv_scores = pd.DataFrame(rows)
cv_scores.to_csv(RESULTS_DIR / "cv_scores.csv", index=False)

# %% 09 cross-validation | corrected interval
# Confidence interval for repeated cross-validation scores
def corrected_ci(values):
    # variance is inflated because CV training sets overlap
    values = np.asarray(values)
    test_train_ratio = 1 / (N_FOLDS - 1)
    t_value = stats.t.ppf(0.5 + CONFIDENCE / 2, len(values) - 1)
    half = t_value * np.sqrt((1 / len(values) + test_train_ratio) * values.var(ddof=1))
    return values.mean(), values.mean() - half, values.mean() + half

# %% 09 cross-validation | summary
# Mean score with corrected confidence interval
summary = pd.DataFrame(
    [[source, head, *corrected_ci(g["balanced_accuracy"]), g["macro_f1"].mean(), g["accuracy"].mean()]
     for (source, head), g in cv_scores.groupby(["source", "head"], sort=False)],
    columns=["source", "head", "bal_acc", "ci_low", "ci_high", "macro_f1", "accuracy"],
)
summary.to_csv(RESULTS_DIR / "cv_summary.csv", index=False)
summary.sort_values("bal_acc", ascending=False).round(4)

# %% 09 cross-validation | comparison plot
# Compare all models and both heads
table = summary[summary["head"] != "baseline"].pivot(index="source", columns="head", values="bal_acc").loc[SOURCES]
table.plot.barh(figsize=(8, 6))
plt.xlabel(f"balanced accuracy (mean of {cv.get_n_splits()} CV folds)")
plt.legend(bbox_to_anchor=(1.02, 1), loc="upper left")
save_figure("cv_comparison")

# %% 10 hypotheses | paired comparison
# Compare two models fold by fold
wide = cv_scores.pivot(index="fold", columns=["source", "head"], values="balanced_accuracy")


def compare(label, a, b, threshold):
    mean, low, high = corrected_ci(wide[a] - wide[b])
    return {"test": label, "difference": mean, "ci_low": low, "ci_high": high, "supported": low > threshold}

# %% 10 hypotheses | results
# Test the pre-written hypotheses H1 to H4
tests = [compare(f"H1 {s} - {PIXELS}", (s, "neural"), (PIXELS, "neural"), 0) for s in BACKBONES]
tests += [compare(f"H2 {s}: neurosymbolic - neural", (s, "neurosymbolic"), (s, "neural"), -NI_MARGIN)
          for s in BACKBONES]
tests.append(compare(f"H3 {H3_NEW} - {H3_REFERENCE}", (H3_NEW, "neural"), (H3_REFERENCE, "neural"), 0))
tests.append(compare("H4 augmentation - no augmentation", (SCRATCH_AUG, "neural"), (SCRATCH, "neural"), 0))
tests = pd.DataFrame(tests)
tests.to_csv(RESULTS_DIR / "hypothesis_tests.csv", index=False)
tests.round(4)

# %% 11 final test | evaluate once
# Fit on the whole pool and score the test set one time
y_test = labels[test_idx]
outputs, preds, test_rows = {}, {}, []
for source in SOURCES:
    for head in HEADS:
        outputs[source, head] = fit_predict(source, head, pool_idx, test_idx)
        preds[source, head] = to_classes(outputs[source, head], head)
        test_rows.append({"source": source, "head": head, **metrics(y_test, preds[source, head])})
y_true, test_table = y_test, pd.DataFrame(test_rows)

# %% 11 final test | results
# Test scores of all models
test_table.to_csv(RESULTS_DIR / "test_results.csv", index=False)
test_table.sort_values("balanced_accuracy", ascending=False).round(4)

# %% 12 analysis | choose models by CV
# Pick the best model per head from CV, not from test
ranked = summary.sort_values("bal_acc", ascending=False)
best = {head: ranked[ranked["head"] == head]["source"].iloc[0] for head in HEADS}
best

# %% 12 analysis | confusion matrices
# Where the chosen models make mistakes
fig, axes = plt.subplots(1, len(best), figsize=(16, 6))
for ax, (head, source) in zip(axes, best.items()):
    ConfusionMatrixDisplay.from_predictions(
        y_true, preds[source, head], display_labels=CLASSES, xticks_rotation=90, ax=ax, colorbar=False)
    ax.set_title(f"{source} | {head}")
plt.tight_layout()
save_figure("confusion_matrices")

# %% 12 analysis | per-class recall
# Share of each class that is found correctly
recall = pd.DataFrame(
    {f"{head}: {source}": recall_score(y_true, preds[source, head], average=None) for head, source in best.items()},
    index=CLASSES)
recall.to_csv(RESULTS_DIR / "per_class_recall.csv")
recall.plot.barh(figsize=(8, 5))
plt.xlabel("test recall")
plt.legend(bbox_to_anchor=(1.02, 1), loc="upper left")
save_figure("per_class_recall")
recall.round(3)

# %% 12 analysis | classification report
# Precision, recall and F1 of every class for the neural model chosen by CV
text = classification_report(y_true, preds[best["neural"], "neural"], target_names=CLASSES, output_dict=True)
class_report = pd.DataFrame(text).T
class_report.to_csv(RESULTS_DIR / "classification_report.csv")
class_report.round(3)

# %% 12 analysis | most confused pairs
# Which true class is most often mistaken for which other class
matrix = confusion_matrix(y_true, preds[best["neural"], "neural"])
pairs = pd.DataFrame([(CLASSES[i], CLASSES[j], matrix[i, j]) for i in range(N_CLASSES)
                      for j in range(N_CLASSES) if i != j], columns=["true", "predicted", "images"])
pairs = pairs.sort_values("images", ascending=False).head(8)
pairs.to_csv(RESULTS_DIR / "confused_pairs.csv", index=False)
pairs

# %% 13 explain | read the concepts
# Concept probabilities behind each neuro-symbolic prediction
nesy_source = best["neurosymbolic"]
concept_logits = outputs[nesy_source, "neurosymbolic"]
probs = {name: part.softmax(1) for name, part in zip(CONCEPTS, concept_logits.split(CONCEPT_SIZES, dim=1))}


def explain(i):
    return "\n".join(f"{name} = {CONCEPTS[name][p[i].argmax()]} ({p[i].max().item():.2f})" for name, p in probs.items())

# %% 13 explain | choose examples
# Pick random correct and wrong predictions
y_nesy = preds[nesy_source, "neurosymbolic"]
rng = np.random.default_rng(SEED)
groups = [np.flatnonzero(y_nesy == y_true), np.flatnonzero(y_nesy != y_true)]
chosen = [i for group in groups for i in rng.choice(group, min(N_EXAMPLES, len(group)), replace=False)]
print("correct:", len(groups[0]), "| wrong:", len(groups[1]))

# %% 13 explain | show examples
# Show images with the concepts the model reports
fig, axes = plt.subplots(len(groups), N_EXAMPLES, figsize=(3.5 * N_EXAMPLES, 4 * len(groups)))
for ax in axes.flat:
    ax.axis("off")
for ax, i in zip(axes.flat, chosen):
    ax.imshow(images[test_idx[i]])
    ax.set_title(f"true: {CLASSES[y_true[i]]}\nrule says: {CLASSES[y_nesy[i]]}\n{explain(i)}", fontsize=8)
plt.tight_layout()
save_figure("explanations")

# %% 14 report | model comparison
# One final table with all models
report = summary.merge(test_table, on=["source", "head"], how="left", suffixes=("_cv", "_test"))
report.insert(1, "family", report["source"].map(FAMILY).fillna("Baseline"))
report["backbone_params_M"] = report["source"].map(params_millions).round(1)
report = report.sort_values("bal_acc", ascending=False)
report.to_csv(RESULTS_DIR / "model_comparison.csv", index=False)
report.round(4)

# %% 14 report | versions
# Library versions for reproducibility
for lib in [torch, timm, sklearn, np, pd]:
    print(lib.__name__, lib.__version__)
print("python", sys.version.split()[0], "| device", DEVICE)
