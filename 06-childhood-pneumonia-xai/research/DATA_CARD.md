# Data Card: Pediatric Pneumonia Chest X-Ray (Stage 1 Secondary Dataset)

This dataset is stored read-only in `data/secondary/Pediatric Chest X-ray Pneumonia/`.

## Provenance

| Item | Value |
|---|---|
| Kaggle Dataset | `andrewmvd/pediatric-pneumonia-chest-xray` |
| URL | <https://www.kaggle.com/datasets/andrewmvd/pediatric-pneumonia-chest-xray> |
| Original Paper | Kermany et al. (2018), *Cell*, 172(5):1122–1131, DOI `10.1016/j.cell.2018.02.010` |
| Licence | Attribution 4.0 International (CC BY 4.0) |
| Cohort | Pediatric patients (ages **1–5 years** in Kermany et al., 2018), Guangzhou Women and Children's Medical Center |
| Official Splits | `train`: 5,232 images (`NORMAL`: 1,349; `PNEUMONIA`: 3,883); `test`: 624 images (`NORMAL`: 234; `PNEUMONIA`: 390) |

## Known Issues & Scope Limits

1. **Age granularity (1–5 vs 1–3 years):** The secondary dataset covers pediatric patients aged **1–5 years**, without per-image age metadata. Narrowing strictly to **1–3 years** requires **Stage 2 (Primary clinical data)** in `data/primary/`.
2. **Class imbalance:** The official `train` folder is 74.2% `PNEUMONIA` vs 25.8% `NORMAL`. Class-weighted loss and `balanced_accuracy` / `Macro-F1` / `PR-AUC` are required instead of plain accuracy alone.
3. **Exact duplicate images:** 30 exact MD5 duplicate image groups exist across the archive; exact duplicates inside `train` and any `train` copies matching `test` must be removed before training.
4. **Patient-grouped scans:** Pneumonia filenames encode patient IDs (`person128_bacteria_606.jpeg`); `train`→`val` splitting must group by patient/scan ID to avoid patient leakage.
5. **Not a clinical diagnostic tool:** This Stage 1 benchmark is for educational ML/XAI comparison only.
