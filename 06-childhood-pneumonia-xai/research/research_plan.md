# Pre-specified Research Plan (Stage 1: Secondary Pediatric Chest X-Ray Benchmark)

## Stage Framing
- **Stage 1 (Current, Secondary):** Train, compare, and explain 7 models (1 baseline + 6 deep learning architectures spanning CNNs and Vision Transformers) on `andrewmvd/pediatric-pneumonia-chest-xray` (Kermany et al., 2018).
- **Stage 2 (Future, Primary):** Validate the best Stage 1 model and XAI pipeline on locally collected **1–3 year old** primary chest X-ray data placed in `data/primary/`.

## Research Question
Which modern deep-learning architecture (from scratch CNN, residual/dense/modern CNNs, and Vision Transformers) achieves the highest leakage-aware balanced accuracy on pediatric chest X-ray pneumonia detection, and do Grad-CAM (for CNNs) and Input-Gradient Saliency (for Transformers) highlight clinically plausible lung regions?

## Candidate Models (Same Split, Transforms, Budget: `EPOCHS = 8`, `SEED = 42`)
1. `Majority baseline` (predicts majority class `PNEUMONIA`)
2. `SimpleCNN` (3-block CNN trained from scratch at `224×224`)
3. `ResNet-18` (`resnet18.a1_in1k`, pretrained CNN)
4. `DenseNet-121` (`densenet121.ra_in1k`, pretrained medical-imaging CNN)
5. `ConvNeXt-Tiny` (`convnext_tiny.fb_in22k_ft_in1k`, modern pretrained ConvNet)
6. `ViT-Small` (`vit_small_patch16_224.augreg_in21k_ft_in1k`, Vision Transformer)
7. `Swin-Tiny` (`swin_tiny_patch4_window7_224.ms_in1k`, Hierarchical Vision Transformer)

## Protocol & Metrics
- **Deduplication & Grouping:** Remove exact MD5 duplicates from `train` and any `train` copy of a `test` image; split cleaned `train` 85/15 into `train`/`val` using `StratifiedGroupKFold` grouped by patient/scan ID (`SEED = 42`).
- **Preprocessing & Imbalance:** Resize to `224×224`, RGB conversion, ImageNet normalization, light train-only augmentation (`RandomHorizontalFlip`, `RandomRotation(7)`), and class-weighted `CrossEntropyLoss` computed from `train` only.
- **Model Selection & Final Test:** Select best epoch per model by `val` balanced accuracy; evaluate the best checkpoint of all models **once** on the official `test` set (`624` images).
- **Primary Metric:** Balanced accuracy (`Macro-F1`, `Sensitivity`, `Specificity`, `ROC-AUC`, `PR-AUC`, and inference latency as secondary).
- **XAI:** Grad-CAM for the best CNN (`ResNet-18` / `DenseNet-121` / `ConvNeXt-Tiny`) and Input-Gradient Saliency for the best Vision Transformer (`ViT-Small` / `Swin-Tiny`) on sample `NORMAL`, `PNEUMONIA`, and misclassified test X-rays.
