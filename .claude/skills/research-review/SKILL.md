---
name: research-review
description: Weekly research review for CIT — summarise rule-based agent findings, paper trading, open studies and data windows, and suggest priorities, as an AI-labelled draft in reports/agents/ai/. Use when the owner asks for a status review, weekly review or "what should I do next".
---

# Weekly research review (AI research agent)

First read `.claude/skills/_rules.md` and follow it exactly.

1. Run `python -m cit.agents run` (read-only watchers) and read its output.
2. Read `PROGRESS.md` (last two weeks), `ROADMAP.md` open items, `git log --since="8 days ago" --oneline`,
   and the newest files in `reports/agents/` (earlier digests and drafts).
3. Read `state/paper/ledger.json` only for totals (equity, trade count, rejection reasons); do not
   compute performance statistics beyond what the agents report.

Write a draft with:
- **Health** — anything at WARN/ALERT and what the owner should do about it (exact command or tab).
- **This week** — what changed (commits, studies, paper results) in plain words.
- **Waiting on data** — each study window with its earliest date.
- **Suggested priorities** — at most three, marked as suggestions, each tied to a roadmap item.
