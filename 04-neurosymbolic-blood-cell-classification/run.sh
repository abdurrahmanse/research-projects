#!/bin/sh
# Usage (from any folder): sh run.sh
set -e
cd "$(dirname "$0")"

[ -x .venv/bin/python ] || uv venv --python 3.11 .venv
uv pip install -q --python .venv/bin/python -r requirements.txt

DATA=data/raw/bloodmnist_128.npz
if [ ! -f "$DATA" ]; then
    mkdir -p data/raw
    URL=$(.venv/bin/python -c "from medmnist import INFO; print(INFO['bloodmnist']['url_128'])")
    curl -L --fail -o "$DATA.part" "$URL"
    mv "$DATA.part" "$DATA"
fi

.venv/bin/python -m ipykernel install --user --name blood-cell-nesy --display-name "Blood Cell NeSy (project 04)"
NOTEBOOK=notebooks/neurosymbolic_blood_cells
.venv/bin/python ../tools/make_notebook.py "$NOTEBOOK.py" "$NOTEBOOK.ipynb"
# no per-cell time limit: the cross-validation cell is long
.venv/bin/python -m nbconvert --to notebook --execute --inplace --ExecutePreprocessor.timeout=-1 --ExecutePreprocessor.kernel_name=blood-cell-nesy "$NOTEBOOK.ipynb"
echo "Done. Outputs are in the notebook and in results/"
