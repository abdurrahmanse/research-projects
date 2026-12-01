# Literature Review: Prompt Injection Detection & Cross-Dataset Generalization in Agentic Cybersecurity

## Scope and Search Process
We reviewed primary peer-reviewed and preprint works on prompt injection in LLM-integrated and tool-using agentic systems, along with statistical cross-validation methodology and dataset documentation. Every cited source was opened and verified directly from arXiv, OWASP, Springer, or Hugging Face.

## Theme 1: From Direct Prompt Injection to Agentic Risk
Standard prompt injection overrides an LLM's developer system instructions using adversarial user inputs (**OWASP LLM01**, 2025). When LLMs act as **autonomous agents** equipped with external tools, memory stores, and web/email access, **Greshake et al. (2023)** demonstrated **Indirect Prompt Injection (IPI)**—adversarial payloads planted in retrieved web pages, emails, or documents that hijack the agent's control flow, exfiltrate data, or propagate across tool chains. **Liu et al. (2024)** formalized prompt injection attacks and defenses across 5 attack types, 10 defenses, and 10 LLMs, showing that isolated case studies underestimate vulnerability when attacks are systematically combined. **Zhan et al. (2024)** introduced **InjecAgent** (1,054 test cases across 17 user tools and 62 attacker tools), demonstrating high compromise rates in ReAct-style tool-using agents even with capable frontier models (e.g., 24% base attack success on GPT-4, nearly doubling under reinforced hacking prompts).

## Theme 2: System-Level Defenses vs. Input Guardrail Classifiers
Architectural defenses attempt to establish trust boundaries inside the model or prompt wrapper. **Hines et al. (2024)** proposed **Spotlighting** (datamarking and encoding untrusted external text), reducing IPI attack success from >50% to <2% in controlled evaluations. **Wallace et al. (2024)** proposed an **Instruction Hierarchy** that trains LLMs to prioritize system messages over user messages and tool outputs. However, OWASP (2025) notes that natural-language token streams still lack a foolproof hardware-like instruction/data separation, making **defense-in-depth**—including fast pre-execution **input guardrail classifiers**—essential in agentic pipelines. **Ji et al. (2025)** (**DMPI-PMHFE**) showed that combining semantic embeddings (DeBERTa-v3) with explicit structural/heuristic features improves prompt-injection guardrail effectiveness across diverse targets.

## Theme 3: The In-Distribution Illusion and Cross-Dataset Generalization
A major methodological weakness in applied prompt-injection detection is relying solely on random train/test splits from a single dataset. **Shire & Kim (2026)** (**PIDS-Bench**) demonstrated that aggregate F1 on in-distribution splits conceals two failure modes under distribution shift: (1) **missed obfuscated/long attacks** (false negatives) and (2) **over-defense** (false positives on benign inputs that share surface keywords with attacks). Similarly, dataset inspections of public corpora such as **`S-Labs/prompt-injection-dataset`** and **`deepset/prompt-injections`** show large differences in prompt length, syntactic templates, and language composition. Finally, **Nadeau & Bengio (2003)** showed that standard paired t-tests across overlapping cross-validation folds inflate Type I error unless variance is corrected for training-set overlap.

## Synthesis & Relevance to This Project
| Study / Resource | Focus | Key Finding | Relevance to Stage 1 |
|---|---|---|---|
| **Greshake et al. (2023)** | Indirect Prompt Injection | Untrusted external data hijacks LLM tool actions | Motivates why prompt classification protects agentic workflows |
| **Liu et al. (2024)** | Formalization & Benchmark | Systematic evaluation across attacks/defenses is required | Motivates multi-model benchmark with fixed budgets |
| **Zhan et al. (2024)** | Tool-integrated agents (`InjecAgent`) | Tool-calling ReAct agents remain vulnerable to IPI | Connects Stage 1 text guardrails to Stage 2 tool-agent tests |
| **Hines et al. (2024)** | Spotlighting defense | Provenance marking lowers IPI success | Explains complementary system defenses alongside classifiers |
| **Wallace et al. (2024)** | Instruction Hierarchy | Training models to prioritize privileged prompts | Explains model-level vs guardrail-level defense layers |
| **Ji et al. (2025)** | Dual-channel detection (`DMPI-PMHFE`) | Combining semantic + heuristic features helps guardrails | Motivates testing word/char TF-IDF + structural text features |
| **Shire & Kim (2026)** | Out-of-distribution & over-defense (`PIDS-Bench`) | ID F1 hides distribution-shift drops and benign FPR | Directly motivates cross-source (`S-Labs` → `deepset`) test + FNR/FPR audit |
| **Nadeau & Bengio (2003)** | CV statistical inference | Overlapping CV folds require variance correction | Used for all pairwise CV model comparisons |
