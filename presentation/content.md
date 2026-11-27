# DOMPilot — presentation content (single source for both decks)

Slot: 15 min, faculty panel, first project presentation, 2026-10-17.
Theme: dark. Background #0F1419, surface #1A2029, text #E6EDF3, muted #8B98A5,
accent (DOMPilot / model) #4CC38A green, planner #5B9CF6 blue, executor #F2A541 amber,
data #B48CF2 purple, slow/bad #E5534B red. One sans font (Inter / Segoe UI), one mono (JetBrains Mono / Consolas).
No gradients. Plain professional.

Speaker notes = what Prakash says. Written in first person, simple English. ~1 min per slide.

---

## 1. Title

**DOMPilot**
A Lightweight Decision Model for Low-Latency Browser Automation by AI Agents

Minor Project · Department of Computer Science · University of Lucknow · Session 2026–27
Logo: synopsis/LU_Logo.jpg

Submitted by: Prakash Chaurasia · Roll No. 2510015015011 · Enrollment No. 21101073
Guide: Prof. Dr. S. P. Kannojia, Professor

Notes:
Good morning. I am Prakash Chaurasia. My minor project is DOMPilot: a small, fast model that lets AI agents click and type on websites without taking screenshots. My guide is Prof. Dr. S. P. Kannojia. In the next 15 minutes I will show the problem, the idea, the design, and what I have built so far.

## 2. AI agents on the web today

Headline: AI agents can already operate websites

- Search, fill forms, book tickets — on their own
- Almost all of them work the same way, every single step:

Pipeline (animated left→right): Web page → Screenshot → Vision LLM → Text reply → Parse → Action
Brace under Screenshot…Parse: "seconds per step"

Notes:
Today AI agents can use websites on their own: search, fill forms, book tickets. Almost all of them work in the same way. For every step they take a screenshot of the page, send the image to a large vision language model, the model writes a text answer like "click the search button", and then code parses that text into an action. This happens for every single click. Image processing plus word-by-word text generation means each step takes seconds.

## 3. Problem

Three cards:
1. **Slow** — image encoding + text generation at every step
2. **Costly** — a large model is called for every click
3. **Brittle** — text reply must be parsed; it can be malformed

Bottom line: We need a fast, cheap, reliable component that turns a step instruction into a browser action.

Notes:
So the problem has three parts. Slow, because of images and text generation at every step. Costly, because a big model is called for every click. Brittle, because the model's text reply has to be parsed, and sometimes it is wrong or in the wrong format. What we need is a small component that takes one step instruction and returns one browser action, fast and reliably.

## 4. The idea: fast thinking for simple steps

Two columns.
Left (blue, "System 2 — slow, deliberate"): LLM Planner. Reasons once per task. "Search flights Delhi → Mumbai" → steps.
Right (green, "System 1 — fast, automatic"): DOMPilot. One forward pass per step. "type Delhi into origin" → typed action.

Footnote: Kahneman, Thinking Fast and Slow. Inspired by TypeSafe AI's Jev (closed, general-purpose) — we build an open, browser-only one.

Notes:
The idea comes from psychology. Kahneman describes two modes of thinking: System 2 is slow and deliberate, System 1 is fast and automatic. Most steps in web automation are simple: pick the right button, type in the right box. They do not need slow reasoning. So we split the work. A large language model still plans the task, once. And a small fast model, DOMPilot, does each step. TypeSafe AI's Jev showed this System-1 idea works for typed decisions, but Jev is closed source and general purpose. DOMPilot is our own open model, built only for the browser.

## 5. One step, two ways

(a) Screenshot-based agent: Web page → Screenshot → Vision LLM → Text reply → Parse → Action  (red boxes) — "slow: image + token-by-token text"
(b) DOMPilot: Web page → Element list → DOMPilot: one forward pass → Typed action  (green) — "fast: no image, no text generation"

Typed action example (mono):
{ "op": "TYPE", "target": 1, "value": "Delhi", "confidence": 0.94 }

Notes:
Here is one step done two ways. Top: the screenshot agent, five stages, two of them heavy. Bottom: DOMPilot. The page is turned into a short text list of elements, the model reads it in one pass, and outputs a typed action: operation, target element number, the value to type, and a confidence score. No image. No generated text. Nothing to parse.

## 6. Objectives

1. Design a compact text representation of a web page's interactive elements
2. Build and train a small model that predicts the action, the target element and the text to type
3. Return typed decisions with confidence scores instead of generated text
4. Connect the model to an LLM planner in a planner–executor loop
5. Measure accuracy and speed against a screenshot-based agent

Notes:
Five objectives. One, a compact text form of the page. Two, a small trained model that predicts action, target and text. Three, typed output with confidence instead of free text. Four, connect it to an LLM planner in a loop. Five, measure accuracy and speed against a screenshot-based agent.

## 7. Literature review

- **Mind2Web** (Deng et al., NeurIPS 2023) — 2,000+ real tasks on 137 websites; showed a small encoder can rank page elements before a large model acts
- **WebArena** (Zhou et al., ICLR 2024) — realistic environment for testing web agents
- **SeeAct** (Zheng et al., ICML 2024) — grounding (finding the right element) is the main weakness of screenshot agents
- **MiniLM** (Wang et al., 2020) / **DeBERTa** (He et al., 2021) — small pretrained text encoders built on the Transformer (Vaswani et al., 2017)
- **Jev** (TypeSafe AI, 2026) — typed, calibrated decisions without text generation; proprietary

Gap: no open model does grounding + action choice in one fast pass on a normal CPU.

Notes:
Related work. Mind2Web gives us the dataset: over two thousand real tasks on 137 websites, and it showed that a small encoder can rank page elements. WebArena is a test environment. SeeAct found that the main weakness of screenshot agents is grounding, which means finding the correct element. MiniLM and DeBERTa are small pretrained encoders we can fine-tune. Jev proves typed decisions work, but is closed. The gap: no open model does grounding and action choice in one fast pass on a CPU.

## 8. Comparison

| Approach | Input | Output | Open | Runs on CPU |
|---|---|---|---|---|
| Screenshot agents (SeeAct) | Image | Text | Partly | No |
| MindAct (Mind2Web) | HTML | Ranking + text | Yes | No |
| Jev | Typed schema | Typed decision | No | — |
| **DOMPilot (proposed)** | **Element list** | **Typed decision** | **Yes** | **Yes** |

Notes:
This table sums it up. Screenshot agents take images and give text. MindAct takes HTML, ranks elements, then still uses a big model. Jev gives typed decisions but is closed. DOMPilot: element list in, typed decision out, open, and runs on a CPU.

## 9. System architecture

Diagram (synopsis Fig 2), build order follows the data flow:
User goal ("Flights Delhi → Mumbai") → LLM Planner (blue) → step instruction → DOMPilot (green box: Encoder → Element head / Operation head / Value head) → typed action → Execution Engine, Playwright (amber) → click/type/select/scroll → Web page in Chrome (grey) → page state → DOM Extractor (amber, numbered element list) → elements → DOMPilot. Dashed: Execution Engine → step result / done → Planner.

Notes:
The full system. The user gives a goal. The LLM planner splits it into step instructions. Each instruction goes to DOMPilot together with the element list from the DOM extractor. DOMPilot returns a typed action. The execution engine, built on Playwright, performs it in Chrome. Then the page is read again and the next step runs, until the model says DONE or the planner stops. Two layers: the planner thinks, DOMPilot acts.

## 10. Page representation

Left (mono, grey): raw HTML
```
<div class="hdr"><nav>
  <a href="/">Home</a>
</nav></div>
<div class="row col-6 mt-3">
  <input id="src" placeholder="Where from?">
  <input id="dst" placeholder="Where to?">
  <button class="btn">Search</button>
</div>
```
Arrow "extract" →
Right (mono, amber): model input
```
[0] link   "Home"
[1] input  "Where from?"
[2] input  "Where to?"
[3] button "Search"
```
Caption: layout code dropped; only visible interactive elements kept; each = index, role, label. Thousands of nodes → a few dozen lines.

Notes:
How the page is represented. Raw HTML is mostly layout. The DOM extractor keeps only visible interactive elements: links, buttons, inputs, dropdowns. Each becomes one line: index, role, label. The label is the visible text, or the placeholder, or the aria-label. A page with thousands of HTML nodes becomes a few dozen short lines. That is all the model reads.

## 11. Demo: DOM Extractor (built)

Status badge: Phase 1 — working
Command (mono): python dompilot/extractor.py https://github.com/login

Left: screenshot assets/demo_github.png
Right: real output (mono):
```
[0]  input  "Username or email address"
[1]  input  "Password"
[2]  link   "Forgot password?"
[3]  button "Sign in"
[4]  button "Continue with Google"
[5]  button "Continue with Apple"
[6]  link   "Create an account"
[7]  button "Sign in with a passkey"
...
14 interactive elements
```
Small secondary line: also run on wikipedia.org (32 elements), duckduckgo.com (125), ixigo.com/flights (150).
Built with Playwright + 120 lines of Python/JS.

Notes:
This part is already built. The extractor opens a page in headless Chrome with Playwright, runs a small script inside the page, and prints the numbered list. On GitHub's login page it finds 14 elements: two inputs, the sign-in button, and so on. I ran it on Wikipedia, DuckDuckGo and ixigo as well. One limitation I found: some sites build input boxes out of plain divs with no semantics, so the extractor misses them. That is on my list.
(If asked for live demo: run the command in a terminal.)

## 12. Decision model

Diagram (synopsis Fig 4):
Input (mono): [CLS] type Delhi in origin [SEP] [1] input "Where from?"   — one pair per element i = 0…N
→ Pretrained encoder (MiniLM / DeBERTa) — borrowed, fine-tuned
→ three heads (ours):
  - Element head — scores every element, softmax → picks target t
  - Operation head — CLICK / TYPE / SELECT / SCROLL / DONE
  - Value head — start/end of the text to type, inside the instruction. Nothing generated.
→ Output (mono): { op: TYPE, target: 1, value: "Delhi", conf: 0.94 }

(Formulas removed from the slide on 2026-10-16 — Prakash not yet comfortable explaining them. Keep in notes only.)

Notes:
Inside DOMPilot. For each element we form a pair: the instruction, then the element line. A pretrained encoder, MiniLM or DeBERTa, turns each pair into a vector h. We do not train the encoder from scratch; we fine-tune it. On top we add three small heads that we design and train. The element head scores all elements and uses softmax to pick the target. The operation head picks click, type, select, scroll or done. The value head marks where the text to type starts and ends inside the instruction, so nothing is generated. Confidence is the product of the two probabilities. Training uses one combined loss over the three heads.

## 13. Methodology and training

Modules table:
| Module | What it does | Tool |
|---|---|---|
| DOM Extractor | Web page → numbered element list | Playwright |
| Dataset Preparation | Mind2Web → (instruction, elements, action) samples | Python |
| Decision Model | Encoder + 3 heads; training and inference | PyTorch, HuggingFace |
| Execution Engine | Performs the action, scrolls, reads the new page | Playwright |
| Planner Interface | Goal → steps; controls the loop | LLM API |

Pipeline (animated): Mind2Web dataset → Preprocess → Train (cloud GPU: Colab/Kaggle) → Checkpoint → Evaluate (test split) → Deploy (laptop CPU); dashed "tune" from Evaluate back to Preprocess.

Notes:
Five modules. The extractor, which exists. Dataset preparation converts Mind2Web into our format. The model in PyTorch and HuggingFace. The execution engine in Playwright. And the planner interface. Training runs on a free cloud GPU, Google Colab or Kaggle, because my laptop has no GPU. The finished model is small and runs on a normal laptop CPU.

## 14. Evaluation plan

| Metric | What it measures |
|---|---|
| Element Accuracy | correct element chosen |
| Operation F1 | correct action type and typed text |
| Step Success Rate | element and action both correct |
| Task Success Rate | whole task completed |
| Latency | ms per step on a laptop CPU vs baseline |

Baseline: a screenshot-based LLM agent on the same tasks. Mind2Web test splits: cross-task, cross-website, cross-domain.

Notes:
Evaluation uses the standard Mind2Web metrics. Element accuracy, operation F1, step success and task success. Plus latency, milliseconds per step on a CPU, compared with a screenshot-based agent on the same tasks. Mind2Web has three test splits of increasing difficulty: new tasks, new websites, new domains. I will report all three honestly.

## 15. Expected outcomes and status

Outcomes:
1. A trained browser decision model that runs on a normal CPU
2. Much lower time per step than screenshot-based agents
3. Structured actions with confidence scores; no text parsing
4. A working demo completing multi-step tasks on real websites

Status / roadmap (progress bar style):
Phase 0 Setup ✔ · Phase 1 DOM Extractor ✔ · Phase 2 Dataset prep (next) · Phase 3 Model + training · Phase 4 Evaluation · Phase 5 Runtime loop · Phase 6 Planner · Phase 7 Report + demo

Closing line: Thank you. Questions?

Notes:
Expected outcomes: a trained model on CPU, much lower time per step, structured output, and a working demo. Status: synopsis submitted, environment set up, DOM extractor working. Next is dataset preparation from Mind2Web, then training on Colab. Thank you. I am happy to take questions.

Q&A prep (notes only):
- Why not just use the Jev API? Project requirement is our own model; also Jev is closed and general, ours is browser-specific and open.
- Why not train from scratch? Language understanding needs huge data/compute; fine-tuning a pretrained encoder is standard and feasible for a student.
- Why no screenshots? Speed; and Mind2Web shows text element lists are enough for grounding.
- What if the page has hundreds of elements? Cap candidates by simple text overlap before the model.
- What about SCROLL? Mind2Web has no scroll labels; the execution engine scrolls the target into view automatically.
- Dataset size? ~2,350 tasks, 137 websites, 31 domains; each task has multiple steps.
- Hardware? Train on Colab/Kaggle free GPU; inference on laptop CPU.
- How is confidence used? Below a threshold, DOMPilot reports back to the planner instead of acting.

## References (last slide footer or notes)
Deng et al. 2023 Mind2Web (NeurIPS) · Zhou et al. 2024 WebArena (ICLR) · Zheng et al. 2024 SeeAct (ICML) · He et al. 2021 DeBERTa (ICLR) · Wang et al. 2020 MiniLM (NeurIPS) · TypeSafe AI 2026 Jev · Vaswani et al. 2017 Transformer · Kahneman 2011 · Playwright
