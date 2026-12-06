# %% [markdown]
# ### Step 1: Import Libraries

# %%
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import random
import time

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from PIL import Image, UnidentifiedImageError
from sklearn.metrics import (ConfusionMatrixDisplay, PrecisionRecallDisplay, average_precision_score,
                             balanced_accuracy_score, confusion_matrix, f1_score, roc_auc_score)
from sklearn.model_selection import StratifiedGroupKFold
import timm
import torch
from torch import nn
from torch.utils.data import DataLoader, Dataset
from torchvision import transforms

# %% [markdown]
# ### Step 2: Settings & Dynamic Device

# %%
SEED = 42
IMG_SIZE = 224
BATCH_SIZE = 64
EPOCHS = 4
LR = 3e-4
DATA_DIR = Path("../data/secondary/Pediatric Chest X-ray Pneumonia")
RESULTS = Path("../results")
RESULTS.mkdir(exist_ok=True)
DEVICE = "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"
assert DATA_DIR.exists(), f"Dataset folder not found: {DATA_DIR}"
print("Using device:", DEVICE)

# %% [markdown]
# ### Step 3: Set Random Seeds & Plot Style

# %%
random.seed(SEED)
np.random.seed(SEED)
torch.manual_seed(SEED)
plt.rcParams.update({"figure.dpi": 110, "savefig.dpi": 150, "axes.spines.top": False, "axes.spines.right": False})

# %% [markdown]
# ### Step 4: Discover Classes Dynamically From Folders

# %%
CLASSES = sorted(d.name for d in (DATA_DIR / "train").iterdir() if d.is_dir())
CLASS_TO_IDX = {name: i for i, name in enumerate(CLASSES)}
print("Discovered classes:", CLASSES)
assert len(CLASSES) == 2, f"Expected 2 classes, found {CLASSES}"

# %% [markdown]
# ### Step 5: Scan Images & Verify Readability (Error Handling)

# %%
def patient_group(path):
    stem = path.stem
    return stem.split("_")[0] if "_" in stem else stem.rsplit("-", 1)[0]

rows, corrupted = [], []
for split_dir in sorted(d for d in DATA_DIR.iterdir() if d.is_dir()):
    for cls in CLASSES:
        for p in sorted((split_dir / cls).glob("*")):
            if p.suffix.lower() not in (".jpeg", ".jpg", ".png"):
                continue
            try:
                with Image.open(p) as im:
                    im.verify()
                rows.append({"path": str(p), "split": split_dir.name, "label": CLASS_TO_IDX[cls],
                             "cls": cls, "group": patient_group(p), "md5": hashlib.md5(p.read_bytes()).hexdigest()})
            except (OSError, UnidentifiedImageError) as err:
                corrupted.append((str(p), str(err)))
print("Valid images:", len(rows), "| Corrupted skipped:", len(corrupted))

# %% [markdown]
# ### Step 6: Remove Exact Duplicates & Overlap Between Train and Test

# %%
df_all = pd.DataFrame(rows)
test_df = df_all[df_all["split"] == "test"].reset_index(drop=True)
train_raw = df_all[df_all["split"] == "train"].copy()
train_clean = train_raw[~train_raw["md5"].isin(set(test_df["md5"]))].drop_duplicates("md5").reset_index(drop=True)
print("Train raw:", len(train_raw), "| Train clean:", len(train_clean), "| Test:", len(test_df))

# %% [markdown]
# ### Step 7: Patient-Grouped Train / Validation Split

# %%
sgkf = StratifiedGroupKFold(n_splits=6, shuffle=True, random_state=SEED)
tr_idx, va_idx = next(sgkf.split(train_clean, train_clean["label"], train_clean["group"]))
train_df = train_clean.iloc[tr_idx].reset_index(drop=True)
val_df = train_clean.iloc[va_idx].reset_index(drop=True)

split_rows = []
for sp_name, frame in [("train", train_df), ("val", val_df), ("test", test_df)]:
    row = {"split": sp_name, "images": len(frame)}
    for idx, cls in enumerate(CLASSES):
        row[cls] = int((frame["label"] == idx).sum())
    split_rows.append(row)
split_df = pd.DataFrame(split_rows)
split_df.to_csv(RESULTS / "table_01_split_summary.csv", index=False)
split_df

# %% [markdown]
# ### Step 8: EDA Plot 1 — Class Balance (Train Only)

# %%
train_df["cls"].value_counts().reindex(CLASSES).plot.bar(color=["#64748b", "#2563eb"], figsize=(5, 3.5))
plt.title("Train class counts")
plt.ylabel("Images")
plt.xticks(rotation=0)
plt.savefig(RESULTS / "fig_01_class_counts.png", bbox_inches="tight")
plt.show()

# %% [markdown]
# ### Step 9: EDA Plot 2 — Sample X-Ray Images Per Class

# %%
fig, ax = plt.subplots(len(CLASSES), 3, figsize=(9, 5.5))
for r, cls in enumerate(CLASSES):
    sub = train_df[train_df["cls"] == cls].head(3)
    for c, (_, row) in enumerate(sub.iterrows()):
        ax[r, c].imshow(Image.open(row["path"]).convert("L"), cmap="gray")
        ax[r, c].set_title(cls)
        ax[r, c].axis("off")
plt.tight_layout()
plt.savefig(RESULTS / "fig_02_sample_images.png", bbox_inches="tight")
plt.show()

# %% [markdown]
# ### Step 10: EDA Plot 3 — Pixel Brightness Distribution (Train Sample)

# %%
bright = train_df.sample(min(400, len(train_df)), random_state=SEED)
bright["mean_px"] = [np.array(Image.open(p).convert("L")).mean() for p in bright["path"]]
for cls, col in zip(CLASSES, ["#64748b", "#2563eb"]):
    bright.loc[bright["cls"] == cls, "mean_px"].plot.hist(bins=20, alpha=0.55, label=cls, color=col)
plt.title("Image brightness distribution (train)")
plt.xlabel("Mean pixel intensity (0-255)")
plt.legend()
plt.savefig(RESULTS / "fig_03_image_brightness.png", bbox_inches="tight")
plt.show()

# %% [markdown]
# ### Step 11: Pre-Resize Images & Build DataLoaders

# %%
MEAN, STD = [0.485, 0.456, 0.406], [0.229, 0.224, 0.225]
train_tf = transforms.Compose([transforms.RandomHorizontalFlip(), transforms.RandomRotation(7), transforms.ToTensor(), transforms.Normalize(MEAN, STD)])
eval_tf = transforms.Compose([transforms.ToTensor(), transforms.Normalize(MEAN, STD)])

class XRayDataset(Dataset):
    def __init__(self, frame, tf):
        with ThreadPoolExecutor() as ex:
            self.imgs = list(ex.map(lambda p: Image.open(p).convert("RGB").resize((IMG_SIZE, IMG_SIZE)), frame["path"]))
        self.labels, self.tf = frame["label"].tolist(), tf
    def __len__(self):
        return len(self.imgs)
    def __getitem__(self, idx):
        return self.tf(self.imgs[idx]), self.labels[idx]

# %%
train_loader = DataLoader(XRayDataset(train_df, train_tf), batch_size=BATCH_SIZE, shuffle=True)
val_loader = DataLoader(XRayDataset(val_df, eval_tf), batch_size=BATCH_SIZE, shuffle=False)
test_loader = DataLoader(XRayDataset(test_df, eval_tf), batch_size=BATCH_SIZE, shuffle=False)
counts = train_df["label"].value_counts().sort_index().values
class_weights = torch.tensor(counts.sum() / (len(CLASSES) * counts), dtype=torch.float32, device=DEVICE)
print("Class weights:", class_weights.cpu().numpy().round(3))

# %% [markdown]
# ### Step 12: Define Custom Baseline CNN & Modern Pretrained Models

# %%
class SimpleCNN(nn.Module):
    def __init__(self, n_classes):
        super().__init__()
        self.features = nn.Sequential(
            nn.Conv2d(3, 16, 3, padding=1), nn.ReLU(), nn.MaxPool2d(2),
            nn.Conv2d(16, 32, 3, padding=1), nn.ReLU(), nn.MaxPool2d(2),
            nn.Conv2d(32, 64, 3, padding=1), nn.ReLU(), nn.AdaptiveAvgPool2d(1),
        )
        self.head = nn.Linear(64, n_classes)
    def forward(self, x):
        return self.head(self.features(x).flatten(1))

# %%
MODEL_SPECS = {
    "SimpleCNN": "scratch",
    "ResNet-18": "resnet18.a1_in1k",
    "DenseNet-121": "densenet121.ra_in1k",
    "ConvNeXt-Tiny": "convnext_tiny.fb_in22k_ft_in1k",
    "ViT-Small": "vit_small_patch16_224.augreg_in21k_ft_in1k",
    "Swin-Tiny": "swin_tiny_patch4_window7_224.ms_in1k",
}

def build_model(name):
    if MODEL_SPECS[name] == "scratch":
        return SimpleCNN(len(CLASSES)).to(DEVICE)
    net = timm.create_model(MODEL_SPECS[name], pretrained=True, num_classes=len(CLASSES))
    params = list(net.parameters())
    for p in params[:-20]:
        p.requires_grad = False
    return net.to(DEVICE)

# %% [markdown]
# ### Step 13: Train & Validate All 6 Deep Learning Models

# %%
def predict_loader(net, loader):
    net.eval()
    probs, ys = [], []
    with torch.no_grad():
        for x, y in loader:
            probs.append(torch.softmax(net(x.to(DEVICE)), dim=1)[:, 1].cpu().numpy())
            ys.append(y.numpy())
    return np.concatenate(ys), np.concatenate(probs)

# %%
def train_one(name):
    net = build_model(name)
    opt = torch.optim.AdamW([p for p in net.parameters() if p.requires_grad], lr=LR, weight_decay=1e-2)
    loss_fn = nn.CrossEntropyLoss(weight=class_weights)
    best_bal, best_state, hist = -1.0, None, []
    for ep in range(1, EPOCHS + 1):
        net.train()
        for x, y in train_loader:
            opt.zero_grad()
            loss_fn(net(x.to(DEVICE)), y.to(DEVICE)).backward()
            opt.step()
        yv, pv = predict_loader(net, val_loader)
        bal = balanced_accuracy_score(yv, (pv >= 0.5).astype(int))
        hist.append({"model": name, "epoch": ep, "val_bal_acc": bal})
        if bal > best_bal:
            best_bal, best_state = bal, {k: v.cpu().clone() for k, v in net.state_dict().items()}
    print(f"{name}: best val bal_acc = {best_bal:.4f}")
    return best_state, hist

# %%
best_states, all_hist = {}, []
for mname in MODEL_SPECS:
    st, h = train_one(mname)
    best_states[mname] = st
    all_hist.extend(h)
hist_df = pd.DataFrame(all_hist)
hist_df.to_csv(RESULTS / "table_02_training_history.csv", index=False)

# %% [markdown]
# ### Step 14: Plot Validation Learning Curves

# %%
hist_df.pivot(index="epoch", columns="model", values="val_bal_acc").plot(marker="o", figsize=(8, 4))
plt.title("Validation balanced accuracy per epoch")
plt.ylabel("Balanced accuracy")
plt.savefig(RESULTS / "fig_04_val_curves.png", bbox_inches="tight")
plt.show()

# %% [markdown]
# ### Step 15: Final Test Evaluation With 95% Bootstrap CI

# %%
def bootstrap_bal_acc_ci(yt, yp, n_boot=1000):
    rng = np.random.default_rng(SEED)
    vals = [balanced_accuracy_score(yt[i], yp[i]) for i in (rng.integers(0, len(yt), len(yt)) for _ in range(n_boot))]
    return np.percentile(vals, [2.5, 97.5])

def eval_metrics(name, yt, pt, ms):
    yp = (pt >= 0.5).astype(int)
    tn, fp, fn, tp = confusion_matrix(yt, yp).ravel()
    lo, hi = bootstrap_bal_acc_ci(yt, yp)
    return {
        "model": name, "balanced_accuracy": balanced_accuracy_score(yt, yp), "ci_low": lo, "ci_high": hi,
        "macro_f1": f1_score(yt, yp, average="macro"), "sensitivity": tp / (tp + fn),
        "specificity": tn / (tn + fp), "roc_auc": roc_auc_score(yt, pt),
        "pr_auc": average_precision_score(yt, pt), "ms_per_img": ms,
    }

# %%
test_rows, test_probs = [], {}
yt_base = test_df["label"].values
maj_cls = int(train_df["label"].mode()[0])
test_rows.append(eval_metrics("Majority baseline", yt_base, np.full(len(yt_base), float(maj_cls)), 0.0))
for mname in MODEL_SPECS:
    net = build_model(mname)
    net.load_state_dict(best_states[mname])
    t0 = time.perf_counter()
    yt, pt = predict_loader(net, test_loader)
    ms = (time.perf_counter() - t0) * 1000 / len(yt)
    test_rows.append(eval_metrics(mname, yt, pt, ms))
    test_probs[mname] = pt
test_table = pd.DataFrame(test_rows).sort_values("balanced_accuracy", ascending=False)
test_table.round(4).to_csv(RESULTS / "table_03_test_comparison.csv", index=False)
test_table.round(4)

# %% [markdown]
# ### Step 16: Plot Model Comparison (With 95% CI Error Bars)

# %%
plot_df = test_table.iloc[::-1]
err = np.vstack([plot_df["balanced_accuracy"] - plot_df["ci_low"], plot_df["ci_high"] - plot_df["balanced_accuracy"]])
plt.figure(figsize=(8, 4.2))
plt.barh(plot_df["model"], plot_df["balanced_accuracy"], xerr=err, color="#2563eb", capsize=3)
plt.title("Test balanced accuracy with 95% bootstrap CI")
plt.xlabel("Balanced accuracy")
plt.xlim(0.4, 1.02)
plt.savefig(RESULTS / "fig_05_model_comparison.png", bbox_inches="tight")
plt.show()

# %% [markdown]
# ### Step 17: Confusion Matrix & Precision-Recall Curve (Separated)

# %%
best_model = test_table.iloc[0]["model"]
best_prob = test_probs[best_model]
ConfusionMatrixDisplay.from_predictions(yt_base, (best_prob >= 0.5).astype(int), display_labels=CLASSES, colorbar=False)
plt.title(f"Confusion matrix ({best_model})")
plt.savefig(RESULTS / "fig_06_best_cm.png", bbox_inches="tight")
plt.show()

# %%
PrecisionRecallDisplay.from_predictions(yt_base, best_prob, name=best_model)
plt.title(f"Precision-Recall curve ({best_model})")
plt.savefig(RESULTS / "fig_07_best_pr_curve.png", bbox_inches="tight")
plt.show()

# %% [markdown]
# ### Step 18: Explainable AI — Grad-CAM (Best CNN) & Saliency (Best Transformer)

# %%
cnn_candidates = ["ResNet-18", "DenseNet-121", "ConvNeXt-Tiny"]
vit_candidates = ["ViT-Small", "Swin-Tiny"]
best_cnn = test_table[test_table["model"].isin(cnn_candidates)].iloc[0]["model"]
best_vit = test_table[test_table["model"].isin(vit_candidates)].iloc[0]["model"]
print("Best CNN:", best_cnn, "| Best Transformer:", best_vit)

# %%
def grad_cam(net, layer, x_1):
    acts, grads = [], []
    h1 = layer.register_forward_hook(lambda _, __, o: acts.append(o))
    h2 = layer.register_full_backward_hook(lambda _, __, g: grads.append(g[0]))
    out = net(x_1)
    net.zero_grad()
    out[0, 1].backward()
    h1.remove(); h2.remove()
    w = grads[0].mean(dim=(2, 3), keepdim=True)
    cam = torch.relu((w * acts[0]).sum(dim=1)).squeeze().detach().cpu().numpy()
    return (cam - cam.min()) / (cam.max() - cam.min() + 1e-8)

def vit_saliency(net, x_1):
    x_in = x_1.clone().detach().requires_grad_(True)
    out = net(x_in)
    net.zero_grad()
    out[0, 1].backward()
    sal = x_in.grad.abs().max(dim=1)[0].squeeze().detach().cpu().numpy()
    return (sal - sal.min()) / (sal.max() - sal.min() + 1e-8)

# %%
cnn_net = build_model(best_cnn); cnn_net.load_state_dict(best_states[best_cnn]); cnn_net.eval()
vit_net = build_model(best_vit); vit_net.load_state_dict(best_states[best_vit]); vit_net.eval()
for p in cnn_net.parameters(): p.requires_grad = True
target_layer = {"ResNet-18": cnn_net.layer4, "DenseNet-121": cnn_net.features, "ConvNeXt-Tiny": cnn_net.stages[-1]}[best_cnn]
pick = [test_df[test_df["label"] == 0].index[0], test_df[test_df["label"] == 1].index[0], test_df[test_df["label"] == 1].index[5]]
err_idx = np.where((yt_base != (test_probs[best_cnn] >= 0.5).astype(int)))[0]
if len(err_idx) > 0: pick.append(int(err_idx[0]))

# %%
fig, ax = plt.subplots(len(pick), 3, figsize=(9.5, 3 * len(pick)))
for r, idx in enumerate(pick):
    img = Image.open(test_df.loc[idx, "path"]).convert("RGB").resize((IMG_SIZE, IMG_SIZE))
    x_1 = eval_tf(img).unsqueeze(0).to(DEVICE)
    cam = np.array(Image.fromarray(grad_cam(cnn_net, target_layer, x_1)).resize((IMG_SIZE, IMG_SIZE)))
    sal = vit_saliency(vit_net, x_1)
    p_cnn = test_probs[best_cnn][idx]
    ax[r, 0].imshow(img); ax[r, 0].set_title(f"True: {test_df.loc[idx, 'cls']} (p={p_cnn:.2f})"); ax[r, 0].axis("off")
    ax[r, 1].imshow(img); ax[r, 1].imshow(cam, cmap="jet", alpha=0.45); ax[r, 1].set_title(f"{best_cnn} Grad-CAM"); ax[r, 1].axis("off")
    ax[r, 2].imshow(img); ax[r, 2].imshow(sal, cmap="hot", alpha=0.45); ax[r, 2].set_title(f"{best_vit} Saliency"); ax[r, 2].axis("off")
plt.tight_layout()
plt.savefig(RESULTS / "fig_08_xai_explanations.png", bbox_inches="tight")
plt.show()

# %% [markdown]
# ### Step 19: Quantitative XAI Faithfulness (Masking Top-20% Pixels vs Random)

# %%
pos_indices = test_df[test_df["label"] == 1].index[:25]
rng = np.random.default_rng(SEED)
faith_rows = []
for idx in pos_indices:
    img = Image.open(test_df.loc[idx, "path"]).convert("RGB").resize((IMG_SIZE, IMG_SIZE))
    x_1 = eval_tf(img).unsqueeze(0).to(DEVICE)
    cam = np.array(Image.fromarray(grad_cam(cnn_net, target_layer, x_1)).resize((IMG_SIZE, IMG_SIZE)))
    sal = vit_saliency(vit_net, x_1)
    with torch.no_grad():
        p0_cnn = torch.softmax(cnn_net(x_1), dim=1)[0, 1].item()
        p0_vit = torch.softmax(vit_net(x_1), dim=1)[0, 1].item()
    mask_cam = torch.tensor(cam >= np.quantile(cam, 0.8), device=DEVICE)
    mask_sal = torch.tensor(sal >= np.quantile(sal, 0.8), device=DEVICE)
    mask_rnd = torch.tensor(rng.random((IMG_SIZE, IMG_SIZE)) >= 0.8, device=DEVICE)
    with torch.no_grad():
        x_cam = x_1.masked_fill(mask_cam, 0.0)
        x_rnd = x_1.masked_fill(mask_rnd, 0.0)
        x_sal = x_1.masked_fill(mask_sal, 0.0)
        faith_rows.append({
            "cnn_drop_gradcam": p0_cnn - torch.softmax(cnn_net(x_cam), dim=1)[0, 1].item(),
            "cnn_drop_random": p0_cnn - torch.softmax(cnn_net(x_rnd), dim=1)[0, 1].item(),
            "vit_drop_saliency": p0_vit - torch.softmax(vit_net(x_sal), dim=1)[0, 1].item(),
            "vit_drop_random": p0_vit - torch.softmax(vit_net(x_rnd), dim=1)[0, 1].item(),
        })
faith_df = pd.DataFrame(faith_rows).agg(["mean", "std"]).T.round(4)
faith_df.to_csv(RESULTS / "table_04_xai_faithfulness.csv")
faith_df

# %%
faith_df["mean"].plot.barh(xerr=faith_df["std"], color=["#2563eb", "#94a3b8", "#ea580c", "#94a3b8"], capsize=3, figsize=(7.5, 3.5))
plt.title("XAI faithfulness: probability drop when masking top 20% pixels")
plt.xlabel("Drop in predicted positive probability (higher = more faithful)")
plt.savefig(RESULTS / "fig_09_xai_faithfulness.png", bbox_inches="tight")
plt.show()
