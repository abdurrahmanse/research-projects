# Neuro-symbolic blood cell classification (PyTorch)

**Status: code written and smoke-tested on random data. The run on real data is pending, so there are no results yet.**

## Question

Can a neuro-symbolic head (network → cell concepts → logic rules → class) classify blood-cell images about as well
as an ordinary neural head, while showing its reasons? Hypotheses, metric and validation plan are in the first cell of
[the notebook](notebooks/neurosymbolic_blood_cells.py).

## How it works

```text
image → backbone → neural head          → 8 class scores
image → backbone → neuro-symbolic head  → 4 concepts → fixed rules → 8 class scores
```

Concepts: nucleus, granules, size, haemoglobin. A class score is the sum, over the concepts, of the log probability
of a value that the rule allows. The rule layer is differentiable and has no trainable weights.
Rule sources and assumptions: [research/knowledge_base.md](research/knowledge_base.md).

## Models

| Group | Model | Training |
|---|---|---|
| Baseline | Majority class | none |
| Simple | Raw pixels (28×28) + linear layer | head only |
| CNN | Small three-block CNN | from scratch, 64×64 |
| CNN | ResNet-18, ConvNeXt V2-T | frozen backbone, linear head |
| Transformer | ViT-S, Swin-T | frozen backbone, linear head |
| Recent | MambaOut-T, DINOv3 ViT-S, SigLIP 2 ViT-B | frozen backbone, linear head |

Every model except the baseline is trained with both heads, for 20 epochs fixed in advance, without early stopping.
Per-epoch curves use the official training and validation splits and are for monitoring only. The backbones differ in size and pretraining data, so this
compares released checkpoints, not architectures alone. DINOv3 weights have their own licence; read it before reuse.

## Reproduce

One command downloads the data (about 569 MB) if it is missing, sets up the environment and runs the notebook.
It needs `uv`. Pretrained weights download from the Hugging Face Hub on the first run.

```bash
sh run.sh
```

To run inside VS Code, choose the kernel **Blood Cell NeSy (project 04)** (`run.sh` registers it).

Data details: [research/DATA_CARD.md](research/DATA_CARD.md). References: [research/references.md](research/references.md).

## Limits

- Pretrained backbones are frozen; fine-tuning could change the ranking.
- Concept targets come from class labels, so concept outputs are not verified and may be reasoning shortcuts.
- The rules are simplified, partly assumed, and not reviewed by an expert.
- No patient IDs, one hospital, normal donors only. This is not a diagnostic tool.
- Exact duplicates only are checked.
- MPS (Apple GPU) runs may differ slightly between repeats even with a fixed seed.
