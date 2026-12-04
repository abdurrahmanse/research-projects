# Automated research agent

This standalone Python CLI performs an evidence investigation with the Anthropic API:

```text
question → plan sub-questions → parallel web research → synthesis → fact-check
```

It is for literature and evidence exploration, not for training models or producing verified study results. Read and verify source pages yourself before citing anything in a paper.

## Setup

Run these commands from the repository root:

```bash
python -m venv agent/.venv
source agent/.venv/bin/activate
python -m pip install -r agent/requirements.txt
```

Provide an Anthropic API key through your shell environment. Do not commit the key, put it in a notebook, or include it in a prompt:

```bash
export ANTHROPIC_API_KEY="your-api-key"
```

## Run

`--project` must be a project folder in this repository. Outputs are written to that project's `research/` directory. Omit `--project` to write under the repository-level `research/` directory.

```bash
python agent/research_agent.py \
  "Do SHAP and LIME agree on tabular health survey models?" \
  --project 01-postpartum-anxiety-xai-hybrid \
  --depth quick
```

Depth controls the number of planned sub-questions: `quick` (3), `standard` (5), or `deep` (8). Larger runs use more API calls and may cost more. Add context when it helps narrow the investigation:

```bash
python agent/research_agent.py \
  "How do SHAP and LIME compare?" \
  --project 01-postpartum-anxiety-xai-hybrid \
  --depth quick \
  --context "Tabular health survey data; compare explanation agreement and evaluation methods."
```

## Output

Each run creates `<project>/research/YYYY-MM-DD-<question-slug>/` with:

| File | Purpose |
|---|---|
| `report.md` | Synthesis, limitations, sources, and the automated fact-check |
| `findings.md` | Findings organized by sub-question |
| `sources.md` | URLs collected from web search and fetch tool results |
| `run.json` | Question, settings, planned sub-questions, source count, and elapsed time |

The fact-check is model-generated and is not proof that every claim is correct. Open key sources and check that each citation supports the claim before using the report in research.

## Boundaries

- The agent writes only into its selected `research/` output directory; keep raw data read-only.
- Research plans and reports are AI-generated drafts. Confirm the question and inclusion criteria yourself.
- A failed sub-question is printed to the terminal; inspect the run output to understand which findings were available.
- Notebook creation, notebook verification, and methods audits use the repository workflows documented in the root [README](../README.md) and governed by [docs/CONSTITUTION.md](../docs/CONSTITUTION.md).
