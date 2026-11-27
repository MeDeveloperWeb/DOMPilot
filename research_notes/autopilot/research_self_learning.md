# research_plan_memory

Read-only research and code mapping. I changed no files. Repo: D:\re-light\minor-project.

Main finding: real systems that "learn per site" (Stagehand, Skyvern, ActionEngine, AgentRR/MobiMem, AWM) learn in memory first and update weights later. For DOMPilot the order should be:
1) Memory that learns instantly: verified program templates (0 planner calls on repeat or slot-variant goals), an element-decision cache checked by signature and by effect (0 Laya calls on remembered lines), site context for the planner (fewer patches on new goals), a per-site alias list, and a learned defer gate.
2) A DAgger-style experience log. Every LLM `pick` or successful patch is a free label on exactly the states Laya struggles with, and Laya's overruled pick is a hard negative.
3) Batch fine-tunes of Laya on Kaggle with old data replayed 2:1 and a KL term to the previous model (WebRL), at most one self-training round per batch of new verified data, gated on the existing suites with memory turned off.

Literature numbers that set the rules:
- Patel 2024: filtered self-trajectories gave +31% relative, but round 2 was worse because the filter's precision fell from 0.431 to 0.252. Errors compound when verification is weak.
- WebRL: replaying only successful steps of middling confidence was best (31.5 vs 23.0–29.1). Without the replay buffer or the KL term the model forgets.
- AWM: most of the gain comes within the first ~40 tasks.
- ActionEngine: 1.5–3.5 LLM calls per task vs 7–16 for reactive agents.
- Stagehand: "a wrong cached click is worse than a slow click".

CPU measurements (random weights with Laya's head shapes from checkpoints/laya-browser/config.json; Laya itself was not loaded):
- Retraining only the final scorer (0.59M params) on stored option vectors: 58 ms per 64-question batch, so effectively instant.
- Retraining the 2-layer head (14.2M params): 1.41 s per question per epoch (forward, backward and optimizer step, 700 tokens).
- One encoder layer: 0.064 s forward, 0.21 s forward+backward. A full or LoRA fine-tune therefore costs about 6 s per question (about 3.3 h for 1,000 questions × 2 epochs).
- So the CPU can do scorer and nearest-neighbour updates instantly and head-only training overnight. Real fine-tunes belong on Kaggle.

Estimated effect on repeat visits for the 16 tasks (not measured yet; that is H33): today 18–20 s and 1.1–1.4 LLM calls per task, made of about 5 s of LLM time plus 3.4 actions × 1.6 s of Laya. With memory, about 0 calls and about 8–10 s per task.

Problems found while mapping the memory code another agent is writing right now:
(a) dompilot/memory.py does not parse (SyntaxError at line 313: real line breaks inside string literals in SiteMemory.context). plan_run.run_task imports it with memory=True by default, so every plan_run run would crash. It may be mid-edit.
(b) Secrets are stored on disk. Decision keys contain the typed value (for example "type SuperSecretPassword! into Password"), and the raw goal and program are saved in data/memory/<host>.json.
(c) The extension (server.py:191) learns from status=="done". That is the planner's own claim, which E32 showed can be false, and one such win already makes an item trusted (memory._trusted is wins > fails).
(d) Memory is on by default in run_task, so compare_modes runs now learn and replay. That breaks comparison with E24–E31.
(e) Decision keys have no host, but the memory file is chosen by the start host, so on multi-site tasks another site's decisions land in the start site's file.
(f) The cache replays the nth identical copy (for example the third "Add to cart") blindly, which breaks the E30 rule; if the list is reordered it clicks the wrong item.
(g) The template slot `(.+?)` can swallow conjunctions, so "add the red lamp and the blue mug to the cart" fits a single-item template.

## Techniques

### Verified program memory with slot templates (record and replay) (small)
- idea: After a verified run, store the program that actually ran (patches applied, picks turned back into label lines). Turn the goal's values into slots, and replay it with 0 planner calls for the same goal or a slot variant. A line that fails still patches that line only. Store an outcome signature with each program (final path pattern plus words that are new on the final page) so a replay can be verified without an LLM.
- fit: Already being built: dompilot/memory.py SiteMemory.recall / learn_program / make_template / fill_template, plan_run.run_task lines 246-267, server.py lines 176-191, plan_lang.Interpreter.effective_program and _pick (lines 632-650, picks become click/type lines). Still to add: an outcome signature per program item checked in run_task; bounded slots (at most the original word count + 2, no 'and' or ',' unless the original had them); secret values kept as slots only, never stored literally.
- gain: Repeat or variant goal: 1.1-1.4 calls/task -> ~0 (about -5 s/task at ~4.5 s per claude -p call, E11/E13). ActionEngine: 1.5-3.5 calls/task vs 7-16 for reactive agents. AWM: +24.6% / +51.1% relative success, mostly within the first ~40 tasks.
- risks: Over-general templates (a slot swallowing 'X and Y'), learning a false done (E32), stale programs after a site redesign (limited: the failing line gets patched), passwords on disk, and benchmark contamination (memory on by default in run_task).
- sources: https://arxiv.org/abs/2409.07429, https://arxiv.org/abs/2505.17716, https://arxiv.org/html/2602.20502, https://www.skyvern.com/docs/developers/features/code-caching, https://docs.stagehand.dev/v3/best-practices/caching

### Element-decision cache, checked by signature and by effect (small)
- idea: Key: (host, path pattern, statement kind, target description WITHOUT the typed value). Stagehand keys by variable names, not values. Value: element signature {role, label, href pattern, anchor = previous distinct label (plan_lang.element_key), frame host, nth}. Act without Laya only if exactly one element on the current page matches. Afterwards check the recorded effect (URL pattern change, field value); on a mismatch, demote the item and patch. Stagehand: on drift, treat it as a miss and never force the cached click.
- fit: memory.SiteMemory._dkey / decision / learn_decision and plan_lang.Interpreter._remembered / _act / _do_action (self.acted). Changes: put the host in _dkey; strip values from search/type/select keys; when there are duplicates, require the href or the anchor label (E30 rule); add the effect check after env.act; no memory bypass on COMMIT or CREATE labels until 2 wins (the RISKY guard in _do_action still applies).
- gain: Each hit skips one Laya pass (~1.6 s, E29) and any defer or patch. At ~3.4 actions/task that is up to ~5 s per repeat task, and loop rounds inside one run benefit too.
- risks: Drift: a reordered list makes nth point at a different item. Cross-host leakage while the host is missing from the key. Confirmation loop: a wrong click reinforced by a weak 'done'. A cache hit skips Laya's word-mismatch guard.
- sources: https://browserbase.com/blog/stagehand-caching, https://docs.stagehand.dev/v3/best-practices/caching, https://medium.com/geekculture/healenium-self-healing-library-for-selenium-test-automation-26c2358629c5, https://www.skyvern.com/docs/developers/features/code-caching

### DAgger-style harvesting of teacher corrections (experience log) (small)
- idea: DOMPilot is already a robot-gated DAgger: the learner hands back when unsure (ThriftyDAgger) and the expert (LLM) labels exactly those states. Log every decision: an LLM `pick N` is a strong label, Laya's overruled pick is a hard negative, and the element a successfully patched line acted on is an alias label for the original line. Cache&Distil: margin sampling and query-by-committee were the best rules for when to ask the LLM, the student tolerated noisy LLM labels, and retraining every 100 vs every 1,000 requests made no difference, so batch training is fine. OCL: the cascade trained only on LLM labels came within ~1 point of the LLM's accuracy and cut cost by up to 90%.
- fit: New data/experience.jsonl, written in the same row format as dompilot/laya_data.py rows {goal=command, kind='step', history=rt.history, items, target, op, url, title, text[:300]} so train_laya.questions_for reads it unchanged. Extra fields: source (llm_pick / patch_alias / self / memory), confidence, top-3, run_id, verified (filled in at run end). Hooks: plan_lang._decide (runtime.decide must also return the shortlist idx/sub it scored), _pick (label plus the ctx line), _patch (negative = Laya's pick behind StepFailed), and Interpreter.learn / run_task (verified flag). Mask password-like values with mcp_server._mask.
- gain: Free, well-targeted labels: about 0.1-0.4 teacher labels per task on practice sites, more on real sites, plus about 3 self labels per verified task. Needed for the gate, the nearest-neighbour memory and the fine-tune.
- risks: The LLM picks wrong sometimes, so keep rows from verified runs only. Page text and values are private, so mask them and keep the file git-ignored. The file grows, so rotate it.
- sources: https://arxiv.org/abs/1011.0686, https://arxiv.org/abs/2109.08273, https://arxiv.org/abs/2310.13561, https://arxiv.org/abs/2402.04513

### Learned defer gate plus a per-site adaptive threshold (small)
- idea: Replace the fixed tau=0.15 (plus the hand-written rules) with a logistic regression that predicts 'Laya's top pick is right'. Features: group mass, margin p1-p2, entropy, top_logit, number of options, command/label word overlap, mismatch flag, op, memory prior, and the site's past accuracy. OCL trains such a small deferral model on the probability vector to predict disagreement with the LLM. Labels come from the log: when Laya deferred and the LLM picked Laya's own top choice, the defer was unnecessary. Per site, adapt tau with Adaptive Conformal Inference: tau <- tau + gamma*(err - alpha).
- fit: runtime.Runtime._decide_laya status logic (lines 220-246). A new checkpoints/laya-browser/gate.json next to laya_gates.json. A small CPU script trains it from data/experience.jsonl in milliseconds. Fall back to the fixed tau until there are 200 or more labelled decisions.
- gain: Fewer wasted defers at the same wrong-act rate (E29: a right pick at 0.16 < tau cost a patch, about 4.5 s plus a call). Small on the 16 tasks (14/16 already use 1 call), larger on real sites.
- risks: Biased labels (outcomes are only known for the paths that were taken). Overfitting with few labels. A lower tau means more wrong clicks, so pick the threshold for a target error (<= 5%, as in E5) on held-out runs, and re-check the 46 absent probes from E27.
- sources: https://arxiv.org/abs/2402.04513, https://arxiv.org/abs/2310.13561, https://arxiv.org/abs/2106.00170

### Per-site alias list (per-site bias terms) (small)
- idea: Learn per-host (command word -> label word) aliases from verified LLM picks and patches, for example 'cart' -> '1' (the badge-only cart link, E15) or 'Cart' -> 'Basket'. Use them to (a) let runtime.words pass the E28 mismatch guard, (b) add a small capped bias to the matching option's score, and (c) tell the planner the site's real wording. This is the safe form of per-site bias: tied to command words, so it does not boost one label for every command.
- fit: runtime._decide_laya mismatch rule (lines 222-226), plan_lang._found word check (around lines 600-606), and a new 'aliases' dict in SiteMemory, shown through SiteMemory.context.
- gain: Removes recurring patches where the site's words differ from the planner's (the most common reason for a patch after E30).
- risks: A wrong pick creates a bad alias, so learn only from verified runs. Keep aliases per host, cap the bias, and drop an alias after a failure.
- sources: https://arxiv.org/abs/1911.00172, https://arxiv.org/abs/2211.11031

### Nearest-neighbour memory of Laya's option vectors (kNN-LM / GRACE style) (medium)
- idea: Keep the head's output vector at each [MASK] marker (what the scorer reads; it encodes command + option + page context). Store vectors of verified right options (+) and overruled wrong picks (-) per site. At decision time, add alpha*similarity to the score of any option within a radius r of a stored vector, as GRACE does with a key and a radius and SERAC with its scope check. Corrections then generalise to reworded commands and other pages of the same kind, and no weights change, so nothing is forgotten.
- fit: laya_model.LayaBrowserModel.forward (also return the vectors gathered at the markers) -> predict / _predict_chunked -> laya_adapter.decide (one vector per item for the asked op) -> runtime._decide_laya (bias before softmax). Store per host as float16 .npy files (768 x 2 bytes per item). Rebuild after any checkpoint change.
- gain: Laya's own decisions improve on visited sites with no training. Can be measured offline first on the experience log (leave one run out, with vs without).
- risks: Too loose a radius lets a correction leak into other contexts. alpha and r need tuning on logged data. The vectors become invalid when the model changes.
- sources: https://arxiv.org/abs/1911.00172, https://arxiv.org/abs/2211.11031, https://arxiv.org/abs/2206.06520

### Planner-side site memory (example programs plus a page map) (small)
- idea: For a first-time goal on a known site, give the planner the labels of the page kinds already seen and 1-3 similar verified programs, so its single program uses the right labels and needs no patches. Synapse: +56% step success from its example memory. ActionEngine: a map of page templates and one planning call per task.
- fit: Already being built: memory.SiteMemory.context / site_map / examples, passed as known= to ClaudePlanner.write (plan_run around line 88). Use only trusted items as examples; cap at about 1,500 characters.
- gain: Fewer patches on new goals for a site. AWM reports most of its gain within the first few tens of tasks.
- risks: Longer prompts (more planner seconds), stale labels after a redesign, wrong examples taken from unverified runs.
- sources: https://arxiv.org/abs/2306.07863, https://arxiv.org/abs/2409.07429, https://arxiv.org/html/2602.20502, https://arxiv.org/abs/2504.07079

### Batch DAgger fine-tune with replay and a KL term (Kaggle) (medium)
- idea: A periodic training round (weekly, or once there are 300+ teacher labels). Weights: teacher labels 1, alias labels 0.7, self labels from verified runs only and only between 0.5 and 0.95 confidence (WebRL: that middle band scored 31.5 vs 23.0-29.1 for the extremes) 0.3. Replay the original H28 set at 2:1 (WebRL caps replay at 2x new data). Add a KL / distillation term to the base model's scores on replay rows (WebRL KL, LwF), lr 1e-5, 1-2 epochs, then refit the temperature. At most one self-training round per batch of new verified data: Patel's round 2 lost accuracy as filter precision fell 0.431 -> 0.252. LoRA forgets less but also learns less.
- fit: train_laya.py: add --experience, --replay-ratio, --kl and per-row weights (rows are already compatible with questions_for). kaggle_laya kernel. Fold into the pending H28 v3 push, which is blocked by the 2-GPU-session limit.
- gain: Laya itself gets better on the sites it is used on, and more generally if the teacher labels are varied. The size is unknown at hundreds of labels; the literature shows +6-31% relative at much larger scale (OpenWebVoyager 19.9 -> 25.8% over 3 cycles).
- risks: Forgetting, confirmation bias, overconfidence on its own picks, and contamination (the same sites in train and test). Use a temporal holdout plus the fixed suites, and always keep the previous checkpoint.
- sources: https://arxiv.org/abs/2405.20309, https://arxiv.org/abs/2411.02337, https://arxiv.org/abs/2410.19609, https://arxiv.org/abs/2405.09673, https://arxiv.org/abs/1612.00796, https://arxiv.org/abs/1606.09282

### What the CPU can train (measured) (medium)
- idea: Measured on this laptop with random weights and Laya's shapes (head: 2 x TransformerEncoderLayer(768, 12 heads, ff 3072); scorer 0.59M; encoder: 22 ModernBERT layers, 768 hidden, 1152 GLU). Scorer only, on stored option vectors: 58 ms per 64-question batch, so instant. Head only (14.2M), on stored encoder outputs: 1.41 s per question per epoch (forward, backward, AdamW, 700 tokens), plus a one-time ~1.4 s encoder pass per question and about 1 MB per question on disk in fp16. Full or LoRA backprop through the encoder: about 4.6 s + 1.4 s = 6 s per question (1,000 questions x 2 epochs = about 3.3 h) and a few GB of the shared 15 GB RAM.
- fit: train_laya.py --head-only (freeze model.encoder, store last_hidden_state per question) or --scorer-only. Either needs stored states for replay of the original questions (2k questions = about 50 min of CPU once).
- gain: Learning can continue while Kaggle is blocked. Head-only cannot fix mistakes made inside the encoder, so it gains less than a full fine-tune.
- risks: Without replay it overfits a few sites. It competes with Prakash's browser for RAM and CPU. Timings are about ±50% (random weights, other processes running).
- sources: https://arxiv.org/abs/2405.09673, https://arxiv.org/abs/2310.13561

### Verification and trust lifecycle for learned items (small)
- idea: Items move from candidate to trusted to suspended to evicted. Trust comes only from evidence that does not depend on the decision itself: an external verify / expect_text pass; or an `if text` whose words were absent before the last action and present after it (the current check tests presence only); or the outcome signature matching on replay; or one async Haiku judge call after the run, only for first-time items (WebRL's reward model is about 80% accurate, so treat the judge as noisy); or Prakash's thumbs-up. Teacher-origin items are trusted after 1 verified win, self-origin items after 2. Any failure that can be pinned on the item suspends it; 2 failures evict it. Spot-check 10% of memory hits with Laya and flag strong disagreement. Audit offline by replaying stored decisions on saved trace reads (runs/<id>/trace.json). AgentRR uses small check functions as the trusted core during replay.
- fit: plan_run.run_task ok rule (lines 263-267), server.py:191 (learns on done only), memory._trusted (wins > fails), Interpreter.learn, mcp_server expect_text, plan_lang if_text (needs the text from before the action). ClaudePlanner defaults to if_text=False, so normal runs have no check at all today.
- gain: Keeps memory and training from compounding errors (Patel round 2), which is what makes 0-LLM-call replays safe.
- risks: Too strict means slow learning. The judge is wrong about 20% of the time. A loose signature verifies falsely. Failure attribution is coarse: today a failed run counts against every memory decision it used.
- sources: https://browserbase.com/blog/stagehand-caching, https://arxiv.org/abs/2505.17716, https://arxiv.org/abs/2411.02337, https://arxiv.org/abs/2405.20309, https://arxiv.org/abs/2409.07429

### Self-generated practice (later, own apps only) (large)
- idea: An LLM proposes tasks, DOMPilot runs them, and a judge scores the outcome (PAE, NNetNav, WebRL). Or crawl and verify operations ahead of time (ActionEngine's crawl cost paid for itself after 39-101 tasks). This fills memory and labels before real use. Agent Q's tree search plus DPO needs many live rollouts and is not suitable here.
- fit: mcp_server dompilot_run_test on tests/fixtures/mini_app and Prakash's localhost apps (his testing use case). On other sites, read-only probing (if found) only.
- gain: Memory is warm before the first real use of his own apps.
- risks: Safety: never on real accounts or real sites. LLM cost. Judge errors. Out of phase order for now.
- sources: https://arxiv.org/abs/2412.13194, https://arxiv.org/abs/2410.02907, https://arxiv.org/abs/2411.02337, https://arxiv.org/html/2602.20502, https://arxiv.org/abs/2408.07199

## Recommendations

1. Unblock: fix the SyntaxError in dompilot/memory.py line 313 (SiteMemory.context: real line breaks inside string literals; use \n). Test: ast.parse passes, `import memory` works, and one plan_run on books.toscrape.com finishes.

2. Benchmark hygiene: every model or system comparison (compare_modes, laya_gates, laya_eval, e2e) runs with memory=False or DOMPILOT_MEMORY_DIR pointing to a new empty folder. Add 'learned memory' to RESEARCH.md §6 threats to validity. Test: two back-to-back compare_modes runs both report memory_hits = 0.

3. No secrets in memory: decision keys use the statement kind + target without the value; goals and programs store password-like values only as slots (reuse mcp_server.SECRET / _mask). Test: after the 16 tasks, grep data/memory/*.json for secret_sauce / SuperSecretPassword! / Password123 gives 0 hits, and a login replay still fills the values from the new goal.

4. Trust only verified outcomes. In run_task, ok = verify / expect_text pass, or an `if text` whose words were absent before the last action. In server.py:191, done-only runs create candidates (used as examples only, never replayed automatically) until an outcome signature or a thumbs-up confirms them. Store an outcome signature (final path pattern + new distinctive words) with each program and check it on every replay. Test: the E32 run-4 scenario (sub-goal false done) leaves no trusted program, and a replay whose final page lacks the signature words counts as a fail.

5. Make the decision cache safe: host in _dkey, keys without values, duplicates (same role + label) need an href or anchor match (no blind nth), an effect check after acting (URL pattern or field value), demote on mismatch, and no bypass on COMMIT/CREATE labels before 2 wins. Test: on a mini_app fixture with products reordered and one button renamed, 0 wrong clicks (misses fall back to Laya); add unit tests.

6. Template guard: a slot may have at most the original value's word count + 2 and may not contain 'and' / ',' / ';' unless the original did. Test: 'add the red lamp and the blue mug to the cart' does not fit the single-item template, while 'add the blue mug to the cart' does.

7. Run H33 (write the hypothesis first): 16 tasks × 3 passes with a fresh memory folder, plus a memory-off control. Pass 1 learns; pass 2 repeats the same goals; pass 3 uses slot variants (another book, product or user). Predictions: pass 2 ≤ 0.2 LLM calls/task, ≤ 10 s/task, 16/16 verified, ≥ 80% of actions from memory; pass 3 ≤ 0.5 calls/task with no lost verifications. Paired Wilcoxon on calls and seconds vs pass 1.

8. Add data/experience.jsonl in the laya_data.py row format plus source / confidence / top-3 / verified / run_id, written from plan_lang._decide, _pick, _patch and Interpreter.learn (runtime.decide must also return the shortlist it scored). Test: after a run with one patch `pick`, the row's target is the picked element and train_laya.questions_for(row) returns 2 questions.

9. Per-site alias list from verified LLM picks and patches. Use it to let runtime._decide_laya pass the mismatch check and plan_lang._found pass its word check, and show it to the planner through SiteMemory.context. Test: the saucedemo badge-only cart ('1') needs a patch on the first run and none on the second.

10. Learned defer gate, once there are ≥ 200 labelled decisions: a logistic regression on group mass, margin, entropy, top_logit, number of options, word overlap and site accuracy, with the threshold set for ≤ 5% wrong acts on held-out runs; adapt tau per site with ACI. Test offline on a time-split log (fewer defers at the same or lower wrong-act rate), then live 25 + 21 and the 46 absent probes no worse.

11. Nearest-neighbour memory on Laya's option vectors: evaluate offline first (leave-one-run-out on the experience log, with vs without). Turn it on live only if it gains ≥ 5 points on corrected cases with no loss on the live suites or the absent probes.

12. Batch fine-tune on Kaggle when the 2-session GPU limit clears (fold into the H28 v3 push): teacher labels (weight 1), alias labels (0.7), self labels from verified runs with confidence 0.5-0.95 only (0.3); replay the original set 2:1; KL to the base model; lr 1e-5, 1-2 epochs; at most one self-training round per batch of new verified data. Switch the default only if: E26 115 paired steps McNemar not worse, live 25 + 21 not worse, absent-probe false acts not higher, 16 tasks with memory off 16/16 with calls ≤ baseline, and the temporal holdout improves. Keep the old checkpoint.

13. CPU fallback only if the GPU stays blocked and there are ≥ 300 teacher labels: head-only training on stored encoder outputs (measured ~1.4 s per question per epoch, ~1 MB per question on disk) with replay of the original data, same gates as step 12. Do not try full or LoRA fine-tunes on this laptop (about 6 s per question, RAM shared with the browser).

14. Later, not now: E2E record/replay is an export of a trusted program + its decision signatures + its outcome signature as a test file, so the memory format above already is the recording.
