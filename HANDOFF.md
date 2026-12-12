# DOMPilot — Project Handoff

> Read this first. It is the single source of truth for what has been decided, what exists, and what to build next.
> Last updated: 2026-10-10.
> **Deadline: first project presentation on 2026-10-17.** Until then, priority = understanding + two small demos (extractor, zero-shot element matcher), not training.

---

## 1. TL;DR

**DOMPilot** is a small, fast, browser-specific decision model. An AI agent (big LLM) says what step to do next ("type Delhi into origin field"); DOMPilot looks at a compact text list of the page's interactive elements and returns a **typed action** in one forward pass — no screenshots, no text generation:

```json
{ "op": "TYPE", "target": 1, "value": "Delhi", "confidence": 0.94 }
```

- It is a **University of Lucknow, Dept. of Computer Science minor project** by **Prakash Chaurasia** (Roll 2510015015011, Enrollment 21101073), guide **Prof. Dr. S. P. Kannojia**.
- **Synopsis is done and submitted** → `synopsis/synopsis.pdf`.
- **Phase 1 (DOM extractor) is built** (`dompilot/extractor.py`). Presentation decks are in `presentation/`. Next: ML concepts for the user, then Phase 2 (dataset prep).

Inspiration: TypeSafe AI's **Jev** (a proprietary "System-1" model that returns typed decisions instead of text). We are **not** using the Jev API — we build and train our own model.

---

## 2. Who you are working with (read before teaching)

| Fact | Implication for the agent |
|---|---|
| Python skill ≈ **4/10** (self-rated) | Explain every new concept before using it. Small steps. No clever one-liners without explanation. |
| **No ML background yet** ("I have no idea how this works, guide me") | Teach the *why* before the *how*. Use the concrete flight-search example below. |
| **No GPU** (Windows laptop) | Train on **Google Colab / Kaggle free GPU**. Local machine only for extraction, data prep, inference on CPU. |
| **Web developer**: knows JavaScript, HTML, DOM well | Skip DOM/HTML teaching. Phase 1 is fast. Gap is only ML. |
| Wants to **learn**, not just receive code | Let them write/run pieces themselves. After each step, check understanding with one quick question. |
| Prefers **direct, no-fluff** communication | Short answers. No padding. |
| Prefers **professional, plain visuals** | No gradients/flashy styling in docs or diagrams. Consistent typography. |

**Teaching rule of thumb:** one concept → one tiny runnable example → user runs it → move on.

---

## 3. The idea in one picture

```
 User goal ──► LLM Planner ──"step instruction"──► DOMPilot ──typed action──► Execution Engine
 ("Flights        (big LLM,                        (our model)                  (Playwright)
  Delhi→Mumbai")   reasons once                        ▲                              │
                   per step)                           │ numbered element list        │ click/type/select/scroll
                       ▲                         DOM Extractor ◄──── page state ──── Web page (Chrome)
                       └──────────────── step result / done ◄──────────────────────────┘
```

Why this is faster than screenshot agents: no image processing and no token-by-token output — just one encoder pass over short text.

---

## 4. Decisions already made (don't re-litigate without reason)

| Decision | Choice | Why |
|---|---|---|
| Use Jev API? | **No.** Own model. | Project requirement: "we make our own model". |
| Train from random weights? | **No.** Fine-tune a **pretrained encoder** + our own heads. | From-scratch language understanding needs far more data/compute than a student has. User confirmed borrowing pretrained parts is fine. |
| Encoder | **MiniLM** (start) or **DeBERTa-v3-small** (if accuracy needs it) | Small, CPU-friendly. MiniLM first for speed. |
| Input | Text list of interactive elements (no screenshots) | Speed; matches Mind2Web format. |
| Output | Typed: op + target index + value span + confidence | No parsing failures; no generation. |
| TYPE value | **Extract a span from the instruction** (start/end tokens) | Keeps model generation-free. |
| Dataset | **Mind2Web** (HuggingFace) | Real tasks, labeled element + op; published baseline (MindAct) to compare against. |
| SCROLL | Not learned; Execution Engine auto-scrolls target into view | Mind2Web has no scroll labels. |
| Language / libs | Python, PyTorch, HuggingFace Transformers, Playwright | Standard, well documented. |
| Planner | Any LLM via API → **chosen 2026-11-12 (Prakash): `claude -p`** (Claude Code CLI, his login, no API key), model alias `haiku` (= claude-haiku-5-5). Flags: `--tools ""` (no tools), `--setting-sources local` (skips his plugins/hooks; `--bare` loses the login), `--strict-mcp-config`, `--no-session-persistence`, `--output-format json` + `--json-schema` (structured `{done, command, element?, note?}`). `dompilot/planner.py`. | Planner is not the research contribution. ~4.6 s per call (mostly CLI start-up) vs DOMPilot ~0.1–0.3 s per step. |
| Training instruction (Phase 2, 2026-11-09) | `goal + "\nPrevious: " + action_reprs[:step] joined by "; "` (or `none`) | Mind2Web has no per-step instructions; matches §7 plan. |
| Example format (Phase 2) | JSONL in `data/`: `instruction, elements (["[i] role \"label\""]), target, op, value, value_span` (char offsets in goal, case-insensitive, or `null`) | Char offsets → token offsets in Phase 3 via tokenizer offset mapping. |
| Candidates per step | 1 target + 40 sampled negatives (seed 0), shuffled; negatives identical to target (role+label) removed; role mapping = `extractor.py` | Fits Colab memory; shuffle stops "always pick 0"; same text format as live pages. |
| Skipped steps | Target missing (`pos_candidates` empty, ~4%) or target has no label (~3.6%, mostly bare `<svg>` icons) | No learnable answer; live extractor drops unlabelled elements too. |
| Encoder choice (Phase 3, 2026-11-10) | `cross-encoder/ms-marco-MiniLM-L6-v2`; its relevance classifier initialises the element head | Already trained to score (query, text) match = our element task; MiniLM size as planned. |
| Op head input | Mean of the target pair's element-segment token states → LayerNorm → Linear(3). Not the pooled vector. | Cross-encoder pooler is saturated (rows ~99% similar); probe on it could not learn ops. Verified by probe + CPU overfit run 2026-11-10. |
| Learning rates | Encoder + element head `5e-5`; op + value heads `1e-3` (`--head-lr`) | Pretrained parts need small steps, random heads need big ones. |
| Instruction kinds (run 2, 2026-11-11) | Train on 50/50 mix of task goals and synthetic step commands made from `action_reprs` with templates; val has both, scored separately | Runtime planner sends step commands; Mind2Web only has goals. Live "click sign in" went from wrong → right. |
| Step-command labels (run 3) | Commands use the label the model sees 70%, Mind2Web wording 30%; negatives never share the target's label | Run 2 error analysis: most "errors" were unanswerable commands from mismatched/duplicate labels. |
| Label rules (run 3) | Wrapped `<label>` text first for text-less inputs; junk `value` (true/false/on/1…) ignored — identical in extractor + data_prep | Found via live suite (httpbin "custname") and Mind2Web check. |
| Evaluation workflow | Every change measured on val (`evaluate.py`, per kind) + live suite (`live_eval.py`, `tests/live_cases.json`) | Prakash: "minimise guessing". Live suite is a dev set; final report needs fresh cases + official test. |
| `textarea` role | Mapped to `input` (extractor + data_prep) | Same job (type text); model hadn't learned `textarea`. |
| History length | Last 4 previous actions in the instruction | Full history up to 316 tokens; recent steps matter most; keeps pairs short. |
| Validation split | 10% of train tasks by md5(task_id) → `data/val.jsonl` | Real test set is password-protected; val ≈ cross-task. |
| Value not in goal (~13% of TYPE/SELECT on train_0, 23% overall) | Keep the example, `value_span = null` → mask span loss in Phase 3 | Element + op still learnable. |
| Build on Laya (ModernBERT-large 421M)? (2026-11-11) | **No.** Laya / `laya-mind2web` = Phase 4 baseline only, on official test splits | ≈30× more compute per token than MiniLM-L6 → seconds per step on CPU, hours per epoch on T4; its head doesn't fit ours; `laya-mind2web` was trained on Mind2Web train (= our val); weak ownership. |
| Work order after run 3 (2026-11-11, Prakash: "autopilot, limited GPU") | Phase 4 eval first (CPU, MindAct top-50 protocol, checked on val; test splits **once** on the frozen model) → data fixes bundled into **one** GPU run (hard negatives, input type) → calibration on CPU → bigger encoder only if needed | Literature review (`reports/Web element grounding papers.md`): gains come from data, not architecture; GPU is the scarce resource. |
| Frozen model for Phase 4 test (2026-11-11) | **Run 4 = DOMPilot v1** (`checkpoints/run4/checkpoints/best.pt`): 20 hard negatives (MindAct ranker top-50) + 20 random, 4 epochs. Official test splits run **once** on it (CPU, top-50 protocol, goal kind = official; step kind = runtime-like extra). Calibration (joint Platt) fitted on val step kind, checked on test. Later models = v2 with their own single test run, disclosed. | Run 4 ≥ run 3 on every val metric (step-cmd element p = 0.058; goal tied) and live 25/25. Remaining step-cmd errors: 68% exact duplicate labels (unanswerable from text; low confidence → deferred). Neighbour text only helps if planner commands carry region context → Phase 5/6 question, not worth GPU now. |
| Runtime design (Phase 5, 2026-11-12) | `dompilot/runtime.py`: extract → word-overlap shortlist to 50 if page > 50 elements (fallback: whole page if no word overlaps) → model → joint-Platt confidence → act if ≥ τ (0.782, ≤ 5% error on val; `--target-error` 0.1 / 0.2 loosen it) else hand back to planner with reason + top 3 → wait (networkidle ≤ 3 s) → history in Mind2Web repr format (`input`→`textbox`, `select`→`combobox`). Same-label links with the same `href` = one choice (probabilities summed). Extractor now clears old `data-dompilot` stamps each call and records `href`. | RESEARCH E8 (shortlist recall@50 = 0.990 for step commands), E5 (threshold transfers to test), E4 (errors = duplicates), E9 (4/4 and 5/5 tasks on practice sites; defers on 6 identical buttons). |
| Neighbour text (future experiment) (2026-11-13) | **Postponed** (optional, if GPU budget allows) | E12: on real planner commands DOMPilot follows the planner 91% and is right 95% when the planner is right; duplicates are already deferred to the planner safely, so neighbour text would mainly save planner calls. Bottleneck is now the planner (right element 53% offline). |
| UI (2026-11-13, branch "UI") | **Browser extension (MV3 side panel), demo/testing version first** — `extension/` + `dompilot/server.py`. Extension reads the page (shared `dompilot/collect.js`) and acts with DOM events; local server (127.0.0.1:8765, stdlib) runs planner + DOMPilot and returns one decision per step. Planner checkbox: goal (claude -p) vs one command (DOMPilot only). | Prakash's choice; extractor is already JS and he is strong in JS/DOM; strong demo. Daily-use version (auto-start, confirm-before-act, any site) deliberately later. |
| New direction (2026-11-13, Prakash) | **Plan language** (Phase 8), then **DOMPilot v2** (Phase 9). Prakash: "do it, autopilot, plenty of time". Agent's calls: own line grammar parsed by our code (never `exec`); one interpreter behind a small browser interface (Playwright now, extension later); budgets (30 actions, 12 LLM calls) + irreversible-action permission; GPU = Kaggle free tier unless Prakash says otherwise. | Current loop calls the LLM before every action → not really different from an LLM agent (YouTube playlist: 15 planner calls, 75% of time). The executor advantage (E12/E13) only shows if the LLM thinks rarely. |
| Absence gates (2026-11-13, RESEARCH E16) | Act only if calibrated confidence ≥ τ **and** best raw score (logit) ≥ 0; `if found` = logit ≥ 3 (`runtime.ACT_LOGIT`, `FOUND_LOGIT`) | When the commanded element is absent, v1 acted on another element 37% of the time (val). Logit gate: 37% → 22% false acts, 2/46 live commands blocked. Thresholds depend on phrasing → v1.5 learned "none". |
| v1.5 (run 5) (2026-11-13, RESEARCH E18) | **Not adopted; v1 (run 4) stays the model.** Code paths kept behind `checkpoints/run5/checkpoints/dompilot.json`. | Step commands −2.1 points (p = 0.032), fewer steps acted on (58% vs 65%), learned `none` no better than v1's raw score, multi-value sub-goals not solvable pair-by-pair. |
| Use Laya (2026-11-26, Prakash: "I don't find it promising. Let's use Laya") | **Reverses the 2026-11-11 "baseline only" row.** Candidate = `cklxx/laya-browser` v19s (Laya head on mmBERT-base 322M, Apache-2.0, already fine-tuned as a browser policy; revision 645cf366). Code vendored + reviewed (`dompilot/laya_model.py`, no `trust_remote_code`), weights in `checkpoints/laya-browser/` (local only, not committed). First step = head-to-head with v1 on identical candidates (RESEARCH Phase 10, H27, E26); decision rule written before measuring. Run 6 (H25) finished on Kaggle, not evaluated. | Prakash's call. Agent's caveats: ~5–6× slower than v1 on CPU (smoke test ~3 s on a toy page, ~8 s on 50 candidates); writes no values (v1's value head / the plan language supplies them); trained on Mind2Web train (= our val) → judge on official test only; less of the model is our own work unless we fine-tune it on our data. |
| Laya replaces MiniLM (2026-11-26, Prakash: "use Laya instead of MiniLM") | **Laya is the default decision model** (`runtime.DEFAULT_CKPT = checkpoints/laya-browser`; MiniLM v1 kept for comparisons via `--ckpt`). Next: fine-tune Laya on DOMPilot's data (H28, Kaggle `dompilot-laya-train`); the fine-tune becomes the default if it beats laya-browser on E26's steps. | Prakash's decision. Measured cost of the switch (E26/E27): −13 points on step commands (p = 0.0015), ~1.8 s per live decision vs ~60 ms, weaker absence detection. |
| Read iframes + wake video players (2026-11-26, E31) | The collector reads every visible frame (≥ 150×100), wakes `<video>` players (script-made mouseover/move) before reads and actions; the extension clicks with the real-click event sequence; plan envs re-read pages older than 2 s (`plan_lang.FRESH_S`). | Prakash's "Thai captions" task: the player was a cross-origin iframe whose controls hid while playing, and JW Player ignored `el.click()` — unreachable before, 10/11 verified after. |
| Self-learning site memory (2026-11-27, Prakash: "it should be learning every time") | `dompilot/memory.py`: verified effective programs as templates (0 planner calls on repeats / same-shape variants), page map + similar programs for the planner, verified decisions skip the model, per-site skills, training log for later fine-tunes; secrets never stored literally. Learning only from verified runs (bench check / MCP expect_text) or `done` (candidates). | The user's KPI: one planner call, then fewer with use. Research (APC, AWM, Skyvern, Stagehand) does the same: store verified programs, replay, fall back to the LLM. |
| Exact-label fast path + no-overlap skip (2026-11-27/28) | An exact unique label match acts without Laya; a click matching no label defers without Laya. | 32 of 56 actions on the 16 tasks needed no model (E34). |
| Laya speed switches (2026-11-28, E43) | int8 encoder and short request format stay OFF (env DOMPILOT_INT8 / DOMPILOT_LAYA_SHORT for A/B); fp32 default; loader on the meta device (4.8 s, 1.08 GB). | int8: live gates passed but paired Mind2Web steps lower (n.s.) for only 1.17x; short: 3x but fails the fresh gate - accuracy first (Prakash). |
| Adversarial review before trusting a fix (2026-11-28, E39) | Every change set is reviewed by independent agents (lenses: correctness, safety, memory, robustness) whose findings are attacked by skeptics before it counts as done. | E39: 30 of 31 findings on the lead's own unit-tested changes were real. |
| Executor = Laya v5 fine-tune (2026-12-12, E51/E53) | `checkpoints/laya_ft_v5/laya-dompilot` is the default (runtime.DEFAULT_CKPT, falls back to base laya-browser if missing; rollback `DOMPILOT_CKPT=checkpoints/laya-browser`). v3 (E49) and v4 (E50) were not adopted. | v5: 85 vs base 73/115 on unseen-website steps (p = 0.0018), level with MiniLM (88, p = 0.51); end to end equal (129 vs 129/140, 1.70 vs 1.66 calls) and 16/16 at 1.1 calls. Rule written before the run; Prakash's OK. |
| No demo video (2026-12-12, Prakash) | The Phase 7 "recorded demo" is dropped; the report (with real screenshots and the MCP session figure) and slides carry the presentation. | Prakash: "We don't need a demo video, it's fine." |
| Final report format (2026-12-12, Prakash) | LaTeX -> PDF (Tectonic), same look as the synopsis (A4, 12pt, LU logo), 40-60 pages, standard minor-project structure (certificate, declaration, acknowledgement, abstract, chapters, references, appendix) until the department's guidelines arrive. | Matches the submitted synopsis; clean tables, figures and equations. |
| Git for minor-project (2026-11-27, Prakash; remote 2026-12-11) | Repo inside minor-project, checkpoint commits after verified steps; pushed to https://github.com/MeDeveloperWeb/DOMPilot (branch `master`) on Prakash's ask. | Many agents changing code overnight; rollback. |
| Pop-under clicks (2026-11-28, E45/E48) | A click whose page opened a pop-under but still changed is trusted, except on add / buy / pay / commit / create presses, which go back to the planner before `done`; a commit press with no effect is never clicked again. | E48: asking on every pop-under cost a planner call per run on video sites; a missed or doubled purchase-type press is the real risk. |
| Wait-and-retry window (2026-11-28, E48) | A click that finds nothing within 5 s of the last action on the same page waits 1 s once and decides again (failure path only). | E48: heavy pages (YouTube player menus) took > 2 s per read; the 2 s window never fired. |
| DOMPilot as an MCP server for browser tests (2026-11-27, Prakash: "create MCP … so the agent can run tests") | `dompilot/mcp_server.py` (stdio, no SDK): `dompilot_run_test` (goal → planner writes the program), `dompilot_run_program` (caller writes it; `llm_help=false` = no LLM at all), `dompilot_get_run`, `dompilot_list_runs`. Pass = `expect_text` visible at the end. Every run traced in `runs/<id>/` (log, element lists, actions, screenshots) + `runs/index.jsonl` so failures can be triaged (app bug vs DOMPilot bug). Outside the §8 phase order — Prakash's request. | The real use case is testing his own apps; traces let the agent fix DOMPilot from real failures. |
| Presentation (2026-10-17) tooling | **Native PPTX with real PowerPoint animations.** Build with `@bapunhansdah/pptxgenjs` fork (`animation:{type,trigger,…}` per object + transitions); fallback = official pptxgenjs + script injecting `<p:timing>` / Morph `<p:transition>` XML. Validate with pptx skill `validate.py`. At most 1 MP4 clip (intro). PDF backup. **Plus a second, browser version (Slidev)** with full motion design (v-motion, springs, motion-reel clips) for use when presenting from own laptop. Same content/outline in both. | User wants two versions: PPTX = safe fallback for college PC; browser = no-holds-barred motion. Embedded-MP4-per-slide rejected (not interactive). |
| Hero MP4 clips tool | **motion-reel kit** (from YouTube "motion graphics with Opus 5.5"; extracted at `C:/Users/Acer/Downloads/motion-reel-kit-extracted`, scripts reviewed, safe). Install day 5 with `sh install.sh --project D:/re-light/minor-project`. Use engine only (`seek(t)` + springs + `render.mjs`); skip music/SFX/VO/critique loop. | Same HTML→Playwright→ffmpeg technique, ready-made. Windows: run via Git Bash; librosa on Py3.13 may fail — audio not needed. |

---

## 5. Current state

```
D:\re-light\minor-project\
├── HANDOFF.md          ← this file
├── CLAUDE.md           ← short agent instructions (points here)
├── .venv\              ← Python venv: playwright (+ chromium installed)
├── dompilot\
│   └── extractor.py    ← Phase 1 DOM extractor (DONE 2026-10-10). `python dompilot/extractor.py <url> [--screenshot x.png] [--json x.json] [--limit N]`
├── presentation\       ← first presentation, 2026-10-17 (15 min, faculty panel, dark theme)
│   ├── content.md      ← single source of truth: 15 slides + speaker notes + Q&A prep
│   ├── DOMPilot.pptx   ← PowerPoint version, native animations, built by pptx/build.js (validated, opens in PowerPoint)
│   ├── pptx\           ← build.js (own <p:timing> generator; fork's animation output is broken), export_png.ps1 / export_pdf.ps1 / dump_timeline.ps1 (PowerPoint COM), README.md
│   ├── slidev\         ← browser version — **abandoned 2026-10-16** (user: too basic; PPTX only from now on). Left as-is.
│   │                     (was: browser version, full motion (Slidev 53; `npm run dev`; Vue components Flow/Arch/ModelDiagram/Typed/Roadmap). Needs internet for Google Fonts, else system fonts. `vite.config.ts` has `cssMinify:false` (Slidev katex CSS bug).
│   ├── DOMPilot-browser.pdf ← static export of the Slidev deck
│   ├── assets\         ← extractor demo screenshots + JSON (github login, wikipedia, duckduckgo, ixigo)
│   └── qa\             ← rendered PNG of every PPTX slide (regenerate, don't hand-edit)
└── synopsis\
    ├── synopsis.tex    ← LaTeX source (article class, 12pt, TikZ diagrams)
    ├── synopsis.pdf    ← submitted synopsis (8 pages)
    └── LU_Logo.jpg     ← university logo for title pages
```

- **2026-11-10:** Phase 2 done (`dompilot/data_prep.py` → `data/train.jsonl`, `data/val.jsonl`); Phase 3 code ready (`dompilot/model.py`, `dompilot/train.py`, `dompilot/pack_kaggle.py`, `notebooks/train_kaggle.ipynb`), CPU overfit check passed. **First Kaggle run 2026-11-11: val element 0.572 / op 0.891 / value 0.467 / step success 0.506 after 3 epochs (still improving).** **Run 2 (step commands + goals, 6 epochs): step-command step success 0.931, goal 0.479 → current model `checkpoints/run2/checkpoints/best.pt`.** Live status: `PROGRESS.md`.
- **2026-11-13:** Phases 4–6 done (official test, runtime, planner; RESEARCH E6–E15). **Phase 8 plan language** built and evaluated: `docs/plan-language.md`, `dompilot/plan_lang.py` (31 unit tests), `plan_run.py`, extension Plan mode (`server.py` /plan/start + /plan/next). Final (E24): 32/32 tasks verified at **1.38 LLM calls per task** vs 5.75 for the step loop (4.2×), 2.2× faster; DOMPilot does 96% of actions. Phase 9: v1.5 (sub-goals + done/none) tried and **not adopted** (E18); int8 not adopted (E20). Model in use: **v1 = run 4**. All experiments: `RESEARCH.md` (H1–H24).
- **Phase 1 status:** extractor works on wikipedia.org (32 elements), duckduckgo.com (125), ixigo.com/flights (150), github.com/login (14). Needs `--disable-http2` launch flag + desktop user agent (some sites reject headless HTTP/2). makemytrip.com blocks headless entirely. **Known limitation (open question §11):** inputs built from plain `<div>`s with no semantics (ixigo From/To boxes) are missed.
- Phase 1 was built by the agent under deadline pressure, *not* by the user step by step. The "learn" part of Phase 1 is still owed: walk Prakash through `extractor.py` (the JS `_JS_COLLECT`, `page.evaluate`, dataclass) before Phase 2.
- Rebuild PDF: `cd synopsis && tectonic synopsis.tex` (Tectonic is installed at `~/.local/bin/tectonic`).
- Machine: Windows 11, Python **3.13**, Node 24, Git. `uv` is **not** installed (use `pip` + `venv`, or install `uv`).
- `minor-project/` is **untracked** inside the parent git repo `D:\re-light` — nothing committed yet.

---

## 6. Technical spec (what we are building)

### 6.1 Page representation (DOM Extractor output)

Keep only visible interactive elements: links, buttons, inputs, selects, textareas, elements with click roles. One line per element: **index, role, label** (label = visible text, else placeholder, else `aria-label`, else `name`).

```
[0] link   "Home"
[1] input  "Where from?"
[2] input  "Where to?"
[3] button "Search"
```

The extractor must also keep a mapping `index → real DOM handle/selector` so the Execution Engine can act on it.

### 6.2 Model

For each element `e_i` and instruction `q`:

```
h_i = Encoder("[CLS] q [SEP] e_i")          # one pair per element, i = 0..N
```

Three heads (the part we design and train):

| Head | Input | Output | Loss |
|---|---|---|---|
| **Element head** | `h_0..h_N` | score per element → softmax `p(i)`; `t = argmax p(i)` | cross-entropy over elements |
| **Operation head** | mean of element tokens in pair `t` (see §4) | one of `CLICK, TYPE, SELECT` (SCROLL/DONE handled outside the model) | cross-entropy |
| **Value head** | token embeddings of `q` | start + end token of the span to type | cross-entropy (start) + (end) |

Total loss: `L = L_elem + λ1·L_op + λ2·L_span` (start with λ1 = λ2 = 1).
Confidence: `p(t) · p(op)`.

Training detail: train the op/value heads on the **gold** target element (teacher forcing); at inference use the predicted one.

### 6.3 Runtime loop

```
loop:
    elements = extract(page)
    action   = model(instruction, elements)
    if action.op == DONE or action.confidence < threshold: report to planner
    execute(action)      # Playwright: scroll into view, then click/fill/select
    wait for page to settle
```

### 6.4 Evaluation (same metrics as Mind2Web)

| Metric | Meaning |
|---|---|
| Element Accuracy | correct element chosen |
| Operation F1 | correct op + typed value |
| Step Success Rate | element **and** op correct |
| Task Success Rate | whole task correct |
| Latency | ms per step on laptop CPU vs a screenshot-based baseline |

---

## 7. Dataset notes — Mind2Web

> ⚠️ Written from memory. **Verify against the dataset card** before coding: https://huggingface.co/datasets/osunlp/Mind2Web

- **Verified 2026-11-09 on HF:** not gated. Train = **1,009 tasks** in `data/train/train_0..10.json` (~6 GB total, ~600 MB each). `scores_all_data.pkl` (245 MB) = MindAct candidate-ranking scores (usable for top-K candidate cut). Test (`test.zip`) is protected against leakage — instructions in https://github.com/OSU-NLP-Group/Mind2Web. Test splits: Cross-Task 252, plus Cross-Website and Cross-Domain. `pos_candidates` can be **empty** (target removed by cleaning) — skip those steps.
- ~2,350 tasks, 137 websites, 31 domains (whole dataset incl. test).
- Splits: `train`, and three test splits — cross-task, cross-website, cross-domain.
- Each task has a list of **actions**; each action has (approximately) `cleaned_html`, `operation` (`op`, `value`), `pos_candidates` (correct element(s)), `neg_candidates` (other elements).
- Ops in data: CLICK, TYPE, SELECT (HOVER/ENTER may appear in original_op — map them).
- Pages are large: **sample** negatives (e.g. 1 positive + 30–60 negatives per step) when training to fit Colab memory.
- Converting each step into our format is **Phase 2**: `(instruction, [element lines], target_index, op, value_span)`.

The step instruction: Mind2Web gives a task-level goal plus action history, not per-step instructions. Simplest start: **instruction = task goal + previous actions as text**. (Later: have an LLM write per-step instructions.) Decide this explicitly in Phase 2 and note it here.

---

## 8. Build roadmap

Each phase has a **learn** part and a **build** part. Don't skip the learn part.

| # | Phase | Learn | Build | Done when |
|---|---|---|---|---|
| 0 | **Setup + basics** | venv/pip, Python functions, lists/dicts, classes; what a tensor is | Project folder, venv, `requirements.txt` | `python -c "import torch, transformers, playwright"` works |
| 1 | **DOM Extractor** | HTML/DOM basics, CSS selectors, Playwright basics | `extract(page) → list[Element]` + pretty printer | Running it on 3 real sites prints clean numbered lists |
| 2 | **Dataset prep** | HuggingFace `datasets`, JSON, train/test splits | Mind2Web → our format; small sample saved to disk | Can print 5 random training examples that look right |
| 3 | **Model + training** | Embeddings, encoders, softmax, cross-entropy, training loop, overfitting | Encoder + 3 heads in PyTorch; Colab notebook | Model overfits 50 examples (sanity), then trains on full train split |
| 4 | **Evaluation** | Metrics, why test splits differ | Eval script for the 5 metrics | Numbers reported on all 3 test splits |
| 5 | **Runtime loop** | Async vs sync Playwright, waiting for pages | Extract → model → execute loop | Completes a 3–5 step task on a real site |
| 6 | **Planner link** | Calling an LLM API, prompts | Planner breaks goal into steps, feeds DOMPilot | End-to-end demo from one user sentence |
| 7 | **Report + demo** | — | Latency comparison vs screenshot agent; final report | Report + recorded demo |
| 8 | **Plan language** (added 2026-11-13, Prakash's idea: `docs/ideas/2026-11-13-plan-language.md`) | Interpreters, grammars, exceptions | `docs/plan-language.md` + `dompilot/plan_lang.py` (parser + runtime, never `exec`) + LLM writes/patches programs; Playwright first, then server/extension | Same task success as the step-by-step loop with ≥ 5× fewer LLM calls (RESEARCH H16), on a task set with loops |
| 9 | **DOMPilot v2** (goal-level model) | Long-context encoders, distillation, quantization | Whole-page model, "done" output, sub-goal data, distillation from verified LLM runs, int8 (idea doc §6) | Official goal-level step success clearly above v1 (25.4 / 24.9 / 23.4) at CPU speed |

Original synopsis plan was ~12 weeks (Phase 0 ≈ wk 1–2, 1–2 ≈ wk 3–4, 3 ≈ wk 5–7, 5–6 ≈ wk 8–9, eval ≈ wk 10–11, report ≈ wk 12). Timeline was removed from the submitted synopsis; adjust freely.

---

## 9. First session — exact plan

1. Explain the whole pipeline in 5 minutes using the flight example (Section 6).
2. Create `dompilot/` with a venv; install `playwright`, run `playwright install chromium`.
3. Teach: what the DOM is (open DevTools on a real page together).
4. Write the **smallest** extractor: open a page, list every `button` and `a` with its text. User runs it.
5. Grow it: add inputs/selects, visibility filter, label fallback (placeholder → aria-label → name), numbering.
6. Stop. Recap what was learned. Note open questions at the bottom of this file.

Suggested layout (create as phases arrive, not all at once):

```
minor-project/
├── dompilot/
│   ├── extractor.py     # Phase 1
│   ├── data_prep.py     # Phase 2
│   ├── model.py         # Phase 3
│   ├── evaluate.py      # Phase 4
│   ├── runtime.py       # Phase 5
│   └── planner.py       # Phase 6
├── notebooks/
│   └── train_colab.ipynb
├── tests/
└── requirements.txt
```

---

## 10. Learning resources (in order)

1. **Python refresh** — official tutorial, chapters 3–9: https://docs.python.org/3/tutorial/
2. **Playwright for Python** — getting started: https://playwright.dev/python/docs/intro
3. **HuggingFace course** — chapters 1–3 (transformers, tokenizers, fine-tuning): https://huggingface.co/learn/llm-course
4. **PyTorch basics** — "Learn the Basics": https://pytorch.org/tutorials/beginner/basics/intro.html
5. **Mind2Web paper** — read Sections 1, 3, 4 (task, data, MindAct): https://arxiv.org/abs/2306.06070
6. **3Blue1Brown neural networks** (intuition for softmax, gradient descent): https://www.youtube.com/playlist?list=PLZHQObOWTQDNU6R1_67000Dx_ZCJB-3pi

---

## 11. Risks and open questions

| Risk / question | Mitigation |
|---|---|
| Mind2Web has task goals, not per-step instructions | Start with goal + action history as input (Section 7); decide in Phase 2. |
| Pages with hundreds of elements → slow / memory | Cap candidates (e.g. top-K by simple text overlap) before the model. |
| Colab free tier time limits | Small encoder (MiniLM), save checkpoints often, subset of data first. |
| Elements inside iframes / shadow DOM | **iframes: read since 2026-11-26 (E31)** — video players are often another site's iframe; every frame ≥ 150×100 is read, players are woken by script-made mouse moves, clicks send real-click events. Shadow DOM and hover-only menus: still a limitation. |
| Custom-widget inputs made of plain `<div>`s (no role/tabindex/input) — e.g. ixigo From/To | Missed by extractor v1. Options later: treat clickable divs with short text as `button`; or use accessibility tree (`page.accessibility.snapshot`). Decide in Phase 5. |
| Some sites block headless Chromium (HTTP/2 reset, bot walls) | `--disable-http2` + desktop UA helps; demo on sites that work (github, wikipedia, ixigo). |
| Real sites change / have CAPTCHAs | Demo on stable sites; never try to bypass CAPTCHAs. |
| Does the department have a report template / page limit / required front pages? (2026-12-12) | Prakash will ask; the report starts with the standard structure and is adjusted when the guidelines arrive. |
| Generalization to unseen websites is hard (cross-domain split) | Expected; report honestly per split. |
| Comparison baseline for latency | Pick one screenshot-based agent (e.g. an LLM vision model via API) and time the same steps. |

| Our val shares websites with train (split by task) | Fine for cross-task-like dev numbers; calibration threshold should be fitted on held-out *websites* (literature: temperature scaling barely transfers out of domain). |
| Icon-only controls (no text anywhere, e.g. saucedemo cart icon, Mind2Web bare `<svg>`s ≈ 4% of test steps) | Invisible to a text-only model. Options later: class/id word hints, or accept as limitation (screenshot models handle them). |
| Real planner phrasing vs our synthetic templates | Step-command accuracy, shortlist recall and defer rate must be re-measured with a real LLM planner in Phase 6. |
| Official test may be used only once | Build + debug the eval pipeline on val; run the 3 test splits once on the frozen final model. |

Add new open questions here as they come up.

---

## 12. Environment gotchas (Windows)

- Shell is Git Bash / PowerShell. In this setup, **backslashes in shell heredocs/sed got mangled** — edit files with an editor/the Edit tool, not `sed` on LaTeX.
- Python 3.13 — check each library supports it; if something fails to install, fall back to Python 3.11/3.12 in a venv.
- Playwright needs `playwright install chromium` after `pip install playwright`.
- Chrome extension cannot open `file://` PDFs; serve with `python -m http.server` if previewing in a browser.

---

## 13. References

- Jev (TypeSafe AI): https://typesafe.ai/blog/introducing-system-one-models-and-jev
- browser-use/jev-ultrafast (Python agent driving a browser with Jev — good reference for DOM indexing in `snapshot.js` and loop in `agent.py`): https://github.com/browser-use/jev-ultrafast
- jkudish/jev-browser (MCP server, Node): https://github.com/jkudish/jev-browser
- Laya (ConvAI Innovations, open-weight System-1 encoder, Apache-2.0; closest open analogue to Jev. Whole-state encoding + multiple-choice "typed questions"; does NOT produce TYPE text, delegates to external provider. Possible second baseline in Phase 4): base https://huggingface.co/convaiinnovations/laya · browser fine-tune https://huggingface.co/cklxx/laya-browser · Mind2Web fine-tune https://huggingface.co/ShaunSpark/laya-mind2web-browser-agent · local agent https://github.com/ChenneyZhuang/laya-browser-agent
- Mind2Web: https://osu-nlp-group.github.io/Mind2Web/ · dataset: https://huggingface.co/datasets/osunlp/Mind2Web
- Full reference list: `synopsis/synopsis.tex` (bibliography at end).
