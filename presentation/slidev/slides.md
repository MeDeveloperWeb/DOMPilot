---
theme: default
title: DOMPilot
titleTemplate: '%s'
colorSchema: dark
aspectRatio: 16/9
canvasWidth: 980
transition: slide-left
fonts:
  sans: Inter
  mono: JetBrains Mono
drawings:
  persist: false
mdc: true
---

<div class="h-full flex flex-col items-center justify-center text-center">
  <img src="/LU_Logo.jpg" class="w-22 rounded-full mb-5" v-motion :initial="{ opacity: 0, scale: 0.6 }" :enter="{ opacity: 1, scale: 1, transition: { type: 'spring', stiffness: 160, damping: 14 } }" />
  <div class="kicker" v-motion :initial="{ opacity: 0 }" :enter="{ opacity: 1, transition: { delay: 300 } }">Minor Project · Department of Computer Science · University of Lucknow · Session 2026–27</div>
  <h1 class="!text-5xl !mb-2 !text-[#4CC38A]" v-motion :initial="{ opacity: 0, y: 24 }" :enter="{ opacity: 1, y: 0, transition: { type: 'spring', stiffness: 140, damping: 16, delay: 400 } }">DOMPilot</h1>
  <p class="!text-xl !leading-snug max-w-3xl" v-motion :initial="{ opacity: 0, y: 16 }" :enter="{ opacity: 1, y: 0, transition: { delay: 650 } }">A Lightweight Decision Model for Low-Latency Browser Automation by AI Agents</p>
  <div class="flex gap-16 mt-10 text-left" v-motion :initial="{ opacity: 0, y: 12 }" :enter="{ opacity: 1, y: 0, transition: { delay: 900 } }">
    <div>
      <div class="kicker !mb-1">Submitted by</div>
      <div class="!text-base">Prakash Chaurasia</div>
      <div class="muted !text-sm">Roll No. 2510015015011 · Enrollment No. 21101073</div>
    </div>
    <div>
      <div class="kicker !mb-1">Under the guidance of</div>
      <div class="!text-base">Prof. Dr. S. P. Kannojia</div>
      <div class="muted !text-sm">Professor</div>
    </div>
  </div>
</div>

<!--
Good morning. I am Prakash Chaurasia. My minor project is DOMPilot: a small, fast model that lets AI agents click and type on websites without taking screenshots. My guide is Prof. Dr. S. P. Kannojia. In the next 15 minutes I will show the problem, the idea, the design, and what I have built so far.
-->

---

<div class="kicker">Background</div>

# AI agents can already operate websites

<v-clicks>

- Search, fill forms, book tickets — on their own
- Almost all of them work the same way, every single step:

</v-clicks>

<div class="mt-8">
  <Flow clicks :items="[
    { label: 'Web page', kind: 'grey' },
    { label: 'Screenshot', kind: 'red' },
    { label: 'Vision LLM', kind: 'red' },
    { label: 'Text reply', kind: 'red' },
    { label: 'Parse', kind: 'red' },
    { label: 'Action', kind: 'grey' },
  ]" size="1.05rem" />
</div>

<v-click>
<div class="mt-3 ml-37 w-130 border-t-2 border-[#E5534B] pt-1 text-center red text-sm italic">seconds per step</div>
</v-click>

<div class="foot"><span>DOMPilot</span><span>2 / 15</span></div>

<!--
Today AI agents can use websites on their own: search, fill forms, book tickets. Almost all of them work in the same way. For every step they take a screenshot of the page, send the image to a large vision language model, the model writes a text answer like "click the search button", and then code parses that text into an action. This happens for every single click. Image processing plus word-by-word text generation means each step takes seconds.
-->

---

<div class="kicker">Problem statement</div>

# Screenshot-based agents are

<div class="grid grid-cols-3 gap-5 mt-6">
  <div v-click><div class="card" v-motion :initial="{ opacity: 0, y: 30 }" :enter="{ opacity: 1, y: 0, transition: { type: 'spring', stiffness: 200, damping: 18 } }">
    <div class="n">01</div>
    <h2 class="red">Slow</h2>
    <p class="!text-base">Image encoding + text generation at every step</p>
  </div></div>
  <div v-click><div class="card" v-motion :initial="{ opacity: 0, y: 30 }" :enter="{ opacity: 1, y: 0, transition: { type: 'spring', stiffness: 200, damping: 18, delay: 80 } }">
    <div class="n">02</div>
    <h2 class="red">Costly</h2>
    <p class="!text-base">A large model is called for every click</p>
  </div></div>
  <div v-click><div class="card" v-motion :initial="{ opacity: 0, y: 30 }" :enter="{ opacity: 1, y: 0, transition: { type: 'spring', stiffness: 200, damping: 18, delay: 160 } }">
    <div class="n">03</div>
    <h2 class="red">Brittle</h2>
    <p class="!text-base">Text reply must be parsed; it can be malformed</p>
  </div></div>
</div>

<v-click>
<div class="mt-10 p-4 border-l-4 border-[#4CC38A] bg-[#1A2029] rounded-r-lg">
  <p class="!m-0 !text-lg">We need a <span class="green">fast</span>, <span class="green">cheap</span>, <span class="green">reliable</span> component that turns a step instruction into a browser action.</p>
</div>
</v-click>

<div class="foot"><span>DOMPilot</span><span>3 / 15</span></div>

<!--
So the problem has three parts. Slow, because of images and text generation at every step. Costly, because a big model is called for every click. Brittle, because the model's text reply has to be parsed, and sometimes it is wrong or in the wrong format. What we need is a small component that takes one step instruction and returns one browser action, fast and reliably.
-->

---

<div class="kicker">The idea</div>

# Fast thinking for simple steps

<div class="grid grid-cols-2 gap-6 mt-4">
  <div v-click><div class="card !border-[#5B9CF6]" v-motion :initial="{ opacity: 0, x: -30 }" :enter="{ opacity: 1, x: 0, transition: { type: 'spring', stiffness: 180, damping: 18 } }">
    <div class="kicker blue">System 2 — slow, deliberate</div>
    <h2>LLM Planner</h2>
    <p class="!text-base">Reasons once per task.</p>
    <p class="mono !text-sm muted">"Search flights Delhi → Mumbai"<br>→ step 1, step 2, step 3 …</p>
  </div></div>
  <div v-click><div class="card !border-[#4CC38A]" v-motion :initial="{ opacity: 0, x: 30 }" :enter="{ opacity: 1, x: 0, transition: { type: 'spring', stiffness: 180, damping: 18 } }">
    <div class="kicker green">System 1 — fast, automatic</div>
    <h2>DOMPilot</h2>
    <p class="!text-base">One forward pass per step.</p>
    <p class="mono !text-sm muted">"type Delhi into origin"<br>→ { op: TYPE, target: 1, value: "Delhi" }</p>
  </div></div>
</div>

<v-click>
<p class="mt-8 muted !text-sm">Kahneman, <i>Thinking, Fast and Slow</i> (2011). Inspired by TypeSafe AI's <b>Jev</b> — closed, general-purpose. We build an open, browser-only one.</p>
</v-click>

<div class="foot"><span>DOMPilot</span><span>4 / 15</span></div>

<!--
The idea comes from psychology. Kahneman describes two modes of thinking: System 2 is slow and deliberate, System 1 is fast and automatic. Most steps in web automation are simple: pick the right button, type in the right box. They do not need slow reasoning. So we split the work. A large language model still plans the task, once. And a small fast model, DOMPilot, does each step. TypeSafe AI's Jev showed this System-1 idea works for typed decisions, but Jev is closed source and general purpose. DOMPilot is our own open model, built only for the browser.
-->

---

<div class="kicker">Comparison of one step</div>

# One step, two ways

<div class="mt-2">
  <div class="muted !text-sm mb-2">(a) Screenshot-based agent</div>
  <Flow :items="[
    { label: 'Web page', kind: 'grey' },
    { label: 'Screenshot', kind: 'red' },
    { label: 'Vision LLM', kind: 'red' },
    { label: 'Text reply', kind: 'red' },
    { label: 'Parse', kind: 'red' },
    { label: 'Action', kind: 'grey' },
  ]" size="0.98rem" />
  <div class="ml-33 w-120 border-t border-[#E5534B] mt-2 pt-1 text-center red text-xs italic">slow: image + token-by-token text</div>
</div>

<v-click>
<div class="mt-7">
  <div class="muted !text-sm mb-2">(b) DOMPilot (proposed)</div>
  <Flow :items="[
    { label: 'Web page', kind: 'grey' },
    { label: 'Element list', kind: 'amber' },
    { label: 'DOMPilot: one forward pass', kind: 'green' },
    { label: 'Typed action', kind: 'grey' },
  ]" size="0.98rem" />
  <div class="ml-64 w-66 border-t border-[#4CC38A] mt-2 pt-1 text-center green text-xs italic">fast: no image, no text generation</div>
</div>
</v-click>

<v-click>
<div class="mt-6 w-full">
  <Typed text='{ "op": "TYPE", "target": 1, "value": "Delhi", "confidence": 0.94 }' />
</div>
</v-click>

<div class="foot"><span>DOMPilot</span><span>5 / 15</span></div>

<!--
Here is one step done two ways. Top: the screenshot agent, five stages, two of them heavy. Bottom: DOMPilot. The page is turned into a short text list of elements, the model reads it in one pass, and outputs a typed action: operation, target element number, the value to type, and a confidence score. No image. No generated text. Nothing to parse.
-->

---

<div class="kicker">Objectives</div>

# Five objectives

<ol class="mt-4 !text-lg space-y-2">
  <li v-click>Design a <b>compact text representation</b> of a web page's interactive elements</li>
  <li v-click>Build and train a <b>small model</b> that predicts the action, the target element and the text to type</li>
  <li v-click>Return <b>typed decisions with confidence scores</b> instead of generated text</li>
  <li v-click>Connect the model to an <b>LLM planner</b> in a planner–executor loop</li>
  <li v-click>Measure <b>accuracy and speed</b> against a screenshot-based agent</li>
</ol>

<div class="foot"><span>DOMPilot</span><span>6 / 15</span></div>

<!--
Five objectives. One, a compact text form of the page. Two, a small trained model that predicts action, target and text. Three, typed output with confidence instead of free text. Four, connect it to an LLM planner in a loop. Five, measure accuracy and speed against a screenshot-based agent.
-->

---

<div class="kicker">Literature review</div>

# What exists

<ul class="mt-2 !text-base space-y-1">
  <li v-click><b class="purple">Mind2Web</b> <span class="muted">Deng et al., NeurIPS 2023</span> — 2,000+ real tasks on 137 websites; a small encoder can rank page elements before a large model acts</li>
  <li v-click><b class="purple">WebArena</b> <span class="muted">Zhou et al., ICLR 2024</span> — realistic environment for testing web agents</li>
  <li v-click><b class="purple">SeeAct</b> <span class="muted">Zheng et al., ICML 2024</span> — <i>grounding</i> (finding the right element) is the main weakness of screenshot agents</li>
  <li v-click><b class="purple">MiniLM</b> <span class="muted">Wang et al., 2020</span> / <b class="purple">DeBERTa</b> <span class="muted">He et al., 2021</span> — small pretrained text encoders built on the Transformer (Vaswani et al., 2017)</li>
  <li v-click><b class="purple">Jev</b> <span class="muted">TypeSafe AI, 2026</span> — typed, calibrated decisions without text generation; proprietary</li>
</ul>

<v-click>
<div class="mt-6 p-3 border-l-4 border-[#F2A541] bg-[#1A2029] rounded-r-lg">
  <p class="!m-0 !text-base"><b class="amber">Gap:</b> no open model does grounding + action choice in one fast pass on a normal CPU.</p>
</div>
</v-click>

<div class="foot"><span>DOMPilot</span><span>7 / 15</span></div>

<!--
Related work. Mind2Web gives us the dataset: over two thousand real tasks on 137 websites, and it showed that a small encoder can rank page elements. WebArena is a test environment. SeeAct found that the main weakness of screenshot agents is grounding, which means finding the correct element. MiniLM and DeBERTa are small pretrained encoders we can fine-tune. Jev proves typed decisions work, but is closed. The gap: no open model does grounding and action choice in one fast pass on a CPU.
-->

---

<div class="kicker">Literature review</div>

# Comparison with existing approaches

<table class="mt-4">
  <thead><tr><th>Approach</th><th>Input</th><th>Output</th><th>Open</th><th>Runs on CPU</th></tr></thead>
  <tbody>
    <tr v-click><td>Screenshot agents <span class="muted">(SeeAct)</span></td><td>Image</td><td>Text</td><td>Partly</td><td class="red">No</td></tr>
    <tr v-click><td>MindAct <span class="muted">(Mind2Web)</span></td><td>HTML</td><td>Ranking + text</td><td>Yes</td><td class="red">No</td></tr>
    <tr v-click><td>Jev</td><td>Typed schema</td><td>Typed decision</td><td class="red">No</td><td>—</td></tr>
    <tr v-click class="hi"><td>DOMPilot (proposed)</td><td>Element list</td><td>Typed decision</td><td>Yes</td><td>Yes</td></tr>
  </tbody>
</table>

<div class="foot"><span>DOMPilot</span><span>8 / 15</span></div>

<!--
This table sums it up. Screenshot agents take images and give text. MindAct takes HTML, ranks elements, then still uses a big model. Jev gives typed decisions but is closed. DOMPilot: element list in, typed decision out, open, and runs on a CPU.
-->

---

<div class="kicker">Proposed system</div>

# System architecture

<div class="h-100 mt-1">
  <Arch />
</div>

<div class="foot"><span>DOMPilot</span><span>9 / 15</span></div>

<!--
The full system. The user gives a goal. The LLM planner splits it into step instructions. Each instruction goes to DOMPilot together with the element list from the DOM extractor. DOMPilot returns a typed action. The execution engine, built on Playwright, performs it in Chrome. Then the page is read again and the next step runs, until the model says DONE or the planner stops. Two layers: the planner thinks, DOMPilot acts.
-->

---

<div class="kicker">Proposed system</div>

# Page representation

<div class="grid grid-cols-[1.25fr_auto_1fr] gap-5 items-center mt-3">
  <div v-motion :initial="{ opacity: 0, x: -20 }" :enter="{ opacity: 1, x: 0 }">
    <div class="muted !text-sm mb-1">Raw HTML</div>

```html
<div class="hdr"><nav>
  <a href="/">Home</a>
</nav></div>
<div class="row col-6 mt-3">
  <input id="src" placeholder="Where from?">
  <input id="dst" placeholder="Where to?">
  <button class="btn">Search</button>
</div>
```

  </div>
  <div v-click class="flex flex-col items-center">
    <span class="muted text-xs italic mb-1">extract</span>
    <svg width="54" height="16" viewBox="0 0 54 16"><path d="M0 8 H46 M40 2 L50 8 L40 14" fill="none" stroke="#8B98A5" stroke-width="1.8" stroke-linecap="round"/></svg>
  </div>
  <div v-click>
    <div class="amber !text-sm mb-1">Model input</div>

```text
[0] link   "Home"
[1] input  "Where from?"
[2] input  "Where to?"
[3] button "Search"
```

  </div>
</div>

<v-click>
<p class="mt-5 !text-base muted">Layout code dropped. Only <b class="text-[#E6EDF3]">visible interactive elements</b> kept. Each = <span class="mono">index, role, label</span>. Thousands of nodes → a few dozen lines.</p>
</v-click>

<div class="foot"><span>DOMPilot</span><span>10 / 15</span></div>

<!--
How the page is represented. Raw HTML is mostly layout. The DOM extractor keeps only visible interactive elements: links, buttons, inputs, dropdowns. Each becomes one line: index, role, label. The label is the visible text, or the placeholder, or the aria-label. A page with thousands of HTML nodes becomes a few dozen short lines. That is all the model reads.
-->

---

<div class="flex items-center gap-3">
  <div class="kicker !mb-0">Demo</div>
  <span class="badge">Phase 1 — working</span>
</div>

# DOM Extractor on a real page

<div class="mono !text-sm muted mb-3">$ python dompilot/extractor.py https://github.com/login</div>

<div class="grid grid-cols-[1.05fr_1fr] gap-5 items-start">
  <img src="/demo_github.png" class="rounded-lg border border-[#263040] w-full" v-motion :initial="{ opacity: 0, y: 12 }" :enter="{ opacity: 1, y: 0 }" />
  <div v-click>
    <Typed :speed="12" :delay="200" text='[0]  input  "Username or email address"
[1]  input  "Password"
[2]  link   "Forgot password?"
[3]  button "Sign in"
[4]  button "Continue with Google"
[5]  button "Continue with Apple"
[6]  link   "Create an account"
[7]  button "Sign in with a passkey"
...
14 interactive elements' />
  </div>
</div>

<v-click>
<p class="mt-3 !text-sm muted">Also run on wikipedia.org (32 elements), duckduckgo.com (125), ixigo.com/flights (150). Built with Playwright + ~120 lines of Python/JS.</p>
</v-click>

<div class="foot"><span>DOMPilot</span><span>11 / 15</span></div>

<!--
This part is already built. The extractor opens a page in headless Chrome with Playwright, runs a small script inside the page, and prints the numbered list. On GitHub's login page it finds 14 elements: two inputs, the sign-in button, and so on. I ran it on Wikipedia, DuckDuckGo and ixigo as well. One limitation I found: some sites build input boxes out of plain divs with no semantics, so the extractor misses them. That is on my list.
(If asked for live demo: run the command in a terminal.)
-->

---

<div class="kicker">Proposed system</div>

# Decision model

<div class="grid grid-cols-[1.6fr_1fr] gap-6 mt-1">
  <ModelDiagram />
  <div v-click class="card !p-4 self-start">
    <div class="kicker">Formulas</div>
    <div class="mono !text-sm space-y-2 leading-relaxed">
      <div>h<sub>i</sub> = Enc([CLS] q [SEP] e<sub>i</sub>)</div>
      <div>p(i) = softmax(wᵀ h<sub>i</sub>)</div>
      <div>t = argmax<sub>i</sub> p(i)</div>
      <div>confidence = p(t) · p(op)</div>
      <div>L = L<sub>elem</sub> + λ₁ L<sub>op</sub> + λ₂ L<sub>span</sub></div>
    </div>
  </div>
</div>

<div class="foot"><span>DOMPilot</span><span>12 / 15</span></div>

<!--
Inside DOMPilot. For each element we form a pair: the instruction, then the element line. A pretrained encoder, MiniLM or DeBERTa, turns each pair into a vector h. We do not train the encoder from scratch; we fine-tune it. On top we add three small heads that we design and train. The element head scores all elements and uses softmax to pick the target. The operation head picks click, type, select, scroll or done. The value head marks where the text to type starts and ends inside the instruction, so nothing is generated. Confidence is the product of the two probabilities. Training uses one combined loss over the three heads.
-->

---

<div class="kicker">Methodology</div>

# Modules and training pipeline

<table class="!text-sm mt-1">
  <thead><tr><th>Module</th><th>What it does</th><th>Tool</th></tr></thead>
  <tbody>
    <tr v-click><td>DOM Extractor <span class="badge !text-xs !py-0 ml-1">built</span></td><td>Web page → numbered element list</td><td>Playwright</td></tr>
    <tr v-click><td>Dataset Preparation</td><td>Mind2Web → (instruction, elements, action) samples</td><td>Python</td></tr>
    <tr v-click><td>Decision Model</td><td>Encoder + 3 heads; training and inference</td><td>PyTorch, HuggingFace</td></tr>
    <tr v-click><td>Execution Engine</td><td>Performs the action, scrolls, reads the new page</td><td>Playwright</td></tr>
    <tr v-click><td>Planner Interface</td><td>Goal → steps; controls the loop</td><td>LLM API</td></tr>
  </tbody>
</table>

<div class="mt-6">
  <Flow clicks :items="[
    { label: 'Mind2Web', sub: 'dataset', kind: 'purple' },
    { label: 'Preprocess', sub: 'training samples', kind: 'purple' },
    { label: 'Train', sub: 'cloud GPU · Colab / Kaggle', kind: 'green' },
    { label: 'Checkpoint', sub: 'saved weights', kind: 'green' },
    { label: 'Evaluate', sub: 'test split', kind: 'blue' },
    { label: 'Deploy', sub: 'laptop CPU', kind: 'amber' },
  ]" size="0.9rem" />
</div>

<div class="foot"><span>DOMPilot</span><span>13 / 15</span></div>

<!--
Five modules. The extractor, which exists. Dataset preparation converts Mind2Web into our format. The model in PyTorch and HuggingFace. The execution engine in Playwright. And the planner interface. Training runs on a free cloud GPU, Google Colab or Kaggle, because my laptop has no GPU. The finished model is small and runs on a normal laptop CPU.
-->

---

<div class="kicker">Evaluation plan</div>

# How we will measure it

<table class="mt-3">
  <thead><tr><th>Metric</th><th>What it measures</th></tr></thead>
  <tbody>
    <tr v-click><td>Element Accuracy</td><td>correct element chosen</td></tr>
    <tr v-click><td>Operation F1</td><td>correct action type and typed text</td></tr>
    <tr v-click><td>Step Success Rate</td><td>element <b>and</b> action both correct</td></tr>
    <tr v-click><td>Task Success Rate</td><td>whole task completed</td></tr>
    <tr v-click class="hi"><td>Latency</td><td>ms per step on a laptop CPU vs baseline</td></tr>
  </tbody>
</table>

<v-click>
<div class="grid grid-cols-2 gap-5 mt-6">
  <div class="card !p-3"><div class="kicker !mb-1">Baseline</div><p class="!m-0 !text-base">A screenshot-based LLM agent on the same tasks</p></div>
  <div class="card !p-3"><div class="kicker !mb-1">Mind2Web test splits</div><p class="!m-0 !text-base">cross-task · cross-website · cross-domain</p></div>
</div>
</v-click>

<div class="foot"><span>DOMPilot</span><span>14 / 15</span></div>

<!--
Evaluation uses the standard Mind2Web metrics. Element accuracy, operation F1, step success and task success. Plus latency, milliseconds per step on a CPU, compared with a screenshot-based agent on the same tasks. Mind2Web has three test splits of increasing difficulty: new tasks, new websites, new domains. I will report all three honestly.
-->

---

<div class="kicker">Expected outcomes and status</div>

# Where this is going

<ol class="mt-2 !text-base space-y-1">
  <li v-click>A trained browser decision model that runs on a normal CPU</li>
  <li v-click>Much lower time per step than screenshot-based agents</li>
  <li v-click>Structured actions with confidence scores; no text parsing</li>
  <li v-click>A working demo completing multi-step tasks on real websites</li>
</ol>

<v-click>
<div class="mt-8">
  <div class="kicker">Status</div>
  <Roadmap />
</div>
</v-click>

<v-click>
<div class="mt-10 text-center">
  <p class="!text-2xl !m-0">Thank you. <span class="green">Questions?</span></p>
</div>
</v-click>

<div class="foot"><span>Deng 2023 · Zhou 2024 · Zheng 2024 · He 2021 · Wang 2020 · TypeSafe AI 2026 · Vaswani 2017 · Kahneman 2011 · Playwright</span><span>15 / 15</span></div>

<!--
Expected outcomes: a trained model on CPU, much lower time per step, structured output, and a working demo. Status: synopsis submitted, environment set up, DOM extractor working. Next is dataset preparation from Mind2Web, then training on Colab. Thank you. I am happy to take questions.

Q&A prep:
- Why not just use the Jev API? Project requirement is our own model; also Jev is closed and general, ours is browser-specific and open.
- Why not train from scratch? Language understanding needs huge data/compute; fine-tuning a pretrained encoder is standard and feasible for a student.
- Why no screenshots? Speed; and Mind2Web shows text element lists are enough for grounding.
- What if the page has hundreds of elements? Cap candidates by simple text overlap before the model.
- What about SCROLL? Mind2Web has no scroll labels; the execution engine scrolls the target into view automatically.
- Dataset size? ~2,350 tasks, 137 websites, 31 domains; each task has multiple steps.
- Hardware? Train on Colab/Kaggle free GPU; inference on laptop CPU.
- How is confidence used? Below a threshold, DOMPilot reports back to the planner instead of acting.
-->
