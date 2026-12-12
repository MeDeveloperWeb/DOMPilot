# Report writing guide (for every chapter writer)

Final minor-project report, University of Lucknow, Department of Computer Science. Student: Prakash Chaurasia;
guide: Prof. Dr. S. P. Kannojia. Title: "DOMPilot: A Lightweight Decision Model for Low-Latency Browser
Automation by AI Agents". LaTeX `report` class, built with Tectonic from `report/main.tex` (preamble already there:
booktabs, tabularx, multirow, tikz, listings, hyperref, amsmath). 40-60 pages total, 8 chapters.

## Sources of truth (use ONLY these for facts and numbers)
- `RESEARCH.md` - every experiment E1-E52 (question, hypothesis, setup, result, significance, decision). Cite the
  experiment in the text the first time a number is used, e.g. "(Experiment E24)".
- `HANDOFF.md` (decisions, spec), `PROGRESS.md` (timeline), `docs/plan-language.md`, `docs/mcp.md`,
  `docs/autopilot-report.md`, `synopsis/synopsis.tex` (the original proposal), `research_notes/autopilot/*.md`,
  `reports/Web element grounding papers.md` (literature), `bench/local/README.md`, the code in `dompilot/`.
- Never invent a number, a citation, a result or a feature. If something is not in these files, leave it out.
  If two files disagree, the later experiment in RESEARCH.md wins.

## Citations
- Only the keys in `report/back/references.tex` (\cite{mind2web}, \cite{awm}, ...). Do NOT edit that file;
  if you need a reference that is missing, list it at the end of your reply instead.

## LaTeX conventions
- File starts with `\chapter{Title}\label{ch:short}`; then `\section`, `\subsection` (no deeper).
- Labels: `fig:`, `tab:`, `eq:`, `sec:` prefixes, unique (prefix with the chapter, e.g. `tab:res-m2w`).
- Tables: `table` + `\centering` + `tabular`/`tabularx` with booktabs rules (`\toprule \midrule \bottomrule`),
  caption ABOVE the table, `\small` inside if wide. No vertical lines.
- Figures: TikZ using the styles in main.tex (`plan`, `model`, `exec`, `data`, `slow`, `grey`, `code`, `arr`,
  `lbl`, `\sub{...}`) - plain, professional, no gradients; caption BELOW. Keep diagrams inside \textwidth.
- Code / plan-language programs / logs: `\begin{lstlisting} ... \end{lstlisting}`.
- Escape LaTeX specials (`%`, `&`, `_`, `#`, `$`). Use `--` for ranges, `$\times$` for "x", `\%` for percent,
  `\,` for thin spaces in numbers like 1\,204, `$p = 0.004$` for p-values.
- No `\usepackage` in chapter files. No `\input` of other chapters. Do not compile (the lead compiles).

## Voice
- Formal academic English, clear and plain (the student is not a native speaker and must be able to defend every
  sentence in a viva). "We" for the project. Short paragraphs; define every term the first time.
- Honest: report negative and non-significant results as such (the project's hypotheses were written before the
  results - say so where it matters). No hype words ("revolutionary", "seamless").
- Name the models: "DOMPilot v1 (MiniLM, 22.7M parameters)", "Laya (mmBERT-base, 322M parameters)".
- The final system uses Laya as DOMPilot's executor model (the student's decision, 2026-11-26); MiniLM v1 is the
  first model and the comparison baseline.
