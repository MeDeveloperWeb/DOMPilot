# DOMPilot — Research Notebook

The scientific record of the project: what we asked, what we expected, what we ran, what came out, and what it means.
`PROGRESS.md` is the day-by-day log; this file is the argument. Update it after every experiment.

**How an entry is written:** question → hypothesis (written *before* the result) → setup (what changed, what stayed fixed) → result (numbers + test of significance where possible) → conclusion (supported / not supported / unclear) → decision.

---

## 1. Research question

> Can a **small text-only encoder** (22.7M parameters, runs on a laptop CPU) choose the right web element, operation and value for an instruction, accurately enough to act as the "hands" of a web agent whose "brain" is a separate planner — and can it **know when it is unsure**, so the planner takes over?

Sub-questions:

| # | Question | Status |
|---|---|---|
| Q1 | How accurate is it on the official Mind2Web test splits, compared with published systems? | **Answered for v1** (§5, E6) |
| Q2 | How accurate is it in the runtime setting (planner sends a step command, page has many elements)? | **Answered**: Mind2Web pages (E6, E7, E10), live practice sites (E9, E11), real planner commands (E12: follows the planner 91%, right 95% when the planner is right) |
| Q3 | Is its confidence honest, and does a defer threshold give high accuracy on the steps it keeps? | **Answered: yes, and it transfers to unseen tasks/websites** (E5) |
| Q4 | What limits it? (data, model size, ambiguity, the candidate ranker, planning) | Partly answered (E2, E4) |
| Q5 | How fast is it on CPU compared with an LLM / screenshot-based agent? | **Answered vs an LLM executor** (E13: 58 ms vs 1.4 s model call, equal accuracy on 25 live commands); screenshot agent not measured |
| Q6 | Can the LLM think *rarely* — write a short program once, handle only exceptions — while DOMPilot does all the acting, without losing task success? | **Answered: yes** (E24: 32/32 verified, 1.38 LLM calls/task, 4.2× fewer than the step loop, DOMPilot 96% of actions) |

## 2. System under study (v1)

- **Input:** instruction (task goal *or* step command) + `Previous: <last 4 actions>`, paired with each interactive element written as `[i] role "label"`.
- **Model:** `cross-encoder/ms-marco-MiniLM-L6-v2` (22.7M) scores every (instruction, element) pair → softmax over elements. Op head (CLICK/TYPE/SELECT) on the chosen pair's element tokens. Value head = start/end span copied from the instruction.
- **Confidence:** p(element) × p(op), then joint Platt scaling (E5).
- **Training data:** Mind2Web train split (1,009 tasks) → 6,240 training examples (886 tasks), 50% goals / 50% synthetic step commands; 40 negative elements per step.
- **Frozen v1 = run 4** (`checkpoints/run4/checkpoints/best.pt`), trained 4 epochs on a Kaggle T4 (~30 GPU minutes).

## 3. Evaluation protocols (what each number means)

| Name | Candidates per step | Instructions | Used for |
|---|---|---|---|
| **P0 — own val** (`train.py`, `evaluate.py`) | target + 40 sampled negatives | goal / step | quick training curves only; changes with the data, so **not comparable across runs** after run 2 |
| **P1 — official top-50** (`official_eval.py`) | MindAct DeBERTa ranker's top 50 | goal (official) or step (`--kind step`) | the comparable number; exact Mind2Web `metric.py` rules |
| **P2 — whole page** (`official_eval.py --top-k 0`) | every labelled candidate (~580) | goal / step | runtime-like (live agent has no ranker) |
| **P3 — live suite** (`live_eval.py`) | real pages, 9 sites, 25 cases | step commands | sanity on real DOMs; **dev set** (used for decisions → optimistic) |

P1 rules (copied from Mind2Web's code): every step counts; steps whose right element was removed by Mind2Web's cleaning or is not in the ranker's top 50 score 0; an element is right if it is *any* acceptable element; action F1 = token-set F1 of `"OP value"` (case-sensitive); step success = element right **and** F1 = 1; scores are averaged per task first (macro).

Splits: **val** = 123 of our train tasks held out by hash (same websites as training; the MindAct ranker *was* trained on them, so its top-50 is easier here: 1% of steps lost vs 5–10% on test). **Test** = Mind2Web's official Cross-Task (252 tasks), Cross-Website (177), Cross-Domain (912). Test data stays on this machine.

## 4. Hypotheses at a glance

| # | Hypothesis (stated before testing) | Verdict | Evidence |
|---|---|---|---|
| H1 | Live failures in run 1 come from training on goals but using step commands at runtime | **Supported** | E2: "click sign in" wrong → right; step-command P0 0.93 |
| H2 | Most run-2 step-command errors are bad synthetic labels, not model limits | **Supported** | E2 error analysis; E3 live 21 → 24/25 |
| H3 | Random negatives overstate accuracy; hard (ranker) candidates are much harder | **Supported** | goal element 0.55 (P0) → 0.29 (P1) |
| H4 | Training on hard negatives (ranker's top-50 look-alikes) improves element choice among hard candidates | **Weak / not significant** | E4: step-command element p = 0.058, goal unchanged |
| H5 | Remaining step-command errors are mostly inherent ambiguity, not model failure | **Supported** | E4: 68% of wrong elements share the exact label of the right one |
| H6 | A 2-parameter Platt scaling of the joint confidence makes it honest, and the fit transfers to unseen tasks/websites | **Supported** | E5: test ECE 0.022–0.032 on all 3 splits; threshold keeps 96–98% accuracy on 63–72% of steps |
| H7 | The model grounds steps much better than it plans from a whole goal → a planner/executor split is right | **Supported** | same candidates: goal 0.24–0.25 vs step command 0.70–0.79 step success |
| H8 | A free word-overlap shortlist keeps the right element in the top 50 for ≥ 95% of step commands (goals ~80%) | **Supported for steps (0.990), wrong for goals (0.456)** | E8 |
| H9 | With the calibrated threshold, the runtime executes clear commands and hands back ambiguous ones | **Supported (3 practice sites)** | E9 |
| H10 | Free shortlist(50) + model is within 2 points of ranker top-50 + model | **Refuted** (0.699 vs 0.792); 85% of the gap = exact ties between duplicate labels | E10 |
| H11 | From one sentence, DOMPilot does most steps alone; the planner helps only on identical elements | **Supported (2 tasks)** | E11 |
| H15 | One sentence → done: ≥ 8/10 tasks verified, ≥ 80% of actions by DOMPilot alone | **Supported: 10/10, 84% alone; no wrong action** | E15 |
| H16 | Calibrated confidence separates present vs absent targets (AUROC ≥ 0.85) | **On paper yes (0.872), in practice no**: 37% false "found" at τ; raw score 0.954 → gates (act ≥ 0, found ≥ 3) | E16 |
| H24 | Final system: plan language ≤ 2.0 calls/task, ≥ 3× fewer calls and ≥ 2× less time than the step loop, fewer than pure LLM | **Supported**: 1.38 calls/task, 4.2× fewer, 2.2× faster, 16/16 tasks fewer than both (p = 3e-5) | E24 |
| H23 | `if text` removes verification reports on form tasks | **Refuted**: 2.67 vs 2.00 calls; guessed confirmation text → else → report → form re-submitted 4+ times | E23 |
| H22 | Improved plan language: ≤ 1.5 LLM calls/task, ≥ 15/16 verified | **Not met**: 1.95 calls/task (3.1× < step loop), 32/32 verified; 11/16 tasks = 1 call | E22 |
| H21 | `open next result` (no item name) lets the LLM plan past unseen result pages: fewer calls and reports, same success | **Supported** (after a search-wait fix): Poetry/Travel/YouTube = 1 LLM call per run, 9/9 verified | E21 |
| H20 | int8 quantization: ≥ 1.5× faster, ≤ 1 point loss | **Not supported**: accuracy same (0.794 vs 0.792), but 0.82× speed on live pages | E20 |
| H19 | `near "<anchor>"` cuts LLM calls on tasks with identical elements, same success, no wrong clicks | **Supported where the planner uses it** (tasks 2/8: −50–65%; overall −32%, p ≈ 0.07); no effect on task 6 | E19 |
| H18 | v1.5 (sub-goals + virtual done/none) keeps accuracy, learns absence, finishes sub-goals | **a ✗ (−2.1, p = 0.03) · b ✗ (none ≈ raw score; 44% false found at 0.5) · c ✓ (done 0.894) · d ✗** → not adopted | E18 |
| H17 | Plan language: same success as the step loop with ≥ 5× fewer LLM calls | **Partly: same success (16/16), 2.8× fewer calls (3.2× on loops), 1.8× faster** | E17 |
| H14 | Fresh live cases (written after freezing, new sites, run once): ≥ 18/21 pass | **Supported: 21/21** (author-written cases, simple pages) | E14 |
| H27 | laya-browser (as downloaded): (a) better on goals; (b) not better on step commands; (c) ≥ 3× slower | **(b) ✓ worse: 0.635 vs 0.765 element, p = 0.0015 (115 steps, partial) · (c) ✓ 7.5× · (a) not run yet** → adopted anyway (Prakash's call) | E26, E27 |
| — | Plan language with Laya (after 2 Laya-specific fixes) | **16/16 verified, 1.6 calls/task, 21 s/task** (MiniLM E24: 16/16, 1.38, ~16 s) | E28 |
| H28 | Fine-tuned on our data, Laya is not significantly worse than v1 on step commands | **Not supported: 76 vs v1 88/115 (p = 0.004); = base Laya (73, p = 0.58); 2.1x faster; gates 23/25 + 20/21** | E49 |
| H53 | v5 is not worse than base Laya end to end (16 tasks; 140 localhost runs paired with E48) | **Supported: 16/16 at 1.1 calls; 129 vs 129 verified (p = 1), 1.70 vs 1.66 calls (p = 0.70) -> v5 is the default** | E53 |
| H51 | v5 (all three forms per step, from v4) significantly better than base Laya; live gates >= 25/25 + 20/21 | **Partly: 85 vs 73/115 (p = 0.0018), vs v4 p = 0.031, = v1 (88, p = 0.51); gates 24/25 + 20/21 (= base)** | E51 |
| H50 | Full-format, gentler fine-tune is significantly better than base Laya and passes the live gates | **Partly: 79 vs 73/115 (p = 0.15, n.s.); gates 25/25 + 20/21 (base 24/25); same speed; shared miss less confident (0.47 vs 0.95)** | E50 |
| H33/H37/H40 | Site memory + fixes: repeats need ~0 planner calls, success up | **Supported (localhost, E40 vs baseline): verified 91 -> 124/140 (p = 1e-7), calls 2.41 -> 1.51 (p = 2e-6); repeats 2.10 -> 0.14 calls, 14.7 -> 4.8 s** | E33, E37, E40 |
| H38-public | Public sites: warm <= 0.5 calls where cold succeeded | **Supported (0.43); cold 28/45 (target 30) on pre-E39 code** | E38 |
| H44 | Page-reading fixes (E41/E42): public cold >= 33/45, forms cold >= 10/18, warm <= 0.3 calls | **Mostly supported: cold 38/45, forms 14/18; warm 0.55 ✗** | E44 |
| H46 | Integration fixes (E45) cost nothing: 16/16, localhost >= E40, public >= E44 | **16/16 ✓, localhost 128/140 ✓; public 141/180 at 1.71 calls ✗ (cost found -> E48)** | E46 |
| H48 | Settle window + narrower pop-under doubt win the E45 cost back on public sites | **Supported: 153/180 verified (p = 0.012 vs E46), 1.31 calls/run (p = 0.002); localhost 129/140** | E48 |
| H32 | Through the MCP, tests get the right verdict (pass = expect_text) and the first reply arrives in time | **Supported: 5/5 verdicts; first reply after 81 s load** (3 DOMPilot bugs found + fixed on the way) | E32 |
| H31 | Reading frames + waking video players solves "set Thai captions" with ≤ 2 LLM calls; 16 tasks unchanged | **Partly: 10/11 verified (was impossible); extension median 1 call, Playwright harness median 3** · 16 tasks 15/16 (miss = YouTube variance: same with wake off, A/B 3/4 vs 3/4) | E31 |
| H12 | On real planner commands: (a) DOMPilot follows the planner ≥ 80%; (b) ≥ 10-point drop vs synthetic; (c) shortlist keeps ≥ 90% | **(a) 0.908 ✓ (b) ✓ but the drop is the planner's path choice, not DOMPilot (c) 0.983 ✓** | E12 |

---

## 5. Experiments

### E1 — Run 1: train on task goals only (2026-11-11)
- **Question:** does the pipeline learn at all?
- **Setup:** goal + history instructions, 40 random negatives, 3 epochs, T4.
- **Result (P0 val):** element 0.572, op 0.891, value 0.467, step success 0.506; still rising each epoch. Live: right on "type prakash into the username field", wrong on "click sign in" (typed "sign" into Username).
- **Conclusion:** it learns; undertrained; the live mistake points at an instruction-format mismatch (→ H1).

### E2 — Run 2: add synthetic step commands (2026-11-11)
- **Hypothesis H1:** runtime instructions are step commands ("click sign in"), Mind2Web only has goals → mismatch.
- **Setup:** step commands made from Mind2Web's action records with templates; 50/50 goal/step mix; `textarea` → `input`; 6 epochs.
- **Result (P0 val):** step commands 0.933 element / 0.931 step success; goals 0.548 / 0.479. Live 21/25.
- **Error analysis (60 step-command errors):** 50 wrong element, 8 same label/other role, 2 value too short. Reading them: most commands were *unanswerable* — Mind2Web's wording differed from the label the model sees, or the label appeared twice.
- **Conclusion:** H1 supported. New hypothesis H2: the data, not the model, is the bottleneck.

### E3 — Run 3: fix the synthetic data (2026-11-11)
- **Hypothesis H2.**
- **Setup:** commands use the model-visible label 70% of the time; no negative shares the target's label; wrapped `<label>` text; role-aware phrasings; 30% longer TYPE values; junk `value` labels ignored. Everything else as run 2.
- **Result:** live **24/25** (fixed: both password cases, "search for Alan Turing", "cheap flights to goa"). P1 val: goal 0.245 step success (run 2: 0.251), step commands 0.786. P0 val not comparable (its commands got easier).
- **Conclusion:** H2 supported for live behaviour; goal-level accuracy unchanged (expected — the fixes targeted commands).

### E4 — Run 4: hard negatives (2026-11-11)
- **Literature:** hard negatives beat random ones in retrieval (DPR, ANCE, RocketQA); MindAct used random ones.
- **Hypothesis H4:** 20 of the 40 negatives taken from the MindAct ranker's top-50 for that step will raise element accuracy among hard candidates.
- **Setup:** only change vs run 3 = negative sampling (20 hard + 20 random); 4 epochs instead of 6 (run 3 gained < 0.01 after epoch 4).
- **Result (P1 val, same 956 steps):**

  | | goal step success | step-cmd element | step-cmd step success | live |
  |---|---|---|---|---|
  | run 3 | 0.245 | 0.786 | 0.786 | 24/25 |
  | run 4 | 0.241 | 0.797 | 0.792 | 25/25 |

  Paired McNemar test (steps right in one run only): goal step 44 vs 45 (p = 1.00); step-cmd element 11 vs 23 (**p = 0.058**); step-cmd step 13 vs 20 (p = 0.30).
- **Error analysis (122 step-command wrong elements, run 4):** 83 (68%) picked an element with **exactly the same label** as the right one (e.g. two "Walgreens" links) — unanswerable from text; 10 label-inside-label (often our 50-character cut in commands); 29 genuinely different. Wrong answers have mean confidence 0.49 vs 0.85 for right ones; the right element was ranked 2nd in 69 of 122.
- **Conclusion:** H4 only weakly supported (small, borderline-significant gain on element choice; none on goals). H5 supported: excluding unwinnable steps and duplicates, step commands are ≈ 94% right. Run 4 ≥ run 3 everywhere → **frozen as v1**.

### E5 — Calibration and the defer threshold (2026-11-11)
- **Hypothesis H6.** Literature (Guo 2017; Desai & Durrett 2020) expects over-confidence, fixable in-domain by temperature scaling, poorly out-of-domain.
- **Setup:** `calibrate.py` on P1 step-command records. Fit on val; check on test splits never used for fitting. ECE with 15 equal-width and 15 equal-mass bins, Brier, AURC; threshold τ = lowest confidence whose kept steps have a 95% upper error bound (Wilson) under the target.
- **Finding 1 (method):** temperature per head made the *product* under-confident (run 2 sample: mean confidence 0.18 vs accuracy 0.34). Calibrating the joint event directly (Platt, 2 numbers) fixed it and keeps the order of steps.
- **Result (v1):**

  | set | raw ECE | Platt ECE | τ = 0.782 keeps | accuracy on kept |
  |---|---|---|---|---|
  | val (fit) | 0.091 | 0.037 | 65.3% | 96.6% |
  | Cross-Task test | 0.090 | **0.032** | 70.0% | **97.7%** |
  | Cross-Website test | 0.100 | **0.028** | 62.8% | **96.0%** |
  | Cross-Domain test | 0.068 | **0.022** | 72.0% | **97.0%** |

- **Conclusion:** H6 supported. Confidence is honest after Platt scaling and the threshold holds on unseen tasks and websites. **Practical meaning:** DOMPilot can act alone on about two-thirds of steps at ~96–98% accuracy and hand the rest to the planner.

### E6 — Official test, frozen v1 (2026-11-11, run once)
- **Setup:** P1 on the three official test splits, goal kind (official) and step-command kind (runtime-like, not an official number).
- **Result (macro):**

  | split | element | action F1 | step success | task success |
  |---|---|---|---|---|
  | Cross-Task, goal | 0.286 | 0.686 | **0.254** | 0.016 |
  | Cross-Website, goal | 0.301 | 0.648 | **0.249** | 0.000 |
  | Cross-Domain, goal | 0.262 | 0.635 | **0.234** | 0.012 |
  | Cross-Task, step command | 0.776 | 0.856 | **0.773** | 0.258 |
  | Cross-Website, step command | 0.710 | 0.824 | **0.703** | 0.192 |
  | Cross-Domain, step command | 0.736 | 0.819 | **0.733** | 0.250 |

- **Published reference (Mind2Web paper, Table 2; element / op F1 / step success; Cross-Task · Cross-Website · Cross-Domain):**

  | system | size | |
  |---|---|---|
  | DeBERTa ranker alone (top-1, element only) | 86M | 26.8 · 21.6 · 24.5 (element) |
  | Flan-T5-base generating the element directly | 220M | 20.2/52.0/17.5 · 13.9/44.7/11.0 · 14.2/44.7/11.9 |
  | MindAct = ranker + Flan-T5-base multiple choice | ≈306M | 43.6/76.8/41.0 · 32.1/67.6/29.5 · 33.9/67.3/31.6 |
  | **DOMPilot v1 on the ranker's top-50** | **22.7M** (+86M ranker) | 28.6/68.6/25.4 · 30.1/64.8/24.9 · 26.2/63.5/23.4 |

- **Reading it honestly:** in P1 DOMPilot is the *second stage* re-ranking MindAct's top 50, so the fair comparison is the MindAct row. It gets ~62% (Cross-Task), ~84% (Cross-Website) and ~74% (Cross-Domain) of MindAct-base's step success with a second stage ~10× smaller, and beats the ranker's own top-1 choice (most on Cross-Website: 30.1 vs 21.6 element). Goal-level accuracy is low for everyone without a planner (task success < 2%), which is why the system is designed around step commands (H7).

### E7 — Whole page, no ranker (2026-11-11/12)
- **Question:** the live agent has no MindAct ranker; it scores every element. How much worse is it with ~500 candidates instead of 50?
- **Hypothesis (stated in the run-up, PROGRESS 2026-11-11):** accuracy drops, but the model still ranks the right element near the top; cost grows with page size.
- **Setup:** P2 on the first 30 Cross-Task tasks (290 steps), goal and step kinds; candidates in document order (ties broken like the live extractor). Compared with P1 on the **same 30 tasks** (paired).
- **Result:**

  | kind | top-50 macro step | whole page macro step | right only with top-50 / only whole page | McNemar p | whole-page recall@1 / @5 |
  |---|---|---|---|---|---|
  | goal | 0.277 | 0.230 | 14 / 0 | < 0.001 | 0.221 / 0.414 |
  | step command | 0.762 | 0.682 | 47 / 12 | < 0.001 | 0.715 / 0.920 |

  Candidates per step: median 474, max 3,362. Model time ~9–11 s per step on CPU (with another eval running in parallel).
- **Conclusion:** the hypothesis holds: whole pages cost ~5 (goal) to ~8 (step) points of step success, because more look-alike distractors compete; the right element is still in the top 5 for 92% of step commands. A pre-filter helps accuracy as well as speed. Whole-page scoring is also far too slow for a live agent (seconds per step) → E8 shortlist; E10 checks whether the free shortlist recovers what the ranker gives.

### E8 — A word-overlap shortlist for big pages (2026-11-12)
- **Question:** E7 showed that whole pages (median ~500, up to 3,600 elements) are too slow on CPU (~20 ms per element). Can a free first pass cut the page to K elements without losing the right one?
- **Hypothesis H8 (written before measuring):** for step commands, a word-overlap shortlist keeps the right element in its top 50 for ≥ 95% of steps; for goals much less (~80%).
- **Setup:** `dompilot/shortlist.py`. Score = sum of shared words between the instruction (without history) and the element label, rarer words on the page count more (IDF), +0.5 if the command hints at the element's role ("button", "field", …). Measured on whole val pages (861 steps with a labelled right element; median 442 elements, max 3,622). No model, test set untouched.
- **Result:**

  | | recall@10 | @20 | @50 | @100 |
  |---|---|---|---|---|
  | step command | 0.877 | 0.959 | **0.990** | 0.993 |
  | goal | 0.151 | 0.250 | 0.456 | 0.653 |

- **Conclusion:** H8 supported for step commands (0.990 ≥ 0.95), wrong for goals (0.456, far below my guess) — goals rarely name the element. Since the runtime only receives step commands, the runtime uses this shortlist (K = 50) when a page has more than 50 elements; if no element shares a word with the command, it scores the whole page instead (safe fallback for paraphrases).
- **Caveat:** our synthetic commands reuse the page's own words by construction (70% use the model-visible label), so this is an upper bound. Real planner paraphrases ("log in" for "Sign in") will lower it → re-measure in Phase 6.

### E9 — Runtime loop on live practice sites (2026-11-12, Phase 5)
- **Question:** put together (extract → shortlist → model → calibrated act-or-defer → execute → wait), does DOMPilot finish multi-step tasks, and does it stop instead of guessing when a command is ambiguous?
- **Hypothesis H9:** with the E5 threshold (τ = 0.782, target ≤ 5% error), clear step commands are executed and ambiguous ones (several identical elements) are handed back.
- **Setup:** `dompilot/runtime.py`, DOMPilot v1, headless Chromium, sites built for automation practice. Same-label links with the same address are merged into one choice (their probabilities add up); same-label elements without a shared address stay separate.
- **Result:**

  | site | commands | outcome |
  |---|---|---|
  | the-internet login | type username · type password · click login · click logout | **4/4 acted** (confidence 0.82–0.99, 120–300 ms each) |
  | saucedemo | type username · type password · click login · open Sauce Labs Backpack · click add to cart | **5/5 acted**; screenshot shows cart = 1, button now "Remove" |
  | saucedemo | … · click login · **click add to cart** (6 identical buttons on the product list) | **deferred**: 6 × 16.7%, confidence 0.53 < 0.78, reason "6 elements are named "Add to cart" and the command doesn't say which one" |

  Live suite after the extractor changes: still 25/25.
- **Conclusion:** H9 supported on these sites; Phase 5 "done when" (finish a 3–5 step task) met. The defer path works exactly where E4 said errors live (duplicates). Note the password step passed the threshold with little room (0.82 vs 0.78).
- **Limits:** 3 sites, commands written by us (not a planner); icon-only controls with no text (e.g. saucedemo's cart icon) are invisible to the extractor and can't be chosen.

### E10 — Can the free shortlist replace the ranker? (2026-11-12)
- **Question:** the runtime has no 86M MindAct ranker; it uses the free word-overlap shortlist (E8). Does shortlist(50) + model match ranker top-50 + model?
- **Hypothesis H10 (before):** for step commands on val whole pages, within 2 points of the ranker setting (0.792 macro).
- **Setup:** `official_eval.py --split val --top-k 0 --shortlist 50 --kind step` (whole page in document order → shortlist 50 → model), paired with the P1 run on the same 956 steps.
- **Result:** macro step success **0.699** vs 0.792 (micro 0.647 vs 0.757). Right only with the ranker 137, only with the shortlist 32 (McNemar p < 0.001). Shortlist dropped the right element in only 8 steps. Recall@5 of the model inside the shortlist 0.961.
- **Why — the tie analysis:** 117 of the 137 ranker-only wins (85%) are **exact ties**: the right element and the chosen one have the same label, so DOMPilot gives them the same score, and the order of the list decides. In the ranker setting the order comes from the ranker, which sees HTML context (ancestors, attributes) and — on val — was trained on these very tasks, so it puts the right copy first. The shortlist keeps *every* copy of a repeated label (151 tied errors vs 53 with the ranker). Breaking ties at random for both: 0.775 (ranker) vs 0.703 (shortlist), micro.
- **Conclusion:** H10 refuted, but the cause is clear and not about the shortlist losing targets (8 steps): **duplicate labels that only context can separate**. This is the same failure as E4 (68% of errors) and E11 (planner said "below the Bike Light link"). Also a caveat for E6: official P1 numbers get help from the ranker's tie order (threat 5).
- **Decision:** the runtime keeps the shortlist (fast; the duplicate rule defers ties safely). The next model change should give DOMPilot context to break ties itself → a neighbour-text experiment (future).

### E11 — One sentence to done: LLM planner + DOMPilot (2026-11-12, Phase 6)
- **Question:** can an LLM planner and DOMPilot finish a task from one user sentence, with DOMPilot doing the clicking and the planner only planning?
- **Hypothesis H11:** on simple practice tasks, DOMPilot handles most steps alone (fast path); the planner's help is needed only where E4/E9 predict — identical elements.
- **Setup:** `dompilot/planner.py`. Planner = `claude -p` (Claude Haiku 5.5 via Prakash's Claude Code login; no tools, no plugins, structured JSON). Each turn it sees the goal, page address/title, the element list, the steps done, and DOMPilot's feedback after a defer; it replies with one plain-English command (or `done`), and may name an element number. DOMPilot uses the planner's number **only after it deferred** (slow path); otherwise it decides alone.
- **Result:**

  | goal (one sentence) | actions | DOMPilot alone / planner-picked | planner calls (time) | DOMPilot time | outcome |
  |---|---|---|---|---|---|
  | the-internet: "log in as tomsmith with password … and then log out" | 4 | 4 / 0 | 5 (24 s) | 0.4 s | done; planner confirmed logout |
  | saucedemo: "log in as standard_user … and add the Sauce Labs Bike Light to the cart" | 4 | 3 / 1 | 6 (28 s) | 1.1 s | done; screenshot: Bike Light shows "Remove", cart = 1 |

  When the planner named an element and DOMPilot chose alone, they agreed 3/3. The one defer was the 6 identical "Add to cart" buttons; the planner's command said *"the button directly below the Sauce Labs Bike Light link"* — context DOMPilot cannot use, because element lines carry no neighbour text.
- **Conclusion:** H11 supported on 2 tasks; Phase 6 "done when" (end-to-end demo from one sentence) met. **Speed contrast:** planner ≈ 4.6 s per call (mostly CLI start-up), DOMPilot ≈ 0.1–0.3 s per step.
- **New evidence for neighbour text:** real planner commands *do* name the region ("below the Bike Light link") — the condition set in E4 for neighbour text to pay off. → E12 and a future neighbour-text experiment.
- **Limits:** 2 tasks; practice sites; planner numbers can be wrong (it first named [14], later the right [8]).

### E12 — DOMPilot on real planner commands (2026-11-12/13)
- **Question (threat 1):** all step-command numbers so far use our own templates. How does DOMPilot do when an LLM planner writes the commands?
- **Hypotheses (written before the run):**
  - **H12a:** DOMPilot picks the element the planner meant on ≥ 80% of steps.
  - **H12b:** DOMPilot's step success on planner commands is ≥ 10 points lower than on our synthetic commands for the same steps (paraphrases, extra context, and the planner choosing a different-but-valid path than Mind2Web's single gold path).
  - **H12c:** the free word-overlap shortlist keeps the planner's element in its top 50 for ≥ 90% of steps (below the 0.99 measured on synthetic commands).
- **Setup:** `dompilot/planner_bench.py`, 120 val steps sampled with seed 0 from steps DOMPilot could score; planner = `claude -p` Haiku 5.5 with the planner.py prompt; it sees the goal, gold history and the top-50 candidates (page order) and returns a command + the element number it means. DOMPilot then reads the command over the same candidates. Official scoring. Paired with the synthetic-command result on the same steps (run 4). Planner commands: median 5 words; 117 of 120 named an element.
- **Result:**

  | measure (120 steps) | value |
  |---|---|
  | DOMPilot picked the element the planner meant | **0.908** |
  | planner's own element choice right (vs Mind2Web gold) | 0.533 |
  | DOMPilot's element right, on planner commands | 0.525 (vs planner 0.533: 3 vs 2 only-one-right, p = 1.00) |
  | DOMPilot step success: planner commands vs synthetic commands | **0.450 vs 0.817** (7 vs 51 only-one-right, p < 0.001) |
  | when the planner chose the right element (64 steps): DOMPilot element / step | **0.953** / 0.812 |
  | when the planner chose a wrong element (53): DOMPilot followed it / right anyway | 0.906 / 0.038 |
  | shortlist keeps the planner's element (whole page, k = 50) | **0.983** |

  The 9 steps with the right element but a wrong op/value were all *planner vs gold-path* differences, not DOMPilot misreadings: gold path clicks a field before typing (3), letter case ("Paris" vs "PARIS", 2), date format ("2023-04-01" vs "04/01/2023"), different search text ("green shirt" vs "shirt"), "Brooklyn, OH" vs "Brooklyn", "6:00 PM" vs "6 00 PM". DOMPilot typed exactly what the command said every time. Of the 8 disagreements with the planner, 3 were context commands DOMPilot can't resolve ("click Add under Children", "Schedule under the 49ers logo"); the rest had the planner's element number pointing at an element other than the one its words named.
- **Conclusion:**
  - H12a **supported** (0.908): DOMPilot is a faithful executor of real planner commands.
  - H12b **supported in number, wrong in cause**: the 37-point drop is not DOMPilot misreading paraphrases — the planner chose a different element than Mind2Web's single gold path on 47% of steps (offline scoring also punishes valid alternative paths). Given a right command, DOMPilot is right 95% of the time.
  - H12c **supported** (0.983).
  - **Speed vs accuracy:** used as the executor, the LLM itself (pointing by number) is no more accurate than DOMPilot reading its command (0.533 vs 0.525, p = 1.0) but takes ~5 s per step vs ~0.1–0.3 s. That is the central claim of the project, now measured.
- **Decision:** the bottleneck for end-to-end success is the **planner**, not DOMPilot. A neighbour-text experiment would now only turn some defers into fast-path actions (duplicates are already handed back safely), so it is **postponed** under the GPU budget. Next: Phase 7 (clean latency benchmark, fresh live cases, report).

### E13 — Clean latency: DOMPilot vs the LLM choosing the element (2026-11-13, Phase 7)
- **Question (Q5):** how fast is DOMPilot per decision on a laptop CPU, compared with asking an LLM to choose the element, at equal footing?
- **Note on method:** a measurement, not a hypothesis test — no prediction was written before the run (E12 had already suggested ~0.2 s vs ~5 s).
- **Setup:** `dompilot/latency.py`, single process (nothing else on the CPU), warm model. The 25 live-suite commands on 9 sites; per command DOMPilot runs the runtime path (shortlist if > 50 elements → model → calibrated confidence); the LLM (`claude -p`, Haiku 5.5, no tools) gets the command + numbered element list and returns element, op, value. Same checker for both. Live suite is a dev set for DOMPilot (bias in its favour on accuracy, none on time).
- **Result:**

  | | accuracy | decision time median | p90 | notes |
  |---|---|---|---|---|
  | DOMPilot v1 | 25/25 | **58 ms** | 230 ms | + extraction 15 ms median; would act alone on 25/25 |
  | LLM (Haiku 5.5) via `claude -p` | 25/25 | 3.7 s wall | 3.9 s | model call alone **1.4 s** median |

  DOMPilot time grows with page size: 24–66 ms for 3–14 elements, 127–250 ms for 32–197 elements.
- **Conclusion:** at equal accuracy on these pages, DOMPilot decides **~24× faster than the bare LLM call** (≈ 64× faster than the CLI round trip), on a CPU, with no network. Earlier per-step figures (400–660 ms) were inflated by evaluations running in parallel.

### E14 — Fresh live test set, run once (2026-11-13, Phase 7)
- **Question (threat 3):** the 25-case live suite guided fixes, so it is optimistic. How does frozen v1 do on cases written afterwards, on sites it was never tested on?
- **Protocol:** element lists of the new pages were looked at (extractor only, no model), cases written and saved to `tests/live_cases_fresh.json`, then run **once** with `live_eval.py --cases tests/live_cases_fresh.json`. 21 commands, 7 pages (new sites: practicetestautomation, demoqa, python.org, quotes.toscrape login, testpages.eviltester; new pages: the-internet /dropdown, books.toscrape Travel).
- **Hypothesis H14 (written before the run):** ≥ 18/21 pass (≥ 85%), below the dev suite's 25/25. Expected failures, if any: selects whose label is the list of all options (the-internet, eviltester), and eviltester's fields labelled only by attribute names (`comments`, `submit`).
- **Found while writing the cases (extractor limitation, not a model result):** the-internet /checkboxes — its two checkboxes have their text as a loose text node next to the box (no `<label>`), so the extractor drops them as unlabelled; no case could be written for them.
- **Result:** **21/21 passed** (avg model time 277 ms, pages of 5–117 elements). Both selects passed (value "Option 2", "Drop Down Item 3"), and so did the attribute-named eviltester fields (`comments`, `submit` among 117 elements).
- **Conclusion:** H14 supported (21 ≥ 18). The dev-suite result (25/25) was not just fitting to its own cases. **Caveat:** the cases were written by the person who built the system, after seeing the element lists — phrasing may lean towards what works; commands are simple and pages unambiguous. The harder evidence remains E6 (official test) and E12 (real planner commands).

### E15 — One sentence → done, 10 tasks with independent checks (2026-11-13, Phase 7)
- **Question:** how often does the full system (planner + DOMPilot) actually complete a task from one sentence, judged by the end state of the page — not by the planner saying "done"?
- **Hypothesis H15 (written before the run):** ≥ 8/10 tasks verified; ≥ 80% of actions done by DOMPilot alone. Expected failures: extractor limits (saucedemo's cart is an icon with no text → task 8 should fail) and planner mistakes.
- **Setup:** `dompilot/e2e_tasks.py`, 10 tasks on 8 practice sites (login/logout, add to cart, login, 3-field form + submit, dropdown, login + tag page, category → book, add to cart + open cart, form with select + submit, site search). Each has a check run on the final page (URL, page text, or form value). Planner `claude -p` Haiku 5.5, max 10 actions per task, DOMPilot v1 with τ = 0.782.
- **Result:** **10/10 tasks verified** (and 10/10 planner said done). 32 actions: **27 by DOMPilot alone (84%)**, 5 picked by the planner after DOMPilot deferred. Every defer was a real ambiguity: 6 identical "Add to cart" buttons (×2 tasks), two "love" tag links to different addresses, a "Login" button next to a "Login" nav link, and the cart link whose only text is the badge "1". No wrong action was executed. Time: planner 189 s over 47 calls (~4 s each); DOMPilot 4.7 s in total (~0.15 s per action).
- **Conclusion:** H15 supported (10 ≥ 8 tasks; 84% ≥ 80% alone). My predicted failure (task 8, icon-only cart) did not happen: once an item is in the cart the icon link shows the badge text "1", the extractor labels it "1", DOMPilot was unsure and deferred, and the planner picked it. **The defer mechanism turned every ambiguity into a slow-but-correct step instead of a wrong click.** In wall time the planner dominates (~97%): end-to-end speed now depends on calling the planner less often, not on DOMPilot.
- **Limits:** 10 tasks, practice sites, short tasks (1–5 actions), tasks written by the author.
- **Extra trial on a real site (Prakash's own goal, 2026-11-13):** `planner.py youtube.com "Play a cat video"` → search "cat" → Search → a cat video (Short) playing; done twice (2/3 and 2/4 actions by DOMPilot alone). First run exposed a **planner** weakness: conditional commands ("wait for … then click the first video", "check whether … if paused …") — DOMPilot rightly deferred all 3, but each cost a planner call. Prompt rules added (no conditions/waiting/checking; name "the first result" by its label) → 0 conditional commands on the re-run.

### Phase 8 — plan language: hypotheses written before building (2026-11-13)
Motivation: in the step-by-step loop the LLM is called before every action (E15: 47 calls for 32 actions; Prakash's YouTube playlist run: 15 calls, 75% of the time), so the system is barely different from an LLM agent even though DOMPilot is ~25× faster per decision (E13). Design: `docs/plan-language.md`.
- **H16 (E16, absence check):** for `if found`, DOMPilot's calibrated confidence separates "a matching element is on the page" from "it isn't" well enough to use as a test: AUROC ≥ 0.85 on val steps where we remove the right element(s) from the candidates. (Risk: v1 never saw "nothing matches" in training; the softmax always picks something.)
- **H17 (E17, three modes):** on the same task set (single-pass tasks from E15 + new tasks with loops), the plan language matches the step-by-step loop on verified success (within 1 task) with **≥ 5× fewer LLM calls** per task and less wall time; a pure LLM agent (LLM picks every element itself) needs the most calls.

### E16 — Can DOMPilot tell "it's on the page" from "it isn't"? (2026-11-13, Phase 8)
- **Question:** the plan language's `if found` (and safe acting in general) needs an absence signal. v1 was never trained on "nothing matches"; softmax always picks something.
- **Hypothesis H16 (written before):** the calibrated confidence separates present from absent with AUROC ≥ 0.85.
- **Setup:** `dompilot/absence_study.py`, 850 val steps (step commands, MindAct top-50 candidates), each scored twice: as is ("present") and with the right element(s) and same-label elements removed ("absent"). Signals: calibrated confidence (best element + exact duplicates), raw cross-encoder score (logit) of the best element, word overlap (no model). Then a live probe: `click <label>` for 18 present and 15 absent labels on 5 live sites; and the gate's cost on the 46 live commands and on the official test step records.
- **Result (val):**

  | signal | AUROC | threshold for ≤ 5% false "found" | present found |
  |---|---|---|---|
  | calibrated confidence | 0.872 | 0.970 | 56.5% |
  | **raw score (logit)** | **0.954** | 6.09 | 81.3% |
  | word overlap | 0.806 | — | — |

  At the normal act threshold (0.782) the confidence says "found" on **37.2% of absent steps** — i.e. when the commanded element isn't there, v1 confidently acts on another one 37% of the time. Act gate "confidence ≥ τ **and** logit ≥ L" on val: L = 0 → absent acts 21.9%, present acts −1.4%; L = 3 → 9.3%, −3.6%. On the official test step records (not fitted on) L = 3 costs ~3 points of coverage and *raises* accuracy on acted steps on all 3 splits (0.977→0.981, 0.960→0.967, 0.970→0.979).
- **Live probe:** present full labels score 4.3–8.9 (partial labels lower: "English" for "English 7,261,000+ articles" −4.8); absent labels all ≤ −2.3; calibrated confidence on absent probes up to **0.82** ("Forgot password" → Password box). But on the 46 live commands, L = 3 blocked **8** correct actions (paraphrases: "choose the large pizza size" −4.6, "search for decorators" −0.7): **the logit's scale depends on phrasing**.
- **Conclusion:** H16 supported on paper (0.872 ≥ 0.85) but **the calibrated confidence is unusable as an absence test** (37% false "found"); the raw score is much better (0.954). Deployed: actions need logit ≥ **0** (val false acts 37% → 22%, 2/46 live commands blocked, all absent live probes blocked); `if found` needs logit ≥ **3** (live probes: all full labels found, no false "found"). Fixed thresholds are a stop-gap; **a learned "none" answer (v1.5) is the principled fix** — and the planner prompt now says `if found` works best with the exact visible label.

### E17 — Three modes on the same 16 tasks (2026-11-13, Phase 8)
- **Hypothesis H17 (written before):** the plan language matches the step-by-step loop on verified success (within 1 task) with **≥ 5× fewer LLM calls** per task and less wall time; a pure LLM agent needs the most calls.
- **Setup:** `dompilot/compare_modes.py`. Tasks 1–10 = E15 (single pass), 11–16 new tasks with loops (first 3 Poetry books; first 3 products to cart; add exactly 5 elements; quotes page 3 via Next; Travel → first 2 books; YouTube logged out: 3 different cat videos). Each run judged by an end-state check (page state or visited URLs). Modes: **step** (`planner.py`, LLM before every action), **plan** (`plan_run.py`), **llm** (`planner.py pure=True`: the LLM picks every element by number). Planner `claude -p` Haiku 5.5 in all modes; max 15 actions (step/llm), 30 actions + 12 LLM calls (plan). One run per task × mode.
- **Result:**

  | mode | verified | LLM calls / task | wall s / task | actions by DOMPilot |
  |---|---|---|---|---|
  | step | 16/16 | 6.1 | 48 | 59/70 |
  | **plan** | **16/16** | **2.2** | **26** | 53/59 |
  | pure LLM | 15/16 (1 Playwright timeout) | 5.1 | 35 | 0/59 |

  | | step calls / s | plan calls / s | pure-LLM calls / s |
  |---|---|---|---|
  | single-pass tasks 1–10 | 4.6 / 29 | **1.9 / 18** | 4.2 / 26 |
  | loop tasks 11–16 | 8.5 / 78 | **2.7 / 38** | 7.0 / 55 |

  Paired by task, plan used fewer LLM calls than step on 15/16 tasks (1 tie; sign test p ≈ 0.0001) and less time on 15/16. Biggest gaps: task 12 (3 products to cart) 10 → 1 call, 64 → 24 s; task 15 (Travel → 2 books) 11 → 3 calls, 152 → 32 s; task 13 (add 5) 6 → 1 call.
- **Conclusion:** H17 **partly supported**. Success: same (16/16). Calls: **2.8× fewer** overall (3.2× on loop tasks), **not** the ≥ 5× predicted; time: 1.8× faster (2.1× on loops). Why not 5×: (1) most tasks are short (1–6 actions), so even one program call caps the ratio; (2) the LLM must `report` whenever the next page is unknown (search results, item lists); (3) DOMPilot's defers on real ambiguities (two "Login"s, identical "Add to cart") become patches. Surprise: the step loop is the **slowest** mode — slower than letting the LLM pick elements itself — because every DOMPilot defer costs an extra planner call; the step loop paid the LLM's latency *and* DOMPilot's caution. The plan language is the only mode where DOMPilot's speed shows up in the total.
- **Noise:** one run per task × mode; LLM plans vary between runs (task 14 re-run: 1 call, 2 actions, 9 s vs 3 calls in the benchmark).
- **Next:** fewer reports (let `open next` / `search` + `if found` cover result pages), DOMPilot-side `done`/`none` (v2), repeated runs for variance.

### Phase 9 — v1.5: hypotheses written before training (2026-11-13)
Design (cheaper than the whole-page v2 in the idea doc): same 22.7M cross-encoder, same heads; the data changes.
- Every element list gets two **virtual candidates**: `done "the goal is already complete"` and `none "nothing on this page matches"`.
- A third instruction kind, **sub-goals**: the LLM split all 1,009 Mind2Web train tasks into short sub-goals (`dompilot/subgoals.py`, `data/subgoals.jsonl`; e.g. "Choose March 18 as the date").
- **done examples:** the page where the next sub-goal starts = the previous sub-goal is complete → target `done` (half of them in train, all in val).
- **none examples:** 12% of step/sub-goal examples lose their right element (and same-label ones) → target `none`; val gets a `none` copy of every step command.
- Runtime/plan language (only for checkpoints marked v1.5): picking `done`/`none` = that answer; `if found` = p(none) < 0.5; `do "<sub-goal>"` = DOMPilot acts until it answers `done`, the LLM expands only what is left.

Hypotheses for run 5 (E18):
- **H18a:** v1.5 keeps v1's accuracy on goals and step commands (official P1 val, within 2 points).
- **H18b:** the learned `none` beats the raw-score gate as an absence test: on the E16 setup, ≤ 10% false "found" while still finding ≥ 90% of present targets (raw score: 12.9% / 92.4% at L = 3).
- **H18c:** v1.5 recognises a finished sub-goal: `done` accuracy ≥ 70% on val done examples, and sub-goal step success lies between goal and step-command step success.
- **H18d (system):** in plan-language runs that use `do`, DOMPilot finishes the sub-goal without the LLM in ≥ half of the uses.

### E18 — v1.5 (run 5): sub-goals + virtual done/none (2026-11-13, Phase 9)
- **Setup:** design and hypotheses in "Phase 9 — v1.5" above. Train 7,219 examples (goal / sub-goal / step ≈ 1/3 each + 979 done, 471 of them with target none), 4 epochs on Kaggle T4 (9.4 min/epoch); best = epoch 4. Evaluated like v1: official P1 val (paired with run 4), E16 absence setup, live suites, a `do` run.
- **Result:**

  | | v1 (run 4) | v1.5 (run 5) | paired |
  |---|---|---|---|
  | P1 val step commands, macro step success | 0.792 | 0.771 (16 steps lost to a false done/none) | v1-only 29 vs v1.5-only 14, **p = 0.032** |
  | P1 val goals, macro step success | 0.241 | 0.234 | 68 vs 51, p = 0.14 |
  | acts alone at ≤ 5% error (val, calibrated) | 65.3% | 58.0% | |
  | absence AUROC: raw score / learned not-none | 0.954 / — | 0.962 / 0.962 | |
  | `if found` = p(none) < 0.5 | — | finds 98.9%, **false "found" 44.2%** | |
  | acting on present / absent targets | 82.8% / 9.3% (gate L = 3) · 85.1% / 21.9% (L = 0) | 75.4% / 8.4% | |
  | P0 val: done / sub-goal / goal / step | — | 0.894 / 0.490 / 0.250 / 0.901 | |
  | live dev / fresh suites | 25/25 · 21/21 | 25/25 · 21/21 | |

  `do "log in as standard_user with password secret_sauce"` on saucedemo: v1.5 was unsure at every step (Password 0.39 vs Username 0.37), copied the wrong value ("in", "log in"), never answered done → the LLM expanded it (run still finished: 5 DOMPilot actions, 1 LLM call).
- **Conclusion:** H18a ✗ (step commands −2.1 points, significant), H18b ✗ (the learned `none` is no better than v1's raw score, and as a 0.5 cut-off it is badly wrong), H18c ✓ (done 0.894; sub-goals between goals and steps), H18d ✗ (multi-value sub-goals fail). **Why:** a pair-by-pair encoder sees one element at a time, so for "log in as X with password Y" it cannot work out which value belongs to which field — that needs the whole page in view (v2's idea A) at a large speed cost. **Decision: v1 stays the model; v1.5 is not adopted.** Its code paths stay behind the `dompilot.json` marker; `if found` uses the raw score for every model.

### E19 — `near`: naming one of several identical elements (2026-11-13, Phase 8; hypothesis written before the run)
- **Why:** duplicates are the main failure everywhere (E4: 68% of step-command errors; E10: 85% of the shortlist gap; E11/E15/E17: the patches). Real planner commands already describe the copy they mean ("the button below the Bike Light link", E11), but DOMPilot's element lines can't use that.
- **Change:** `click "<what>" near "<anchor>"` (and `open ... near ...`): DOMPilot must be sure what `<what>` is (top match + exact duplicates) and must find the anchor (raw score ≥ FOUND_LOGIT); the runtime then takes the copy closest to the anchor in page order (ties: the one after it). No training.
- **Hypothesis H19:** on the E17 tasks with duplicates (2: Bike Light to cart; 6: login + tag "love"; 8: Backpack to cart + open cart), the planner prompt *with* `near` needs fewer LLM calls than *without* it (3 runs each per task), with the same verified success and no wrong element clicked.
- **Result:** two rounds of 18 runs (3 tasks × with/without `near` × 3), all judged by end-state checks.

  | round | condition | verified | LLM calls / run | patches / run | s / run |
  |---|---|---|---|---|---|
  | E19 | with `near` | 8/9 (1 crash) | 2.62 | 1.25 | 22 |
  | E19 | without | 9/9 | 3.67 | 1.89 | 27 |
  | **E19b** (fixes below) | **with `near`** | **9/9** | **2.33** | 1.11 | 20 |
  | E19b | without | 9/9 | 3.44 | 1.44 | 26 |

  Per task (E19b, calls per run): task 2 (Bike Light) **1/1/1 vs 3/3/3**; task 8 (Backpack + cart) **3/2/2 vs 4/4/3**; task 6 (login + tag "love") 4/4/3 vs 4/3/4 — the planner rarely foresees the duplicates there ("Login" button vs link, two "love" links), so `near` didn't help. Paired over the 9 E19b runs: `near` fewer calls in 7, more in 1, tie 1 (sign test p ≈ 0.07). No wrong element clicked in any run.
- **Bugs found by E19 (fixed before E19b):** (1) the parser turned quoted digit text into numbers — `click "1"` (saucedemo's cart badge) crashed the run; numbers are now only parsed where the grammar has a bare number (`repeat N`, `pick N`), with a test. (2) Asked to replace one failed line, the LLM sometimes returned the *whole program*, re-running finished steps on the wrong page (more failures, more calls); the patch prompt now says "ONLY the replacement; lines before it already ran".
- **Caveat:** in E19b the patch prompt mentions `near` in both conditions, so some "without" runs used it during patches (4 of 9) — the measured gap is conservative. One planner model, 3 tasks.
- **Conclusion:** H19 supported where the planner sees the duplicates up front (tasks 2, 8: −50–65% LLM calls, same success, no wrong clicks); no effect when it doesn't (task 6). Overall −32% LLM calls, −23% time. A structural rule, no training, fixes the error type that dominated every experiment — when the planner names an anchor.

### E20 — int8 quantization for CPU speed (2026-11-13; hypothesis stated before measuring)
- **Hypothesis H20:** dynamic int8 quantization (PyTorch, every Linear layer) makes v1's CPU decisions ≥ 1.5× faster while losing ≤ 1 point of official val step-command step success, and keeps 25/25 + 21/21 live.
- **Setup:** `predict.load(..., int8=True)` (`official_eval.py --int8`, `Runtime(int8=True)`); same checkpoint (run 4), no retraining.
- **First measurement (synthetic page, 50 elements, single process):** 219 → 177 ms (1.24×); file 91 → 59 MB (embeddings stay float). PyTorch marks this quantization API as deprecated.
- **Result:**

  | | official val step commands (macro step success) | 46 live commands right | acts alone | live decide median / mean / p90 |
  |---|---|---|---|---|
  | fp32 (v1) | 0.792 | 46/46 | 43 | **58** / 113 / 259 ms |
  | int8 | 0.794 (paired 6 vs 9, p = 0.61; same element on 832/851 steps) | 46/46 | 40 | 75 / 113 / 231 ms |

  Per command, int8 was **0.82×** the speed (median): slower on the small pages that make up most live use, slightly faster only on big ones (50 elements: 1.24×; p90 −11%).
- **Conclusion:** H20 **not supported**. Accuracy holds, but there is no speed gain where it matters: for a 22.7M model on short inputs, quantizing activations on the fly costs about what the int8 matrix maths saves. The API is also deprecated. **fp32 stays.** Real speed-ups would need a different runtime (e.g. ONNX Runtime) — not worth it while DOMPilot is ~3% of task time (E15/E17: the LLM dominates).

### E21 — `open next result`: planning past a page the LLM hasn't seen (2026-11-13; hypothesis written before the run)
- **Why:** most remaining LLM calls in E17's plan runs were `report`s on result lists — the LLM had to see the list before it could name an item for `open next`.
- **Change:** `open next result` needs no name: the runtime finds the page's main result list from structure — links sharing one `path`, ≥ 3 different targets, labels averaging ≥ 3 words; score = items × average words — and walks it in page order. Probe on 6 pages: picks book titles (not the 50 one-word categories), YouTube video titles, HN story titles; finds no list on quotes/python.org home.
- **Hypothesis H21:** on E17's result-list tasks (11 Poetry 3 books, 15 Travel 2 books, 16 YouTube 3 cat videos), the prompt *with* `open next result` needs fewer LLM calls and fewer reports than *without* it (3 runs each, `ablation.py --feature result`), with the same verified success.
- **Result:**

  | round | task | with `open next result`: calls per run · verified | without: calls per run · verified |
  |---|---|---|---|
  | E21 | 11 Poetry 3 books | **1 · 1 · 1** · 3/3 | 2 · 2 · 2 · 3/3 |
  | E21 | 15 Travel 2 books | **1 · 1 · 1** · 3/3 | 3 · 2 · 2 · 3/3 |
  | E21 | 16 YouTube 3 cat videos | 4 · 4 · 4 · **1/3** | 11 · 6 · 6 · 2/3 |
  | **E21b** (fix below) | 16 YouTube | **1 · 1 · 1 · 3/3** (9 s/run) | 2 · 2 · 2 · 3/3 (19 s/run) |

  With `open next result` the LLM wrote, e.g., `search "cat videos"` · `repeat 3: open next result / go back` · `done` — one call, no report. Without it, it had to `report` to see the list first.
- **Bug found (E21) and fixed:** after `search` + Enter the runtime read the page before YouTube rendered its results (only the suggestion dropdown was visible) → "no result list" → patches/reports. Fix: after Enter wait for the address to change, then 1.5 s; `open next result` re-reads up to twice before failing. The fix also helped the baseline (6–11 → 2 calls).
- **Conclusion:** H21 supported. All three result-list tasks became **one-LLM-call tasks** (E17 step loop on the same tasks: 7, 11, 14 calls; E17 plan language: 2, 3, 6). A page-structure rule — no training — let the LLM plan past pages it had not seen.
- **Limits:** 3 tasks, 3 runs each; the result-list rule is a heuristic (≥ 3 links, labels ≥ 3 words); pages with short result labels (tags, numbers) are not detected and fall back to the LLM.

### E22 — The improved plan language on all 16 tasks (2026-11-13; hypothesis written before the run)
- **Setup:** plan mode only, all 16 E17 tasks, 2 repetitions, with `near`, `open next result` and every fix since E17 (search wait, digit labels, patch prompt, absence gate). Compared with E17's step loop (6.1 calls/task, 48 s) and E17's plan language (2.2 calls, 26 s).
- **Hypothesis H22:** ≤ 1.5 LLM calls per task on average (≥ 4× fewer than the step loop) with ≥ 15/16 tasks verified in each repetition.
- **Result:** two repetitions, 16/16 verified in both; **2.1 and 1.8 LLM calls per task** (22 s and 19 s per task), DOMPilot did 67/70 and 64/66 actions. Sum of calls over the 16 tasks: step loop (E17) 97, plan language (E17) 35, now 34 and 29. 11 of 16 tasks took exactly 1 call in both repetitions — including every loop task (11–16; E17 step loop: 7, 10, 6, 3, 11, 14). The average is held up by (a) **verification reports**: on forms the LLM ends with `report "check the confirmation"` (+1 call; tasks 3, 4, 9), and (b) run-to-run variance on two flaky pages (demoqa ads: 7 and 9 calls; eviltester: 8 vs 2).
- **Conclusion:** H22 **not met** (1.95 > 1.5 calls/task; 3.1× fewer than the step loop, not 4×). Success held (32/32). Remaining cost = the LLM checking its own result. → E23: `if text "<words>"`, a plain page-text check.

### E23 — `if text`: verifying the outcome without asking the LLM (2026-11-13; hypothesis written before the run)
- **Change:** `if text "<words>":` … `else:` … — case/space-insensitive search in the page's visible text (Playwright: `inner_text("body")`; extension: `document.body.innerText`). No model. Prompt: "to verify the outcome, do not end with report: use if text … done … else report".
- **Hypothesis H23:** on the form tasks whose extra call was a verification report (3 login, 4 demoqa form, 9 eviltester form), the prompt *with* `if text` needs fewer LLM calls than *without* (3 runs each), with the same verified success.
- **Result:**

  | task | with `if text`: calls per run | without: calls per run |
  |---|---|---|
  | 3 practicetestautomation login | 1 · 1 · 2 | 1 · 1 · 2 |
  | 4 demoqa form | 2 · 2 · 1 | 1 · 1 · 1 |
  | 9 eviltester form | 2 · **11** · 2 | 3 · 2 · 6 |
  | **mean** | **2.67** (9/9 verified) | **2.00** (9/9 verified) |

  What went wrong with it: (1) the LLM sometimes wrote the `if text … else` block on one line → did not parse → a retry call; (2) the LLM **guessed** the confirmation text of a page it had never seen ("Processed Form Details"); the check failed, the `else` branch reported, and — seeing only the element list, not the page text — the LLM concluded the form had not been submitted and **submitted it again, 4+ times** (the action budget capped it). Without `if text`, in this round the LLM mostly did not add a verification report at all (task 4: 1 call every run).
- **Conclusion:** H23 **refuted**. A text check is only as good as the text it checks for, and the planner had to guess it. **Safety lesson:** verification loops on guessed evidence can repeat real actions (re-submitting a form). **Decisions:** `if text` stays in the language but is off in the default prompt; reports and patches now include the first 1,200 characters of the page's visible text, so the LLM checks outcomes against what is actually there.

### E24 — Final system, all three modes on today's code (2026-11-13; hypothesis written before the run)
- **System (frozen for this run):** DOMPilot v1 (run 4) + plan language with `near`, `open next result`, absence gate, search wait, page-text excerpt in reports/patches, repeated-submit guard; `if text` off in the prompt. Step loop and pure-LLM agent re-run on the same code (they also get the search/extract fixes).
- **Hypothesis H24:** plan language 32/32 verified (2 runs × 16 tasks) at ≤ 2.0 LLM calls per task; vs the step loop: ≥ 3× fewer calls and ≥ 2× less wall time; and fewer calls than the pure LLM agent.
- **Result** (`checkpoints/run4/e24_rep1.json`, `e24_rep2.json`):

  | mode | verified | LLM calls / task | wall s / task | actions by DOMPilot |
  |---|---|---|---|---|
  | step loop (LLM before every action) | 16/16 | 5.75 | 34 | 54/65 |
  | pure LLM agent (LLM picks every element) | 15/16 | 5.81 | 35 | 0/74 |
  | **plan language, run 1** | **16/16** | **1.38** | **16** | 58/60 |
  | **plan language, run 2** | **16/16** | **1.38** | **15** | 52/55 |

  Per task, the plan language used fewer LLM calls than the step loop on **16/16** tasks and fewer than the pure LLM agent on **16/16** (sign tests p = 3 × 10⁻⁵ each). **11 of 16 tasks took exactly one LLM call in both runs**, including every loop task (step loop on 11–16: 7, 10, 6, 3, 5, 14 calls). The only tasks above 2 calls: 6 (login + tag "love": 3/3 — duplicates the planner doesn't foresee) and 9 (eviltester form: 4/2).
- **Conclusion:** H24 **supported**: 32/32 verified, **1.38 LLM calls per task** (≤ 2.0), **4.2× fewer calls** and **2.2× less time** than the step loop on the same code, fewer than the pure LLM agent everywhere. Against the idea doc's target (5–10× fewer calls): met on loop tasks (7–14×), 4.2× overall — short tasks cap the ratio (a 2-action task can't drop below 1 call). **Answer to Q6: yes** — the LLM can think once per task in most cases, while DOMPilot does 96% of the actions.

### E25 — Diagnosis: why the YouTube playlist run stopped (2026-11-14, Prakash's Chrome, read-only)
- **Context:** Prakash's extension run "create a playlist … one breakfast for every day, no repetition in a week" (logged in) stopped after opening the first result. Logged out, the agent reproduced a silent 12-call `report` loop (fixed: `ask`, stuck guard, panel wait indicator).
- **Method:** in Prakash's own Chrome (signed in), with Claude in Chrome: ran DOMPilot's collector on the results page and on a Short, opened More actions → Save to playlist → New playlist (typed a title, then **Cancel** — nothing saved or created), captured the element lists at each state, and ran DOMPilot v1 locally on the commands a planner would write.
- **Findings:**
  1. `open next result` picks the **Shorts shelf** (25 Shorts, score 274) over the regular video list (8 videos, score 111) — the rule rewards item count.
  2. On a Short there is no Save button; it is inside **More actions** → "Save to playlist" → dialog (each playlist = a button "<name> <privacy>", plus "New playlist") → form ("Choose a title", "Visibility", "Cancel", "Create" — and YouTube's header also has a "Create" button).
  3. DOMPilot with **exact labels**: `click More actions` 0.99, `click Save to playlist` 0.99, `click New playlist` 1.00, `create a new playlist` 0.93, `type Breakfast Week into Choose a title` 0.92 — all right. With **paraphrases** it fails or hesitates: `click Save` → right element but weak score (deferred); `type … into the playlist name field` → **Search box ranked first** (0.65 vs 0.29); `click Create` → 50/50 header vs dialog (deferred; `near` needed); `save this video to the playlist …` → Search box at 0.78, blocked only by the raw-score gate.
- **Conclusion:** the model is accurate on exact labels; the run failed on (a) paraphrased commands, (b) hidden menus/duplicates the planner cannot foresee, (c) Shorts chosen as "results".
- **Hypotheses (written before the fixes):**
  - **H25 (model):** training v1's recipe plus LLM-written paraphrases of step commands (how a planner refers to an element: function words, partial labels, synonyms — value text kept exact) raises DOMPilot's agreement with *real* planner commands on the E12 set from 0.908 to ≥ 0.94, without losing more than 1 point of official val step-command success, and fixes the two paraphrase failures above.
  - **H26 (structure):** choosing the result list that **starts earliest** on the page, among lists scoring ≥ 30% of the best, picks YouTube's regular videos instead of the Shorts shelf while keeping books/HN/Poetry choices unchanged.

### Phase 10 — Laya: hypotheses written before measuring (2026-11-26)
- **Context:** Prakash (2026-11-26): "I don't find it promising. Let's use Laya." This reverses the 2026-11-11 decision (HANDOFF §4: Laya = baseline only). H25 (run 6, paraphrases) finished on Kaggle but is left unevaluated for now.
- **Candidate:** `cklxx/laya-browser` v19s (revision 645cf366, Apache-2.0): Laya's decision head on mmBERT-base, **322M params (14× v1)**, fully fine-tuned as a browser agent's per-step policy on Mind2Web train + WebChain + NNetNav + synthetic forms. One pass answers "which operation" (CLICK / TYPE / SELECT / DONE / BLOCKED / WAIT / SCROLL) and "which element" for each operation; it sees page text (1,200 chars) and the history. It writes no values. Code vendored and reviewed (`dompilot/laya_model.py`), weights local (`checkpoints/laya-browser/`, sha256 checked).
- **laya-browser's training data** (its model card, `code/finetune/`, `results/` logs, read 2026-11-26): Laya's 322M mmBERT-base checkpoint, fully fine-tuned in versions v1 → v19s on one RTX 4070 Ti, no paid API. Sources: (1) ~421 real pages collected with headless Chromium, a random element as gold and a **goal written for it by a local Qwen3-8B** (~5.2k); (2) ~700 real "DONE" landing pages after actually clicking, + 659 "step-2" goals with history; (3) **all of Mind2Web train** (~7.3k steps, gold + 44 *random* negatives, goal = the task goal; 20% of websites held out) → includes our val tasks; (4) NNetNav-live (synthetic web trajectories); (5) "webgym": its own synthetic form sites, 7 kinds, + DAgger (model drives, scripted expert labels); (6) scripted scroll/search/select rollouts; (7) v19s: **WebChain**, 3,000 human trajectories on real sites (10.9k steps). Final run: 121,630 training questions, 1 epoch (74 min). Its own held-out Mind2Web CLICK target top-1: 0.58 (random negatives). **Everything is goal-level** ("search packages for json and open argo"), none is a one-step command → explains the "advance the goal" behaviour (E28) and why DOMPilot's step-command data is what it lacks.
- **Setup (E26):** `dompilot/laya_eval.py`, the official protocol on the same top-50 candidates, order and seeded step commands as v1 → every step pairs with v1's record → McNemar. First 25 tasks of each official test split (clean for laya: it trained on Mind2Web *train*), step-command kind (what the plan language sends) and goal kind (what laya was trained for). TYPE/SELECT values from v1's value head on laya's element. Plus E12's 120 real planner commands (val → laya saw these tasks in training: optimistic for laya).
- **Hypotheses:**
  - **H27a (goals):** on task goals laya-browser beats v1's element accuracy by ≥ 5 points (it reads page text and all candidates at once, is 14× bigger, and trained on goal-level data).
  - **H27b (step commands, DOMPilot's real job):** laya-browser is **not** better than v1 on step commands (v1 element 0.71–0.78 on test): within ±3 points or worse, because v1 trained on exactly this input and laya on goals.
  - **H27c (cost):** laya-browser is ≥ 3× slower per decision on this laptop's CPU (smoke test: ~3 s on a 4-element page).
  - **Decision rule (set now):** adopt laya-browser as the runtime's decision model if it is not significantly worse than v1 on step commands (McNemar p ≥ 0.05 or better) **and** agrees with real planner commands at least as often as v1 (0.908). If it wins only on goals, use it where goals are the input (the `do` statement / goal-level steps) and keep v1 for step commands. If it loses on both, the "build on Laya" path is a fine-tune on our step-command + paraphrase data (Kaggle GPU).
- **Update (same day):** Prakash: "I asked you to use Laya **instead of** MiniLM" → the adoption is his decision, not the test's. Laya is now the runtime's default model (`runtime.DEFAULT_CKPT = checkpoints/laya-browser`; `--ckpt checkpoints/run4/checkpoints/best.pt` still runs MiniLM). E26/E27 now measure what the switch costs, and H28 asks whether a fine-tune removes that cost.

### E26 — laya-browser vs v1 on identical Mind2Web candidates (2026-11-26, partial)
- **Setup:** as above. The run stopped after 11 Cross-Task tasks (two Laya processes + Chromium ran out of RAM; nothing else ran) → **115 paired step-command steps**. Goal kind and the planner set not run yet.
- **Result (step commands, Cross-Task, 115 steps):** element accuracy **Laya 0.635 vs v1 0.765**; Laya-only right 3, v1-only right 18, **McNemar p = 0.0015**. Step success 0.626 vs 0.757 (same p). Median time per step (top-50 candidates, all of Laya's questions) **9.2 s vs 1.2 s** (7.5×).
- **Conclusion:** H27b supported (Laya is worse on step commands, significantly); H27c supported (7.5× slower here; 1.8 s median on live pages with the op given, E27). Laya as downloaded was trained to plan from whole goals, not to follow one command.

### E27 — Laya on live pages: accuracy and gates (2026-11-26)
- **Setup:** `dompilot/laya_gates.py`. The 25 dev + 21 fresh live cases (pages only read) through `Runtime` with Laya (shortlist 50; when the command names its operation, only that operation's target question). Absent probes: each command on a page of another site (46). Values from the command (`laya_adapter.value_from`).
- **Result:** dev **22/25** (v1 24/25), fresh **20/21** (v1 21/21). Of the 4 misses, 2 were the value rule ("enter X as the Y"; fixed since), 1 was "choose" forcing SELECT on radio buttons (fixed: fall back to Laya's own operation when no `<select>` exists; v1 also missed this case), 1 was Laya's ("enter … as the email" → Full Name). Median model time **1.8 s** (v1 ~60 ms, E13). **Laya cannot tell "absent"**: its raw score for the best element is ~14–15 on absent targets too (absent median 14.3, max 15.3; right present min 12.6); only scores below ~6 mean "not here" (10/46 absent, 0/42 right present).
- **Decision:** Laya's gates = `checkpoints/laya-browser/laya_gates.json`: act if p(element) ≥ 0.3 and raw score ≥ 6; `if found` = raw score ≥ 6 **and** Laya's pick shares most of the asked words (plan_lang._found). The E16 absence gate is weaker with Laya; the plan language's other guards (role check, repeated-commit, create-once, budgets) stay.

### E28 — The plan language with Laya, E24's 16 tasks (2026-11-26)
- **Setup:** `compare_modes.py --modes plan` (Claude Haiku planner, practice sites, headless), Laya (laya-browser) as DOMPilot's model, one run per configuration. Baseline E24 (MiniLM v1): 16/16 per run, 1.38 LLM calls/task, ~16 s/task.
- **Run 1 (as switched):** 14/16, 2.0 calls/task, 25 s/task. Failures traced by re-running with actions shown:
  1. `type "secret_sauce" into "Password"` → **Username** (0.92). Every field was shown to Laya as empty; its rules ("fill required fields", "a field that already contains the value…") made it re-fill Username. **Fix:** fields carry the values typed earlier in the run (`laya_adapter.filled_from`, as laya-browser's own Mind2Web converter does); also in the fine-tune data (Kaggle v2).
  2. After the failed login, `open "shopping cart"` and `click "Add to cart" near …` → **Login** (0.95–0.96): Laya "advances the goal" instead of finding the named element. **Fix:** a click must share a word with the picked label, else hand back (`runtime.words`, `result["mismatch"]`).
- **Run 2 (both fixes):** 15/16, 2.3 calls/task, 30 s/task; task 8 fixed. Task 12 failed: 6 identical "Add to cart" buttons → Laya's raw score ~0.8 for all → E27's score gate (≥ 6) blocked every right click (5 patches, stuck). The word check alone blocks every CLICK absent probe of E27 → **score gates off for Laya** (`laya_gates.json`). Task 12 then: 1 LLM call, 3 × "Add to cart" (next), done.
- **Run 3 (final settings):** **16/16 verified, 1.6 LLM calls/task, 21 s/task**, 53/55 actions by DOMPilot alone. Remaining extra calls: task 2 (6 calls: "Add to cart" near "Sauce Labs Bike Light"), tasks 1/6/8/13 (2 each).
- **Conclusion:** with the fixes, off-the-shelf Laya runs the plan language as reliably as MiniLM on these 16 tasks (16/16 both), at **+0.2 LLM calls/task** (1.6 vs 1.38) and **+5 s/task** (21 vs ~16 s; ~1–2 s per Laya decision vs ~60 ms). One run each → differences of a call or a few seconds are within run-to-run noise (E22 vs E24 differed by 0.6 calls on the same code). The two Laya-specific guards (current field values, word match on clicks) are needed: without them 2/16 tasks clicked wrong elements.

### E29 — Why Laya is slow on CPU, and a hidden truncation (2026-11-26)
- **Trigger:** Prakash's Brave run "open deathnote s1 ep 5" (done, 3 actions, **35 s**, 4 LLM calls; one was a patch because Laya's right pick had confidence 0.16 < τ 0.3).
- **Speed test** (`tests/laya_speed.py`, books.toscrape.com, 114 elements, 5 commands × 2 timed runs, same picks 5/5 in every setting): as-is 3.2 s/decision · page text 300 chars 2.7 s · + int8 encoder 2.3 s · + shortlist 25 1.9 s.
- **Token budget of one question** (50 options): options 845 tokens, rules text 297, state 303 (1,200 chars). laya-browser's option budget is 768 tokens: with ≥ ~45 options the labels fill it and **the instructions — the command itself — are cut to ~18 tokens** (`_sequence`: `head_ids[:max(8, budget)]`). laya-browser trained with ≤ 40 targets; E26's 50-candidate eval cut longer commands and goals (part of its low score there, not measured separately).
- **Decision:** Laya reads ≤ 30 elements per question (`runtime.LAYA_SHORTLIST_K`; bigger lists split in chunks of 30), page text 300 chars, τ 0.15 (the word check guards wrong clicks). Fine-tune (H28) uses a **short input**: no rules text, 300 chars of text (`build_request(short=True)`) → ~40% fewer tokens.
- **Result (live suites, same code otherwise):** dev **24/25** (was 22/25; MiniLM 24/25), fresh **20/21** (MiniLM 21/21), median **1.6 s**/decision (was 1.8 s). Misses: "add extra cheese" (no verb → Laya chose TYPE on a text box), "enter prakash@example.com as the email" → Full Name (Laya).

### E30 — Plan once: the planner may not "report to look" (2026-11-26)
- **Trigger:** Prakash's run used 4 LLM calls for 3 actions; 2 were `report`s the planner wrote to *look at* the next page (results list, episode list) before choosing — against the plan language's point. Prakash: "didn't I ask for a program-like thing".
- **Change (planner prompt, `plan_run.SYSTEM`, used by the extension's server too):** replaced "end the chunk with report where you cannot know the next page" by: write the WHOLE task to done, naming elements on unseen pages by the words you expect (open "Episode 5"); do not report to look — a line that fails calls you back automatically (patch), so a guess that works costs nothing; do exactly what the goal asks (after run 5 over-planned "search for X" into opening a result). Runtime: identical copies + command doesn't say which → always hand back (run 5: "open Cart" clicked a random "Add to cart" at 0.16).
- **Result (16 tasks, Laya, one run each):** before 1.6 calls/task (E28 run 3) → run 4 1.2 (15/16) → run 5 1.1 (15/16) → **run 6: 16/16 verified, 1.1 LLM calls/task (14 tasks = 1 call), 18 s/task, 54/55 actions by DOMPilot**. MiniLM E24: 16/16, 1.38, ~16 s.
- **Conclusion:** most extra calls came from the planner's habit of looking before acting, not from the executor. Optimistic programs + automatic patches is the right contract: pay an LLM call only when a guess fails.

### Phase 10b — fine-tuning Laya on DOMPilot's data: hypothesis written before training (2026-11-26)
- **H28:** fine-tuning laya-browser (all but the token embeddings, 3 epochs, lr 2e-5) on DOMPilot's run-6 set (goal / step command / paraphrase, same candidates, plus page text and history) makes Laya **at least as accurate as MiniLM v1 on step commands**: on the E26 paired test, McNemar not significantly worse than v1 (p ≥ 0.05 or better), and ≥ 24/25 + 21/21 on the live suites. Speed is unchanged (same architecture).
- **Decision rule:** the fine-tuned checkpoint replaces laya-browser as the default if it beats laya-browser on the E26 steps (paired) without losing live cases; if it does not reach v1, the remaining gap is reported as the cost of Prakash's switch.

### E31 — Video players: controls in another site's frame, shown only on mouse movement (2026-11-26)
- **Trigger (Prakash, Brave):** "open solo leveling s1 e3 with thai captions" → 5 LLM calls, 58.6 s, ended in `ask` ("Thai captions are not listed"). Thai *was* available — Prakash had to hover the video to see the captions button.
- **Diagnosis (`tests/probe_player*.py`, before any fix):** (1) the player is a **cross-origin iframe** (`megaplay.buzz`, JW Player); the collector read only the top frame (86 elements, none of the player). (2) While playing, JW Player hides its control bar after a few idle seconds (`jw-flag-user-inactive`): **1** element idle → **10** after the mouse moves (`Closed Captions`, `Settings`, …). (3) `Thai` is in the DOM (Off, Chinese, English, Indonesian, Thai, Vietnamese) but hidden until the CC / Settings menu opens — ordinary plan steps. Script-made events: `mouseover` + `mouseenter` + two `mousemove`s at changing positions wake the player (1 → 10); pointer, keyboard and focus events do not — so the extension (which cannot move the real mouse) can do it.
- **H31 (written before the fix):** reading every visible frame (≥ 150×100 px) and waking visible `<video>` players (those mouse events) before each read and before each action lets DOMPilot finish the Thai-captions task (verified: Thai captions on) with ≤ 2 LLM calls, and does **not** change the 16-task result (16/16) — the 16 sites have no big iframes or videos, so their element lists must stay identical.
- **Changes:** `collect.js` reads every frame ≥ 150×100 (numbering continues across frames; `extractor.extract` page first, then frames; `extractor.locate` finds an element's frame and wakes its player before acting); `__dompilotWake` + a 120 ms wait when a ≥ 200×100 video is present (JW shows the bar 0–50 ms after the events, not in the same tick: 1 → 1 → 10 items at 0 / 50 ms). Extension: `allFrames` reads, index → (frameId, local index) map. Two more causes found while testing: (4) **the extension's `el.click()` did not work on JW's caption items** (captions stayed English) — a bare click has no position and no down/up; a dispatched pointerdown → mousedown → pointerup → mouseup → positioned click works (tests: links, checkboxes, submit still work — `tests/test_panel_click.py`). (5) **stale snapshot**: both envs decided on the page read before the planner's call; the player's "Play" had turned into "Pause" by the time it answered (5 s click timeout + a patch) → `observe()` re-reads when the snapshot is > 2 s old (`plan_lang.FRESH_S`; extension: a `read` round trip), and `pick N` finds the element the planner was shown even if numbers shifted (new unit test). Side fix: `/plan/start` dropped the page text.
- **Result:** the S1 version of Prakash's goal has **no answer** — S1 ep 3 offers only Off / English (JW API); S2 ep 3 has Thai (Prakash's run had stayed on S2). Run on S1 after the fix: correct `ask` ("only Off and English"). **S2 task ("play solo leveling season 2 episode 3 with thai captions"):** Playwright harness 7/8 runs verified Thai (the miss: the first run, before the stale-snapshot fix — Laya picked "Focus" for "Settings"; its element lists were not logged, so the cause is not known), LLM calls 3, 6, 1, 3, 4, 4, 3 (verified runs); **extension path (`tests/sim_extension_plan.py`, page loaded first, panel's own click code): 3/3 verified, LLM calls 1, 3, 1, 15–48 s.** Before: 0/1 (Prakash: 5 calls, 58.6 s, `ask`). Remaining extra calls are the planner's: it writes `select "Thai" from …` for a button menu, `click "Play"` for an autoplaying video, and in the Playwright harness it sees the page 1 s after load (player still loading → a vaguer `do`).
- **Regression (16 tasks, `compare_modes_laya7_e31.json`):** **15/16 verified, 1.4 LLM calls/task, 20 s/task, 53/54 actions by DOMPilot** (E30 run 6: 16/16, 1.1, 18 s). Tasks 1–15 all pass (13 with 1 call). The miss is task 16 (YouTube, the only task with `<video>`): after the 2nd `go back`, "no result list found" → 4 patches → stuck. **A/B on task 16 (wake on vs off, interleaved, 4 runs each, `tests/e31_task16_ab.py`): on 3/4, off 3/4 — both arms failed in the same round, the same way** → YouTube variance (search page not re-rendered after back), not caused by E31. Cost of the wake on YouTube: 15.1 vs 13.6 s per run (+1.5 s, the 120 ms wait on every read of a page with a video). `compare_modes` now keeps each run's step log (`log`, `visited`) — the first failure had none.
- **Conclusion:** H31 **partly**: task solved (10/11 verified after the fix vs 0 before), ≤ 2 LLM calls only on the extension path's median (1), not in the Playwright harness (median 3); 16 tasks: no loss attributable to the change (15/16; the miss reproduces with the wake off). Video controls were unreachable for three independent reasons (frame, idle hiding, click events) — each would have kept the task impossible alone.

### E32 — DOMPilot as an MCP test runner (2026-11-27)
- **Question (Prakash):** the real use is testing his own apps: another agent should run browser tests *through* DOMPilot, and every run should be reviewable so DOMPilot can be fixed from real failures.
- **Built:** `dompilot/mcp_server.py` — MCP over stdio (hand-written JSON-RPC: the SDK would also own stdout; here the real stdout is kept for the protocol and fd 1 → stderr, so prints from libraries / child processes cannot corrupt it — tested). Tools: `dompilot_run_test` (goal → Claude planner), `dompilot_run_program` (the caller writes the plan; `llm_help=false` → no LLM at all: a failed line ends the run with the reason + the page's elements), `dompilot_get_run`, `dompilot_list_runs`. **Pass = `expect_text` visible at the end** (page + frames); without it the reply warns that "passed" only means DOMPilot finished. Runs one at a time in a worker thread (one browser, one Laya); a fresh headless profile per run. Trace per run: `runs/<id>/trace.json` (job, log, every page read with its element list, every action with confidence, final page text) + `step_NN.png` + `final.png`; `runs/index.jsonl`; values typed into password-like fields are masked in traces. Tests: `tests/test_mcp_server.py` (protocol in fake mode, incl. noise on stdout), `tests/mcp_e2e.py` (real browser + Laya on `tests/fixtures/mini_app`, served on localhost).
- **E2E run 1 (before fixes), 5 runs:** login program (no LLM) passed, 0 LLM calls; a line for a missing "Wishlist" stopped at that line with the reason (Laya had picked "Checkout" at 0.96 — the word guard refused); wrong password → failed (the app-side failure is caught); `run_test` (planner) passed, 6 LLM calls, 56 s; **`click "Add to cart" near "Blue Mug"` failed — the product name is plain text, and `near` only looked for anchors among elements.** First call: the model load took ~10 min (torch import under low RAM), longer than the call's 600 s wait.
- **Fixes:** (1) `near` falls back to the page's text (`PlaywrightEnv.nearest`): the copy sharing the deepest DOM ancestor with the visible text (same card / row), then the nearest on screen; names split over tags handled (`tests/test_near_text.py`: list, grid where the button is closer to the next card's title, table row, absent text). The extension env has no `nearest` yet (same error as before). (2) The model loads in the background when the server starts (`DOMPILOT_PRELOAD`, default on; ~1.7 GB while the server runs).
- **H32 (before re-running):** with the fixes, all 5 E2E runs give the expected verdict (4 by design: passed, failed-at-line, passed, passed, failed) and the first reply arrives within its 600 s wait.
- **E2E run 2:** run 3 (`near` plain-text anchors, buy 2 items) **now passes**, 0 LLM calls, 25 s; runs 2 and 5 fail as designed. Run 4 (`run_test`, planner) **failed correctly**: the planner's patch turned `open "Red Lamp"` into `do "confirm Red Lamp is listed"`, whose expansion said `done` — and **a `done` inside a `do` expansion ended the whole task** before cart and checkout. `expect_text` caught the false "done" (verdict failed, DOMPilot status done) → fix: a `done` in an expansion ends only the sub-goal (new unit test). Run 1's reply again came back "running": the background load still took **672 s** inside the server (vs ~81 s for the same load in a plain script: import 17 s + load 64 s).
- **Slow load, diagnosed (`tests/probe_load.py`):** main thread 81 s, worker thread 80 s, thread + stdout redirect 75 s — neither is the cause. The real server alone with an idle stdin pipe: **not loaded after 400 s**. Cause: on Windows, while the main thread waits in a synchronous read on the stdin pipe, other calls on that pipe wait too; something in the torch/transformers import queries stdin, so the load only went on when the next request arrived (E2E: the 2nd tool call came 600 s later → "ready after 672 s"). Fix: the protocol reads a private copy of the pipe; fd 0 → NUL (child processes no longer inherit the protocol pipe either). **After: 84 s with an idle pipe** (import 26 s, load 58 s).
- **E2E run 3 (all fixes):** **5/5 expected verdicts** — login passed (0 LLM calls, 12 s, the first reply on time: model ready after 81 s); missing "Wishlist" stopped at that line with the reason (0 calls); buy two items with `near` text anchors passed (0 calls, 34 s); `run_test` with the planner passed (5 LLM calls, 113 s); wrong password failed. **Conclusion:** H32 supported. The caller-written path (`run_program`, `llm_help=false`) is the fast, predictable one (0 LLM calls, 8–34 s); the planner path works but costs ~5 calls and ~2 min on a 3-step shop flow. Three DOMPilot bugs were found by using it as a test runner (text anchors, sub-goal `done`, stdin pipe) — the review loop works.


## Phase 11 — autopilot: one planner call, then learning per site (2026-11-27, Prakash: "it should be learning every time")

### E33 — Site memory: replay what worked, learn what the site looks like (hypothesis written before measuring)
- **Design (`dompilot/memory.py`):** one JSON per site: (1) **programs** = the *effective* program of each verified run (every patch, report reply and `pick N` applied — the interpreter now records what actually ran; `pick` is stored as `click "<label>" [near "<previous label>"]`), generalised to a **template**: values of the goal in data positions (typed / searched text, targets and anchors that are not just UI words, `repeat N` counts) become slots → a variant goal of the same shape fills the template; (2) **pages** = labels seen per path pattern (`/watch/*/*`), given to the planner with similar verified programs on a first write of a new goal; (3) **decisions** = command → element (role, label, which copy) from verified runs, used without the model; (4) the `do` skills, now per site (side fix: unit tests had been overwriting `data/skills.json` with `{}`). Everything counts wins/fails; an item that fails as often as it wins is not used. Recalled programs still run line by line; a failing line is patched by the planner and the run is learned again. Learning needs a verified run (or `done` where nothing verifies: extension).
- **H33:** on the benchmark's learning-curve runs (bench/run.py `--mode sequence`): (a) **warm** (same goal again) needs **0 planner calls** in ≥ 90% of runs with verified success ≥ cold's; (b) **variants** (same kind, new values) average **≤ 0.5 planner calls** with success ≥ cold's −5 points; (c) cold first visits are not worse than without memory (calls/task within +0.2).

### E34 — Exact-label fast path (hypothesis written before measuring)
- **Change:** `Runtime.exact_match`: when the command's target is the exact label (case/space-insensitive) of exactly one element with a fitting role (or copies that lead to the same link), act on it without Laya (0 ms). Ambiguous, partial or role-mismatched targets still go to Laya. `DOMPILOT_EXACT=0` switches it off (A/B).
- **H34:** on the 16 tasks: ≥ 30% of DOMPilot decisions skip the model, DOMPilot time per task drops ≥ 30%, and verified tasks do not drop (16/16, or the same misses as E31's regression).
- **Result (16 tasks, memory isolated per run, `compare_modes_e34_exact_memory.json`):** **16/16 verified, 1.2 LLM calls/task, 17 s/task** (E31 regression: 15/16, 1.4, 20 s); **32 of 56 actions** took the exact path (no model); total wall time 270 s vs 319 s (−15%). DOMPilot-only time was not logged by compare_modes, so the "≥ 30% DOMPilot time" part is not measured. **Conclusion:** H34 supported on decisions skipped and on success; the time saving is −15% end to end (LLM and browser time dominate).


### E35 — Verified runs become training data for the executor (2026-11-27)
- **Change:** every action of a verified run is appended to the site memory's `_training.jsonl` (page elements, command, chosen element, source: model / exact / memory / LLM pick, recent history); typed secrets masked (command and history). Failed runs teach nothing. LLM picks (Laya unsure, teacher chose) are the DAgger-style labels research recommended (`research_notes/autopilot/research_self_learning.md`). Batch fine-tuning on these waits for a free Kaggle GPU (H28's kernel is still queued).

### E36 — Phase 2: four packages built in parallel, each adversarially reviewed (2026-11-28)
- **Process:** 4 implementer agents (own clone each), 4 adversarial reviewers, 3 fix rounds (review found 1 major issue in A, B and C each — all fixed; D approved). 303 tests after the merges (77 before).
- **A — page reading + actions:** icon/badge labels (empty or digit-only text → aria-label / title / code words, count kept as suffix: saucedemo cart "1" → "shopping cart (1)"); click fallback when an overlay intercepts pointer events; settle = load done + DOM quiet 300 ms + no spinner + no open fetch, capped 3 s (`DOMPILOT_SETTLE=networkidle` = old). **Measured** (reference steps, no model, interleaved): SPA actions 0.579 vs 0.598 s/action (n.s., Wilcoxon p = 0.19) but task checks **70/70 vs 65/70** (the old wait read 8 pages too early, new 4); full page loads **0.955 → 0.463 s** for the navigating click (−52%).
- **B — interpreter + planner:** lenient parser for the planner's common slips (replayed on 387 logged replies: 0 changes to what parsed, 14 corrected lines kept); `do` expansions stored only after they ran, a `report` inside an expansion's check becomes an internal fail (so a failed check is patched, not stored); `open next result` reloads once after `go back` (YouTube); TYPE/SELECT need the field description to fit the element (`field_fits`: 26/26 right picks kept, 10/11 wrong refused on the E27 probes); patch prompt no longer offers `report`; MCP `run_test` uses the default prompt (E23).
- **C — memory hardening:** secrets never stored literally (password slots; repeated secrets as back-references), decision keys without typed values, slot-length / conjunction guards, trust lifecycle (`verified` items vs `done`-only candidates; risky labels need 2 wins), merging saves (extension + MCP may write the same site file). **Measured:** the 16 recorded practice programs still replay word for word (16/16).
- **D — Laya speed:** no-overlap skip (a click whose words match no element defers in ~1 ms instead of a model pass); logit cache; cost keys (`laya_path/ms/tokens`) in every decision; **loader 40.9 s → 4.8 s, RSS after load 2.77 → 1.08 GB, peak 4.37 → 1.49 GB, logits bit-identical**. Switches measured (threads 2, under load, 5 requests × 6 interleaved rounds): int8 1.24× faster (4/5 same picks), short format 1.62× (4/5; the miss deferred) — **both stay off** until the live gates (24/25 + 20/21) and the E26 paired test say they keep accuracy.

### E37 — Fixes from the hard localhost benchmark (2026-11-28)
- **Baseline (`e33_local_v2`, before E36/E37):** cold **22/35 verified, 3.40 calls/run**; warm 23/35, 1.66; variant 46/70, 2.29. Learning already visible where tasks succeed (e.g. admin-change-role 3 → 0 calls, 34 → 7 s; settings tasks 1-2 → 0 calls, ~3-4 s).
- **Failure mechanisms found (bench/findings.md):** F1 component-library dropdowns (role=option divs, tabindex −1) invisible + `select` only for `<select>` (also autocomplete comboboxes); F2 paraphrased variants miss exact templates; F3 a loop-round patch stored for every round + `if found` blind to plain-text names; F4 CSS-hidden radios inside label cards invisible; F5 the "pressed twice" guard blocked a retry with new input; F6 a guessed `if found "Confirm"` silently skipped the real "Delete user" → false done. Also a bench bug: the runner's static server broke client-side routes (fixed; admin tasks re-run).
- **Fixes:** collector roles + hidden-input-through-label + dialog flag; `select` on custom dropdowns (open, or type into an autocomplete, then click the option); `if found` sees page text; effective-program rule for loops; input re-arms submit; `if found` = no while a dialog is open → planner; prompt: `if found` only for optional things. 312 tests.
- **H37 (before the re-run):** on the same 35 tasks, cold verified ≥ 28/35 and calls/run ≤ 2.5; warm ≥ cold and ≤ 0.5 calls/run; variants ≥ 55/70.


### E38 — More false-"done" guards + fuzzy recall (hypothesis written before measuring, 2026-11-28)
- **Changes after E37's run started (found in its logs):** F7 a guessed error check (`if found "Invalid coupon"`) that is "no" while the page shows an error-like sentence ("This coupon has expired") goes to the planner; F8 `done` right after an action that made a NEW error appear ("You must accept the Terms of Service") goes to the planner once; patches are told about fresh form errors; F9 with a dialog open its elements are decided first; F10 the custom-dropdown path also runs when a native `<select>` elsewhere was picked; ticking a checkbox / choosing an option re-arms submit buttons; F2 fuzzy recall (word alignment, synonyms only, ≥ half the content words exact, slot guards). 321 tests.
- **H38 (localhost suite, same 35 tasks):** cold ≥ 30/35 verified with ≤ 1.8 calls/run; warm ≥ 30/35 with ≤ 0.3 calls/run; variants ≥ 60/70 with ≤ 0.8 calls/run (fuzzy recall turns paraphrase variants into 0-call replays).
- **H38-public (45 public tasks, first measurement, no baseline):** cold ≥ 30/45 verified; warm needs ≤ 0.5 calls/run where cold succeeded.
- **Result, public suite (`e38_public`, measured on the code BEFORE the E39 review fixes, so false error checks inflate calls):** cold **28/45** verified, 2.56 calls/run; warm 30/45, 1.76 (22/45 with 0 calls); variants 54/90, 2.37. Where cold and warm both verified (28 tasks): **1.54 -> 0.43 calls, 19.4 -> 11.6 s**. By category (cold verified / warm calls): shopping **11/13 / 0.38**, YouTube **6/7 / 0.71**, video+anime 5/7 / 2.14, forms **6/18** / 3.00 (date pickers, autocomplete, hover cards, sliders, checkbox trees, a TinyMCE iframe, overlapped elements, table sorting). Anime tasks (Prakash's use): search / open episode / season+episode all verified, warm 0 calls (8.6-13.4 s).
- **Conclusion:** H38-public partly: warm ≤ 0.5 calls where cold succeeded ✓ (0.43); cold 28/45 ✗ (target 30). Learning works on real sites; the hard-widget forms are the weak category. Root causes being analysed (24 failing tasks).


### E39 — Adversarial review of the lead's own E37/E38 changes (2026-11-28)
- **Why:** F1-F10, fuzzy recall, shadow DOM and hover reveal were written by the lead alone and only unit-tested.
- **Review (35 agents: 4 lenses - correctness, safety, memory integrity, robustness - each finding attacked by an independent skeptic):** **30 of 31 findings confirmed** (`research_notes/autopilot/review_e37_e38.json`). The serious ones: the error-text checks (F7/F8) treat static or old page text as new errors ("If the information is wrong you should see error messages" on a login page, YouTube titles like "Can't Feel My Face") -> extra patch calls on correct runs, a stop when LLM help is off, a loop to "stuck"; the dialog-first rule takes non-modal cookie banners as on top and can beat an exact full-page label; fuzzy recall treats particles and negations as filler, so "sign up" / "log out" could replay a log-in program and "turn off" a "turn on" one, with no LLM; the custom-dropdown path can type into a wrong field or click any element containing the value; shadow-DOM elements are numbered after the light DOM (wrong copy for `near`/`next`); several hidden items in one hover menu overwrite each other's stamp; patched conditionals replace the whole block in the stored program.
- **Lesson:** a feature that passes its own unit tests is not done - every one of these had tests; the adversarial reviewers found the scenarios the tests did not cover. Also: the E38 public run in progress measures the defective version (e.g. YouTube warm replays paid 1 patch call from false error checks).
- **Action:** three fix groups (interpreter / memory / collector) in separate clones, each re-reviewed adversarially before merging; then the local and public suites are re-run (E40).


### E40 — Re-run after the E39 fixes (hypothesis before measuring)
- **Merged:** E39 fix groups G1 (interpreter, 14 findings + re-review fixes), G2 (memory, 8), G3 (collector, 8 + a `modal` flag): 402 tests.
- **H40 (localhost, same 35 tasks, paired with e37_local):** verified not lower than E37 (108/140) and LLM calls/run lower (the false error checks are gone); no new false "done".
- **Result (`e40_local`, 140 runs):** cold **31/35** verified, 2.20 calls/run; warm **30/35**, 0.71 (**29/35 runs with 0 calls**); variants **63/70**, 1.56. Where cold and warm both verified (29 tasks): **2.10 -> 0.14 calls, 14.7 -> 4.8 s**. Paired vs the baseline e33_local_v2: verified **91 -> 124** (McNemar exact p = 1.0e-7), LLM calls/run **2.41 -> 1.51** (sign test p = 2.0e-6), median 16.5 -> 10.1 s. Paired vs E37: verified 108 -> 124 (p = 0.0025), calls 1.88 -> 1.51 (p = 0.011).
- **Conclusion:** H40 supported. H38 (localhost): success targets met (cold 31 >= 30, warm 30 >= 30, variants 63 >= 60); call targets missed on average (cold 2.20 > 1.8, variants 1.56 > 0.8; warm 0.71 > 0.3 overall but 0.14 where cold had succeeded) - paraphrased variants still cost a planner call more often than fuzzy recall covers, and failed cold runs leave nothing to replay. Remaining failures (10 tasks with >= 1 failed run) include F14 (coupon retry re-arm, queued) and the shop-checkout template split (fixed in E42).

### E41 — Root causes of the 24 failing public tasks (analysis, 2026-11-28)
- **Method:** 3 read-only agents, each with one headless browser on the live sites, read every failed run's log + the task check/reference (`research_notes/autopilot/public_failure_analysis.json`, 36 entries).
- **By layer:** page reading 16 (rich-text editors shown as buttons; calendar day cells `role=gridcell` with roving tabindex; fields named by aria-labelledby / a broken `label for` / a fieldset legend; the value attribute used as a name; JS-click spans with only `cursor:pointer` - animekai's Sub/Dub switch; sortable table headers; tree toggles; no checked/selected state; `<select>` options; nav chrome), interpreter 8 (patches never see earlier failed attempts; a setup-only patch ends without typing the value -> false done; `open next result` twice without going back; nested `do` patches; hover reveal missing for `near`/`next`; no `check`/`uncheck`; `open` ticking a filter checkbox), executor/action 6 (typing not verified - an overlay cleared the field -> false done; "Episode 250" clicked "Episode 130" - numbers must match; click timeouts without a reason; pop-under ads swallowing the first click), checks too strict 3 (YouTube's Shorts shelf counts as "a video" for a person).
- **Action:** E41 fix workflow (3 groups in own clones, re-reviewed): collector (P1), interpreter + planner (P2), runtime + actions (P3).


### E43 — Speed switches through the accuracy gates (2026-11-28)
- **Question:** do package D's int8 encoder and short request format keep Laya's accuracy on the live suites (dev 25 + fresh 21; gate = at least 24/25 and 20/21, the E28/E29 level)?
- **Result (`dompilot/laya_gates.py`, same pages, one arm at a time, `checkpoints/laya-browser/gates/`):** default **24/25 + 20/21**, median 1,204 ms/decision (was ~1.6 s in E29: the E36 loader, logit cache and no-overlap skip); **int8 25/25 + 20/21, 1,032 ms (1.17x)**; short format 24/25 + **19/21**, **398 ms (3.0x)**.
- **Paired Mind2Web step test (`laya_eval.py`, first 10 Cross-Task tasks, 115 steps, same steps):** element right default **73/115** vs int8 **70/115** (only default 9, only int8 6, McNemar exact p = 0.61); full step 72 vs 68 (p = 0.45). Not significantly worse - but lower point estimate for a 1.17x speed gain (~170 ms/decision).
- **Decision:** int8 stays **off** (Prakash prioritises accuracy; the gain is small); fp32 stays the default. The short format stays off (fails the fresh gate); it is the fine-tune's input format (H28), where it may keep accuracy at 3x speed. (Both still worse than MiniLM v1 on these steps, as in E26 - Prakash's choice of Laya.)


### E44 — Both suites on the E41 + E42 code (hypothesis written before measuring, 2026-11-28)
- **Merged:** E41 P1 collector (contenteditable editors as inputs, calendar gridcells, richer field names, value is content, JS-click spans via cursor:pointer, sortable headers, tree toggles, element state / options / chrome flags, custom dialogs and overlays, labels for unlabeled checkboxes), P2 interpreter (patch history to the planner, setup-only patch check, `open next result` after `open`, nested `do` patches, reveal for near/next, `check` / `uncheck`, `open` never targets form controls, one wait-and-retry, chrome-aware result lists, state shown to the planner), P3 runtime (hit-test + read-back for typing, number guard, click-timeout retry with a reason, chrome rule for same-label copies, pop-under recovery, hover reveal near an anchor); E42 memory (PIN code not secret, adjacent slots) + F14 (a rejected press re-arms). Each group re-reviewed adversarially; 602 tests.
- **H44:** public suite cold >= 33/45 verified (E38: 28) with forms cold >= 10/18 (E38: 6); public warm <= 0.3 calls where cold succeeded; localhost no worse than E40 (124/140, 1.51 calls/run).
- **Result, public (`e44_public`, code before the E45 integration fixes):** cold **38/45** verified (2.13 calls/run), warm **38/45** (1.07; 29/45 with 0 calls), variants **72/90** (1.62). By category, cold verified: forms **14/18** (E38: 6/18), shopping 12/13, video 6/7, YouTube 6/7. Where cold and warm both verified (38 tasks): **1.92 -> 0.55 calls, 19.0 -> 12.1 s**. Paired vs E38 (180 runs): verified **112 -> 148** (McNemar exact p = 2.1e-7), LLM calls/run **2.26 -> 1.61** (sign test p = 1.6e-4), median 20.4 -> 15.8 s; cold alone 28 -> 38 (p = 0.006).
- **Conclusion:** H44 public: cold 38 >= 33 ✓, forms 14 >= 10 ✓, warm 0.55 > 0.3 ✗ (YouTube's player/filter tasks still patch on replay). The E41 page-reading fixes carried the forms category. Localhost on the final code follows after the E45 fixes (E46).


### E45 — Integration review of the merged E41/E42 code (2026-11-28)
- **Why:** the three E41 groups were reviewed separately; E39 already showed a cross-group test clash (G1 x G2).
- **Review (16 agents, 2 lenses - cross-group correctness, safety - each finding attacked by a skeptic):** **13 of 14 confirmed** (`research_notes/autopilot/integration_review_e41.json`). Safety-critical: `check "Select row" near "Bob"` ticks the NEXT row when the checkbox column comes first (page-order tie-break prefers the copy after the anchor); hover reveal for `near` names copies differently from the collector (icon-only buttons named by data-testid) and falls back to revealing row 1; every `<nav>` counts as chrome, including in-content pagination; pop-under recovery can repeat a click on widgets that act on pointerdown; the E42 rejected-press rule can be fooled by a ticking number next to a "minimum" message (disabling the double-submit guard); `uncheck` on a tri-state "Select all" selects every row; the E42 "PIN code" exemption also un-masks ATM / card PINs.
- **Lesson:** parallel groups need an integration review after merging, not only per-group reviews - 13 defects existed only in the combination.
- **Action:** two fix groups (interpreter; collector + actions + memory), re-reviewed; E44's public run in progress measures the code before these fixes.


### E46 — Final runs on the final code (hypothesis written before measuring, 2026-11-28)
- **Code:** everything through E45 (integration fixes: DOM-proximity copy choice for `near`, decided-once rejected-press rule with success words and number-insensitive sentences, presses recorded only after the browser acted, no memory decisions among identical copies, tri-state checkboxes, check-through-label safety, collector-named hover copies, in-content `<nav>` is not chrome, a pop-under re-click only when the first click changed nothing, card/ATM PINs stay secret). 746 tests.
- **H46:** (a) the 16 practice tasks stay 16/16; (b) localhost not worse than E40 (124/140 verified, 1.51 calls/run); (c) public not worse than E44 (148/180, 1.61 calls/run). The E45 fixes are safety fixes, so no gain is expected - the point is that they cost nothing.
- **Result (a), 16 practice tasks (`compare_modes_e46.json`):** **16/16 verified**, 1.5 calls/task, 18 s/task; task 13 took 5 calls (see E47) - with E47's fix it takes 1 call (11.2 s).
- **Result (b), localhost (`e46_local`, 140 runs):** cold **31/35**, warm **32/35** (0.51 calls/run, 28/35 with 0 calls), variants **65/70**; **128/140 verified**, 1.53 calls/run. Where cold and warm both verified (31 tasks): **2.10 -> 0.10 calls, 17.6 -> 5.3 s**. Paired vs E40: 124 -> 128 (McNemar p = 0.29), calls 1.51 -> 1.53 (p = 0.53) - not worse. Paired vs the baseline e33_local_v2: **91 -> 128 verified (p = 3.0e-9), 2.41 -> 1.53 calls/run (p = 8.6e-6)**.

### E47 — Two regressions found in E46's logs (2026-11-28)
- **`click next` on a single button (16-task, task 13):** `repeat 5: click next "Add Element"` failed rounds 2-5 ("already used") and, since E39 no longer reuses a patch for a line that once worked, paid 4 patch calls. Fix: `click next` on a group of ONE button presses it again (links / `open next` stay one-time). Task 13: 5 -> 1 call.
- **A labelled select "named by its options" (`admin-invite-user` variant):** E41's rule for unlabelled selects took the one-word label "Role" as option-derived because its placeholder option says "Choose a role", so `select "Support" from "Team"` landed on Role. Fix: an option-derived name needs >= 3 words. 748 tests.

- **Result (c), public (`e46_public`, code with E47 but before E48):** cold **37/45**, warm 34/45 (1.09 calls/run, 29/45 with 0 calls), variants 70/90; **141/180 verified, 1.71 calls/run**; where both verified: 1.59 -> 0.41 calls, 17.2 -> 11.0 s. Paired vs E44: verified 148 -> 141 (McNemar p = 0.19), calls 1.61 -> 1.71 (sign test p = 0.048) - **H46(c) not met cleanly**: the E45 safety fixes cost some deferrals (variant runs: more calls in 24, fewer in 6). Paired vs E38: 112 -> 141 verified (p = 2.5e-5), 2.26 -> 1.71 calls (p = 2.6e-4).

### E48 — Recovering the E45 cost on public sites (hypothesis written before measuring, 2026-11-28)
- **Diagnosis (e46_public logs):** 26 of the extra failures were "no element shares a word" right after a menu click on YouTube's player: the next decision came > 2 s after the click (more work per read since E45: press watch, page text before each press, shadow and pointer passes), so E41's one-time wait-and-retry (window 2 s) never ran; on animekai every click opens a pop-under, and E45's doubt note sent each correct `done` back to the planner.
- **Changes:** retry window 5 s (failure path only, one 1 s wait); the pop-under doubt kept only for add / buy / commit / create presses, otherwise a log note. 749 tests.
- **H48 (public suite, paired with e46_public):** LLM calls/run lower than E46 (sign test p < 0.05) with verified not lower; back to E44's level (~1.6 calls/run, ~148/180).
- **Result (`e48_public`, final code):** cold **39/45** (1.84 calls/run), warm **39/45** (0.69; **32/45 with 0 calls**), variants **75/90** (1.36); **153/180 verified (85%), 1.31 calls/run**. Where cold and warm both verified (38 tasks): **1.71 -> 0.34 calls, 17.9 -> 10.4 s**. By category, cold verified / warm calls: forms **16/18** / 0.78, shopping 12/13 / **0.15**, video 6/7 / 1.29, YouTube 5/7 / 0.86. One page-load timeout (practicesoftwaretesting.com) counted as a failure.
- **Paired:** vs E46 verified 141 -> 153 (McNemar p = 0.012), calls 1.71 -> 1.31 (sign test p = 0.0018); vs E44 148 -> 153 (p = 0.30), 1.61 -> 1.31 (p = 0.053); **vs the first public run E38: 112 -> 153 verified (p = 1.3e-8), 2.26 -> 1.31 calls/run (p = 2.8e-7)**, cold 28 -> 39 (p = 0.007).
- **Conclusion:** H48 supported - the E45 safety fixes now cost nothing on public sites; E48 is the best public result (more verified and fewer calls than E44).
- **Localhost check (`e48_local`, final code, paired with e46_local):** **129/140 verified** (best so far; cold 31/35, warm 32/35, variants 66/70), 1.66 calls/run (E46 1.53; sign test p = 0.16, not significant); repeats where cold worked: 2.43 -> 0.23 calls, 19.9 -> 5.0 s. The rise is in **cold** runs (2.11 -> 2.57, p = 0.12): in the 14 cold runs with more calls the failed lines are the planner's wording of a fresh program ("Load more products", "State" next to "PIN code", a date typed into a disabled picker) - E48's two changes cannot add calls here (the settle wait only runs on a line that already failed, 3 times in those runs; localhost apps open no pop-unders). Read as planner sampling variance on cold runs (see threat 8). Paired vs the baseline e33_local_v2: **91 -> 129 verified (p = 4.1e-10), 2.41 -> 1.66 calls/run (p = 0.009)**.
- **Decision:** E48 is the final code of this run. Remaining failures (7 localhost tasks, 12 public tasks) go to the next round: hover-only controls in the extension, date pickers that need a click instead of typing, YouTube filter panels, pop-under-heavy video sites.

### E49 — The Kaggle fine-tune of Laya (H28; hypothesis written before measuring, 2026-12-12)
- **Setup:** Kaggle GPU run (kernel version 3, dataset version with the E36 `options` fix), 3 epochs on `laya_train.jsonl` (our typed questions from Mind2Web *train*, short input format: no rules text, 300 chars of page text). Checkpoint `checkpoints/laya_ft_v3/laya-dompilot`.
- **Training log (our val, 861 steps, before -> after):** step command element+op 0.826 -> **0.966**, paraphrased commands 0.702 -> **0.871**, whole goals 0.239 -> 0.323 (val = Mind2Web train websites -> optimistic).
- **H49 (= H28, before the tests):** (a) on the paired Mind2Web test steps (first 10 Cross-Task tasks, 115 steps, `laya_eval.py`) the fine-tune is **not significantly worse than MiniLM v1** (McNemar p >= 0.05; base Laya was 0.635 vs 0.791, p = 0.0015) and better than base Laya; (b) live gates (`laya_gates.py`) **>= 24/25 + 20/21** (the E43 bar that the base model's short format missed at 19/21); (c) median decision **<= 500 ms** (short format, E43: 398 ms) vs 1,204 ms now. If (a)-(c) hold, the fine-tune replaces base Laya as the default.
- **Result (a), Mind2Web paired steps (115, `official_test_task_top50_step_first10.jsonl`):** element right **76/115 (fine-tune) vs 73 (base Laya) vs 88 (MiniLM v1)**. vs base: only fine-tune 8, only base 5, McNemar p = 0.58 (no significant gain); **vs v1: only fine-tune 2, only v1 14, p = 0.004 - still significantly worse ✗**.
- **Result (b), live gates:** **23/25 + 20/21** (base: 24/25 + 20/21) - misses the bar by one dev case ✗. Dev misses: "choose the large pizza size" -> 'Small' (deferred), "add extra cheese" -> a text box (deferred), "enter prakash@example.com as the email" -> **'Full Name' acted at confidence 0.95** (a wrong action, not a hand-back). Fresh 20/21 as before.
- **Result (c), speed:** median model time **562 ms vs 1,204 ms (2.1x faster)**; the 500 ms target is missed narrowly ~.
- **Conclusion:** H49/H28 **not supported**. The fine-tune learned our question format (val 0.83 -> 0.97) and is twice as fast, but on unseen test steps it is no better than base Laya and still below MiniLM v1, and it made one confident wrong action on a live page. The val gain did not transfer: val shares websites with training (threat 2), and the short format drops the page text the base model uses.
- **Decision:** base Laya (full format) **stays the default**; the fine-tune is kept as `checkpoints/laya_ft_v3` (`--ckpt` switch) for the report's speed/accuracy trade-off. No second training run before the deadline (one week left; the gap to v1 is the cross-website problem, not training length).

### E50 — Second Laya fine-tune: full input format, gentler training (Prakash: "fine tune", 2026-12-12; hypothesis before the result)
- **Why:** E49 trained in the short format (no rules text, 300 chars of page text) for 3 epochs at lr 2e-5 - val rose but unseen test steps did not (76 vs base 73, p = 0.58), train loss fell to 0.13 (over-fitting the training websites). Two changes: **full format** (what base Laya reads: rules text, 1,200 chars of page text; median 837 tokens) and **2 epochs at lr 1e-5**. Same data. Kaggle kernel version 4; the current models are not touched (`checkpoints/MODEL_SHA256.txt`, read-only).
- **H50 (before the tests):** vs base Laya on the same 115 paired Mind2Web test steps: element right **>= base (73) and significantly better (McNemar p < 0.05)**; live gates **>= 24/25 + 20/21** with **no confident wrong action**. Speed is expected to equal base (~1.2 s, same input length). Adopt as the default only if both hold.
- **Training (Kaggle v4):** 2 x ~31 min epochs; val step element+op 0.849 -> **0.961** (epoch 1, saved), paraphrase 0.714 -> 0.861, goal 0.239 -> 0.267; epoch 2 not better (0.956).
- **Result (a), Mind2Web paired (115 steps):** element right **v4 79 vs base 73** (only v4 9, only base 3, McNemar p = 0.15) vs E49's short-format tune 76 (p = 0.45) vs MiniLM v1 88 (p = 0.02). Better point estimate, **not significant ✗**.
- **Result (b), live gates (same day, base re-run alongside in `runs/e50_base_rerun`):** **v4 25/25 + 20/21** vs base 24/25 + 20/21 ✓. The one miss is shared: "enter prakash@example.com as the email" -> 'Full Name'; **base acts at confidence 0.95, v4 at 0.47** (under v4's proposed tau 0.471 it would hand back). Base's extra miss ("add extra cheese", deferred) v4 gets right.
- **Result (c), speed:** median model time **1,805 ms (v4) vs 1,801 ms (base, same day)** - equal, as expected (the E43 figure of 1,204 ms was a quieter machine).
- **Conclusion:** H50 **partly supported**: v4 is better or equal on every measure and never worse (Mind2Web +6 steps, gates +1, its error less confident), but the Mind2Web gain is not significant with 115 steps, so the pre-set rule does not adopt it. v4's scores are on a different scale (temperature from the tune; proposed gates tau 0.471, act_logit 4.36) - adopting it needs its own `laya_gates.json`, not base's (tau 0.15).
- **Error analysis (paired steps, 2026-12-12):** the 9 steps only v4 got right are mostly commands that name a control loosely or by its current value ("press the Filter by button", "open the Sort by: Featured page", "write 2 in the 0 field", "type 10/5/23 in the 10/1/23 field") and plain links ("click the Tickets & Passes link"); the 3 only base got right are a zip-code field, the year "2010" in a list of years and a calendar date ("25 March 2023, Saturday") - look-alikes in a grid. Of the 33 steps both miss, 20 are unwinnable for a text model (12 target not among the candidates, 5 target without a label, 3 dropped by the ranker) and 13 are real wrong picks.
- **Decision:** base stays the default for now; v4 kept in `checkpoints/laya_ft_v4`. The deciding test is end-to-end (E51, if Prakash wants it): the 16 tasks + localhost suite with v4, paired with E48.

### E51 — v5: continue from v4 on every training step in all three forms (Prakash: "custom tune", 2026-12-12; hypothesis before the result)
- **Why:** v3/v4 saw each Mind2Web train step once, as ONE of goal / step command / paraphrase (2,151 step commands of 6,240 rows). DOMPilot sends step commands at runtime, and v4's gains were in reading commands (E50 error analysis: fields named by their current value, filter/sort buttons). v5 = every train step as goal **and** step command **and** paraphrase (~3x rows; `data_prep.py --all --all-kinds --out data/v5`, `laya_data.py --dir data/v5`), started from v4 (private Kaggle dataset `dompilot-laya-v4`, sha256 6fdb5de5...), full format, 1 epoch, lr 1e-5. Same val set definition; Mind2Web test splits untouched.
- **H51 (before the tests):** vs base Laya on the 115 paired test steps, v5 element right **>= 80 and significantly better (McNemar p < 0.05)**; live gates **>= 25/25 + 20/21** with no confident wrong action; same speed. Then the winner of v4/v5 goes to the end-to-end check (E52: 16 tasks + localhost suite paired with E48); it becomes the default only if not worse there (Prakash's OK, 2026-12-12; freeze 2026-12-15).
- **Training (Kaggle v5):** 18,720 rows, 1 epoch (4,872 s on the GPU); val element+op: step commands 0.957 (v4) -> **0.964**, paraphrases 0.850 -> 0.878, goals 0.256 -> 0.321.
- **Result (a), Mind2Web paired (115 steps, per step):** element right **v5 85** vs base Laya 73 (only v5 13, only base 1, **McNemar p = 0.0018**) vs v4 79 (only v5 6, only v4 0, **p = 0.031**) vs MiniLM v1 88 (only v5 3, only v1 6, **p = 0.51 - no longer significantly worse**) ✓.
- **Result (b), live gates:** **24/25 + 20/21** (= base; v4 25/25) ✗ against the pre-set 25/25. Misses: "add extra cheese" (deferred, like base) and the shared "enter prakash@example.com as the email" -> 'Full Name', acted at confidence 0.81 (base 0.95, v4 0.47).
- **Result (c), speed:** median model time **1,282 ms** (base 1,204 in E43, 1,801 on E50's day) - same class.
- **Conclusion:** H51 **partly supported**: (a) clearly yes - the first fine-tune significantly better than base Laya and level with MiniLM v1 on unseen-website steps (answers H28: not significantly worse than v1); (b) not met - equal to base, not better. More rows of the runtime's own question form (step commands) was what moved the test number, as hypothesised.
- **Decision:** v5 is the v4/v5 winner and goes to the end-to-end check (E53).

### E53 - v5 end to end before any switch (hypothesis written before the run, 2026-12-12)
- **Setup:** `DOMPILOT_CKPT=checkpoints/laya_ft_v5/laya-dompilot` (new switch in `runtime.py`); v5 gets base Laya's decision policy (`laya_gates.json`: tau 0.15, score gates off, word-match check) so only the model changes. (1) the 16 practice tasks (`compare_modes.py --modes plan`), (2) the localhost suite (`bench/run.py --suite local --mode sequence`, 140 runs) paired with `e48_local` (base Laya, same code).
- **H53:** (1) 16/16 verified; (2) verified not significantly lower than E48's 129/140 (McNemar) and LLM calls/run not significantly higher than 1.66 (sign test). **Rule fixed now:** v5 becomes DOMPilot's default only if (1) and (2) both hold; otherwise base stays and v5 is reported as a result.
- **Result (1), 16 tasks (`compare_modes_e53_v5.json`):** **16/16 verified, 1.1 LLM calls/task, 14 s/task**, 54/55 actions by DOMPilot (base on the final code, E46: 16/16, 1.5, 18 s).
- **Result (2), localhost (`e53_local_v5`, paired with `e48_local`):** cold 32/35, warm 33/35, variants 64/70; **129/140 verified (= 129; only v5 3, only base 3, McNemar p = 1)**, **1.70 calls/run (1.66; sign test p = 0.70)**, median 10.8 s/run (11.6). vs the baseline e33_local_v2: 91 -> 129 (p = 7.5e-11), 2.41 -> 1.70 calls (p = 9.6e-5).
- **Conclusion:** H53 supported - v5 is not worse end to end (and more accurate on unseen-website steps, E51).
- **Decision (rule fixed before the run; Prakash's OK of 2026-12-12):** **v5 is DOMPilot's default executor** (`runtime.DEFAULT_CKPT`; falls back to base laya-browser when the v5 folder is missing; rollback `DOMPILOT_CKPT=checkpoints/laya-browser`). v5 uses base Laya's decision policy (tau 0.15, score gates off). Weights read-only, sha256 a133d1cd... in `checkpoints/MODEL_SHA256.txt`. 751 tests pass.

- **Correction (2026-12-12, found by the report fact-check):** in E49-E51 MiniLM v1's score on the 115 paired steps was written as 91; the evaluator's 0.791 is a *per-task (macro)* average. Per step v1 is right on **88/115** (as in E26); the paired p-values were computed per step and are unchanged.

### E52 — DOMPilot as an MCP tool where the calling agent is the planner (Prakash, 2026-12-12)
- **Question:** can any AI agent use DOMPilot through MCP with **no second LLM** - the agent plans, DOMPilot only grounds and acts - and does the site memory still learn?
- **Built:** `mcp_server.py` v0.2: step-by-step session tools `dompilot_open` (url + goal; returns the page and the memory's `remembered_program`), `dompilot_act` (plan-language steps; unquoted simple forms quoted; valid plan language never rewritten), `dompilot_read_page`, `dompilot_close(goal_achieved)` (true = learned as a verified program); DOMPilot's own planner is now optional everywhere (`run_program` default `llm_help=false`). The session browser has its own thread; one lock keeps one model user at a time. Setup guide: `docs/mcp.md`.
- **Test (`bench/mcp_e2e.py`, real server, real Laya, local shop app, scratch memory):** the agent's 3 steps (search, open product) all right, **7.2 s**; an unquoted step was quoted and worked; a step naming an element that does not exist was **refused with nothing clicked**; after `close(goal_achieved=true)`, the same goal returned the 3-line program, replayed from memory in **1.9 s**. First open 24.5 s (model load), later opens ~3 s. 751 tests pass (7 MCP protocol tests).
- **Conclusion:** the planner/executor split works across process boundaries: any MCP client can be the planner, and DOMPilot keeps its self-learning. **Decision:** the MCP is the recommended way to use DOMPilot from agents; documented in the report.

---

## 6. Threats to validity (things that could make our numbers wrong)

1. **Synthetic step commands.** Step-command numbers (E4–E7, E10) use our own templates. *Partly resolved by E12:* on real planner commands DOMPilot follows the planner 91% of the time and is right 95% when the planner is right; offline end-to-end numbers are then limited by the planner's path choice (and Mind2Web's single gold path).
2. **Val is not independent of the ranker or the websites.** Val tasks share websites with training and were seen by the MindAct ranker → val is easier than test. Decisions were made on val; the test was run once on the frozen model.
3. **Live suite is a dev set.** 25 cases chosen and used while fixing → optimistic. *Addressed by E14* (21 fresh cases, 21/21) — but those were written by the author too; an outside person's commands would be a stronger test.
4. **One training seed per run.** No variance estimate (GPU budget). Differences of ~1–2 points are within noise; paired McNemar tests are used where possible.
5. **Duplicate ties in P1** are broken by the ranker's order (stage-1 information). Whole-page mode uses document order instead.
6. **Latency:** numbers in E6/E7/E10 were measured with several evaluations running in parallel → not clean. E13 is the clean single-process measurement (live pages, ≤ 197 elements).
7. **Unwinnable steps:** ~10% of steps can't be won by any text-only model (Cross-Task test: 119 targets removed by Mind2Web's cleaning + 84 bare icons with no text = 9.7%), and in P1 another 5–10% are lost because the ranker left the target out of its top 50 (Cross-Task 5.4%, Cross-Website 10.4%). All counted as failures, as in the official protocol.
8. **Benchmark runs (Phase 11) are single runs with a sampling planner.** Each condition ran once; the planner (Claude) writes a different program on each cold run, so cold-run calls move by ~0.4/run between identical code versions (E46 vs E48 localhost cold: 2.11 vs 2.57, p = 0.12). Paired tests over 140-180 runs are used, and only differences with p < 0.05 are claimed. The localhost apps and all reference solutions were written by our own agents; the public sites change over time (one page-load timeout in E48) - repeated runs, outside-written tasks and a fixed snapshot of public sites would make the numbers stronger.

## 7. Where we are heading (updated 2026-11-28)

What the evidence says now (Phase 11, E33-E48):
- **Site memory works.** A goal that worked once replays with ~0 planner calls (localhost repeats 0.23 calls / 5.0 s, public 0.34 calls / 10.4 s; cold ~2 calls / ~19 s). Variants of a learned goal are mostly recalled as templates (localhost variants 1.74 calls/run vs cold 2.57).
- **Success went up, not only cost down:** localhost verified 91 -> 129/140 (p = 4e-10), public 112 -> 153/180 (p = 1e-8). Most of that came from reading pages better (component dropdowns, dialogs, hidden radios, hover menus, shadow DOM) and from false-"done" guards, not from the model.
- **Adversarial review pays:** each independent review round found real defects in code that passed its unit tests (E39: 30, E45: 13); a benchmark-only check would have missed most of them (they are safety cases the benchmark does not hit).
- **What is left is first visits.** Cold runs still cost ~2 planner calls, mostly the planner's guessed wording on pages it has not seen.

Next, in order:
1. ~~Kaggle fine-tune of Laya (H28)~~ done (E49): 2.1x faster, not more accurate on unseen steps -> base Laya stays.
2. **Cold-run cost:** give the planner the page map before it writes (already for known sites) and teach DOMPilot the remaining widget kinds (date pickers that refuse typing, hover-only controls in the extension).
3. **Stronger evaluation:** repeat each benchmark condition 3x, add tasks written by someone outside the project.
4. **Later (Prakash):** E2E record/replay on top of site memory.

## 8. Sources

Literature review with full citations: `reports/Web element grounding papers.md`. Experiment outputs: `checkpoints/run*/checkpoints/official_*.json(l)`, `calibration*.json`. Day-by-day log: `PROGRESS.md`. Decisions: `HANDOFF.md` §4.
