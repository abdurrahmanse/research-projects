# Label definition: probable postpartum depressive symptoms

The Kaggle file has no column that measures depression. Its columns are one age band, nine symptom or behaviour questions and (listed as the dataset's target) *Feeling anxious*. To study **postpartum depression**, this project builds its own screening label from the questionnaire. The rule was fixed before any model was trained.

## Rule

A respondent has **probable depressive symptoms** when at least **4 of 6** symptom items are present.

| Symptom item | Counted as present | Counted as absent |
|---|---|---|
| Feeling sad or tearful | Yes, Sometimes | No |
| Trouble sleeping at night | Yes, Two or more days a week | No |
| Problems concentrating or making decisions | Yes, Often | No |
| Overeating or loss of appetite | Yes | No, Not at all |
| Feeling of guilt | Yes, Maybe | No |
| Problems of bonding with baby | Yes, Sometimes | No |

An empty answer ("No answer") counts as absent. "At least 4 of 6" means a majority of the items.

## Features

The six symptom items define the label, so they are **removed from the model inputs**. Otherwise the model would only learn the rule. The four remaining inputs are:

- Age band
- Irritable towards baby and partner
- Feeling anxious (anxiety is now a feature, not the target)
- Suicide attempt item

## What the label is, and is not

- It is a **screening proxy** built by the researcher, not a diagnosis and not a validated scale such as the Edinburgh Postnatal Depression Scale (EPDS). It has not been compared with any clinician's assessment.
- The cut-off of 4 is a design choice. A sensitivity analysis with cut-offs of 3 and 5 is reported in `results/label_rule_sensitivity.csv`.
- Any accuracy therefore describes how well four answers predict a rule applied to six other answers. It does not describe how well the model detects clinical depression.

## Why not the other options

- *Suicide attempt item as target:* a real column, but it is a suicide-risk item, not depression, and is ethically very sensitive.
- *Keep Feeling anxious as target:* a real column, but then the project is about anxiety, not depression.
- *A dataset with a real depression label (for example EPDS scores):* the strongest design, and the recommended future step. It was not available for this project.
