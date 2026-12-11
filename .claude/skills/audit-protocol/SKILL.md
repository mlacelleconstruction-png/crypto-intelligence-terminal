---
name: audit-protocol
description: Audit a CIT study protocol (draft or committed) before it is run, for leakage, multiple testing, degenerate measures and power, writing an AI-labelled draft to reports/agents/ai/. Use when the owner asks to check or audit a protocol.
---

# Audit a protocol before it runs (AI research agent)

First read `.claude/skills/_rules.md` and follow it exactly.

Input: a protocol path or study number. Read it, the code it names, and earlier protocols and results it
depends on. Do not run anything except the allowed commands.

Check and report, each as PASS / CONCERN / FAIL with a one-line reason and a suggested fix:
1. **Causality** — every feature uses data ≤ t; outcomes start after the decision bar; warm-up bars
   are inputs only.
2. **Data independence** — has any earlier study computed outcomes on the evaluation range? Is a
   sealed or already-used test split involved?
3. **Multiple testing** — number of hypotheses and configurations, and the correction used.
4. **Measure can vary** — could stops, caps, halts, floors or ties make the primary statistic constant?
   Estimate the stop rate or halt timing from existing runs if relevant (study 012's failure).
5. **Power** — rough expected observations and clusters versus the effect size claimed.
6. **Baselines and placebos** — does the comparison remove "trading less" or "market drift" as explanations?
7. **Decision rule** — is pass/fail fully mechanical, and does a pass change nothing without the owner?
8. **Reproducibility** — fixed seeds, data fingerprint, a runner that refuses a second run.

End with the three most important changes, if any.
