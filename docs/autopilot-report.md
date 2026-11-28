# Autopilot run report (2026-11-27 → 28)

Goal (Prakash): give DOMPilot a command → ideally **one** planner call, then the local model does the rest; it must
**learn per site** and get better with use; fast on CPU; Laya stays the executor.

## What DOMPilot can do now

| Capability | Where | Measured |
|---|---|---|
| **Site memory (self-learning).** Every verified run is stored as the program that actually worked, generalised to a template (values of the goal become slots). A repeat or a same-shape variant replays with **0 planner calls**; paraphrases ("show me the X category" after "open the Y category") are matched by strict word alignment. Verified element choices skip the model. Page labels seen before are given to the planner on first visits. | `dompilot/memory.py` | repeats: localhost **0.23 calls, 5.0 s**, public **0.34 calls, 10.4 s** (cold ~2 calls, ~19 s) |
| **Exact-label fast path / no-overlap skip.** A unique exact label acts without Laya; a click matching no label defers without Laya. | `runtime.py` | 32 of 56 actions on the 16 practice tasks needed no model |
| **Training data from use.** Every action of a verified run (page, command, element, who chose it) is logged for a later Laya fine-tune. | `memory.log_training` | — |
| **Hard widgets.** Component-library dropdowns and autocompletes, radio cards, switches, dialogs (modal-aware), shadow DOM, hover-only menus (Playwright), rich-text editors, calendars, sortable headers, tree toggles, JS-only clickable spans, checkbox state + `check` / `uncheck`. | collector + interpreter | forms cold verified **6/18 → 14/18** |
| **False-"done" guards.** Typed text is read back; a `done` right after an action that produced a new error, or a guessed error check that misses the real message, goes back to the planner; patches see earlier failed attempts and fresh form errors. | interpreter / runtime | — |
| **Faster, lighter Laya.** Loader 40.9 → 4.8 s, 2.77 → 1.08 GB; logit cache; median decision ~1.2 s (was ~1.6 s). int8 / short-format switches measured and kept off (accuracy first). | `laya_model.py` | E36, E43 |

## Results (hard benchmark, `bench/`)

The benchmark: 35 localhost tasks on 7 realistic apps + 45 public tasks (YouTube, anime/video, shopping, forms), each run
**cold** (empty memory), **warm** (same goal again) and on **variants** (same kind, other values), every run checked by
the page's end state.

| Suite | Before (baseline) | After | Paired test |
|---|---|---|---|
| Localhost, 140 runs | 91 verified, 2.41 calls/run | **129 verified, 1.66 calls/run** (E48, final) | McNemar p = 4e-10; sign test p = 0.009 |
| Public, 180 runs | 112 verified, 2.26 calls/run | **153 verified, 1.31 calls/run** (E48, final) | McNemar p = 1e-8; sign test p = 3e-7 |
| Public cold (first visit) | 28/45 | **39/45** | p = 0.007 |

Final localhost run (E48, final code): **129/140 verified, 1.66 calls/run**; repeats where cold had worked: **0.23 calls, 5.0 s** (cold 2.43 calls, 19.9 s). The run before it (E46) gave 128/140 and 1.53 calls/run: cold-run calls vary by ~0.4 between runs because the planner writes a new program each time (RESEARCH threat 8). The 16 original practice tasks: 16/16, 1.5 calls/task.

Final public run (E48, all fixes): **153/180 verified (85%), 1.31 calls/run**; repeats where cold had worked: **0.34 calls, 10.4 s** (cold 1.71 calls, 17.9 s); 32 of 45 repeats needed no planner call. Cold verified by category: forms 16/18, shopping 12/13, video 6/7, YouTube 5/7.

## How it was built (the "company")

- **Research** (3 agents): plan caching & site memory (APC, AWM, Skyvern, Stagehand ...), self-learning executors, CPU speed.
- **Audit + code map** (2 agents), **benchmark builders** (2 agents, every task with a verified reference solution).
- **Implementers in parallel clones** → **adversarial reviewers** → **fixers**, four rounds (E36, E39, E41, E45).
- Every change set reviewed by independent skeptics before it counted as done: E39 found 30 real defects in the lead's
  own unit-tested changes, E45 found 13 that only existed when three parallel groups were combined.
- RESEARCH.md E33–E48: every step with its hypothesis written before the result, the setup, the statistics, the decision.

## Needs you (Prakash)

1. **Kaggle fine-tune:** the queued run crashed (fixed and smoke-tested locally). The agent may not publish to your
   account, so run:
   `.venv\Scripts\kaggle datasets version -p kaggle_laya/dataset -m "fix options" --dir-mode zip`
   then `.venv\Scripts\kaggle kernels push -p kaggle_laya/kernel`.
2. **Reload the extension** (collect.js and panel.js changed) and restart `dompilot\server.py`.
3. **Cleanup (optional):** agent clones `D:\re-light\mp-fix-*`, `mp-pub-*`, `mp-int-*`, and four worktrees of the outer
   repo in `D:\re-light\.claude\worktrees` (`git -C D:/re-light worktree remove --force .claude/worktrees/wf_634087fd-033-N`
   + `git -C D:/re-light branch -D worktree-wf_634087fd-033-N`, N = 1..4) - removal was not permitted to the agent.

## Known limits

- CSS-hover menus work in Playwright runs (MCP, plan_run) but not in the extension (scripts cannot fire `:hover`).
- Paraphrased variants still cost a planner call when the wording differs beyond the synonym list; the new phrasing is
  then learned.
- Laya (as downloaded) is still less accurate than MiniLM v1 on Mind2Web step commands (E26/E43); the fine-tune is the
  path to close that.
