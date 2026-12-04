# Agent instructions

This repository contains independent research projects. Before research or code changes, read [docs/CONSTITUTION.md](docs/CONSTITUTION.md) and the target project's README and data card. The constitution governs research workflows.

## Working rules

- Keep project-specific code, data documentation, and outputs inside that project's folder.
- Treat files in `data/` as read-only. Clean or transform data in code.
- Never invent results, citations, or dataset details. Verify sources and report uncertainty.
- For notebooks, edit the `.py` source and use the repository's notebook tooling; do not edit `.ipynb` files directly.
- Ask for confirmation before choosing an ambiguous research question, target, metric, or validation scheme.

## Entry points

- Claude Code agents, skills, commands, and hooks are in [`.claude/`](.claude/).
- Notebook research starts with `/study`; use `/verify` before delivery and `/audit` before claiming results.
- Literature reviews start with `/lit-review`; the standalone Claude API research CLI is documented in [agent/README.md](agent/README.md).
