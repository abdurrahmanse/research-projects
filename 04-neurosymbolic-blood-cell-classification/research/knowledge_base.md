# Knowledge base: sources and assumptions

The rules in the notebook are a **simplified teaching knowledge base**. They were not reviewed by a haematologist.
Sources were read on 2026-11-25.

- **OS**: OpenStax, *Anatomy and Physiology 2e*, section 18.4 Leukocytes and Platelets.
  <https://openstax.org/books/anatomy-and-physiology-2e/pages/18-4-leukocytes-and-platelets>
- **CU**: Columbia University histology lab, *Hematopoiesis* (a bone-marrow guide).
  <https://histologylab.ctl.columbia.edu/lab07/hematopoiesis>
- **A**: assumption or simplification made for this project (no source read states it directly).

| Class | Nucleus | Granules | Size | Haemoglobin |
|---|---|---|---|---|
| basophil | lobed: two lobes (OS) | dark-blue, large (OS) | medium: 8–10 µm (OS; bin is A) | no (A) |
| eosinophil | lobed: two to three (OS) | red-orange (OS) | medium: 10–12 µm (OS) | no (A) |
| neutrophil | lobed: two to five (OS) | fine, light lilac (OS) | medium: 10–12 µm (OS) | no (A) |
| lymphocyte | round or indented, no distinct lobes (OS) | none: "less visible" granules (OS; simplified, A) | small or medium: 6–9 and 10–14 µm (OS) | no (A) |
| monocyte | indented or horseshoe (OS) | none: "less obvious" granules (OS; simplified, A) | large: 12–20 µm (OS) | no (A) |
| platelet | absent: a cytoplasm fragment, not a cell (OS; inferred, A) | any value allowed (OS does not say) | tiny: 2–4 µm (OS) | no (A) |
| immature granulocyte | round (myelocyte) or indented (metamyelocyte) (CU) | fine: granules present (CU); "fine" is A | large: promyelocyte is a "large cell" (CU); for the whole group A | no (A) |
| erythroblast | round: CU describes a dense nucleus; the shape is A | none (A) | small (A) | yes: haemoglobin in later stages (CU) |

The size bins (tiny, small, medium, large) are ordinal labels chosen for this project, and their micrometre ranges overlap.

## Important limit

No image has its own concept annotation. Concept targets come **only from the class label** through this table.
So a high class score does not prove that the "nucleus" output really looks at the nucleus. The network may use any
visual shortcut that predicts the class (a *reasoning shortcut*, Marconato et al., 2023).
The printed concepts are the model's rule-based account, not verified observations.
