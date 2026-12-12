# DOMPilot — Progress Log

> Running memory between sessions. Read after `HANDOFF.md`.
> `HANDOFF.md` = the spec (what we build, decisions table, roadmap).
> This file = **where we are + what we talked about**. Keep it short.

**How to update (agent, end of every session or after any decision):**
1. Edit **Now** (phase, next step, blockers).
2. Add a row to **Decisions** if anything was decided (and mirror big ones into `HANDOFF.md` §4).
3. Add a dated entry to **Session log**: 3–6 bullets max — what was done, what Prakash understood, what is still unclear.
4. Move answered questions out of **Open questions**.

---

## Now

| | |
|---|---|
| **Phase** | 8 — Plan language: built + evaluated (E16–E24; final: 32/32 verified, 1.38 LLM calls/task, 4.2× fewer than the step loop). Phase 9: v1.5 tried and rejected (E18). Phases 1–7 experiments done |
| **Next step** | **Phase 11 — autopilot (2026-11-27/28): one planner call, then learning per site.** Site memory (E33), exact fast path (E34), training log (E35), 4 parallel packages (E36), hard-benchmark fixes (E37). Hard benchmark: `bench/` (35 localhost + 45 public tasks, cold/warm/variant). Next: E37 re-run result, public suite, int8/short gates, fine-tune push (Prakash), fuzzy templates |
| **Blockers** | Kaggle push needs Prakash (dataset version + kernel push denied to the agent: external account) |

### Setup checklist

- [x] Python venv `.venv` (Python 3.13) with Playwright + Chromium
- [x] Install ML libs into venv: torch 2.15.0+cpu, transformers 5.22.2, datasets 5.1.0 (2026-11-09)
- [x] `requirements.txt` written (hand-picked, pinned; not `pip freeze` — venv also has presentation-only libs)
- [x] Smoke test: `python -c "import torch, transformers, datasets, playwright; print('ok')"` passes
- [x] HuggingFace account (`light1028`) + token; logged in locally; Mind2Web is **not gated** (2026-11-09)
- [x] Kaggle account (phone-verified, for free GPU) (2026-11-09)
- [ ] Decide where processed data + checkpoints live (Google Drive or Kaggle Dataset)

---

## Decisions

Small, working-level decisions. Big ones also go in `HANDOFF.md` §4.

| Date | Decision | Why |
|---|---|---|
| 2026-11-09 | Keep this `PROGRESS.md` as cross-session memory alongside `HANDOFF.md` | Context window is limited; new sessions need state fast |
| 2026-11-09 | Phase 2 example format, instruction format, 40 negatives, skip rules, null value_span → masked loss | See HANDOFF §4 (Phase 2 rows) |

---

## Open questions

- How did the 2026-10-17 presentation go? Any feedback from the panel that changes scope?
- Mind2Web train = 11 JSON files, ~6 GB (fits in 26 GB free, but start with 1 file ~600 MB). Decide in Phase 2: download one file first, or all.
- Test set (`test.zip`, 568 MB) is protected — how to get it is in the Mind2Web GitHub repo. Needed in Phase 4, not now.

---

## Session log

### 2026-11-09
- Started build work after the presentation. Prakash asked what setup is needed.
- Created this file. Checked machine: Python 3.13 venv has Playwright only; no torch/transformers/datasets; no GPU; 26 GB free on `D:`.
- Agent installed torch (CPU), transformers, datasets; wrote `requirements.txt`. Remaining setup: HuggingFace token, Kaggle/Colab account.
- Prakash made HF + Kaggle accounts. Agent checked Mind2Web on HF: not gated; train = 1,009 tasks in 11 JSON files (~6 GB); `scores_all_data.pkl` (245 MB) = MindAct's candidate ranking scores (useful for top-K candidates); test split password-protected (see GitHub repo). HANDOFF §7 updated with these facts.
- Setup done except storage choice (Drive vs Kaggle Dataset), which waits for Phase 3.
- `extractor.py` walkthrough done as pseudocode (main → extract → `_JS_COLLECT` → format; dataclass; `page.evaluate` returns plain JSON only; `data-dompilot` stamp = handle for Phase 5). Prakash skipped the check question ("why selector string, not el?").
- Phase 2 started. Agent inspected `train_10.json` (cached at `~/.cache/huggingface/hub/...`): task keys `website, domain, subdomain, annotation_id, confirmed_task, action_reprs, actions`; action keys `action_uid, raw_html, cleaned_html, operation{op,original_op,value}, pos_candidates, neg_candidates`. **Candidates have no text** — only `tag` + attributes + `backend_node_id`; label must be read from `cleaned_html` (e.g. `<a backend_node_id="170"><text ...>NFL</text></a>`). ~500 negatives per step; cleaned_html ~300k chars.
- Agent created `dompilot/explore.py` (prints one task's goal + steps); Prakash ran it. Fixed `SyntaxWarning` (backslash path in docstring → raw string `r"""`). train_10 findings: 9 tasks, 3 steps with empty `pos_candidates` (skip), TYPE values sometimes absent from goal (open question).
- Agent wrote `dompilot/data_prep.py` step 1: `index_html` (lxml HTMLParser → `{backend_node_id: element}`, parse once per step) + `get_label` (all inner text via `itertext`, else attrs `aria_label, placeholder, title, alt, value, input_value, name`; cap 80). Added `lxml==6.1.3` to requirements. train_10 coverage: 20,075 labelled, 568 no label, 0 not found.
- Observation: negatives include big containers (`html`, `header`, `div`, `ul`) whose label = all their children's text. Fine as negatives for now; maybe filter/limit in sampling later.
- Explained `data_prep.py` to Prakash (they asked "write first, then explain").
- Prakash: "do it till u get it right". Agent wrote step 2 in `data_prep.py`: `get_role` (copy of extractor mapping), `describe`, `make_instruction`, `find_span`, `build_example`, `convert_file`, `show`, `main` (writes `data/<file>.jsonl`, prints 5 random examples + stats).
- Results: train_10 → 46 examples; train_0 (100 tasks, 774 steps) → 715 examples (31 no positive, 28 unlabelled positive), 1.3 min, 1.8 MB. Ops: CLICK 587, TYPE 105, SELECT 23. Value found in goal 111/128 (87%); misses are typos/autocomplete (`Springfiels` → `SPRINGFIELD`) or unstated values (`FREESHIP3093`). Validator: 0 bad examples (target in range, indices sequential, no duplicate lines, span text matches value).
- Facts: `cleaned_html` strips `id`/`for`, so no `<label for>` lookup possible. "Espaa" (lost ñ) is in Mind2Web source, not our bug. Mind2Web history uses its own role names (`[textbox]`, `[div]`) — runtime (Phase 5) should write history in the same style.
- Phase 2 "done when" met (5 random examples look right). Explanation of step 2 code still owed.

### 2026-11-10
- Prakash: "complete building till I can start to train". Agent built everything up to training (Prakash has not learned Phase 3 concepts yet — teach before/while results come in).
- `data_prep.py`: history capped to last 4 actions (`MAX_HISTORY`; instruction tokens p99 was 271 with full history); `--all` mode → `data/train.jsonl` (6,245 ex, 886 tasks) + `data/val.jsonl` (866 ex, 123 tasks); split by md5(task_id) % 10 == 0 → val. No task overlap; all 63 val websites also in train → val ≈ cross-task. Totals: 7,775 steps, 413 no positive, 251 unlabelled positive; value in goal 934/1,213 (77%). Ops train: CLICK 5,182 / TYPE 785 / SELECT 278.
- `model.py`: encoder `cross-encoder/ms-marco-MiniLM-L6-v2` (22.7M params, BERT, 384 hidden, uncased); element head = its pretrained relevance classifier (Linear 384→1) on pooler output; op head Linear→3 (CLICK/TYPE/SELECT); value head Linear→2 (start/end) over instruction tokens only. `Collator` tokenizes pairs (instruction, element line without "[i] "), max_len 192, char span → token span via offset mapping. `decode` → `{op, target, value, confidence}`, value copied from original instruction string (keeps case).
- `train.py`: AdamW, lr warmup 10% + linear decay, grad clip 1.0, fp16 on GPU, teacher forcing; eval each epoch (element_acc, op_acc, value_acc exact-match, step_success); saves `last.pt` + `best.pt` (by step_success) + `config.json`. `--limit`/`--eval-on-train` for overfit sanity.
- `pack_kaggle.py` → `dist/dompilot-kaggle.zip`; `notebooks/train_kaggle.ipynb` (GPU + Internet on, finds data via glob under /kaggle/input, sanity run then 3-epoch full run).
- CPU is slow: first sanity run (16 ex × 25 epochs) hit agent's 15-min timeout while conversion was also running.
- CPU sanity (12 ex, `data/sanity/`): element head + span head learned, **op head stuck at ln 3 ≈ 1.10**. Higher head lr (`--head-lr 1e-3`, kept) didn't fix it. Linear probe showed cause: cross-encoder **pooler output saturated** (cosine 0.993 between rows). Probe on mean of element-segment tokens + LayerNorm → acc 1.00. Changed op head to that. Rerun: op loss 1.09 → 0.14, op_acc 1.00, element_acc 1.00 by epoch 8 (run killed at epoch 9 by Claude Code for low system memory — laptop RAM tight during CPU training; don't run other heavy jobs alongside). Value ceiling on that set 6/8 (2 values not in goal).
- Packed `dist/dompilot-kaggle.zip` (3.4 MB: model.py, train.py, train.jsonl, val.jsonl). Added `.gitignore` (data/, dist/, checkpoints/, *.pt, .venv/).
- Kaggle run 1 (log `~/Downloads/train-kaggle.log`) failed before training: **no GPU** (`nvidia-smi` missing, torch 2.11.0+cpu) and **dataset not found** under /kaggle/input. Kaggle env: Python 3.13, transformers 5.20.2. Notebook rewritten: cell 1 asserts GPU with fix instructions; cell 2 finds train.jsonl/val.jsonl/train.py anywhere and prints the /kaggle/input tree if missing; cell ids added (nbformat warning).
### 2026-11-11
- **First real training run done** (Kaggle T4, log `~/Downloads/fork-of-train-kaggle.log`, dataset `chaurasiaprakash/dompilot`). Kaggle mounts at `/kaggle/input/datasets/<user>/<slug>/` — new glob finder handled it.
- Sanity (32 ex, 15 epochs): element 1.00, op 1.00, value 0.55, step 0.84 → pipeline correct on GPU.
- Full run, 3 epochs × 781 batches, ~8 min/epoch (26 min total). Val (866 ex):

  | epoch | element_acc | op_acc | value_acc | step_success |
  |---|---|---|---|---|
  | 1 | 0.520 | 0.876 | 0.287 | 0.456 |
  | 2 | 0.547 | 0.885 | 0.380 | 0.478 |
  | 3 | 0.572 | 0.891 | 0.467 | 0.506 |

- Reading: still improving every epoch and train element loss still ~1.1 → **undertrained; more epochs is the cheapest win**. Element choice is the bottleneck. value_acc ceiling ≈ 0.77 (values not in goal). op_acc only a little above "always CLICK" (val is 83% CLICK) — op errors partly come from wrong elements.
- Caveat for report: not directly comparable to MindAct — we use 40 *random* negatives; MindAct picks among top-50 *hard* candidates from its ranker, on the official test splits. Our val = own cross-task-like split.
- Harmless warning: `lr_scheduler.step() before optimizer.step()` = fp16 GradScaler skipped the first step (overflow check).
- `best.pt` not yet in local `checkpoints/` (only the log was downloaded).

- Kaggle API set up: `kaggle` CLI 2.2.5 in venv (+ `six`), token at `~/.kaggle/access_token` (Prakash created; agent never reads it). Kernels: `chaurasiaprakash/train-kaggle`, `chaurasiaprakash/fork-of-train-kaggle` (run 1). Dataset: `chaurasiaprakash/dompilot`. Run 1 outputs downloaded → `checkpoints/run1/checkpoints/best.pt`.
- Playwright had been updated → needed `playwright install chromium` again (headless shell v1243).
- Wrote `dompilot/predict.py` (live page → extractor → model → action + top-3 + timing; never clicks). Live results with run 1:

  | page | instruction | result |
  |---|---|---|
  | github login | type prakash into the username field | ✅ TYPE [0] "Username…" value "prakash" (0.82) |
  | github login | click sign in | ❌ TYPE [0] username, value "sign"; "Sign in" button only 3rd (25.8%) |
  | wikipedia | search for Alan Turing | ✅ TYPE [10] "Search Wikipedia" value "Alan Turing" (0.85) |
  | duckduckgo | type cheap flights to goa in the search box | ❌ CLICK [1] "Search" button; real box is `textarea "Search privately"` |

  Latency on laptop CPU: 90–283 ms for 14–32 elements, 1.19 s for 136 elements (scales with element count); extract 18–50 ms.
- Findings: (1) **trained on task goals, used with step commands** — "click sign in" is a step instruction, Mind2Web gives goals → mismatch; model learned "login page, first step → username". (2) **`textarea` role** barely seen in training (Mind2Web search boxes are mostly `input`). (3) Run 1 still undertrained.
- Proposed run 2 (awaiting Prakash's OK): synthetic step instructions from `action_reprs` mixed with goal format; map `textarea` → `input` in extractor + data_prep; 6 epochs.
- Prakash: "do it". Done:
  - `textarea` → `input` in `extractor.py` and `data_prep.get_role`.
  - `data_prep.py`: `make_step_command` parses `action_reprs[step]` (`[role] label -> OP: value`) and fills a random template (CLICK: click/click on/press/tap/open/go to {L}; TYPE: type {V} into {L} / enter {V} in {L} / fill {L} with {V} / write {V} in the {L} field / type {V}; SELECT: select {V} from {L} / choose {V} in {L} / pick {V} for {L} / select {V}). Every example has `kind` = goal | step. Train: each step once, kind 50/50 (3,119 goal / 3,126 step). Val: each step in both kinds (866 + 866). Value in command 671/671 for step kind.
  - `train.py`: evaluation also prints metrics per kind.
  - Kaggle via API: `pack_kaggle.py` stages `kaggle/dataset/` + `kaggle/kernel/`; `kaggle datasets version -p kaggle/dataset -m "..." -r tar` (Kaggle unpacks tars → `data/`, `dompilot/`); `kaggle kernels push -p kaggle/kernel` (metadata sets GPU + internet + dataset). Kernel `chaurasiaprakash/dompilot-train` v1 = run 2, 6 epochs, started 2026-11-11.
- **Run 2 results** (7.4 min/epoch; outputs in `checkpoints/run2/`, best = epoch 6). Val 1,732 (866 goal + 866 step):

  | epoch | all step_success | goal: elem / op / value / step | step-cmd: elem / op / value / step |
  |---|---|---|---|
  | 1 | 0.643 | 0.484 / 0.827 / 0.240 / 0.394 | 0.925 / 0.958 / 0.973 / 0.893 |
  | 3 | 0.688 | 0.523 / 0.859 / 0.273 / 0.455 | 0.928 / 0.995 / 0.960 / 0.920 |
  | 6 | **0.705** | 0.548 / 0.863 / 0.380 / **0.479** | 0.933 / 0.998 / 0.973 / **0.931** |

  Step-command kind plateaus ~0.93 from epoch 3. Goal kind slightly below run 1 (0.479 vs 0.506) — only half the training examples are goals now.
- Live tests, run 2 (`--ckpt checkpoints/run2/checkpoints/best.pt`):
  - github "type prakash into the username field" ✅ (0.9997)
  - github "click sign in" ✅ CLICK [3] "Sign in" (0.9994) — fixed
  - wikipedia "search for Alan Turing" ◐ right element, but op CLICK (Mind2Web often clicks a box before typing; "search for X" isn't one of our templates)
  - duckduckgo "type cheap flights to goa in the search box" ◐ right element (textarea fix works), op TYPE, but value "goa" instead of "cheap flights to goa" (span too short)
- Ideas if improving further: add "search for {V}" templates; longer values in templates; hard negatives; bigger encoder.
- Prakash: wants an accurately working agent → "polish, minimise guessing, then train". Agent's approach: measure first, fix only what evidence shows.
  - `dompilot/evaluate.py` (scores a checkpoint on JSONL on CPU, saves `errors_<kind>.jsonl` with cause). Run 2 step-kind: 0.931, 60 errors = 50 wrong element, 8 same label/other role, 2 value too short. Reading them: **most are bad synthetic commands**, not model errors — Mind2Web's repr label ≠ our label (`go to Deluxe Bedroom` → gold checkbox "1"), case/role duplicates (`WOMEN` vs `Women`, link vs button "Search").
  - `tests/live_cases.json` (25 cases, 9 sites: saucedemo, the-internet, quotes.toscrape, httpbin form, github login, wikipedia, duckduckgo, books.toscrape, HN) + `dompilot/live_eval.py`. Run 2: **21/25**, avg model 407 ms. Fails: password field ×2 (picked Username), "search for Alan Turing" (CLICK), value "goa" (too short).
  - Found during suite building: `<label>Customer name: <input></label>` gave label "custname". Also in Mind2Web (174 wrapped inputs in 40 tasks, 123 labels change, e.g. `sameLocation` → "Return to a different location").
  - Fixes for run 3: (A) step commands use our label 70% / Mind2Web wording 30%; (B) drop negatives with the target's label (any case/role); (C) wrapped `<label>` text in extractor + data_prep; (D) role-aware CLICK phrasings ("click the {L} button", "check {L}", …), extra TYPE phrasings ("enter {V} in the {L} box"), "search for {V}" when label has "search"; (E) 30% of step-command TYPE values swapped for a 2–6-word phrase from a task goal; plus junk `value` labels (true/false/on/1…) ignored in extractor + data_prep.
  - Conversion was killed by Claude Code (low system RAM) at file 9/11. Prakash OK'd making it lighter: `iter_tasks` streams tasks with `ijson` (one task in memory; identical output, verified), and `convert_all` saves each file to `data/parts/<md5 of data_prep.py>/` → resumes after a stop; parts from older code never reused.
  - Caveat: live suite now guides decisions → it is a dev set, not a final test. Keep a fresh set of live cases for the final report.

- **Pipeline ready for training.** Prakash's next actions: upload zip as Kaggle Dataset → new notebook from `notebooks/train_kaggle.ipynb` → GPU + Internet on → Run All → report numbers.
- Research: Jev has no paper (blog only; "RLCD" unconfirmed). Laya = ModernBERT-large 421M, Apache 2.0, no paper. Agent's advice: **don't build on Laya** (≈30× more compute/token → seconds per step on CPU, hours/epoch on T4; its head doesn't fit ours; `laya-mind2web` saw Mind2Web train = our val; weak ownership). Use it as Phase 4 baseline on official test. Awaiting Prakash's OK to log in HANDOFF §4.
- Reconversion finished (streaming). 7,775 steps → ok 7,101 / positive_unlabelled 261 / no_positive 413. Train 6,240 (3,150 goal / 3,090 step, 886 tasks), val 1,722 (861 + 861, 123 tasks). Checks: task overlap 0, dup-label targets 0, span mismatches 0, step-cmd TYPE/SELECT spans 100%, step cmds mention target label 92%. Val is 10 smaller than run 2's (label changes) → compare per-kind rates, not counts.
- **Run 3 pushed** (dataset version uploaded, kernel `chaurasiaprakash/dompilot-train` pushed, 6 epochs, RUNNING). Next: `kaggle kernels output chaurasiaprakash/dompilot-train -p checkpoints/run3` → `evaluate.py --kind step` + `live_eval.py` → compare with run 2.
- Prakash asked for research papers on the same principle → literature review done: `reports/Web element grounding papers.md` (52-paper annotated reading list, exact citations; notes in `research_notes/Web element grounding papers/`). Key takeaways:
  - Closest design = MindAct's DeBERTa-v3-base (86M) cross-encoder ranker. Used alone on official splits: **26.8 / 21.6 / 24.5 element acc** (cross-task/website/domain) = realistic floor. MindAct + Flan-T5-base 41.0 / 29.5 / 31.6 step success = stretch. No paper found with a sub-100M single-pass element+op+value model on official splits, nor calibrated deferral for DOM agents → our gap/originality.
  - Expect a big drop on official test: our 0.548 goal element acc is vs 40 random negatives; official pages ≈ 580 elements.
  - Cheapest gains (data, not model): hard negatives with false-negative filtering (DPR/ANCE/RocketQA); text of ~5 neighbouring elements per line (Dual-VCR Recall@1 25.4 → 37.3); input `type` in role (`input[password]`, targets the live-suite password fails). Listwise 41-way loss already right. Bigger encoder last.
  - Eval protocol: acceptable elements, macro-average per task, gold history; report Recall@1/5/10/50 + CPU latency; check `metric.py` in Mind2Web repo.
  - Calibration: ECE (15 bins + equal-mass), Brier, temperature scaling on held-out *websites*, risk–coverage curve → thresholds (act / ask planner / ask user); calibrate the joint event, not per head.
  - Report's suggested order: official eval first → hard negatives + neighbour text → calibrate → bigger encoder only if needed.
- Prakash: "you are on autopilot, work on it, keep in mind limited GPU" → decisions logged in HANDOFF §4 (no Laya base; work order). Prakash: training/eval on private Kaggle isn't redistribution — agreed for eval; test data never used for training. Top-50 eval runs on CPU anyway.
- **Run 3 results** (`checkpoints/run3/`, best = epoch 5, 7.6 min/epoch): all 0.719 | goal 0.538 elem / 0.469 step | step-cmd 0.976 elem / **0.969** step (run 2: 0.931, but run 3 val commands are easier: own labels 70%). Epochs 5–6 add < 0.01 → **run 4 = 4 epochs** (saves ~15 GPU min).
- **Live suite run 3: 24/25** (run 2: 21/25). Fixed: both password cases, "search for Alan Turing" (TYPE), "cheap flights to goa" (full value). New fail: "choose the large pizza size" → TYPE on Customer name (radio targets are rare: 9 of 3,090 step examples). Not chased (dev case, rare type).
- **Phase 4 started.** Mind2Web `test.zip` (password from their README, `data/m2w_test/`, local only) + `scores_all_data.pkl` (MindAct DeBERTa ranker) downloaded to `data/m2w_dl/`.
  - `dompilot/official_eval.py`: official protocol from Mind2Web `metric.py` (every step counts; top-50 ranker candidates; element = any positive; action F1 = token-set F1 on "OP value", case-sensitive; step success = element ok and F1 = 1; macro per task). `--prepare-ranks` turns the pkl into `data/m2w_ranks_top50.json` with a safe unpickler (blocks code in the pickle). Saves per-step JSONL with logits next to the ckpt. CPU ~0.9 s/step → val ~17 min, all 3 test splits ~2.5 h.
  - First look (run 2, 10 val tasks, top-50 hard candidates): element 0.36, step 0.30 (vs 0.55 / 0.48 with 40 random negatives) — as the literature predicted. Main cause: wrong element among look-alikes. ~7% of steps lost to unlabelled positives (bare `<svg>` icons, no text anywhere) → limitation of text-only input.
  - `dompilot/calibrate.py`: ECE (15 equal-width + equal-mass bins), Brier, AURC, reliability table, per-head temperatures (diagnostic), **joint Platt scaling** on "step right?" (per-head temperatures made the product under-confident), act-or-defer thresholds with a Wilson 95% upper bound on error. Saves `calibration.json`.
- **Run 4 data (converting):** `HARD_NEGATIVES = 20` of the 40 negatives = MindAct ranker's top-ranked look-alikes for that step (train tasks only; val tasks' ranks used only in eval), rest random. Only change vs run 3 → clean comparison.
- `requirements.txt`: + ijson, kaggle, six.
- **Run 2, official protocol, val top-50 (goal kind, 123 tasks / 956 steps):** macro element **0.294** / action F1 0.724 / step success **0.251** / task 0.008. Causes: wrong_element 610, ok 206, no_positive 56, positive_unlabelled 39, wrong_action 35, not_in_topk 10. Our recall@1/5/10 among candidates 0.281 / 0.537 / 0.699. ~1.15 s/step CPU (49 candidates). Ref: MindAct ranker alone 26.8 elem on official Cross-Task test (not directly comparable: ranker saw our val tasks → only 1% not_in_topk vs ~11% on test).
- `official_eval.py --kind step`: step commands (training templates, seeded per step) on the same top-50 candidates = runtime-like metric. Run 3 on 3 tasks: recall@1 0.79 (vs 0.976 with random negatives).
- Run 4 data converted + checked (6,240 / 1,722, overlap 0, dup-label 0, span mismatch 0) → pushed: kernel v3 = run 4, 4 epochs, 2026-11-11.
- Run 3 official evals (goal + step kind) were **killed by Claude Code for low system RAM** (two evals in parallel + other apps). Not restarted — needs Prakash's OK; next time run them one at a time.
- Prakash freed RAM ("stopped all other processes") → evals may run in parallel again (~6 GB free).
- **Run 3, official protocol val top-50:** goal kind macro element 0.283 / F1 0.694 / step 0.245 (≈ run 2). **Step-command kind: element 0.786 / F1 0.908 / step 0.786 / task 0.285**; recall@1/5/10 0.826 / 0.969 / 0.986 when gettable; 105 of 956 steps unwinnable (no_positive 56, unlabelled 39, not_in_topk 10) → 84% of winnable steps right.
- **Calibration, run 3 step kind (in-sample, needs held-out check):** raw ECE 0.094 → joint Platt 0.038; Brier 0.126 → 0.107; AURC 0.041. Act if conf ≥ 0.846 → 60.5% of steps at 96.7% accuracy; ≥ 0.666 → 75.1% at 92.0%. Per-head temperatures: element 1.92, op 2.28 (both over-confident; product under-confident after per-head scaling → Platt on joint is the right tool).
- **Run 4 trained** (4 epochs × 7.5 min; best = epoch 4). Its own val now has hard negatives → not comparable to run 3 (goal elem 0.289, step-cmd 0.941). **Live suite 25/25** (pizza radio case fixed too), avg 611 ms.
- **Run 4, official protocol val top-50:** goal macro element 0.271 / F1 0.701 / step 0.241 / task 0.016 (≈ run 3). Step kind element 0.797 / F1 0.909 / **step 0.792** / task 0.293; recall@1 0.840.
  - Paired McNemar run 3 vs run 4 (same 956 steps): goal element p 0.70, goal step p 1.00; step-cmd element 11 vs 23 only-right, **p 0.058**; step-cmd step p 0.30. → hard negatives: small, not significant gain.
  - Step-cmd wrong_element 122: **83 exact duplicate labels** (picked element has the same label as the right one → unanswerable from text), 10 label-inside-label (often our 50-char truncation in commands), 29 different label. Wrong ones have mean conf 0.49 vs 0.85 when right; right element was #2 in 69/122. → excluding unwinnable + duplicates, step-cmd ≈ 94% right.
  - Calibration run 4 (fit on val step kind): raw ECE 0.091 → Platt 0.037; act if conf ≥ 0.782 → 65.3% of steps at 96.6%; ≥ 0.681 → 79.0% at 92.0%.
- **Decision: run 4 frozen as DOMPilot v1** (HANDOFF §4). Official test splits (goal kind) started on CPU, 3 in parallel (~0.5 GB each).
- **OFFICIAL TEST, DOMPilot v1 (run 4), goal kind, MindAct top-50 candidates (macro):**

  | split | element | action F1 | step success | task | not_in_topk |
  |---|---|---|---|---|---|
  | Cross-Task (252 tasks, 2,094 steps) | 0.286 | 0.686 | 0.254 | 0.016 | 113 |
  | Cross-Website (177 tasks, 1,373 steps) | 0.301 | 0.648 | 0.249 | 0.000 | 143 |
  | Cross-Domain | running | | | | |

  Reference (Mind2Web Table 2, Ele / Op F1 / Step SR): DeBERTa ranker alone top-1 26.8 / 21.6 / 24.5 Ele; Flan-T5-base generation 20.2/52.0/17.5 · 13.9/44.7/11.0 · 14.2/44.7/11.9; **MindAct Flan-T5-base (≈306M) 43.6/76.8/41.0 · 32.1/67.6/29.5 · 33.9/67.3/31.6**. Framing: DOMPilot here = stage 2 re-ranking the ranker's top-50 (like MindAct's Flan-T5), so compare with MindAct rows; it beats the ranker's own top-1 (esp. Cross-Website 30.1 vs 21.6) with 22.7M params and adds op + value. ms/step not a clean latency number (3 evals in parallel).
- **Test, step-command kind (runtime-like), top-50:** Cross-Task step 0.773 (element 0.776, recall@1 0.869 when gettable, task 0.258); Cross-Website step 0.703 (element 0.710, recall@1 0.814, task 0.192). Cross-Domain running.
- **Calibration transfers to unseen data** (Platt fitted on val, step kind): Cross-Task ECE 0.090 → 0.032, τ 0.782 → acts on 70.0% at 97.7%; Cross-Website ECE 0.100 → 0.028, τ 0.782 → 62.8% at 96.0% (val: 65.3% at 96.6%). τ 0.681 → 94.3% / 89.5% (target 90%). Literature expected poor transfer; here it held (same domains, new tasks/sites). `calibration_valfit.json` = val-only fit.
- `official_eval.py`: chunked scoring for whole pages (64 pairs at a time; verified identical: 20/20 actions, logit diff 0.0000); whole-page candidates in document order (tie-break like live extractor; "positives first" would win every duplicate tie). Note: top-50 mode breaks duplicate ties by ranker order (stage-1 info) — mention in report.
- Whole-page (no ranker, like runtime) sample running: first 30 Cross-Task tasks, goal + step kinds.
- Prakash asked for findings written like a scientist → **`RESEARCH.md`** (question, hypotheses H1–H7 with verdicts, experiments E1–E7, threats to validity, next experiments). CLAUDE.md now points to it; memory saved.
- **Test Cross-Domain (goal, official):** element 0.262 / F1 0.635 / step 0.234 / task 0.012 (MindAct-base 31.6 → ~74%).
- **Stopped at end of session (PC closing), partial results saved:** Cross-Domain step kind 432/912 tasks (step 0.734); whole-page E7 goal 14 tasks (step 0.270), step 15 tasks (step 0.679, recall@5 0.944; median ~530 candidates, max 3,362, ~145 s/step under load). `official_eval.py --resume` added (keeps finished tasks, redoes the cut one).
- **Resume next session (same flags + `--resume`):**
  - `official_eval.py --ckpt checkpoints/run4/checkpoints/best.pt --split test_domain --kind step --resume`
  - `official_eval.py --ckpt checkpoints/run4/checkpoints/best.pt --split test_task --top-k 0 --limit-tasks 30 --resume` (and `--kind step`)
  - then `calibrate.py checkpoints/run4/checkpoints/official_val_top50_step.jsonl --eval checkpoints/run4/checkpoints/official_test_domain_top50_step.jsonl`
  - then RESEARCH.md E5/E6/E7 cells, then Phase 5 (shortlist stage + duplicate policy + runtime loop).
- Neighbour text: pairs have room (median 57 tokens, p99 122, max 153 of 192) but +25–60% compute per pair (GPU per epoch and CPU latency). Held until run 4 results.

### 2026-11-12
- Resumed the stopped evals with `--resume` (two at a time for RAM): Cross-Domain step kind, whole-page step then goal (running).
- **Phase 4 done** (official numbers on all 3 test splits, goal kind; RESEARCH E6). **Phase 5 started and its "done when" met.**
- **E8 shortlist** (`dompilot/shortlist.py --study`, val whole pages, median 442 / max 3,622 elements): word-overlap recall@50 = **0.990 for step commands** (@20 0.959), 0.456 for goals. H8 supported for steps, wrong for goals.
- **Runtime** `dompilot/runtime.py` (design in HANDOFF §4): extract → shortlist (> 50 elements) → model → joint-Platt confidence → act if ≥ 0.782 else hand back with reason → wait → history. Extractor: clears old `data-dompilot` stamps each call (stale stamps could hit the wrong element) + records `href` (same-label links to one address = one choice).
- **E9 live runs (practice sites):** the-internet login → logout **4/4**; saucedemo login → open Backpack → add to cart **5/5** (screenshot: cart 1, "Remove"); saucedemo "click add to cart" on the list of 6 → **deferred** (6 × 16.7%, conf 0.53). Live suite still 25/25 after extractor changes.
- Next: Phase 6 planner — needs Prakash's choice of LLM/API (no Jev). Owed teaching: Phase 3 learn part + Phase 5 learn part (sync vs async Playwright, waiting for pages).
- **Final test numbers in:** Cross-Domain step kind 0.733 (element 0.736, recall@1 0.862, task 0.250); Cross-Domain calibration ECE 0.068 → 0.022, τ 0.782 → 72.0% kept at 97.0%. Whole page E7 (30 Cross-Task tasks, paired with top-50): goal 0.277 → 0.230, step 0.762 → 0.682 (both McNemar p < 0.001), ~9–11 s/step.
- **E10 running:** `official_eval.py --split val --top-k 0 --shortlist 50 --kind step` (does the free shortlist match the ranker?). `--shortlist K` option added.
- **Phase 6:** Prakash chose `claude -p` as planner (HANDOFF §4). `dompilot/planner.py` (closed loop; planner sees goal, page, elements, steps done, DOMPilot feedback; DOMPilot uses the planner's element number only after it deferred). `runtime.decide(page, cmd, elements)` + `decide_on(cmd, element)` (slow path).
- **E11 end-to-end (one sentence):** the-internet login→logout 4 actions, all by DOMPilot alone; saucedemo login + add Bike Light 4 actions, 3 alone + 1 planner-picked after DOMPilot deferred on 6 identical "Add to cart" (screenshot verified: Bike Light "Remove", cart 1). Planner ~4.6 s/call, DOMPilot 0.1–0.3 s/step. **Phase 6 "done when" met.** Planner commands carry region context ("the button directly below the Bike Light link") → neighbour text now worth testing.
- **E12 running:** `dompilot/planner_bench.py --steps 120` — DOMPilot on real planner commands vs synthetic (hypotheses H12a–c written in RESEARCH.md before the run).

### 2026-11-13
- **E10 done:** free shortlist(50) + model 0.699 vs ranker top-50 0.792 (val step kind; p < 0.001) — 85% of the gap = exact ties between duplicate labels (ranker order breaks ties with HTML context; on val it was also trained on these tasks). Shortlist itself lost the target in only 8 steps. H10 refuted; runtime keeps the shortlist (duplicates are deferred safely).
- **E12 done (120 val steps, real Haiku planner commands):** DOMPilot follows the planner's intended element **0.908**; planner's own element right 0.533 vs DOMPilot on its commands 0.525 (p = 1.0) at ~5 s vs ~0.2 s per step; when the planner is right, DOMPilot element 0.953; step success 0.450 vs 0.817 on synthetic commands, but the drop = planner path choice vs Mind2Web gold (all 9 op/value misses were planner-vs-gold differences). Shortlist keeps the planner's element 0.983.
- Decision: **E13 neighbour text postponed** (GPU budget; would only turn duplicate defers into fast actions). Bottleneck now = planner. Next: Phase 7 (clean latency benchmark, fresh live test set, end-to-end task set, report).
- **E13 latency (clean, single process):** 25 live commands / 9 sites — DOMPilot 25/25, median **58 ms** (p90 230 ms) + extract 15 ms; LLM (Haiku via claude -p) choosing the element 25/25, 3.7 s wall, **1.4 s** model call alone → ~24× faster than the bare LLM call. `dompilot/latency.py`, results `checkpoints/run4/latency.json`.
- **E14 fresh live test (run once):** `tests/live_cases_fresh.json`, 21 commands on 7 new pages (practicetestautomation, demoqa, the-internet /dropdown, python.org, quotes.toscrape login, testpages.eviltester, books.toscrape Travel) → **21/21**, avg 277 ms. Extractor limitation found: the-internet /checkboxes (text node next to box, no `<label>`) → checkboxes dropped as unlabelled.
- **E15 end-to-end (10 one-sentence tasks, 8 practice sites, independent end-state checks):** **10/10 verified**; 32 actions = 27 DOMPilot alone (84%) + 5 planner-picked after defers (all real ambiguities: duplicate "Add to cart", two "love" links, Login button vs link, cart badge "1"); no wrong action. Planner 189 s / 47 calls, DOMPilot 4.7 s total. `dompilot/e2e_tasks.py`, results `checkpoints/run4/e2e_tasks.json`. `planner.run` gained `verify=` and `rt=`.
- Phase 7 experiments done (E13 latency, E14 fresh live 21/21, E15 e2e 10/10). Next: the final report (from RESEARCH.md) + owed teaching.
- Prakash tested `planner.py youtube.com "Play a cat video" --show` → crash: URL without `https://`. Fixed: `extractor.normalize_url()` used by extractor/predict/runtime/planner. Re-run (headless): success, cat Short playing (screenshot `checkpoints/run4/youtube_test.png`); 3 actions, 2 DOMPilot alone.
- Planner wrote conditional/waiting commands ("wait for …, then click the first video", "check whether … if paused …") → DOMPilot correctly deferred, but planner calls wasted. Added prompt rules (no conditions/waiting/checking; name "the first result" by its exact label). Re-run: 0 conditional commands, success again (4 actions, 2 alone; defers: Search box vs Search button same label at conf 0.79 ≈ τ; shortened video title).
- `predict.py` default checkpoint → run 4 (was run 1).

### 2026-11-13 (branch "UI")
- Prakash wants a UI → **browser extension, demo/testing version first** (his choice; daily-use version later). Design approved in chat: side panel, works on the current tab, Planner checkbox (goal via `claude -p` vs one command to DOMPilot only), plain log, Run/Stop, max 10 actions, local Python server decides.
- Built: `extension/` (MV3: manifest, background.js, panel.html, panel.js, README.md) + `dompilot/server.py` (stdlib HTTP on 127.0.0.1:8765; POST /step; answers only `chrome-extension://` origins on POST; /health open). Collector JS moved to **`dompilot/collect.js`** = single source for extractor.py (Playwright) and the extension (server copies it to `extension/collect.js` at start). `planner.py`: `elements_text()` helper; errors raise RuntimeError (not SystemExit).
- Tests: live suite still 25/25 after the collector move; server origin checks (no Origin / website → 403 on POST); Playwright simulation with the panel's own `actInPage` code (saucedemo login + Bike Light ✓; "click add to cart" on the login page → DEFER 0.74); **real unpacked extension in Chromium**: panel's own `run()` — one command ✓, planner goal on saucedemo ✓ (4 actions, 33.5 s, screenshot: Bike Light "Remove", cart 1), no JS errors.
- Not yet checked: side panel in Brave (Chromium-based; should work — fallback = popup window if not).

### 2026-11-13 (plan language, Phase 8)
- Prakash (from a side conversation, `docs/ideas/2026-11-13-plan-language.md`): the step loop calls the LLM before every action → barely different from an LLM agent. New direction: **the LLM writes a short program in our language, DOMPilot runs it**; then **DOMPilot v2** (goal-level). "do it, autopilot, plenty of time". Agent's calls in HANDOFF §4 (own grammar, never exec; one interpreter behind a browser interface; budgets + irreversible guard; GPU = Kaggle free). Roadmap: Phase 8 plan language, Phase 9 v2.
- Built: `docs/plan-language.md` (spec), `dompilot/plan_lang.py` (parser + interpreter: repeat / if found / else / go back / report / done / do with remembered expansions in `data/skills.json` / pick in patches / click|open next; exceptions → LLM patch; budgets 30 actions, 12 LLM calls; RISKY-words guard), `dompilot/plan_run.py` (Playwright adapter + `claude -p` program writer), `tests/test_plan_lang.py` (22 unit tests with fakes; pytest added to requirements).
- Found + fixed while testing: (1) "nothing matches" spreads softmax evenly → `if found`/`next` said yes → now same-label mass + spread guard; (2) generic descriptions ("book title") ground to the wrong element ("Books") → `next` now = **items of the same list as one named item** (collector records a tag.class `path`; Element.path), (3) navigation race on extract → `extractor.safe_extract`.
- First runs: hand-written "first three Poetry books" → 4 actions, 0 LLM calls; LLM-written → click Poetry + report, then a 3-line loop → 4 actions by DOMPilot, **2 LLM calls**. Smoke test E17 task 13 (add 5 elements): step 6 calls / 38 s, **plan 1 call / 15 s**, pure LLM 6 calls / 40 s; all verified.
- E17 (16 tasks × 3 modes: step / plan / pure LLM) running; E16 absence study (`dompilot/absence_study.py`) written, runs after E17 (keeps E17 timings clean). Pure-LLM baseline = `planner.run(pure=True)`; `compare_modes.py` records visited pages for loop-task checks.
- Extension: Plan mode (default) in `panel.html/js` (act incl. Enter for `search`, back, stop), server `/plan/start` + `/plan/next` (interpreter thread per run, `ExtensionEnv` via queues, ThreadingHTTPServer). Not yet tested end-to-end.
- **E17 done (16 tasks × 3 modes, verified end states):** step 16/16, 6.1 calls, 48 s/task · **plan 16/16, 2.2 calls, 26 s/task** · pure LLM 15/16, 5.1 calls, 35 s. Plan fewer calls on 15/16 tasks (sign test p ≈ 0.0001). H17 partly: 2.8× fewer calls (loops 3.2×), not ≥ 5×. Step loop is the slowest mode (defers cost planner calls). Results `checkpoints/run4/compare_modes.json`.
- **Extension plan mode tested (simulation, real server):** `tests/sim_extension_plan.py` plays the extension with the panel's own `actInPage` (copied from panel.js at run time). python.org "search the site for decorators" → 1 LLM call, `search` = type + synthetic Enter → form submitted (`/search/?q=decorators`). books.toscrape "first three Poetry books" → click Poetry, report, `repeat` + `open next` + `go back` → 4 actions all DOMPilot, 2 LLM calls. Fixed: server log line expected `status` (plan replies carry `need`). Real unpacked-extension check in Chromium/Brave still to do.
- **Real unpacked extension, Plan mode (Chromium via Playwright, `tests/real_extension_check.py`):** the-internet "add exactly 5 elements" → program `repeat 5: click "Add Element"` → 5 actions by DOMPilot, **1 LLM call, 15.5 s**; screenshot shows exactly 5 Delete buttons. (Script points the panel's `chrome.tabs.query` at the target tab, since the panel opens as a tab there.)
- **E16 done (absence):** calibrated confidence AUROC 0.872 but **37% false "found"** at τ (absent target → v1 acts on another element); raw logit AUROC **0.954**. Gates deployed (HANDOFF §4): act needs logit ≥ 0, `if found` needs logit ≥ 3 (live probes: full labels 4.3–8.9, absent ≤ −2.3). L = 3 for actions blocked 8/46 live commands (phrasing-dependent scale) → kept at 0. Learned "none" planned for v1.5.
- **Sub-goals done:** `data/subgoals.jsonl`, all 1,009 tasks (0 invalid), 3.4 sub-goals/task, median 2 actions each.
- **v1.5 built (data + runtime, not trained yet):** `data_prep.py` — kinds goal/subgoal/step, virtual candidates `done`/`none` in every list, done examples (next sub-goal's page), none examples (12%), val adds a `none` copy of every step command (patch script kept in `data/scratch/patch_v15.py`). Runtime/plan_lang/official_eval/absence_study handle v1.5 only when the checkpoint has `dompilot.json` {"virtual": true}: picking done/none = that answer; `if found` = p(none) < 0.5; `do` = DOMPilot acts until done, LLM expands the rest. v1 unchanged (regression-checked). Hypotheses H18a–d in RESEARCH before training. Conversion running.
- Owed teaching, written form: `docs/learn/01-how-dompilot-decides.md` (tokens, cross-encoder, softmax, cross-entropy, heads, training loop, overfitting, calibration) + runnable `docs/learn/examples/` (tokens, softmax_ce, tiny_training) + 5 exercises. Prakash should run them and answer the exercises.
- **v1.5 data converted + checked:** train 7,219 (goal 2,089 / subgoal 2,069 / step 2,082 / done 979; 471 of them target `none`), val 3,709 (goal/subgoal/step/none 861 each, done 265); overlap 0, all virtual targets correct, both virtual lines in every list, span mismatch 0, dup-label 0. **Run 5 pushed** (kernel v4, 4 epochs) 2026-11-13.
- **Run 5 = v1.5 evaluated (RESEARCH E18): not adopted, v1 stays.** P1 val step 0.771 vs 0.792 (p = 0.032; 16 false done/none), goal 0.234 vs 0.241 (n.s.); acts alone 58% vs 65% at ≤ 5% error; learned none AUROC 0.962 = raw score 0.962, p(none) < 0.5 → 44% false found; done 0.894, sub-goal 0.49; live 25/25 + 21/21; `do` login sub-goal not solvable pair-by-pair (which value → which field). `if found` now raw score for all models. Checkpoint marked `checkpoints/run5/checkpoints/dompilot.json`; its calibration in `calibration_valfit.json`.
- **`near` clause added** (`click/open "<what>" near "<anchor>"`: copy of identical elements closest to the anchor in page order; spec + prompt + 3 tests). **E19 (first run)**, tasks 2/6/8 × with/without near × 3: near 2.62 LLM calls/run vs 3.67 (−29%), patches 1.25 vs 1.89; task 2 (Bike Light) 2/2/1 calls vs 4/4/4; task 6 planner never used near (no change); 1 crash in near condition.
- Bugs found by E19: (1) parser turned quoted digit text (`click "1"`, the cart badge) into an int → crash; fixed (numbers only for repeat/pick N) + test. (2) patch prompt: the LLM returned the whole program instead of the failed line → re-ran finished steps; prompt now says "ONLY the replacement, do not repeat lines that ran" and mentions near. **E19b** (same design, fixes in) running.
- **E19b done:** with near 9/9, 2.33 LLM calls/run, 20 s vs without 9/9, 3.44, 26 s (−32% calls); task 2: 1/1/1 vs 3/3/3, task 8: 3/2/2 vs 4/4/3, task 6 no change (planner doesn't foresee those duplicates). Sign test 7/1/1 p ≈ 0.07. No wrong clicks. Caveat: patch prompt mentions near in both conditions → gap conservative. RESEARCH E19 written.
- **E20 int8 (dynamic quantization):** val step 0.794 vs 0.792 (n.s.), live 46/46 both, but live decide median 75 ms vs 58 ms (0.82×; only big pages gain ~1.2×), acts alone 40 vs 43; API deprecated → **not adopted**, fp32 stays. `load(..., int8=)`, `official_eval --int8`, `Runtime(int8=)` kept as options.
- **`open next result`** added (page's main result list from structure: same-path links, ≥ 3 targets, labels ≥ 3 words avg, score = items × words; probe: book titles / YouTube titles / HN titles picked, none on quotes/python.org home; 2 tests → 28 pass). `ClaudePlanner(near=, next_result=)` switches; generic `dompilot/ablation.py`. **E21** (tasks 11/15/16 × on/off × 3) running; H21 in RESEARCH before the run.
- **E21 (open next result, tasks 11/15/16 × on/off × 3):** on 7/9 verified, **2.00 calls/run**, 0.33 reports, 20 s vs off 8/9, 4.00 calls, 1.67 reports, 37 s. Poetry and Travel: **1 call every run, 0 reports** (vs 2–3). YouTube: on 1/3 verified (4 calls), off 2/3 (6–11 calls) — failures because after `search`+Enter the runtime read the page before YouTube rendered results. Fixed: `runtime.act` waits for the URL to change + 1.5 s after Enter; `open next result` re-reads up to 2× (env.wait) before failing. **E21b** (task 16 on/off × 3 with the fix) running.
- **E21b (YouTube, fixed):** on 3/3 verified, **1 call/run**, 9 s vs off 3/3, 2 calls, 19 s. → Poetry/Travel/YouTube are now one-LLM-call tasks (E17 step loop: 7/11/14 calls). RESEARCH E21 written; H21 supported.
- **E22 (improved plan language, all 16 tasks × 2):** 32/32 verified, **2.1 / 1.8 calls/task** (19–22 s); 11/16 tasks = 1 call in both reps incl. all loop tasks. H22 (≤ 1.5) not met: extra calls = verification reports on forms + flaky pages (demoqa ads). → **`if text "<words>"`** added (plain visible-text check; Playwright + extension + server + prompt rule; 2 tests → 30 pass). **E23** ablation (tasks 3/4/9 × on/off × 3) running.
- **E23 (if text, tasks 3/4/9 × on/off × 3): H23 refuted** — 2.67 vs 2.00 calls/run (9/9 both). LLM guessed confirmation text of an unseen page → else → report; seeing only elements, it re-submitted the form 4+ times (budget capped). Decisions: `if text` off in the default prompt (kept in the language); reports/patches now include 1,200 chars of visible page text (`plan_lang.page_text`).
- **Repeated-submit guard** (plan_lang `COMMIT` words: pressing the same submit/save/confirm/... button twice on one page → stop and report; test → 31 pass). **E24** (final system: step ×1, llm ×1, plan ×2 on all 16 tasks, today's code) started; H24 in RESEARCH.
- **E24 final system (today's code; step ×1, llm ×1, plan ×2, 16 tasks):** step 16/16, 5.75 calls, 34 s · pure LLM 15/16, 5.81 calls, 35 s · **plan 32/32, 1.38 calls/task, 15–16 s, DOMPilot 110/115 actions**. Plan fewer calls than step and than llm on 16/16 tasks (p = 3e-5). 11/16 tasks = 1 LLM call in both runs (all loop tasks). **H24 supported; Q6 answered yes.** 4.2× fewer calls overall (loop tasks 7–14×).
- **Prakash's extension run (YouTube, logged in): "Create a playlist ... one breakfast for every day, no repetition in a week"** → program `search` + `repeat 7: open next result / do "save this video to playlist Breakfast Week ..." / go back` → panel stopped after the first video (a Short). Reproduced (logged out): the server ran **12 silent LLM calls in one request (~100 s)** — the LLM used `report "Sign in, then reply continue"` to talk to the *user*, but report only goes back to the LLM. Fixes: **`ask "<message>"`** (stop and tell the user), **no-progress guard** (4 LLM calls in a row without an action → "stuck"), **panel wait indicator** ("⏳ planner thinking… N s"); prompt rule "user must act → ask". Re-run logged out: 1 call, 7.7 s → "Please sign in ...". 33 tests pass. Logged-in path (save Short to playlist) still untested by the agent (needs his account).

### 2026-11-14
- Prakash: "run an agent to test this yourself on Chrome" + "autopilot, try making the model accurate". **E25 diagnosis in his signed-in Chrome (read-only; dialogs cancelled, nothing saved):** `open next result` picks YouTube's Shorts shelf; on a Short, Save is in More actions → "Save to playlist" → dialog ("<name> <privacy>" rows, "New playlist") → form ("Choose a title", "Visibility", "Cancel", **"Create" duplicated by the header's "Create"**). DOMPilot v1 on exact labels: all right (0.92–1.00); on paraphrases weak ("click Save" weak; "the playlist name field" → Search box first; "click Create" 50/50).
- H26 (earliest result list) tried: no change on 5 live pages; YouTube's logged-out layout puts Shorts first anyway → kept (harmless), not a fix.
- **H25 (paraphrase training) in progress:** `dompilot/paraphrases.py` (claude -p, 2 planner-style commands per Mind2Web step, value kept exact; 3 shards in parallel), data_prep = v1 recipe + kind "para" (USE_VIRTUAL False), `dompilot/planner_replay.py` (replays E12's 120 real planner commands on any checkpoint; v1 baseline reproduced: agree 0.908, element 0.525, 0.953 when planner right).
- **Safety (from E25):** a `do` inside `repeat 7` whose expansion creates a playlist would be replayed every round (7 playlists). Fixed: creation buttons ("Create", "New …") pressable once per run on any page (`plan_lang.CREATE`), prompt rule "one-time steps before the loop; a do in a loop must be repeatable". Test → 34 pass.
- Paraphrases done: `data/paraphrases.jsonl`, 7,101 steps, 14,196 planner-style commands (value kept exact; 0 dropped). Run 6 data conversion started (v1 recipe + kind "para", 1/3 each in train; val: goal/step/para).
- Run 6 data checked (train 6,240 = goal 2,089 / step 2,151 / para 2,000; val 2,550 = 861 / 861 / 828 para; no virtual lines; spans OK) → **run 6 pushed** (kernel v5, 4 epochs).

### 2026-11-26
- Run 6 finished on Kaggle (status COMPLETE); the background watch had been killed earlier (low RAM). Not downloaded/evaluated.
- **Prakash: "I don't find it promising. Let's use Laya."** → HANDOFF §4 row (reverses "Laya = baseline only"). Read the Laya cards: base `convaiinnovations/laya` is near chance zero-shot and meant to be fine-tuned; `cklxx/laya-browser` v19s is Laya already fine-tuned as a browser policy (mmBERT-base 322M, Apache-2.0) → chosen as the candidate.
- Downloaded laya-browser (pinned revision, sha256 checked, 644 MB), vendored + reviewed its model code (`dompilot/laya_model.py`), adapter `dompilot/laya_adapter.py` (our element list ↔ laya's page format), `tests/laya_smoke.py` (toy page: right op + element ×3, ~3 s each on CPU).
- RESEARCH Phase 10: H27a–c + decision rule written **before** measuring. E26 running: `dompilot/laya_eval.py` (official test, first 25 tasks per split, step + goal kinds, paired with v1; then E12's 120 planner commands). Log: `checkpoints/laya-browser/e26.log`.
- **Prakash: "I asked you to use Laya instead of MiniLM"** → Laya is now the default model: `runtime.DEFAULT_CKPT = checkpoints/laya-browser` (server, plan_run, extension all use it); MiniLM via `--ckpt checkpoints/run4/checkpoints/best.pt`. Runtime: op named by the command → only that op's target question (1 pass); values read from the command (`laya_adapter.value_from`); page url/title/text passed to Laya (plan_lang, server, panel.js step mode now sends `text`).
- E26 (partial, 115 paired steps): Laya 0.635 vs v1 0.765 element (p = 0.0015), 9.2 s vs 1.2 s. Run died at 11 tasks (two Laya processes + Chromium → RAM) → **one Laya process at a time** from now on.
- E27 (live): Laya 22/25 dev, 20/21 fresh (v1 24/25, 21/21), median 1.8 s; Laya's raw score can't tell absent targets → gates `checkpoints/laya-browser/laya_gates.json` (p ≥ 0.3, score ≥ 6) + word match for `if found`. 38 tests pass (`tests/test_laya_adapter.py` new).
- **H28 fine-tune pushed:** `dompilot/laya_data.py` (run-6 set + page text/history → `data/laya_{train,val}.jsonl`), `dompilot/train_laya.py` (CE on Laya's op + target questions, token embeddings frozen, 3 epochs, lr 2e-5, temperature refit), new private Kaggle dataset `chaurasiaprakash/dompilot-laya` + kernel `chaurasiaprakash/dompilot-laya-train` (v1). CPU smoke test passed (4 examples, checkpoint loads in Runtime).
- Prakash asked: original Laya or laya-browser? Agent: fine-tune laya-browser first (faster on CPU, already web-trained; original = ModernBERT-large, ~2.5× compute, 192-token option budget); original only if this falls short. Read laya-browser's training data (RESEARCH Phase 10): all goal-level (Qwen-written goals on ~421 pages, all of Mind2Web train, NNetNav, synthetic webgym + DAgger, WebChain) — no step commands.
- **E28 test run (plan language, 16 tasks, Laya):** run 1 14/16 (password typed into Username: fields shown empty; "open shopping cart" → Login: Laya advances the goal) → fixes: fields carry earlier typed values (`filled_from`, also in fine-tune → Kaggle kernel v2), click must share a word with the label (`mismatch`). Run 2 15/16 (6 identical "Add to cart" → raw score 0.8 < gate 6) → score gates off for Laya. **Run 3: 16/16, 1.6 LLM calls/task, 21 s/task** (MiniLM E24: 16/16, 1.38, ~16 s). 40 tests pass.
- Prakash tested in Brave ("open deathnote s1 ep 5": done, 35 s, "felt slow"). **E29:** Laya ~3 s/decision on a 114-element page; with 50 options its 768-token option budget cut the command to ~18 tokens → Laya shortlist 30, page text 300 chars, τ 0.15 → live 24/25 + 20/21, 1.6 s median. Fine-tune switched to a short input (no rules text) → dataset v3 uploaded, but **kernel v3 push refused: "Maximum batch GPU session count of 2 reached"** (v1 + v2 still QUEUED; CLI can't cancel) → Prakash to cancel v1/v2 on kaggle.com, then push v3.
- Prakash: "what's the point if it makes so many calls — I asked for a program". Cause: planner prompt told it to `report` where it couldn't see the next page. **E30:** prompt now = write the whole task to done, guess names on unseen pages, failures patch automatically, do only what the goal asks; runtime never guesses between identical copies. **16/16, 1.1 calls/task (14 tasks = 1 call), 18 s/task.**
- Next: download → `checkpoints/laya-dompilot/` → `laya_eval.py --ckpt checkpoints/laya-dompilot` (same 25 Cross-Task tasks; planner set) + `laya_gates.py` → H28 decision → default checkpoint.

### 2026-11-26/27 (E31: video players)
- Prakash asked whether JS-rendered actions are missing from what the model sees → yes for click/hover-revealed menus, late content, listener-only divs, shadow DOM, iframes (collector = one DOM snapshot of the top frame).
- Prakash's Brave run "open solo leveling s1 e3 with thai captions": 5 LLM calls, 58.6 s, `ask` — "Thai captions were available, but I had to hover the video". **Diagnosis:** player = cross-origin iframe (JW Player, `megaplay.buzz`), never read; controls hidden while playing until the mouse moves; the extension's `el.click()` is ignored by JW's caption menu; envs decided on stale snapshots. S1 ep 3 truly has no Thai (only Off/English) — Thai is on S2 ep 3, where his run stayed.
- **Fixes:** collector reads all frames ≥ 150×100 + wakes `<video>` players (script-made mouse moves, 120 ms wait); `extractor.locate`; extension `allFrames` + frame map, real-click event sequence; `observe()` re-reads after 2 s (`FRESH_S`; extension `read` round trip); `pick N` survives renumbering; `/plan/start` keeps page text. 49 tests pass (new: `tests/test_frames.py`, `tests/test_panel_click.py`, a pick test).
- **Result (S2 task):** extension path 3/3 verified Thai, 1/3/1 LLM calls; Playwright harness 7/8, median 3 calls (planner's extra lines). RESEARCH E31, HANDOFF §4 + §11 updated.
- Regression: 16 tasks 15/16, 1.4 calls/task, 20 s; miss = YouTube task 16 ("no result list" after the 2nd back) — A/B wake on/off 3/4 vs 3/4, same failure in both → YouTube variance. Open: make `open next result` robust after `go back` on YouTube.
- Prakash: restart `server.py` **and reload the extension** (collect.js + panel.js changed).

### 2026-11-27 (E32: DOMPilot MCP for browser tests)
- Prakash: the real use is testing his own projects — another agent should run browser tests through DOMPilot, and the agent here monitors runs and fixes DOMPilot. Gave him a prompt for the other agent (use only DOMPilot tools, `expect_text` per test, classify APP BUG vs DOMPILOT BUG, don't work around DOMPilot, report file with run ids).
- Built `dompilot/mcp_server.py` (stdio JSON-RPC, no SDK): `dompilot_run_test`, `dompilot_run_program` (`llm_help=false` = zero LLM calls), `dompilot_get_run`, `dompilot_list_runs`; traces in `runs/<id>/` + `runs/index.jsonl` (git-ignored; password-like values masked). `LANGUAGE` moved to `plan_lang` (light import for the tool description). `plan_run.run_task` takes `planner=` / `tracer=`. `compare_modes` keeps step logs.
- E2E on `tests/fixtures/mini_app` (localhost) found and fixed: `near` with a plain-text anchor (`PlaywrightEnv.nearest`, same card/row), `done` inside a `do` expansion ended the whole task. `expect_text` caught a false "done". 61 tests pass.
- Register in the project to test: `claude mcp add dompilot -- D:\re-light\minor-project\.venv\Scripts\python.exe D:\re-light\minor-project\dompilot\mcp_server.py`. Don't run `server.py` (extension) at the same time (two Laya models).

### 2026-11-27/28 (autopilot run, Phase 11)
- Prakash: "it's all yours ... single planner call ... it should be learning every time ... make a team like a company". Laya stays (MiniLM "dumb"), make it faster; git allowed (local repo in minor-project, checkpoint commits, never pushed); all-out usage; laptop safety: Laya capped at 6 threads, RAM/CPU watcher (`dompilot/resources.py`) + bench waits for resources.
- Phase 1 workflow (7 agents): research (plan caching & memory, self-learning, CPU speed) + failure audit + code map -> `research_notes/autopilot/`; hard benchmark built and validated: `bench/local` (7 SPA apps, 35 tasks, 70 variants) and `bench/public` (45 tasks: youtube, video, shopping, forms).
- Built: site memory (`dompilot/memory.py`, E33: replay verified programs as templates, page map for the planner, verified decisions, per-site skills), exact-label fast path (E34: 16/16, 1.2 calls/task, 17 s), training log (E35), `bench/run.py` + `bench/report.py`.
- Phase 2 workflow (11 agents: 4 implementers + reviewers + fixers): page reading/actions, interpreter/planner, memory hardening, Laya speed (loader 40.9 -> 4.8 s, 2.77 -> 1.08 GB) -> merged, 303 tests.
- Bench baseline e33_local_v2: cold 22/35, 3.40 calls; warm 23/35, 1.66; variant 46/70, 2.29 (warm vs cold where both verified: 2.43 -> 0.38 calls, 13.5 -> 4.9 s). Findings F1-F6 fixed (E37), 312 tests; re-run e37_local running (first 20 runs: 0 failures).
- Kaggle fine-tune "COMPLETE" but crashed (KeyError 'options'; no checkpoint). Fixed + CPU smoke run OK; **Prakash: push it** - `kaggle datasets version -p kaggle_laya/dataset -m "fix options" --dir-mode zip`, then `kaggle kernels push -p kaggle_laya/kernel`.
- Leftover: 4 agent worktrees in D:\re-light\.claude\worktrees (outer repo; removal was denied to the agent) - `git -C D:/re-light worktree remove --force .claude/worktrees/wf_634087fd-033-N` + `git -C D:/re-light branch -D worktree-wf_634087fd-033-N` (N = 1..4).
- E37-E42 (2026-11-28): bench findings F1-F14 fixed; the lead's own changes adversarially reviewed (E39: 30/31 findings confirmed, all fixed in 3 groups, re-reviewed); public-suite root causes (E41, 36 entries) fixed in 3 groups (collector / interpreter / runtime), re-reviewed; 602 tests. Localhost E40: **124/140 verified, 1.51 calls/run; repeats 0.14 calls, 4.8 s** (baseline 91/140, 2.41). Public E38 (pre-fix): 28/45 cold, warm 0.43 calls where cold worked; E44 re-run of both suites in progress.
- Speed: int8 encoder passes the live gates (25/25 + 20/21, 1.17x) but is lower on paired Mind2Web steps (70 vs 73/115, n.s.) -> off; short format 3x faster but 19/21 fresh -> off (it is the fine-tune's format). Loader 40.9 -> 4.8 s, 2.77 -> 1.08 GB (E36).
- Kaggle fine-tune: crashed (KeyError fixed, CPU smoke OK) - Prakash to push dataset version + kernel (agent not allowed to publish to his account).
- E44-E48 (2026-11-28): public suite 148/180 (E44); integration review E45 (13 cross-group defects fixed); final localhost E46 **128/140, 1.53 calls/run, repeats 0.10 calls / 5.3 s**; E46 public 141/180 (E45 safety cost) -> E48 fixes (settle window, pop-under doubts) and a final public re-run. 749 tests. Report for Prakash: docs/autopilot-report.md.
- E48 final (2026-11-28): public **153/180 verified, 1.31 calls/run** (vs first public run 112, 2.26: p = 1e-8 / 3e-7); localhost **129/140, 1.66 calls/run** (vs baseline 91, 2.41: p = 4e-10 / 0.009); repeats 0.23 (local) / 0.34 (public) calls. RESEARCH §4 table, threat 8 (single runs, sampling planner) and §7 'Where we are heading' updated. Final code = E48. Next: Kaggle fine-tune push (Prakash), cold-run cost, 3x repeated runs.

### 2026-12-11/12
- Repo pushed to https://github.com/MeDeveloperWeb/DOMPilot (master). Agent clones and old worktrees moved to the Recycle Bin.
- E49 Kaggle fine-tune (kernel v3) finished: val step 0.83 -> 0.97, but on the paired Mind2Web test steps 76/115 vs base 73 (p = 0.58) vs MiniLM v1 91 (p = 0.004); live gates 23/25 + 20/21; 562 vs 1,204 ms. Base Laya stays default; fine-tune kept in checkpoints/laya_ft_v3. Last week: final report, slides, demo, viva prep.
- 2026-12-12 (automation, Prakash away): E50 v4 fine-tune (79 vs base 73/115, p = 0.15; gates 25/25 + 20/21). E51 v5 (all three forms per step, from v4) training on Kaggle (private dataset dompilot-laya-v4 uploaded). E52 MCP step-by-step tools: the calling agent plans, DOMPilot acts (no second LLM), learns on close(goal_achieved); docs/mcp.md. Final report drafted in report/ (LaTeX, 8 chapters + appendices, 13 figures, ~57 pages of chapters), two independent fact-checks applied (found: v1 paired-step count is 88/115, not 91 - fixed in RESEARCH E49-E51). Remaining: v5 result + model-swap decision (end-to-end check), slides, viva prep (no demo video - Prakash).
- 2026-12-12 evening: E51 v5 = 85/115 (base 73, p = 0.0018; MiniLM 88, p = 0.51); E53 end to end 16/16 at 1.1 calls, localhost 129/140 = base (p = 1), calls 1.70 vs 1.66 (p = 0.70) -> **v5 is the default executor** (rollback: DOMPILOT_CKPT=checkpoints/laya-browser). Prakash: reload server.py / extension to pick it up.
