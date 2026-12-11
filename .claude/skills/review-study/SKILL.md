---
name: review-study
description: Critically review one completed CIT research study (protocol + results) and write an AI-labelled draft to reports/agents/ai/. Use when the owner asks to review, critique or sanity-check a study, e.g. "/review-study 011".
---

# Review a study (AI research agent)

First read `.claude/skills/_rules.md` and follow it exactly.

Input: a study number (e.g. `011`). If none is given, review the most recently committed results file
(`git log --name-only -- reports/study_*_results.md`).

Read: `reports/study_<n>_protocol.md`, `reports/study_<n>_results.md`, the runner `backend/cit/study<n>.py`,
any files under `reports/study_<n>/`, the git history of those files (was the protocol committed before
the results?), and the earlier studies the protocol cites.

Write a draft with these sections:
1. **What was tested** — one paragraph in plain words.
2. **Did the study follow its protocol?** — compare the runner with the protocol line by line;
   list any deviation, and check the commit order.
3. **Threats to validity** — leakage or look-ahead, multiple testing and selection, data reuse across
   studies, degenerate or capped measures (study 012's lesson), power, regime dependence, cost assumptions.
4. **Are the conclusions proportionate?** — quote any sentence that over-claims, and propose a rewording.
5. **Suggested follow-ups** — at most three, each with the data it would need and whether that data
   exists yet. Mark these as suggestions.
