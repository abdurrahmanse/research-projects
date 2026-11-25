#!/bin/sh
# Usage (from any folder): sh run.sh
set -e
cd "$(dirname "$0")"

DATA=data/raw/bloodmnist_128.npz
if [ ! -f "$DATA" ]; then
    mkdir -p data/raw
    curl -L --fail -o "$DATA.part" "https://zenodo.org/records/10519652/files/bloodmnist_128.npz?download=1"
    mv "$DATA.part" "$DATA"
fi

[ -x .venv/bin/python ] || uv venv --python 3.11 .venv
uv pip install -q --python .venv/bin/python -r requirements.txt

mkdir -p results
.venv/bin/python -m ipykernel install --user --name blood-cell-nesy --display-name "Blood Cell NeSy (project 04)"
NOTEBOOK=notebooks/neurosymbolic_blood_cells
.venv/bin/python ../tools/make_notebook.py "$NOTEBOOK.py" "$NOTEBOOK.ipynb"
# no per-cell time limit: the cross-validation cell is long
.venv/bin/python -m nbconvert --to notebook --execute --inplace --ExecutePreprocessor.timeout=-1 --ExecutePreprocessor.kernel_name=blood-cell-nesy "$NOTEBOOK.ipynb"
echo "Done. Outputs are in the notebook and in results/"
