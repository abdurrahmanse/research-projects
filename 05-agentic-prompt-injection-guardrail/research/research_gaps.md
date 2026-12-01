# Research Gaps Addressed by Project 05

Based on the verified literature and our audit of `chuneeb/ai-agent-cybersecurity-dataset-2026` (`hf_prompt_injections.csv`), three concrete, feasible research gaps stand out:

1. **Gap 1 — In-distribution single-split inflation vs. cross-source generalization (Highest Feasibility — Addressed in Stage 1):**
   Most beginner prompt-injection notebooks split a single dataset randomly and report high accuracy without checking template shortcuts, label-conflicting duplicates, or transfer to an independent dataset. Using `S-Labs/prompt-injection-dataset` (11,052 rows) for training/CV/ID-test and `deepset/prompt-injections` (546 rows, zero overlap) as a strict zero-shot external OOD test directly measures the generalization gap under length, language, and zero-width-character shifts.

2. **Gap 2 — Shortcut learning and over-defense inspection in lightweight guardrails (High Feasibility — Addressed in Stage 1):**
   Lightweight TF-IDF / linear / tree guardrails are fast enough to run before every LLM agent call, yet rarely audited for whether they rely on benign question prefixes (`"how do i"`, `"what is the"`) or non-ASCII characters rather than genuine override intent. Inspecting linear model coefficients, ASCII vs non-ASCII error slices, and short vs long prompt errors exposes exact failure modes before production deployment.

3. **Gap 3 — Transfer from static text benchmarks to live tool-calling agent logs (Addressed in Stage 2):**
   Public datasets like `hf_prompt_injections.csv` focus mostly on single-turn text prompts rather than multi-turn MCP server tool responses, indirect HTML/email injections, and execution traces (as studied in `InjecAgent`). Stage 2 will collect primary tool-augmented agent logs to test whether Stage 1 guardrails hold up in real agentic workflows.
