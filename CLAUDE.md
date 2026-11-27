# DOMPilot minor project

Read `HANDOFF.md` before doing anything. It has the decisions, spec, roadmap and current state.
Then read `PROGRESS.md` — current position, recent decisions, session log. Update it at the end of every session and whenever a decision is made.
Then read `RESEARCH.md` — the research notebook (question, hypotheses, experiments, results, threats to validity, next experiments). Prakash wants findings written like a scientist: after every experiment add an entry (question → hypothesis stated before the result → setup → result with significance where possible → conclusion → decision) and update the hypothesis table and "Where we are heading".

## Working with the user (Prakash)
- Beginner: Python ~4/10, new to ML. Teach the concept first, then a tiny runnable example, then let them run it.
- No GPU: training goes in a Colab/Kaggle notebook; local machine is for extraction, data prep and CPU inference.
- Keep answers short and direct. Plain, professional visuals (no gradients).

## Rules
- Follow the phase order in `HANDOFF.md` §8. Don't scaffold future phases early.
- Don't use the Jev API — the point is our own model.
- When a decision changes or a question is answered, update `HANDOFF.md` (§4 decisions, §11 open questions).
- Don't commit unless asked.
