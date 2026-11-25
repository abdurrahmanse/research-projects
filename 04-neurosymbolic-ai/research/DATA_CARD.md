# Data card: BloodMNIST (128 px)

This card sits in `research/` because the repository guard blocks writes inside `data/`.

| Item | Value |
|---|---|
| File | `data/raw/bloodmnist_128.npz` (not committed) |
| Download | <https://zenodo.org/records/10519652/files/bloodmnist_128.npz?download=1> |
| MD5 | `adace1e0ed228fccda1f39692059dd4c` (checked by the notebook) |
| Distribution | MedMNIST+, DOI 10.5281/zenodo.10519652, licence CC BY 4.0 |
| Original data | Acevedo et al. (2020), DOI 10.1016/j.dib.2020.105474 |
| Content | 17,092 RGB images of single normal peripheral blood cells, 8 classes |
| Official split | train 11,959, validation 1,712, test 3,421 (from the MedMNIST metadata) |
| Preparation | MedMNIST states a 200×200 centre crop of the 360×363 source images before resizing |
| Staining and device | May Grünwald-Giemsa stain; CellaVision DM96 (Acevedo et al.) |
| Collection | Hospital Clinic of Barcelona |

## Known issues

- **No patient IDs.** The images were anonymised, so a patient-grouped split is impossible. Cells from one person may be in both development and test data.
- Donors had no infection, blood disease, cancer or drug treatment. **Results do not transfer to disease diagnosis.**
- One hospital, one staining method, one imaging device.
- The source authors say that separating the immature granulocyte subtypes is subjective.
- The notebook counts exact (pixel-identical) duplicates only. Near-duplicates are not checked.
- The source article says the data is intended for research and education.
