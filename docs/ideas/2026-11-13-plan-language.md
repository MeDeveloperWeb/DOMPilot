# Idea: the LLM writes a program, DOMPilot runs it

*From Prakash, worked out in a side conversation on 2026-11-13 (branch "debug"). Handoff for the main agent. Status: **idea, approved in direction, nothing built yet.***

## 1. The problem that started it

Prakash used the new browser extension (planner on) on YouTube:

> "create me a playlist for breakfast recipes, one every day, different item every week, choose any good veg ones"

| | |
|---|---|
| Planner (`claude -p`) calls | **15** (~6 s each) |
| Planner time | **~92 s of 123.5 s (75%)** |
| Actions | 10 (hit the 10-action cap): 6 by DOMPilot alone, 4 named by the planner (+1 failed, page changed) |
| DOMPilot defers | 4 (Search box vs Search button, 20× "View", "Name" field, 2× "Create") |
| Side effect | It really created a playlist "Veg Breakfast Weekly" on his logged-in account |

He then asked the key question: **"If we have to ask the planner on every step, what is the difference from just running an LLM?"**

**Honest answer (given to him):** in the current loop (`planner.py`, `server.py`), almost none. The LLM is called before *every* action, already receives the full element list and already names the element, so DOMPilot only repeats the last bit of work. This was a design mistake in the loop, made for accuracy, since re-planning per step is known to help. It wasted the project's point: **fast model by default, LLM only when needed.**

What our measurements *do* support (RESEARCH.md):
- E12: given the LLM's command, DOMPilot picks the element the LLM meant 91% of the time (95% when the LLM is right). The LLM pointing at the element itself is no more accurate (0.533 vs 0.525, p = 1.0).
- E13: DOMPilot decides in 58 ms (median) vs 1.4 s for the bare LLM call, at equal accuracy on 25 live commands.
- E15: 10/10 one-sentence tasks verified, 84% of actions by DOMPilot alone, no wrong action. But 47 planner calls for 32 actions.
- Goal-level weakness: same candidates, goal instruction 0.24 vs step command 0.77 step success (E6/E12).

So the executor claim stands. The **system** claim ("faster than an LLM agent") does not yet, because the loop calls the LLM every step.

## 2. The idea (Prakash's)

**The LLM does not drive the browser step by step. It writes a short *program* in a language we define, and DOMPilot runs it.**

- The commands are **intelligent**: `search "vegetarian breakfast recipes"`, not "click the input, type, click the button". DOMPilot works out the clicks itself.
- The program has **control flow**: repeat, if, go back, so loops and counting never need the LLM.
- The program can **report back**: "do these 4 steps, then report the result to me" (the LLM doesn't know the page yet, so it plans a chunk and asks to see the outcome).
- **Low confidence = an exception**: any time DOMPilot is unsure, the runtime automatically asks the LLM, which patches the program, and the run continues.
- It works like Python code you'd write for DOMPilot, but an intelligent version: every line is a goal, not a selector.

Prakash's two example tasks:

```
# "make me a playlist of 7 veg breakfast recipes"
search "vegetarian breakfast recipes"
repeat 7:
    open next result                                   # runtime remembers which were opened
    do "save this video to playlist Veg Breakfast Weekly"
    go back
report "playlist made"
```

```
# "I can't pass level 7 of Game X, help"
search "Game X level 7 walkthrough"
open the result that best matches "level 7"
if found "level 7" in chapters or description:        # answered by DOMPilot's confidence
    click it                                           # video plays from that moment
else:
    report "no level 7 chapter"                        # LLM decides: transcript? other video?
```

## 3. The crux (why this is the right design)

1. **The LLM thinks rarely: once per program, plus exceptions.** That is the real answer to "why not just an LLM?". Target: 5–10× fewer LLM calls per task (YouTube playlist: ~15–70 calls → ~3–6).
2. **DOMPilot turns the LLM's thinking into a reusable reflex.** Program lines are plain-language goals grounded *by meaning* on each new page. Unlike Selenium-style scripts, they don't break when the layout changes, and they cost ~60 ms per step instead of ~5 s.
3. **Calibrated confidence is the glue.** It already decides act vs defer (E5: acts on 63–72% of steps at 96–98% accuracy on unseen sites). In the language it gets two more jobs:
   - **exception trigger**: unsure → ask the LLM
   - **perception test**: `if found "level 7"` = "is there an element matching this, above the threshold?"
4. **Plain code does what code is good at.** Loops, counters, memory ("which videos are done") and variables live in the runtime, not in any model.
5. **The language is the contract** between slow reasoning (LLM) and fast acting (DOMPilot). This is the System-2 / System-1 split the project promised, made concrete and measurable.

## 4. Who does what

| Part | Job |
|---|---|
| LLM (planner) | understands the request, writes the program, answers reports and exceptions, reads page text when asked |
| Runtime (plain code) | parses and runs the program: loops, ifs, memory, variables, step limits, escalation |
| DOMPilot | every `search` / `open` / `click` / `type` / `select` / `do "…"`, and every `if found …` check |

## 5. Draft of the language (to design properly)

| Primitive | Meaning | Today? |
|---|---|---|
| `click / type / select "<step command>"` | one action (current DOMPilot) | ✅ works |
| `search "<query>"` | find the search box, type, submit | ⚠ needs a multi-step sub-goal or a built-in macro (type + click Search/Enter) |
| `open "<description>"` / `open next result` | click the item best matching a description / the next unopened one | ⚠ "next" needs runtime memory of opened items; ordinals ("3rd") not trained |
| `do "<sub-goal>"` | DOMPilot runs steps (goal + its own history) until done or unsure | ❌ needs v2: a "done" output + better goal-level accuracy |
| `if found "<thing>" [in <where>]` | perception check via calibrated confidence | ⚠ easy to add (confidence ≥ τ) |
| `repeat N:` / `go back` | control flow / browser back | ✅ trivial in the runtime |
| `read "<what>"` | send page text to the LLM, get an answer | ❌ needs page-text collection (DOMPilot clicks, it doesn't read) |
| `report "<msg>"` | hand back to the LLM with page state, LLM continues/patches | ⚠ easy |
| *(implicit)* exception | any primitive below threshold → LLM gets error + page + program position → returns replacement lines → resume | ⚠ easy |

**Safety note:** never `exec` LLM-written Python. Define our own small grammar (or strict JSON) and interpret it. The LLM output is untrusted text. Keep the step limit and the Stop button; keep "practice sites / logged out" for live tests.

## 6. What DOMPilot needs for this to shine (v2 roadmap, measurable)

Prakash's direction: **make it accurate on goals; "we are creating the best agent, not a side project".** Agreed framing: aim for the *best small, fast, self-aware agent*. A 150M model will not out-reason frontier LLMs on open goals (published 3–7B models reach ~50% step success on Mind2Web), but it can own the routine decisions and know when to escalate.

| # | Change | Fixes |
|---|---|---|
| A | **Whole-page model**: goal + history + all elements + key page text in one input (e.g. ModernBERT-base, 8k tokens); the model points at one element | sees the page as a whole; separates duplicates by position/context; one pass per page instead of N pairs |
| B | **"done" output** | lets `do "<sub-goal>"` finish without asking |
| C | **Sub-goal training data**: LLM splits Mind2Web's 1,009 tasks into short sub-goals; train on goal / sub-goal / step levels | reflexes for "save to playlist", "add to cart", "log in" |
| D | **Distillation**: run LLM agents on many tasks, keep only verified successes, train DOMPilot to make the same decisions | moves reasoning into the fast model over time |
| E | **int8 quantization** (CPU) | keeps the bigger model fast |

Official goal-level step success today: 25.4 / 24.9 / 23.4 (Cross-Task / Website / Domain). The MindAct-Large level (~50) is the stretch target.

## 7. How to evaluate it (same discipline as RESEARCH.md)

Compare three modes on the same task set (E15's 10 tasks + the YouTube playlist + the game walkthrough + new ones), each with an independent end-state check:
1. current loop (LLM every step)
2. plan language (LLM writes the program, exceptions only)
3. pure LLM agent (LLM picks elements itself)

Metrics: tasks verified, **LLM calls per task**, wall time, share of actions by DOMPilot alone, wrong actions. Hypothesis to write down first: mode 2 ≥ mode 1 on success, with ≥ 5× fewer LLM calls.

## 8. Open questions for Prakash (not yet answered)

1. Should the LLM write the **whole program upfront**, or **a few lines at a time** with reports in between (more like a conversation)? Likely a mix: chunks ending in `report`.
2. **GPU budget** for v2: Kaggle free (~30 h/week) only, or rent a GPU (a few dollars/hour)?
3. **Deadline** for the final submission/viva: decides whether v2 (§6) fits or we polish v1 + the plan language.

## 9. Related work to check (not verified in our notes unless marked)

- WebAgent / HTML-T5 (Gur et al., ICLR 2024): an LLM writes *Python programs* that act on the page. **In our notes** (`reports/Web element grounding papers.md`). Closest precedent; theirs uses selectors, ours uses meaning plus confidence.
- Plan-and-Act (ICML 2025): planner/executor split; replanning helps. **In our notes.**
- "LLM writes code as actions" and "reusable workflows / skills" lines of work: worth a quick literature check before writing the report.
