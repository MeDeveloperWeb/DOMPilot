# audit: failure taxonomy

Read-only audit of RESEARCH.md E17-E32, PROGRESS.md, checkpoints/laya-browser/*.log|json, checkpoints/run4/compare_modes*.json, e19/e19b/e21/e21b/e23 step logs, e31_task16_ab.json, runs/*/trace.json (17 MCP runs) and runs_e2e_stderr.log, checked against plan_lang.py, plan_run.py, runtime.py, collect.js and mcp_server.py.

LAYA ERA, 16-task harness (7 runs x 16 tasks = 112 runs): 170 LLM calls, 58 above one per task, 6 failures.
Where the 58 extra calls went:
- Gates/tau/truncation: 33 (E28 r1-r3: task 2 = 14, task 12 = 13, task 13 = 4, task 1 = 2).
- Duplicate "love" links (task 6): 7.
- Cart icon labelled "1" (task 8): 6.
- YouTube results not re-rendered after go back (task 16): 4.
- Re-submit loop (task 9, E28 r2): 4.
- Planner reports (E28 r1 tasks 4 and 10): 2.
- Unattributed: 2 (E30 r4 task 5, no step log).

The 6 failures:
- 2 stuck (score gate on identical "Add to cart" buttons, task 12 in r1 and r2).
- 1 stuck (YouTube after the second go back, task 16 r7).
- 3 false "done": password typed into Username (task 8 r1); random "Add to cart" clicked for "open Cart" (task 8 r5); over-planning, a result opened when the goal said only search (task 10 r4).

Current system (E30 r4 to E31 r7, 64 runs): 12 extra calls and 3 failures. Extra calls: YouTube 4, love duplicates 3, cart label 3, unattributed 2.

MCP planner path (3 runs of a 3-step shop flow): 14 calls (11 extra) and 207 s, against 0 calls and 25-34 s for caller-written programs. The 11 extra calls:
- 4 blind-guessed lines (search box, result list, product name as a link).
- 2 from "Cart" vs "Cart (1)".
- 2 from a guessed `if text "Order placed"`. `mcp_server.py:314` re-enables `if_text=True`, which E23 refuted.
- 1 patch that answered with report.
- 1 expansion.
- 1 plain-text `near` anchor (since fixed).

Time: in the Laya runs LLM time is only 830 of 2442 s (34%; 25-31% after E30). Non-LLM time is 4.8 s per task plus 2.41 s per action. By wall time the executor is now the largest cost; by calls it is the base call that every repeat run still pays.

Learning layer (the main gap to the goal):
- `data/skills.json` is `{}` today.
- `tests/test_plan_lang.py` makes 34 `.run()` calls with `skills={}`. `Interpreter.run` always calls `save_skills()` on the real `SKILLS_FILE`, so every pytest run wipes what was learned.
- Expansions are cached before they run, so failed ones get reused: of 7 logged reuses, 3 were deferred straight away, 3 replayed wrong bodies in runs that failed, and 1 worked.
- Patches are never saved, so the same patch recurs run after run (task 6 in 6 of 7 runs, task 8 in 5 of 7).
- Another agent has just started `dompilot/memory.py` and `tests/test_memory.py` (E33). It should take over the effective-program, page and decision memory; `plan_lang`'s skills still need the persistence fixes.

Small notebook discrepancy: RESEARCH E30 credits the over-planning failure ("search for X" turned into opening a result) to run 5, but the data puts it in run 4 (`compare_modes_laya4.json` 10:plan). Excluded: the example.com DNS error (environment, not DOMPilot).

Highest-value open fixes:
1. Persist verified effective programs and decisions per site (E33), and stop the tests from overwriting `skills.json`.
2. Exact-label fast path, plus DOM-text `near` anchors without a second Laya call, to cut executor time.
3. Recovery after go back without calling the LLM (wait, reload or go to the saved URL), plus a futility check.
4. Treat equivalent duplicate links as one choice, and label icon controls from class, data-test or href.
5. Turn `if_text` off in MCP and add an automatic post-submit check.
6. A lenient parser.
7. No `report` in patch replies.
8. A word check for TYPE/SELECT.

## No cross-run learning. Every run starts from zero: the planner write call is paid on every repeat visit; site-specific patches are never saved (`_patch` replaces `stmts[i]` in memory only); `do` expansions are cached BEFORE they run (plan_lang.py:613 sets `self.skills[key]` before `_block(body)`), are keyed on the exact sub-goal text (netloc|subgoal), and record no failures; the real `data/skills.json` is overwritten by the unit tests and by concurrent interpreters (last writer wins). [interpreter] x112
- cost: 112 planner write calls (66% of all 170 Laya-era calls, ~500 s of LLM at a 4.1-5.1 s median first call), plus at least 11 recurring same-site patch calls. Repeat visits cannot go below 1 call; 6 of 7 skill reuses did harm or did not help.
- evidence: Files: `data/skills.json` = `{}` (2 bytes, mtime 2026-11-27 23:10); `tests/test_plan_lang.py:94` `make()` passes `skills={}`, and the file has 34 `.run(` calls; `plan_lang.py:319` `save_skills(self.skills)` always writes `SKILLS_FILE`, which is never redirected.

The 7 logged skill reuses:
- `[skill] reusing "add the Sauce Labs Backpack to the cart"` -> `! click "Add to cart": DOMPilot is unsure (6 elements are named "Add to cart" and the command doesn't say which one, confidence 0.53)` (e19 8:plain:1 and 8:plain:2).
- `reusing "open the page for the tag love"` -> `! open "love": ... 2 elements are named "love" lead to different places` (e19b 6:plain:0).
- e21 16:on:2: `reusing "scroll down until the cat video results are loaded and listed"` x2 -> body `search "cat videos"`; the run failed.
- e31_task16_ab run 4: `reusing "open a cat video from the search results that has not been opened yet"` -> `! open next result: no result list found`; the run failed.
- Only e19b 8:plain:2 worked.

Recurring patches: task 6 +1 call in 6 of 7 consecutive Laya runs; task 8 +1 in 5 of 7. All 112 Laya 16-task runs paid the write call (112 of 170 calls).
- fix: 1. Use the E33 `memory.py` that is being written: store the EFFECTIVE program of each verified run (patches applied) per host as a slot template, replay it with 0 planner calls, and record each command's element decision (label + copy index) from verified runs.
2. In `plan_lang._do`: cache an expansion only after the sub-goal ran with no patch; write a patched body back; count wins and fails and evict losers; match sub-goals by a normalized/slot key, not raw text.
3. Make `SKILLS_FILE` follow an environment variable (like `DOMPILOT_MEMORY_DIR`) and point tests at `tmp_path`.
4. Save by read-modify-write under a file lock, so `server.py` and `mcp_server.py` do not clobber each other.

## Executor wall time dominates now. About 1.6 s of Laya per decision even on 3-element pages; `near` runs a second Laya decision for the anchor; every action waits up to 3 s for `networkidle` plus 300 ms; about 4.8 s fixed cost per task. [executor] x393
- cost: 1612 s non-LLM out of 2442 s wall (66%) over 112 runs and 393 actions; Laya model time is about 629 s (393 x 1.6 s) plus second decisions for `near` and `if found`.
- evidence: - Laya runs: wall 2442 s, LLM 830 s (34%), non-LLM 1612 s; LLM share only 25-31% in E30 r4 to E31 r7.
- Regression over 54 one-call verified runs: non-LLM = 4.8 s + 2.41 s per action.
- `laya_gates.jsonl` model time: median 1614 ms, p90 4689 ms, max 10953 ms.
- MCP program runs on a 3-element login page: actions 2.0-2.8 s apart (run 20261127-013020-fa0d steps at 665.2, 667.3, 670.0) although every command was an exact label (`TYPE input "Username" = demo [DOMPilot 0.99]`).
- `near` actions took 6.5-8.9 s (runs 015805-cf94, 021955-c89b: `CLICK button "Add to cart" [DOMPilot near text "Blue Mug" 0.79]`).
- `runtime.act`: `page.wait_for_load_state("networkidle", timeout=3000)` then `wait_for_timeout(300)` after every action.
- fix: - Exact-label fast path in `runtime.decide`: if exactly one element's normalized label (lowercase, punctuation and '(N)' counts stripped) equals the quoted target and its role fits the op, act without Laya (~0 ms). This covers every action in the MCP program runs.
- In `_near`, call `env.nearest` (DOM text) for the anchor before Laya.
- Let memory decisions from verified runs skip the model.
- Replace the fixed networkidle wait with 'URL changed, or the DOM has had no mutations for 300 ms, max 3 s'.
- Keep one warm Laya process (MCP/server preload).

## After `go back`, a late or missing re-render on single-page apps (YouTube) leaves no result list. `open next result` retries only 2 x 1.5 s, then hands to the LLM. The patch and expansion re-issue the same failing primitive, the failed expansion is cached and reused, and the stuck guard allows 4 futile calls before stopping. [site] x6
- cost: Laya: 12 extra calls and 3 failed tasks (152.6 s). MiniLM E21: at least 9 extra calls and 2 failures before the search-wait fix; E17: 5 extra.
- evidence: `e31_task16_ab.json` runs 3 and 4 (both arms), after two good clicks: `! open next result: no result list found on this page (no group of >= 3 title-like links)` -> `[LLM patch] do "open a video from the search results that is different from the two already opened"` -> `[LLM expand] open next result` -> the same error -> ... -> `stuck: the planner was asked 4 times in a row without any action being possible` (5 calls, 51.9 s and 49.9 s). `visited` stops at `results?search_query=cat+videos`.

Other evidence:
- `compare_modes_laya7_e31.json` 16:plan: 5 calls, 50.8 s, stuck.
- Pre-fix E21 (results read before rendering): 16:on:0/1/2 at 4 calls each, 2 failed, `[LLM patch] report "The search results list is not visible yet (only search suggestions are shown)..."`; 16:off:0 used 11 calls in 104.8 s.
- E17 task 16: 6 calls.
- fix: - `PlaywrightEnv.back`: remember the URL and list size at each `open next result`. After `go_back`, poll up to about 5 s until a group of at least that size is back; otherwise `page.reload()` or `goto(saved URL)`, then scroll one viewport and read again.
- Futility check in `Interpreter._patch` and `_do`: if the reply reduces to the statement that just failed on the same URL, run that recovery once without the LLM, then stop with the reason.
- Never cache an expansion that ended in a failure; stop on the second identical error (same line, URL and message) instead of after 4 calls.

## Laya gates and inputs mis-set when Laya was switched in. E27's raw-score gate (>= 6) blocked identical buttons (score ~0.8); tau 0.3 deferred correct picks (Laya's temperature 4.55 flattens big lists); with 50 options the command was truncated to ~18 tokens. Fixed in E28 r3 and E29. [executor] x11
- cost: 33 extra calls (about 170 s of LLM) and 2 failed tasks (180.8 s wall).
- evidence: - E28 run 2: '6 identical "Add to cart" -> Laya's raw score ~0.8 for all -> E27's score gate (>= 6) blocked every right click (5 patches, stuck)'.
- `compare_modes_laya.json` and `laya2.json` 12:plan: 7 and 8 calls, 84.4 s and 96.4 s, note `stuck: the planner was asked 4 times in a row without any action being possible`.
- `laya_gates.json` tau_note: '0.3 deferred a right pick at 0.16 ("Death Note" on a results page ...)'.
- RESEARCH E29: 'with >= ~45 options the labels fill it and the instructions - the command itself - are cut to ~18 tokens'.
- E28 r1-r3: task 2 needed 5/6/6 calls, task 13 2/3/2, task 1 2/1/2; all became 1 call after E29 (tau 0.15, at most 30 options).
- Prakash's Brave run (E29): 1 patch from a 0.16 < 0.3 defer.
- Attribution for tasks 1, 2 and 13 is inferred: E28 runs kept no step logs.
- fix: Done: score gates off for Laya, tau 0.15, `LAYA_SHORTLIST_K` 30. Remaining:
- Fit Laya's temperature per op on the live present/absent probes.
- Keep step logs in every harness run (`compare_modes` now does).
- Treat identical-copy groups as one mass in all paths.

## Video players unreachable (fixed in E31): the player was in a cross-origin iframe the collector never read; JW Player hides its controls until the mouse moves; the extension's bare `el.click()` was ignored by the caption menu; decisions were made on stale snapshots. [page-reading] x4
- cost: 25 LLM calls and 4 failed tasks (about 336 s).
- evidence: - `e31_captions.json` run 1: `"status": "stopped", "llm_calls": 12, "seconds": 148.6`; run 2: `"status": "ask", "captions": "English", "llm_calls": 4`.
- `e31_captions_s2.json` run 1: `"status": "stopped", "llm_calls": 4, "actions": 0`.
- Prakash's Brave run: 5 calls, 58.6 s, ended in `ask` ('Thai captions are not listed').
- RESEARCH E31: 1 element visible while idle, 10 after the mouse moves; 'Play' had become 'Pause' (5 s click timeout + a patch).
- fix: Done in E31: read every frame >= 150x100, wake video players with mouse events, a positioned pointer-event click sequence, `FRESH_S` re-read, `pick` by identity. Remaining: the extension env has no `nearest` yet.

## Same-label elements the program does not disambiguate, so the duplicate guard defers and a patch follows. Three kinds:
(a) Equivalent links with different addresses (quotes.toscrape tag 'love').
(b) Role duplicates ('Login' nav link vs 'Login' submit).
(c) Identical list buttons ('Add to cart' x6) named without near/next, including `do` bodies cached as a bare `click "Add to cart"`. [executor] x45
- cost: About 55 extra LLM calls (38 logged defers + 7 Laya task-6 extras + 10 MiniLM task-6 extras), each about 5 s of LLM plus a re-read; 0 failures (the guard is safe).
- evidence: (a) The live page has `<a class="tag" href="/tag/love/page/1/">love</a>` and `<a class="tag" style="font-size: 28px" href="/tag/love/">love</a>` (same page) -> `! open "love": DOMPilot is unsure (2 elements are named "love" lead to different places, confidence 0.68)`, 11 times in the logs.
(b) `<a href="/login">Login</a>` and `<input type="submit" value="Login">` -> `! click "Login": DOMPilot is unsure (not sure enough, confidence 0.72)`, 12 times (MiniLM).
(c) `6 elements are named "Add to cart" and the command doesn't say which one, confidence 0.53`, 15 times; MCP 6310: `! open "Cart": DOMPilot is unsure (2 elements are named "Add to cart" ..., confidence 0.23)`.

Task 6 (login + tag love): +1 call in 6 of 7 Laya runs (+2 in E28 r1); 3 calls in all 5 MiniLM plan runs (E17, E22 x2, E24 x2).
- fix: - (a) In `runtime._decide_laya` and `decide`, merge same-label links whose addresses are equivalent: strip the trailing slash, `index.html` and `page/1`, or one path is a prefix of the other. Alternatively, for plain navigation links (reversible), take the first copy in page order.
- (b) When a label is shared by a submit inside the form whose fields this run just filled (`history`) and a navigation link, prefer the submit.
- (c) Reject or rewrite a cached `do` body that has a bare duplicate-label click.
- Remember which copy worked per site (memory decisions).

## The planner verifies outcomes it cannot see: it guesses the confirmation text (`if text`), adds verification reports, and after a false 'not submitted' re-submits forms. MCP re-enables `if_text`. [planner] x17
- cost: About 40 extra LLM calls (E23 19 after removing parse retries, MiniLM task 9 12, task 3 3, Laya task 9 4, MCP 2); at least 4 duplicate real form submissions (safety); 1 action-budget stop.
- evidence: - `e23_text.json`: with `if text` 24 calls in 9 runs, without 18 in 9.
- e23 9:on:1 (11 calls): `if text "Processed Form Details"` -> `[LLM report] report "The submit click ran but the page still shows the blank form, and 'Processed Form Details' was not found..."` -> the form re-submitted 4+ times.
- e23 9:off:2: 5 verification reports (`if found "Submitted Values"` ...).
- E22a task 9: 8 calls, `action budget (15) used up`; E24a task 9: 4 calls, `stopped before pressing "submit" a second time on this page`; `compare_modes_laya2.json` 9:plan: 5 calls, 8 actions, same stop.
- `mcp_server.py:314` `ClaudePlanner("haiku", if_text=True)`: runs 68d6 and 6310 ended `if text "Order placed"` -> else report -> `[LLM report] if text "Thank you for your order"`.
- fix: - Set `if_text=False` in `mcp_server.py` (E23 decision); the caller's `expect_text` is the check.
- Add an automatic post-commit check in `plan_lang`: after a COMMIT click, if the URL or visible text changed and the values typed in this run appear in the page text, accept `done` without the LLM.
- If an `if text` check fails, fuzzy-check the goal's values in the page text before the `else`/report branch.

## The planner reports to look at a page before acting: the next page is unknown, so it writes `report` to see it, or to read the results. Fixed by E21 (`open next result`) and E30 (plan the whole task, guess, patch on failure). [planner] x21
- cost: About 39 extra LLM calls (E17 about 19, E21 off arm about 18, Prakash 2); about 5 s each.
- evidence: - E21 off arm: `[LLM write] click "Poetry" / report "Poetry category page is open. Show me the book title list so I can open the first three in order."` (11:off x3, 15:off x3, 16:off: 4/3/2 reports, e21b off x3; about 18 reports).
- E17 plan mode: 35 calls for 16 tasks ('the LLM must report whenever the next page is unknown').
- Prakash's run (E29/E30): 4 calls for 3 actions, 2 of them reports to look.
- E28 r1 task 10 (2 calls; note quotes the result list).
- E30: 1.6 -> 1.1 calls per task.
- fix: Done (E21 and E30 prompt rules). Keep it measured: count `reports` in every harness result. The remaining cost moved to wrong guesses (see 'guessed structure').

## The `done` message is the planner's prediction, written before execution, and nothing checks it. A wrong action earlier in the run then finishes as a confident false success. [interpreter] x4
- cost: 4 failed tasks reported as success (silent), counted again under their root causes.
- evidence: 3 of the 6 Laya failures ended finished/done with a success note but failed the end-state check:
- `compare_modes_laya.json` 8:plan ('Sauce Labs Backpack is in the cart and the cart page is open'; password typed into Username).
- `compare_modes_laya5.json` 8:plan ('Added Sauce Labs Backpack to the cart and opened the cart'; random 'Add to cart' at 0.16).
- `compare_modes_laya4.json` 10:plan ('Searched python.org for decorators and opened the first result'; over-planning).
MCP 20261127-015833-fb0d: `verdict failed, dompilot_status done, "Red Lamp is listed on the shop page"` (a `done` inside a `do` expansion ended the task; fixed).
- fix: Before accepting `done`, run a cheap post-condition with no LLM: the goal's quoted values and nouns appear in the final URL or page text, and the last commit action changed the page. If not, report the mismatch. MCP: keep `expect_text` required, or warn.

## Icon controls have no usable label, or a dynamic one. The collector takes innerText first, so the saucedemo cart link is labelled by its badge '1' (and dropped when empty), and the mini_app cart is 'Cart (1)'. The planner writes 'Cart' or 'shopping cart', and Laya maps it to 'Add to cart', 'Checkout' or 'Login'. [page-reading] x16
- cost: About 23 extra LLM calls (8 logged + 6 Laya + 2 MCP + about 7 in MiniLM task 8) and 1-2 false-done failures.
- evidence: - `collect.js` `label()`: innerText -> placeholder -> aria-label -> title -> value -> name -> alt, with no id/class/data-test/href fallback.
- MiniLM logs: `! open "shopping cart": DOMPilot is unsure (5 elements are named "Add to cart" and the command doesn't say which one, confidence 0.54)` -> `[LLM patch] open "1"` / `pick 1 "shopping cart link showing 1"` (8 in E19/E19b).
- E28 r1: `open "shopping cart"` -> Login (0.95-0.96).
- E30 r5: 'open Cart' clicked a random 'Add to cart' at 0.16 (a false done).
- Laya task 8: +1 call in 5 of 7 runs (cause inferred; no step logs).
- MCP 68d6: `! click "Cart": DOMPilot is unsure (Laya picked "Checkout", which shares no word with the command, confidence 0.25)` -> `[LLM patch] click "Cart (1)"`.
- fix: - `collect.js`: when innerText is empty or only digits, build the label from aria-label, title, data-test, id or first-class tokens and the href's last path segment, keeping the badge, e.g. 'shopping cart link 1' or 'cart 1'.
- Executor lexical matcher: compare labels with '(N)' counts and badges stripped ('Cart' == 'Cart (1)').
- Tighten the click word check: prefer the label whose words are all contained in the command's words over one that merely contains them ('Add to cart').

## The planner guesses the structure of pages it has not seen, wrongly. This is the price of the E30 contract: a search box that doesn't exist, a result list that doesn't exist, a plain-text product name as a link, `select` for a button menu, 'Play' on an autoplaying video. [planner] x14
- cost: About 24 extra LLM calls (MCP 4 patches + 1 expansion; E31 19 over 10 verified runs) and 1 false done. MCP planner path: 207 s and 14 calls for 3 runs, against 25-34 s and 0 calls for caller-written programs.
- evidence: MCP runs 68d6 and 6310: `search "Red Lamp"` -> `! search "Red Lamp": DOMPilot is unsure (Laya answered DONE (no element to act on), confidence 0.56)`; 6310: `! open next result: no result list found on this page`; fb0d: `open "Red Lamp"` -> `Laya picked "Checkout", which shares no word with the command, confidence 0.95` -> `[LLM patch] do "confirm the Red Lamp product is listed on the shop page"` -> false done.

RESEARCH E31: 'Remaining extra calls are the planner's: it writes `select "Thai" from ...` for a button menu, `click "Play"` for an autoplaying video, and in the Playwright harness it sees the page 1 s after load'. Caption runs used 3, 6, 1, 3, 4, 4, 3 calls (Playwright) and 1, 3, 1 (extension).
- fix: - Feed the write prompt the site's known page kinds and labels (`memory.py` 'pages'), so first-visit programs name real labels.
- When a guessed line fails, let the patch rewrite the rest of the program (see 'patch overlap').
- `select` on a non-`<select>`: click the field, then click the option.
- `click "Play"` when a 'Pause' control is present: treat as already done.
- Take the write call's page read after load and media are ready, not at 1 s.

## `report` used to talk to the user: the planner asked the user to sign in through `report`, which only goes back to the LLM, so it looped silently (fixed in E25 with `ask` and the stuck guard). [planner] x1
- cost: 12 LLM calls, about 100 s, 1 failed task.
- evidence: PROGRESS 2026-11-13: 'the server ran 12 silent LLM calls in one request (~100 s) - the LLM used report "Sign in, then reply continue" to talk to the user'. After the fix: 1 call, 7.7 s -> 'Please sign in ...'.
- fix: Done: the `ask` statement, `MAX_CALLS_WITHOUT_ACTION` = 4, and the panel wait indicator. Lower the guard to 2 identical errors (see the late re-render entry).

## Ungrammatical but obvious planner syntax gets rejected by the strict parser and costs a full LLM re-call (`_llm` retries once). [interpreter] x15
- cost: 15 LLM calls (about 75 s).
- evidence: 15 retries in 103 logged runs (write 8, expand 5, patch 2):
- `click "Add to cart" for "Sauce Labs Backpack"`
- `click "Add to cart" on the "Sauce Labs Backpack" item`
- `click "Add to cart" next to "Sauce Labs Bike Light"`
- `click "Login" button`
- `click "Login" button below the password field`
- `if found "Remove" near "Sauce Labs Bike Light":`
- a one-line `if text "Prakash": done "..."` (E23 4:on:0, 4:on:1, 3:on:2)
- `if text "Thank you for submitting" or text "submitted":`
- patch `open "1" /    done "..."` (bad indentation)
- fix: A normalizer before `parse()`:
- `for`, `next to`, `beside`, `below`, `under` and `on the "Y" item` -> `near "Y"`.
- Drop trailing button/link/field/box words outside quotes.
- Split one-line `if ...: A else: B`.
- `or text` -> any of.
- Re-indent inconsistent blocks.
Ask the LLM again only if normalization fails.

## Ad overlays and dropdowns intercept clicks (demoqa ads, YouTube search suggestions); the browser action times out and becomes LLM patches. [site] x4
- cost: About 14 extra LLM calls and 1 action-budget stop.
- evidence: - `e22_plan_rep1.json` 4:plan: 7 calls, note 'Submitted the text box form after clearing the Advertisement overlay'.
- `e22_plan_rep2.json` 4:plan: 9 calls, 'action budget (15) used up'.
- RESEARCH E22: 'demoqa ads: 7 and 9 calls'.
- E21 16:off:0: `! click "cat videos": the browser could not do it: TimeoutError` and `! open "Cat TV for Cats to Watch ...": the browser could not do it: TimeoutError`.
- fix: - Playwright `page.route`: abort known ad/tracker hosts (googlesyndication, doubleclick, adservice).
- On a click Timeout whose message says 'intercepts pointer events': press Escape, close the intercepting element if it has a close control, retry once, and only then patch.

## `do` expansions are rejected whole because they contain verification blocks (`if found ... done / else: report`), so the expand call is wasted and a patch follows. [interpreter] x6
- cost: About 12 LLM calls (a wasted expansion plus a patch each; 2 also had a parse retry).
- evidence: `! do "add the Sauce Labs Bike Light to the cart": the expansion of "add the Sauce Labs Bike Light to the cart" may only use plain actions`, after `[LLM expand] open "Sauce Labs Bike Light" / click "Add to cart" / if found "Remove": / done "..." / else: / report "..."`. Six times: e19 2:plain:0 and 2:plain:2, e19b 2:plain:0 and 8:plain:0, e21 16:off:2, e23 9:on:1. Still in the code: `plan_lang.py:611` rejects `report` anywhere in an expansion.
- fix: Accept `if found` / `if text` in expansions. Treat a `done` inside them as the end of the sub-goal (as now). Raise StepFailed only when a `report` is actually reached, instead of rejecting up front.

## Interpreter bugs found by experiments (all fixed): a quoted digit parsed as a number crashed the run (`click "1"`); `pick N` used stale numbers after the page changed; decisions were made on a stale snapshot ('Play' had become 'Pause'); a `done` inside a `do` ended the whole task. [interpreter] x5
- cost: 2 failed tasks (one crash, one false done) and about 3 extra calls.
- evidence: - `e19_near.json` 8:near:0: `calls None, verified False` (crash, E19 bug 1).
- e19 2:plain:1 and e19b 2:plain:1: `! pick 8 "Add to cart for Sauce Labs Bike Light": the browser could not do it: Error`.
- E31: '5 s click timeout + a patch'.
- MCP fb0d: `[LLM expand] if text "Red Lamp": / done "Red Lamp is listed on the shop page"` ended the run before the cart step.
- fix: Done: digits only for `repeat` and `pick`, `pick` by identity (`st.seen`), `FRESH_S` re-read, `done` inside `do` ends only the sub-goal. Keep the unit tests.

## Laya cannot tell 'absent' for TYPE/SELECT. With score gates off, the only guard is the word check, which runs for CLICK only (`runtime.py:225` `hint == "CLICK"`), so a missing field is filled into another input at high confidence. [executor] x12
- cost: 1 failed task so far; a latent risk of silently typing values (including passwords) into the wrong field and then a false done.
- evidence: `laya_gates.jsonl` replayed under the current gates (tau 0.15, word check for CLICK only): 23 of 46 absent probes would act, 11 of them typing into a wrong field:
- `type Password123 into the password field -> TYPE 'Search This Site' conf 1.00`
- `enter 9876543210 as the telephone number -> TYPE 'q' conf 1.00`
- `type Lucknow into the current address box -> TYPE 'Password' 0.96`
- `search for decorators -> TYPE 'Username' 0.954`
- `type cheap flights to goa in the search box -> TYPE 'Full Name' 0.97`
Present miss: `enter prakash@example.com as the email -> TYPE 'Full Name' conf 0.97`. E28 r1: `type "secret_sauce" into "Password"` -> Username (0.92) -> task 8 false done (fixed by `filled_from`).
- fix: Extend the mismatch check to TYPE/SELECT: the field's label, placeholder or name must share a word with the field part of the command, using a small synonym map (email/e-mail/mail, password/pass, phone/telephone/mobile, search/q/find, name/full name). For `search`, prefer type=search, role=searchbox or name=q inputs.

## Over-planning beyond the goal: the planner opened a result when the goal said only 'search'. [planner] x1
- cost: 1 failed task (14.1 s).
- evidence: `compare_modes_laya4.json` 10:plan: verified False, 1 call, 2 actions, note 'Searched python.org for decorators and opened the first result'. Fixed by the E30 prompt rule 'Do exactly what the goal asks'. RESEARCH E30 credits this to run 5; the data shows run 4.
- fix: Done in the prompt. The post-condition check from the false-done entry would also catch it.

## Patch replies that use `report` to ask for a page the patch prompt already contained (the patch prompt still says 'You may also use report or done'). [planner] x8
- cost: 8 extra LLM calls (about 40 s); each patch call already carried the page and text.
- evidence: 8 patches answered with `report` in the logs. Examples:
- MCP 68d6: `[LLM patch] report "The shop page already lists Red Lamp with its own Add to cart button, and no search box was found. Confirm the page before adding the item."` -> `[LLM report] click "Add to cart" near "Red Lamp" / ...`
- e21 16:on:0: `[LLM patch] report "The search results list is not visible yet (only search suggestions are shown)..."`
The offer is in `plan_run.py` `ClaudePlanner.patch`.
- fix: Remove `report` from the patch prompt's options. If a patch reply is only `report`, do not spend a second call: retry the recovery or stop with the reason.

## A patch can only replace one line. Lines planned on a wrong assumption still run and fail; multi-line patches repeat lines that are still queued (whole-program patches re-run finished steps). [interpreter] x4
- cost: 4 extra LLM calls, plus a double-execution risk for commit buttons.
- evidence: MCP 6310:
- `[LLM patch] click "Add to cart" near "Red Lamp"` for the failed `search` line, so the next line `! open next result: no result list found` became obsolete and cost another patch.
- The nested patch `open "Cart (1)" / click "Checkout" / if text "Order placed": ...` repeats lines still queued after it; only the `done` prevented a second checkout.
E19 2:plain:1 and 8:near:1: `[LLM patch] type "standard_user" into "Username" / type "secret_sauce" into "Password" / click "Login" / ...` -> `! type "standard_user" into "Username": DOMPilot is unsure (not sure enough, confidence 0.69)` -> another patch.
- fix: Patch reply format: replacement lines plus 'skip N following lines'. Drop patch lines whose source equals the next queued lines (suffix overlap). If a patch ends in `done`, skip the rest. The COMMIT guard already blocks a second submit on the same page.
