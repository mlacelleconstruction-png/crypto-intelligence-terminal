---
name: propose-study
description: Draft a pre-registration for the next CIT research study from what earlier studies found, as an AI-labelled draft in reports/agents/ai/. Use when the owner asks what to research next or to draft a study protocol.
---

# Propose the next study (AI research agent)

First read `.claude/skills/_rules.md` and follow it exactly.

Read: `ROADMAP.md`, `PROGRESS.md` (newest entries first), every `reports/study_*_results.md` (verdict
sections at least), `ARCHITECTURE.md` sections on the engines involved, and the output of
`python -m cit.agents run` (data available, windows, used test splits).

Then write a draft protocol in the style of `reports/study_011_protocol.md`:
- **Question** and why it follows from earlier results (cite them).
- **Data** — which dataset, which bars, and proof that no earlier study evaluated outcomes on the
  evaluation range. If the right data does not exist yet, say when it will (the agents' study calendar).
- **Definitions** — causal features only (bar t uses data ≤ t); name existing code to reuse.
- **Hypotheses** fixed in advance, with the correction for multiple tests; no search on the evaluation data.
- **Success criteria** — statistical and economic, including a check that the measure can actually
  vary (stop-capped or halted measures made study 012 uninformative).
- **Decision** — what changes if it passes and if it fails. Nothing is ever deployed without the owner.
- **Open questions for the owner.**

State at the top that this is a draft for the owner to edit, and that a real protocol must be committed
by the owner before any code or result exists.
