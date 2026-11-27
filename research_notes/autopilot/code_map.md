DOMPilot implementer's map. All paths are under D:\re-light\minor-project\dompilot\ unless marked otherwise.

1. ONE RUN: DATA FLOW (plan_run.run_task, plan_run.py:223-252)
- Setup:
  - Uses `rt` or builds Runtime(DEFAULT_CKPT), which loads Laya.
  - Sets rt.history=[] (231).
  - Launches Chromium, goes to normalize_url(url) and waits 1 s (233-238).
  - Builds ClaudePlanner(model, near, next_result, if_text) (239). Default if_text=False, which strips the `if text` lines from SYSTEM (68). Only mcp dompilot_run_test sets if_text=True.
  - Builds Interpreter(rt, PlaywrightEnv(page, rt, tracer), planner, goal, ...) (240).
- Interpreter.run (plan_lang.py:300-321):
  - With no program text: env.observe() -> page_text() (241-252: url, title, first 1200 chars of visible text, up to 200 `[i] role "label"` lines) -> _llm("write").
  - Otherwise it calls parse(text) directly.
- parse (154) -> _parse_block (166): regex PATTERNS (94-115) and indented blocks -> list[Stmt] (80-90: kind, args, body, orelse, src, ctx, seen).
- _block (324) runs each Stmt through _stmt (336-394). A StepFailed becomes _patch (331). Lines returned by report or patch run next (332-333).
- Action statements -> primitives -> _decide(command) (397-406):
  - env.observe().
  - If rt.laya is set, copies env.url, title and text() into rt.page_url / page_title / page_text.
  - rt.decide(None, command, els).
- Command strings sent to Laya:
  - search: `type Q into the search box` (380)
  - click/open: `click X` (385)
  - type: `type T into F` (387)
  - select: `select O from F` (389)
  - next: `click X` / `open X` (420)
  - near: `click X`, then `click ANCHOR` (498, 506)
  - if found: `click X` (530)
  - `open next result` (452-489) and `if text` (347-356) use no model.
- Runtime.decide (runtime.py:115-184): if there are more than 30 elements and has_overlap(), shortlist to 30 (124-127), then _decide_laya (186-247):
  - op_of(command) hint (68).
  - laya_adapter.decide (laya_adapter.py:74-122), which uses make_page (40), filled_from(history) (27), history_of (59) and model._predict_chunked.
  - Gates set the status: mismatch (no shared word on a CLICK, 222-226), TYPE/SELECT with no value, identical copies, tau/act_logit (laya_gates.json overrides, 98-101).
  - Returns {status act|defer|done, element, op, value, confidence, ranking[(el,p)], p_op=1.0, top_logit, mismatch, reason, model_ms}.
- Consumers of that result:
  - _act (408): status/element/confidence/reason.
  - _next (418) and _near (491): ranking, p_op, top_logit, mismatch.
  - _found (524): top_logit, element.label.
- _do_action (566-596): budgets, RISKY, COMMIT/CREATE de-dupe -> env.act({element, op, value, command}, press_enter) (587) -> log line `"{command} -> OP role "label" ({how})"` (595).
- PlaywrightEnv.act (plan_run.py:177) -> Runtime.act (runtime.py:261-293): locate() in the element's frame, scroll, then click / fill (+Enter, wait_for_url) / select_option, networkidle 3 s + 300 ms, then rt.history.append(...) (292).
- Ending: Done, AskUser or Stop ends the run. save_skills (319) runs. Returns {status, message, stats, log, url}. run_task then sets result["verified"]=verify(page) (243-248).

2. LLM CALL SITES
All four go through Interpreter._llm (plan_lang.py:272-297):
- Budgets: max_llm (12), and MAX_CALLS_WITHOUT_ACTION=4 (216).
- One retry if the reply does not parse; the parse error is appended to the `error` kwarg.
- planner.off (mcp OffPlanner, mcp_server.py:194) raises Stop instead of calling.
- Every call is ClaudePlanner._ask (plan_run.py:73-81): a `claude -p --model haiku` subprocess with SYSTEM (29-54, LANGUAGE plus rules) and JSON schema {program}, timeout 180 s.

| Call | Code | Called from | Context it gets |
|---|---|---|---|
| write | plan_run.py:87 | run 306 | goal + page_text (+ parse-error note). No memory and no site history; `log` is passed but unused. |
| report | :91 | _stmt 370-374 | goal, whole program, message, last 15 log lines (_done, 84), current page |
| patch | :97 | _patch 637-652 | goal, program with `->` on the failing line, the line, why, last 15 log lines, page. `pick` gets ctx=failing stmt and seen=els (644-647). A single plain replacement overwrites stmts[i] in place (650-651), so it lands in self.program. |
| expand | :106 | _do 608-613 | overall goal, sub-goal, page. Result is rejected if it contains do/pick/report. |

Legacy step mode, not the plan language: server.decide_step (server.py:71-115) calls planner.ask_planner (planner.py:62) on every step, MAX_TRIES 3.

3. EXISTING PER-SITE SKILLS (data/skills.json)
- Format: SKILLS_FILE (plan_lang.py:30) holds {"<netloc>|<subgoal lower>": "<program text>"}.
- Load: load_skills (662), once in Interpreter.__init__ (262). Tests inject skills={}.
- Reuse: _do (599-618) builds the key from urlparse(env.url).netloc (602). A hit parses the stored text (603-606).
- Write: a miss calls expand, and skills[key] is set immediately (613), before the body runs. The whole dict is rewritten at the end of every run (319), whatever the status.
- Weaknesses:
  - (a) Only `do` sub-goals are remembered. The main program, patches, picks and element choices are all lost.
  - (b) The key is an exact string: paraphrases, item names ("playlist Breakfast" vs "Lunch") and www vs no-www all miss.
  - (c) An expansion is stored before it is verified, even when it or the run fails. There is no success count, timestamp or eviction, so a bad expansion is reused forever.
  - (d) Patches made inside an expansion body are never written back; the string was captured before execution.
  - (e) No locking. server.py runs ThreadingHTTPServer plus PlanSession threads; each loads at init and rewrites at the end, so the last writer wins.
  - (f) Tests overwrite the real file. make() passes skills={} and run() always calls save_skills, so pytest replaces data/skills.json. It is currently `{}` (2 bytes). The store path must be injectable and tests should use tmp_path.
  - (g) _do_by_dompilot (620) is dead in the Laya era (runtime.py:102 sets virtual=False).

4. WHERE A PER-SITE MEMORY LAYER HOOKS IN
- Retrieve, before write: Interpreter.run, plan_lang.py:304-306.
  - Look up (site netloc normalised without www, normalised goal).
  - A verified program -> run it with 0 LLM calls.
  - A similar goal -> pass it as examples, e.g. a `memory=` kwarg to ClaudePlanner.write. FakePlanner takes **kw, so extra kwargs are safe.
  - The start site is env.url at that point.
- Store, after a verified run: run_task, plan_run.py:243-248.
  - Only there are `verified` and `it` both available; Interpreter.run does not know the verdict.
  - mcp goes through run_task, with verify = expect_text (mcp_server.py:317-323), so it is covered.
  - The extension needs its own hook in PlanSession._run (server.py:181-184). It only has status=="done" and no independent check.
  - Store to_text(it.program); single-line patches are already applied in place.
  - Report lines, multi-line patches and `pick` lines are not in it.
  - Convert each pick into a labelled statement using the element actually acted on (its label is in it.log / _do_action), so the program can be replayed.
  - Also store the skills body after its patches.
- Cached element decisions: Interpreter._decide, plan_lang.py:397, before rt.decide.
  - Key: (netloc, URL path template, command); value: element signature (role, label, href pattern, path, frame).
  - On a unique match in the current els, return a synthetic result with all the keys in section 1. This skips the ~1.6 s Laya call.
  - _near groups identical copies from `ranking` (501). The synthetic ranking must contain every same-label copy, or _near and _next pick wrongly. Simplest: only short-cut _act and _found, or return the full copy group.
  - Record entries in _do_action (566): it has command, el and `how`.
  - The strongest learning signal is a patch `pick`: the failing statement (st.ctx.src) maps to the picked element.
  - Only commit entries after the run verifies.
  - Cheap non-memory speedup at the same spot: if the quoted text equals exactly one element's label with the right role, act without Laya. This would also replace the anchor decide in _near (506), which costs a second Laya pass.

5. DECISION LOGGING FOR TRAINING
- Hook: in _decide (397) capture command, els, url, title, page_text and a copy of rt.history. In _do_action (566) attach the executed element and `how` (DOMPilot / "LLM picked" / near / result list). At the end of run_task, flush with the run's verified flag.
- Format: write rows in the existing laya_train.jsonl shape that train_laya.py reads: {task_id, step, kind, goal (= the command), history, items [[role,label]], target (index into items), op, url, title, text}. el.index equals list position in extract, ExtensionEnv and FakeEnv.
- Gold labels:
  - LLM picks after a defer; these correct Laya.
  - Patch replacements that then succeeded: the original phrasing maps to the acted element.
  - Weaker: DOMPilot acts in verified runs.
- Existing trace: mcp RunTrace (mcp_server.py:129-189) already logs reads (147) and steps (150) to runs/<id>/trace.json. It does not link decisions to reads, and has no page text or history.

6. INTERFACES A CHANGE MUST KEEP WORKING
- env, required: url, title (property on PlaywrightEnv, plain attribute on ExtensionEnv), observe() -> list[Element], act(result, press_enter), back().
- env, optional (callers check with hasattr): text() for if text, the excerpt and Laya text; nearest(anchor, candidates) at 511; wait(ms) at 477.
- Element (extractor.py:26-34): index, role, label, selector, href, path, frame.
- PlaywrightEnv (plan_run.py:148-220): FRESH_S=2.0 cache (167), tracer hooks. tests/test_near_text.py builds PlaywrightEnv(page, rt=None), so keep the signature (page, rt, tracer=None).
- ExtensionEnv (server.py:123-168): HTTP queue round trips; act appends RT.history itself; no nearest or wait; elements carry no frame; a user stop raises PlanStop.
- FakeEnv (tests/test_plan_lang.py:20-48) and TextEnv (395-401).
- rt: decide(None, cmd, els), calibrated(), tau, act_logit, found_logit, and optional laya, virtual, history, page_*. FakeRT (51-74) has no laya, history or virtual, so any memory code must cope with that.
- Planner: write/patch/report/expand(**kw) -> text; optional `off`. FakePlanner (77-89) pops replies per kind, so a test where memory supplies the program must expect 0 write calls.
- mcp_server.py:51 imports plan_lang at startup, also in FAKE tests. plan_lang and any memory module must not import torch at module level.
- Global state: server.py RT is shared by all sessions.

7. TESTS
Run with D:\re-light\minor-project\.venv\Scripts\python.exe -m pytest <file> -q, from the project root.
- tests\test_plan_lang.py: 31 functions / 38 cases, fakes only, no browser or model. This is the main suite for interpreter and memory changes. It currently overwrites data/skills.json.
- tests\test_laya_adapter.py: 6. Imports runtime, so torch and transformers get imported, but no model is loaded.
- tests\test_mcp_server.py: 5. Runs the real stdio server with DOMPILOT_MCP_FAKE=1, no model or browser.
- tests\test_frames.py (4), tests\test_near_text.py (4), tests\test_panel_click.py (4): real headless Chromium on offline fixtures. Run them one at a time to stay at 2 browsers or fewer.
- `-m pytest tests -q` collects all six; probe_* and e31_* files are not collected. There is no conftest.
- Off-limits now (they load Laya or go live): compare_modes.py (results in checkpoints/run4/compare_modes.json; the 16 tasks are E15 plus LOOP_TASKS 39-59; plan mode run_one 76-81), plan_run.py, runtime.py, tests\mcp_e2e.py, tests\sim_extension_plan.py.