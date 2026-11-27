// Builds DOMPilot.pptx — dark theme, native PowerPoint animations.
// Run: node build.js
const pptxgen = require("@bapunhansdah/pptxgenjs");
const path = require("path");
const fs = require("fs");
const JSZip = require("jszip");

const SKILL = "C:/Users/Acer/.claude/skills/synced/017fd8a5-8a56-4b30-bb8e-990f3a6f225b_50601894-d22e-4459-b0fc-0bd919ec4b5e/pptx";
const { applyTheme } = require(path.join(SKILL, "scripts/apply_theme.js"));

const OUT = path.join(__dirname, "..", "DOMPilot.pptx");
const ASSETS = path.join(__dirname, "..", "assets");
const LOGO = path.join(__dirname, "..", "..", "synopsis", "LU_Logo.jpg");

// ---------- palette ----------
const P = {
  bg: "0F1419", surface: "1A2029", box: "232B36", text: "E6EDF3", muted: "8B98A5",
  green: "4CC38A", blue: "5B9CF6", amber: "F2A541", purple: "B48CF2", red: "E5534B", line: "5C6775",
};
const THEME = {
  name: "DOMPilot Dark",
  headFontFace: "Calibri", bodyFontFace: "Calibri",
  colors: {
    dk1: P.text, lt1: P.bg, dk2: P.muted, lt2: P.surface,
    accent1: P.green, accent2: P.blue, accent3: P.amber, accent4: P.purple, accent5: P.red, accent6: P.line,
    hlink: P.blue, folHlink: P.purple,
  },
};
const MONO = "Consolas";

const pres = new pptxgen();
pres.layout = "LAYOUT_16x9"; // 10 x 5.625 in
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.author = "Prakash Chaurasia";
pres.title = "DOMPilot";
pres.subject = "Minor project presentation";
const C = pres.SchemeColor;

// ---------- layouts ----------
pres.defineSlideMaster({
  title: "TITLE", background: { color: P.bg },
  objects: [],
});
pres.defineSlideMaster({
  title: "CONTENT", background: { color: P.bg },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.5, y: 0.3, w: 9.0, h: 0.7, fontSize: 28, bold: true, color: C.text1, margin: 0, valign: "middle" }, text: "" } },
    { text: { text: "DOMPilot · Prakash Chaurasia · University of Lucknow", options: { x: 0.5, y: 5.2, w: 6, h: 0.3, fontSize: 9, color: C.text2, margin: 0, isTextBox: true } } },
  ],
  slideNumber: { x: 9.0, y: 5.2, w: 0.5, h: 0.3, fontSize: 9, color: P.muted, align: "right" },
});

// ---------- animation registry ----------
// The fork's own timing output is broken (every effect delay 0, every group auto-start), so
// animations are stripped from the pptxgenjs calls and recorded here; the post-process step
// writes a correct <p:timing> per slide, resolving each shape by its objectName.
const ANIM = {};            // slideNo -> [{ name, type, trigger, duration, delay, direction }]
let slideNo = 0;
function wrap(slide) {
  const no = ++slideNo;
  ANIM[no] = [];
  for (const fn of ["addText", "addShape", "addImage", "addTable"]) {
    const orig = slide[fn].bind(slide);
    slide[fn] = (a, b) => {
      const opts = fn === "addShape" ? b : (b || a);
      if (opts && opts.animation) {
        if (!opts.objectName) throw new Error(`animated shape without objectName on slide ${no}`);
        ANIM[no].push({ name: opts.objectName, ...opts.animation });
        delete opts.animation;
      }
      return fn === "addShape" ? orig(a, b) : orig(a, b);
    };
  }
  return slide;
}

// ---------- helpers ----------
// fresh animation object every call (pptxgenjs mutates options)
const anim = (type, trigger = "afterPrevious", extra = {}) => ({ type, trigger, duration: 500, ...extra });
const fade = (trigger = "afterPrevious", extra = {}) => anim("fadein", trigger, extra);
// user feedback 2026-10-10: no fly-in boxes; everything that used to fly now fades.
const fly = (_direction, trigger = "afterPrevious", extra = {}) => anim("fadein", trigger, extra);
const wipe = (direction, trigger = "afterPrevious", extra = {}) => anim("wipe", trigger, { direction, ...extra });

let nameCounter = 0;
const nm = (s) => `${s}-${++nameCounter}`;

function box(slide, { x, y, w, h, text, fill = P.box, line = P.line, color = P.text, fontSize = 14, bold = false, mono = false, align = "center", animation, sub, name }) {
  const runs = sub
    ? [{ text, options: { fontSize, bold, color, breakLine: true } }, { text: sub, options: { fontSize: fontSize - 4, color: P.muted } }]
    : text;
  slide.addText(runs, {
    x, y, w, h, shape: pres.shapes.ROUNDED_RECTANGLE, rectRadius: 0.06,
    fill: { color: fill }, line: { color: line, width: 1 },
    fontSize, bold, color, align, valign: "middle", margin: 4,
    fontFace: mono ? MONO : undefined, isTextBox: true, objectName: name || nm("box"),
    animation,
  });
}

function arrow(slide, { x1, y1, x2, y2, color = P.line, animation, dashed = false, name }) {
  const x = Math.min(x1, x2), y = Math.min(y1, y2);
  const w = Math.abs(x2 - x1), h = Math.abs(y2 - y1);
  slide.addShape(pres.shapes.LINE, {
    x, y, w, h, flipH: x2 < x1, flipV: y2 < y1,
    line: { color, width: 1.5, endArrowType: "triangle", dashType: dashed ? "dash" : "solid" },
    objectName: name || nm("arrow"), animation,
  });
}

function label(slide, { x, y, w, h = 0.3, text, color = P.muted, fontSize = 11, italic = false, align = "left", bold = false, mono = false, animation, name, valign = "top" }) {
  slide.addText(text, { x, y, w, h, fontSize, color, italic, bold, align, valign, margin: 0, isTextBox: true, fontFace: mono ? MONO : undefined, objectName: name || nm("label"), animation });
}

function bullets(slide, items, { x, y, w, h, fontSize = 16, color = P.text, animation, name, paraSpaceAfter = 8 }) {
  const runs = items.map((t, i) => ({ text: t, options: { bullet: true, breakLine: i < items.length - 1, paraSpaceAfter } }));
  slide.addText(runs, { x, y, w, h, fontSize, color, valign: "top", margin: 0, isTextBox: true, objectName: name || nm("bullets"), animation });
}

function content(title, section) {
  const s = wrap(pres.addSlide({ masterName: "CONTENT", sectionTitle: section }));
  s.addText(title, { placeholder: "title" });
  return s;
}

function notes(slide, text) { slide.addNotes(text.trim()); }

// =====================================================================
pres.addSection({ title: "Introduction" });

// ---------- 1. Title ----------
{
  const s = wrap(pres.addSlide({ masterName: "TITLE", sectionTitle: "Introduction" }));
  s.addImage({ path: LOGO, x: 4.5, y: 0.35, w: 1.0, h: 1.0, objectName: "logo", animation: anim("zoom", "withPrevious", { duration: 600 }) });
  label(s, { x: 0.5, y: 1.45, w: 9, h: 0.3, text: "UNIVERSITY OF LUCKNOW · DEPARTMENT OF COMPUTER SCIENCE", fontSize: 11, color: P.muted, align: "center", animation: fade() });
  label(s, { x: 0.5, y: 1.95, w: 9, h: 0.8, text: "DOMPilot", fontSize: 54, bold: true, color: P.green, align: "center", valign: "middle", animation: anim("floatin", "afterPrevious", { duration: 700 }) });
  label(s, { x: 0.8, y: 2.8, w: 8.4, h: 0.7, text: "A Lightweight Decision Model for Low-Latency Browser Automation by AI Agents", fontSize: 20, color: P.text, align: "center", valign: "middle", animation: fade() });
  label(s, { x: 0.5, y: 3.55, w: 9, h: 0.3, text: "Minor Project · Session 2026–27", fontSize: 12, color: P.muted, align: "center", animation: fade() });

  s.addText([
    { text: "Submitted by", options: { fontSize: 10, color: P.muted, breakLine: true } },
    { text: "Prakash Chaurasia", options: { fontSize: 15, bold: true, color: P.text, breakLine: true } },
    { text: "Roll No. 2510015015011", options: { fontSize: 11, color: P.muted, breakLine: true } },
    { text: "Enrollment No. 21101073", options: { fontSize: 11, color: P.muted } },
  ], { x: 0.9, y: 4.1, w: 4, h: 1.1, margin: 0, valign: "top", isTextBox: true, objectName: "submitted-by", animation: fly("left") });
  s.addText([
    { text: "Under the guidance of", options: { fontSize: 10, color: P.muted, breakLine: true } },
    { text: "Prof. Dr. S. P. Kannojia", options: { fontSize: 15, bold: true, color: P.text, breakLine: true } },
    { text: "Professor, Department of Computer Science", options: { fontSize: 11, color: P.muted } },
  ], { x: 5.1, y: 4.1, w: 4, h: 1.1, margin: 0, valign: "top", align: "right", isTextBox: true, objectName: "guide", animation: fly("right", "withPrevious") });
  notes(s, `
Good morning. I am Prakash Chaurasia. My minor project is DOMPilot: a small, fast model that lets AI agents click and type on websites without taking screenshots. My guide is Prof. Dr. S. P. Kannojia. In the next 15 minutes I will show the problem, the idea, the design, and what I have built so far.`);
}

// ---------- 2. Agents today ----------
{
  const s = content("AI agents can already operate websites", "Introduction");
  bullets(s, [
    "Search, fill forms, book tickets — on their own",
    "Almost all of them work the same way, at every single step:",
  ], { x: 0.5, y: 1.2, w: 9, h: 1.0, animation: fade("onClick") });

  const steps = [["Web page", P.box, P.line], ["Screenshot", P.box, P.red], ["Vision LLM", P.box, P.red], ["Text reply", P.box, P.red], ["Parse", P.box, P.red], ["Action", P.box, P.line]];
  const bw = 1.35, gap = 0.18, x0 = 0.5, y = 2.6;
  steps.forEach(([t, f, l], i) => {
    const x = x0 + i * (bw + gap);
    box(s, { x, y, w: bw, h: 0.75, text: t, fill: f, line: l, fontSize: 14, animation: fly("left", i === 0 ? "onClick" : "afterPrevious", { duration: 350 }) });
    if (i < steps.length - 1) arrow(s, { x1: x + bw, y1: y + 0.375, x2: x + bw + gap, y2: y + 0.375, animation: fade("withPrevious", { duration: 200 }) });
  });
  // brace-ish underline for the slow part
  const sx = x0 + 1 * (bw + gap), ex = x0 + 4 * (bw + gap) + bw;
  s.addShape(pres.shapes.LINE, { x: sx, y: 3.55, w: ex - sx, h: 0, line: { color: P.red, width: 1.5 }, objectName: "slow-line", animation: wipe("left", "onClick") });
  label(s, { x: sx, y: 3.65, w: ex - sx, h: 0.4, text: "image processing + token-by-token text generation → seconds per step", fontSize: 13, italic: true, color: P.red, align: "center", animation: fade() });
  label(s, { x: 0.5, y: 4.4, w: 9, h: 0.5, text: "One large model call per click.", fontSize: 18, bold: true, color: P.text, align: "left", animation: fade("onClick") });
  notes(s, `
Today AI agents can use websites on their own: search, fill forms, book tickets. Almost all of them work in the same way. For every step they take a screenshot of the page, send the image to a large vision language model, the model writes a text answer like "click the search button", and then code parses that text into an action. This happens for every single click. Image processing plus word-by-word text generation means each step takes seconds.`);
}

// ---------- 3. Problem ----------
{
  const s = content("Problem", "Introduction");
  const cards = [
    ["Slow", "Image encoding + text generation at every step", P.red],
    ["Costly", "A large model is called for every click", P.amber],
    ["Brittle", "The text reply must be parsed — it can be malformed", P.purple],
  ];
  cards.forEach(([h, d, c], i) => {
    const x = 0.5 + i * 3.1;
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y: 1.3, w: 2.8, h: 2.4, rectRadius: 0.08, fill: { color: P.surface }, line: { color: c, width: 1.5 }, objectName: `card-${h}`, animation: fly("bottom", "onClick", { duration: 450 }) });
    label(s, { x: x + 0.25, y: 1.5, w: 2.3, h: 0.7, text: h, fontSize: 30, bold: true, color: c, animation: fade("withPrevious") });
    label(s, { x: x + 0.25, y: 2.3, w: 2.3, h: 1.2, text: d, fontSize: 15, color: P.text, animation: fade("withPrevious") });
  });
  s.addText([
    { text: "Needed: ", options: { bold: true, color: P.green } },
    { text: "a fast, cheap and reliable component that turns a step instruction into a browser action." },
  ], { x: 0.5, y: 4.1, w: 9, h: 0.8, fontSize: 18, color: P.text, margin: 0, valign: "middle", isTextBox: true, objectName: "needed", animation: fade("onClick") });
  notes(s, `
So the problem has three parts. Slow, because of images and text generation at every step. Costly, because a big model is called for every click. Brittle, because the model's text reply has to be parsed, and sometimes it is wrong or in the wrong format. What we need is a small component that takes one step instruction and returns one browser action, fast and reliably.`);
}

// ---------- 4. Idea ----------
pres.addSection({ title: "Idea" });
{
  const s = content("The idea: fast thinking for simple steps", "Idea");
  const col = (x, c, tag, title, lines, animation) => {
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y: 1.2, w: 4.4, h: 3.0, rectRadius: 0.08, fill: { color: P.surface }, line: { color: c, width: 1.5 }, objectName: nm("col"), animation });
    label(s, { x: x + 0.3, y: 1.35, w: 3.8, h: 0.3, text: tag, fontSize: 11, color: c, bold: true, animation: fade("withPrevious") });
    label(s, { x: x + 0.3, y: 1.65, w: 3.8, h: 0.5, text: title, fontSize: 24, bold: true, color: P.text, animation: fade("withPrevious") });
    bullets(s, lines, { x: x + 0.3, y: 2.25, w: 3.8, h: 1.9, fontSize: 14, animation: fade("withPrevious") });
  };
  col(0.5, P.blue, "SYSTEM 2 — SLOW, DELIBERATE", "LLM Planner",
    ["Reasons once per task", "\"Search flights Delhi → Mumbai\"  →  list of steps", "Any large model via API"], fly("left", "onClick"));
  col(5.1, P.green, "SYSTEM 1 — FAST, AUTOMATIC", "DOMPilot",
    ["One forward pass per step", "\"type Delhi into origin\"  →  typed action", "Small encoder, runs on a laptop CPU"], fly("right", "onClick"));
  label(s, { x: 0.5, y: 4.4, w: 9, h: 0.6, text: "Kahneman, Thinking Fast and Slow. Inspired by TypeSafe AI's Jev (closed, general-purpose) — DOMPilot is open and browser-only.", fontSize: 12, italic: true, color: P.muted, animation: fade("onClick") });
  notes(s, `
The idea comes from psychology. Kahneman describes two modes of thinking: System 2 is slow and deliberate, System 1 is fast and automatic. Most steps in web automation are simple: pick the right button, type in the right box. They do not need slow reasoning. So we split the work. A large language model still plans the task, once. And a small fast model, DOMPilot, does each step. TypeSafe AI's Jev showed this System-1 idea works for typed decisions, but Jev is closed source and general purpose. DOMPilot is our own open model, built only for the browser.`);
}

// ---------- 5. One step, two ways ----------
{
  const s = content("One step, two ways", "Idea");
  const row = (y, tag, items, tagColor, first) => {
    label(s, { x: 0.5, y: y - 0.35, w: 6, h: 0.3, text: tag, fontSize: 12, bold: true, color: tagColor, animation: fade(first ? "onClick" : "afterPrevious") });
    let x = 0.5;
    items.forEach(([t, w, lc], i) => {
      box(s, { x, y, w, h: 0.7, text: t, line: lc, fontSize: 13, animation: fly("left", "afterPrevious", { duration: 300 }) });
      if (i < items.length - 1) arrow(s, { x1: x + w, y1: y + 0.35, x2: x + w + 0.2, y2: y + 0.35, animation: fade("withPrevious", { duration: 150 }) });
      x += w + 0.2;
    });
    return x;
  };
  row(1.45, "(a)  SCREENSHOT-BASED AGENT", [["Web page", 1.3, P.line], ["Screenshot", 1.3, P.red], ["Vision LLM", 1.3, P.red], ["Text reply", 1.3, P.red], ["Parse", 1.3, P.red], ["Action", 1.3, P.line]], P.red, true);
  label(s, { x: 2.0, y: 2.2, w: 6, h: 0.3, text: "slow: image + token-by-token text", fontSize: 12, italic: true, color: P.red, align: "center", animation: fade() });

  row(3.0, "(b)  DOMPILOT (PROPOSED)", [["Web page", 1.3, P.line], ["Element list", 1.5, P.amber], ["DOMPilot — one forward pass", 3.3, P.green], ["Typed action", 1.5, P.line]], P.green, true);
  label(s, { x: 3.5, y: 3.75, w: 3.3, h: 0.3, text: "fast: no image, no text generation", fontSize: 12, italic: true, color: P.green, align: "center", animation: fade() });

  box(s, { x: 0.5, y: 4.3, w: 9, h: 0.6, text: '{ "op": "TYPE",  "target": 1,  "value": "Delhi",  "confidence": 0.94 }', mono: true, fontSize: 15, fill: P.surface, line: P.green, color: P.green, animation: anim("zoom", "onClick", { duration: 400 }) });
  notes(s, `
Here is one step done two ways. Top: the screenshot agent, five stages, two of them heavy. Bottom: DOMPilot. The page is turned into a short text list of elements, the model reads it in one pass, and outputs a typed action: operation, target element number, the value to type, and a confidence score. No image. No generated text. Nothing to parse.`);
}

// ---------- 6. Objectives ----------
{
  const s = content("Objectives", "Idea");
  const items = [
    "Design a compact text representation of a web page's interactive elements",
    "Build and train a small model that predicts the action, the target element and the text to type",
    "Return typed decisions with confidence scores instead of generated text",
    "Connect the model to an LLM planner in a planner–executor loop",
    "Measure accuracy and speed against a screenshot-based agent",
  ];
  items.forEach((t, i) => {
    const y = 1.25 + i * 0.75;
    // auto-plays on slide entry; Space skips ahead
    s.addText(String(i + 1), { x: 0.6, y, w: 0.55, h: 0.55, shape: pres.shapes.OVAL, fill: { color: P.green }, color: P.bg, fontSize: 18, bold: true, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: `obj-num-${i}`, animation: anim("zoom", "afterPrevious", { duration: 300, delay: i ? 300 : 0 }) });
    label(s, { x: 1.4, y, w: 8.0, h: 0.55, text: t, fontSize: 16, color: P.text, valign: "middle", animation: wipe("left", "withPrevious", { duration: 500 }) });
  });
  notes(s, `
Five objectives. One, a compact text form of the page. Two, a small trained model that predicts action, target and text. Three, typed output with confidence instead of free text. Four, connect it to an LLM planner in a loop. Five, measure accuracy and speed against a screenshot-based agent.`);
}

// ---------- 7. Literature ----------
pres.addSection({ title: "Background" });
{
  const s = content("Literature review", "Background");
  const rows = [
    ["Mind2Web", "Deng et al., NeurIPS 2023", "2,000+ real tasks on 137 websites; a small encoder can rank page elements before a large model acts", P.purple],
    ["WebArena", "Zhou et al., ICLR 2024", "Realistic environment for testing web agents", P.blue],
    ["SeeAct", "Zheng et al., ICML 2024", "Grounding — finding the right element — is the main weakness of screenshot agents", P.red],
    ["MiniLM / DeBERTa", "Wang et al. 2020 · He et al. 2021", "Small pretrained text encoders built on the Transformer (Vaswani et al., 2017)", P.green],
    ["Jev", "TypeSafe AI, 2026", "Typed, calibrated decisions without text generation — proprietary", P.amber],
  ];
  rows.forEach(([n, cite, d, c], i) => {
    const y = 1.2 + i * 0.6;
    s.addText([{ text: n, options: { bold: true, color: c, breakLine: true } }, { text: cite, options: { fontSize: 10, color: P.muted } }],
      { x: 0.5, y, w: 2.4, h: 0.55, fontSize: 14, margin: 0, valign: "top", isTextBox: true, objectName: `lit-${i}`, animation: fade("afterPrevious", { duration: 400, delay: i ? 500 : 0 }) });
    label(s, { x: 3.0, y, w: 6.5, h: 0.55, text: d, fontSize: 13, color: P.text, animation: fade("withPrevious", { duration: 400 }) });
  });
  s.addText([{ text: "Gap: ", options: { bold: true, color: P.green } }, { text: "no open model does grounding + action choice in one fast pass on a normal CPU." }],
    { x: 0.5, y: 4.3, w: 9, h: 0.6, fontSize: 16, color: P.text, margin: 0, valign: "middle", isTextBox: true, objectName: "gap", animation: fade("afterPrevious", { delay: 600 }) });
  notes(s, `
Related work. Mind2Web gives us the dataset: over two thousand real tasks on 137 websites, and it showed that a small encoder can rank page elements. WebArena is a test environment. SeeAct found that the main weakness of screenshot agents is grounding, which means finding the correct element. MiniLM and DeBERTa are small pretrained encoders we can fine-tune. Jev proves typed decisions work, but is closed. The gap: no open model does grounding and action choice in one fast pass on a CPU.`);
}

// ---------- 8. Comparison ----------
{
  const s = content("Comparison with existing approaches", "Background");
  const hdr = (t) => ({ text: t, options: { bold: true, color: P.muted, fill: { color: P.surface }, fontSize: 13 } });
  const cell = (t, o = {}) => ({ text: t, options: { color: P.text, fontSize: 14, ...o } });
  const hi = (t) => cell(t, { bold: true, color: P.green, fill: { color: "1E2E26" } });
  s.addTable([
    [hdr("Approach"), hdr("Input"), hdr("Output"), hdr("Open"), hdr("Runs on CPU")],
    [cell("Screenshot agents (SeeAct)"), cell("Image"), cell("Text"), cell("Partly"), cell("No")],
    [cell("MindAct (Mind2Web)"), cell("HTML"), cell("Ranking + text"), cell("Yes"), cell("No")],
    [cell("Jev"), cell("Typed schema"), cell("Typed decision"), cell("No"), cell("—")],
    [hi("DOMPilot (proposed)"), hi("Element list"), hi("Typed decision"), hi("Yes"), hi("Yes")],
  ], { x: 0.5, y: 1.3, w: 9, colW: [2.9, 1.6, 1.8, 1.2, 1.5], rowH: 0.55, border: { type: "solid", color: P.line, pt: 0.75 }, margin: 0.08, valign: "middle", objectName: "compare-table" }); // no animation: fork targets the wrong id for tables
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 0.45, y: 1.3 + 4 * 0.55 - 0.03, w: 9.1, h: 0.62, rectRadius: 0.05, fill: { color: P.green, transparency: 100 }, line: { color: P.green, width: 2 }, objectName: "highlight", animation: anim("pulse", "onClick", { duration: 800 }) });
  label(s, { x: 0.5, y: 4.4, w: 9, h: 0.5, text: "Element list in → typed decision out. Open, and runs on a CPU.", fontSize: 18, bold: true, color: P.text, animation: fade("onClick") });
  notes(s, `
This table sums it up. Screenshot agents take images and give text. MindAct takes HTML, ranks elements, then still uses a big model. Jev gives typed decisions but is closed. DOMPilot: element list in, typed decision out, open, and runs on a CPU.`);
}

// ---------- 9. Architecture ----------
pres.addSection({ title: "Design" });
{
  const s = content("System architecture", "Design");
  // positions
  const goal = { x: 0.5, y: 3.95, w: 2.1, h: 0.9 };
  const plan = { x: 0.5, y: 1.6, w: 2.1, h: 0.9 };
  const dp = { x: 3.3, y: 1.3, w: 3.4, h: 1.5 };
  const exe = { x: 7.4, y: 1.6, w: 2.1, h: 0.9 };
  const web = { x: 7.4, y: 3.95, w: 2.1, h: 0.9 };
  const ext = { x: 3.95, y: 3.95, w: 2.1, h: 0.9 };
  const FB = 1.12; // y of the dashed feedback line (below the title box, above the boxes)

  box(s, { ...goal, text: "User goal", sub: "\u201cFlights Delhi \u2192 Mumbai\u201d", fontSize: 14, animation: fade("onClick") });
  arrow(s, { x1: goal.x + goal.w / 2, y1: goal.y, x2: plan.x + plan.w / 2, y2: plan.y + plan.h, animation: wipe("bottom") });
  box(s, { ...plan, text: "LLM Planner", sub: "splits goal into steps", line: P.blue, fontSize: 14, animation: fade() });

  arrow(s, { x1: plan.x + plan.w, y1: plan.y + plan.h / 2, x2: dp.x, y2: plan.y + plan.h / 2, animation: wipe("left") });
  label(s, { x: plan.x + plan.w, y: plan.y + 0.05, w: dp.x - plan.x - plan.w, h: 0.3, text: "step instruction", fontSize: 10, italic: true, align: "center", animation: fade("withPrevious") });

  // DOMPilot block
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { ...dp, rectRadius: 0.08, fill: { color: "16231C" }, line: { color: P.green, width: 1.5 }, objectName: "dompilot-frame", animation: fade() });
  label(s, { x: dp.x, y: dp.y + dp.h + 0.04, w: 1.6, h: 0.28, text: "DOMPilot (executor)", fontSize: 12, bold: true, color: P.green, align: "left", animation: fade("withPrevious") });
  box(s, { x: dp.x + 0.15, y: dp.y + 0.15, w: 1.1, h: 1.2, text: "Encoder", line: P.green, fontSize: 13, animation: fade("withPrevious") });
  ["Element head", "Operation head", "Value head"].forEach((h, i) => {
    const y = dp.y + 0.12 + i * 0.43;
    box(s, { x: dp.x + 1.55, y, w: 1.7, h: 0.36, text: h, line: P.green, fontSize: 11, animation: fade("afterPrevious", { duration: 250 }) });
    arrow(s, { x1: dp.x + 1.25, y1: y + 0.18, x2: dp.x + 1.55, y2: y + 0.18, animation: fade("withPrevious", { duration: 150 }) });
  });

  arrow(s, { x1: dp.x + dp.w, y1: exe.y + exe.h / 2, x2: exe.x, y2: exe.y + exe.h / 2, animation: wipe("left") });
  label(s, { x: dp.x + dp.w, y: exe.y - 0.02, w: exe.x - dp.x - dp.w, h: 0.45, text: "typed\naction", fontSize: 10, italic: true, align: "center", animation: fade("withPrevious") });
  box(s, { ...exe, text: "Execution Engine", sub: "Playwright", line: P.amber, fontSize: 14, animation: fade() });

  arrow(s, { x1: exe.x + exe.w / 2, y1: exe.y + exe.h, x2: web.x + web.w / 2, y2: web.y, animation: wipe("top") });
  label(s, { x: exe.x + exe.w / 2 + 0.1, y: 2.95, w: 1.4, h: 0.6, text: "click / type /\nselect / scroll", fontSize: 10, italic: true, animation: fade("withPrevious") });
  box(s, { ...web, text: "Web page", sub: "in Chrome", fontSize: 14, animation: fade() });

  arrow(s, { x1: web.x, y1: web.y + web.h / 2, x2: ext.x + ext.w, y2: web.y + web.h / 2, animation: wipe("right") });
  label(s, { x: ext.x + ext.w, y: web.y + 0.05, w: web.x - ext.x - ext.w, h: 0.3, text: "page state", fontSize: 10, italic: true, align: "center", animation: fade("withPrevious") });
  box(s, { ...ext, text: "DOM Extractor", sub: "numbered element list", line: P.amber, fontSize: 14, animation: fade() });

  arrow(s, { x1: ext.x + ext.w / 2, y1: ext.y, x2: ext.x + ext.w / 2, y2: dp.y + dp.h, animation: wipe("bottom") });
  label(s, { x: ext.x + ext.w / 2 + 0.1, y: 3.3, w: 1.2, h: 0.3, text: "elements", fontSize: 10, italic: true, animation: fade("withPrevious") });

  // dashed feedback: exe top -> up -> left -> planner top
  s.addShape(pres.shapes.LINE, { x: exe.x + exe.w / 2, y: FB, w: 0, h: exe.y - FB, line: { color: P.line, width: 1.5, dashType: "dash" }, objectName: "fb1", animation: wipe("bottom", "onClick") });
  s.addShape(pres.shapes.LINE, { x: plan.x + plan.w / 2, y: FB, w: exe.x + exe.w / 2 - plan.x - plan.w / 2, h: 0, line: { color: P.line, width: 1.5, dashType: "dash" }, objectName: "fb2", animation: wipe("right") });
  arrow(s, { x1: plan.x + plan.w / 2, y1: FB, x2: plan.x + plan.w / 2, y2: plan.y, dashed: true, animation: wipe("top") });
  label(s, { x: 1.7, y: FB + 0.04, w: 2.5, h: 0.3, text: "step result / done", fontSize: 10, italic: true, animation: fade("withPrevious") });
  notes(s, `
The full system. The user gives a goal. The LLM planner splits it into step instructions. Each instruction goes to DOMPilot together with the element list from the DOM extractor. DOMPilot returns a typed action. The execution engine, built on Playwright, performs it in Chrome. Then the page is read again and the next step runs, until the model says DONE or the planner stops. Two layers: the planner thinks, DOMPilot acts.`);
}

// ---------- 10. Page representation ----------
{
  const s = content("Page representation", "Design");
  label(s, { x: 0.5, y: 1.15, w: 4, h: 0.3, text: "RAW HTML", fontSize: 11, bold: true, color: P.muted, animation: fade("onClick") });
  s.addText(
    `<div class="hdr"><nav>\n  <a href="/">Home</a>\n</nav></div>\n<div class="row col-6 mt-3">\n  <input id="src"\n    placeholder="Where from?">\n  <input id="dst"\n    placeholder="Where to?">\n  <button class="btn">Search\n  </button></div>`,
    { x: 0.5, y: 1.45, w: 4.3, h: 2.9, fontFace: MONO, fontSize: 12, color: P.muted, fill: { color: P.surface }, line: { color: P.line, width: 1 }, valign: "top", margin: 10, isTextBox: true, objectName: "raw-html", animation: fade("withPrevious") });
  arrow(s, { x1: 4.95, y1: 2.9, x2: 5.65, y2: 2.9, color: P.amber, animation: wipe("left", "onClick") });
  label(s, { x: 4.85, y: 2.5, w: 0.9, h: 0.3, text: "extract", fontSize: 11, italic: true, color: P.amber, align: "center", animation: fade("withPrevious") });
  label(s, { x: 5.8, y: 1.15, w: 4, h: 0.3, text: "MODEL INPUT", fontSize: 11, bold: true, color: P.amber, animation: fade() });
  s.addText(
    `[0] link   "Home"\n[1] input  "Where from?"\n[2] input  "Where to?"\n[3] button "Search"`,
    { x: 5.8, y: 1.45, w: 3.7, h: 2.9, fontFace: MONO, fontSize: 15, color: P.amber, fill: { color: P.surface }, line: { color: P.amber, width: 1 }, valign: "middle", margin: 10, isTextBox: true, objectName: "element-list", animation: wipe("top", "afterPrevious", { duration: 700 }) });
  bullets(s, [
    "Layout code dropped; only visible interactive elements kept",
    "Each element = index, role, label (text → placeholder → aria-label → name)",
    "Thousands of HTML nodes → a few dozen short lines",
  ], { x: 0.5, y: 4.45, w: 9, h: 0.75, fontSize: 13, paraSpaceAfter: 2, animation: fade("onClick") });
  notes(s, `
How the page is represented. Raw HTML is mostly layout. The DOM extractor keeps only visible interactive elements: links, buttons, inputs, dropdowns. Each becomes one line: index, role, label. The label is the visible text, or the placeholder, or the aria-label. A page with thousands of HTML nodes becomes a few dozen short lines. That is all the model reads.`);
}

// ---------- 11. Demo ----------
{
  const s = content("Demo: DOM Extractor (built)", "Design");
  s.addText("PHASE 1 · WORKING", { x: 7.6, y: 0.42, w: 1.9, h: 0.4, shape: pres.shapes.ROUNDED_RECTANGLE, rectRadius: 0.2, fill: { color: "16231C" }, line: { color: P.green, width: 1 }, color: P.green, fontSize: 10, bold: true, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: "status-badge", animation: anim("zoom", "withPrevious", { duration: 400 }) });
  s.addText("$ python dompilot/extractor.py https://github.com/login", { x: 0.5, y: 1.15, w: 9, h: 0.45, fontFace: MONO, fontSize: 13, color: P.text, fill: { color: P.surface }, line: { color: P.line, width: 1 }, valign: "middle", margin: 8, isTextBox: true, objectName: "cmd", animation: wipe("left", "onClick", { duration: 800 }) });
  s.addImage({ path: path.join(ASSETS, "demo_github.png"), x: 0.5, y: 1.8, w: 4.3, h: 2.69, objectName: "demo-shot", animation: fade("afterPrevious") });
  s.addText(
    `[0]  input  "Username or email address"\n[1]  input  "Password"\n[2]  link   "Forgot password?"\n[3]  button "Sign in"\n[4]  button "Continue with Google"\n[5]  button "Continue with Apple"\n[6]  link   "Create an account"\n[7]  button "Sign in with a passkey"\n...\n14 interactive elements`,
    { x: 5.0, y: 1.8, w: 4.5, h: 2.69, fontFace: MONO, fontSize: 11.5, color: P.amber, fill: { color: P.surface }, line: { color: P.amber, width: 1 }, valign: "top", margin: 8, isTextBox: true, objectName: "demo-out", animation: wipe("top", "afterPrevious", { duration: 1200 }) });
  label(s, { x: 0.5, y: 4.6, w: 9, h: 0.5, text: "Also run on wikipedia.org (32 elements), duckduckgo.com (125), ixigo.com/flights (150).  Playwright + ~120 lines of Python/JS.", fontSize: 12, color: P.muted, animation: fade("onClick") });
  notes(s, `
This part is already built. The extractor opens a page in headless Chrome with Playwright, runs a small script inside the page, and prints the numbered list. On GitHub's login page it finds 14 elements: two inputs, the sign-in button, and so on. I ran it on Wikipedia, DuckDuckGo and ixigo as well. One limitation I found: some sites build input boxes out of plain divs with no semantics, so the extractor misses them. That is on my list.
(If asked for a live demo: run the command in a terminal.)`);
}

// ---------- 12. Decision model ----------
{
  const s = content("Inside DOMPilot: the decision model", "Design");
  // full-width diagram, fade-only chain; formulas intentionally omitted (user not ready to defend them)
  const L = 0.5, W = 9.0;
  s.addText('[CLS] type Delhi in origin [SEP] [1] input "Where from?"', { x: L, y: 1.15, w: W, h: 0.5, fontFace: MONO, fontSize: 14, color: P.text, fill: { color: P.surface }, line: { color: P.line, width: 1 }, align: "center", valign: "middle", margin: 4, isTextBox: true, objectName: "model-in", animation: fade("onClick") });
  label(s, { x: L, y: 1.67, w: W, h: 0.25, text: "one pair per element  i = 0 … N", fontSize: 11, italic: true, align: "center", animation: fade("withPrevious") });
  arrow(s, { x1: L + W / 2, y1: 1.95, x2: L + W / 2, y2: 2.25, color: P.green, animation: fade("withPrevious") });
  box(s, { x: L, y: 2.25, w: W, h: 0.6, text: "Pretrained encoder (MiniLM / DeBERTa) — borrowed, then fine-tuned", line: P.green, fontSize: 15, animation: fade("onClick") });
  const heads = [["Element head", "scores every element, picks target t"], ["Operation head", "CLICK · TYPE · SELECT · SCROLL · DONE"], ["Value head", "start / end of the text to type"]];
  const hg = 0.3, hw = (W - 2 * hg) / 3;
  label(s, { x: 2.15, y: 2.9, w: 2.7, h: 0.25, text: "three heads — designed and trained by us", fontSize: 10, italic: true, color: P.green, align: "center", animation: fade("onClick") });
  heads.forEach(([h, d], i) => {
    const x = L + i * (hw + hg);
    arrow(s, { x1: x + hw / 2, y1: 2.85, x2: x + hw / 2, y2: 3.2, color: P.green, animation: fade(i ? "afterPrevious" : "afterPrevious", { duration: 300, delay: 150 }) });
    box(s, { x, y: 3.2, w: hw, h: 0.85, text: h, sub: d, line: P.green, fontSize: 15, animation: fade("withPrevious", { duration: 400 }) });
  });
  heads.forEach((_, i) => {
    const x = L + i * (hw + hg);
    arrow(s, { x1: x + hw / 2, y1: 4.05, x2: x + hw / 2, y2: 4.35, color: P.green, animation: fade(i ? "withPrevious" : "onClick", { duration: 300 }) });
  });
  s.addText('{ op: TYPE,  target: 1,  value: "Delhi",  conf: 0.94 }', { x: L, y: 4.35, w: W, h: 0.55, fontFace: MONO, fontSize: 16, color: P.green, fill: { color: P.surface }, line: { color: P.green, width: 1 }, align: "center", valign: "middle", margin: 4, isTextBox: true, objectName: "model-out", animation: anim("zoom", "afterPrevious", { duration: 400 }) });
  notes(s, `
Inside DOMPilot. For each element we form a pair: the instruction, then the element line. A pretrained encoder, MiniLM or DeBERTa, turns each pair into a vector h. We do not train the encoder from scratch; we fine-tune it. On top we add three small heads that we design and train. The element head scores all elements and uses softmax to pick the target. The operation head picks click, type, select, scroll or done. The value head marks where the text to type starts and ends inside the instruction, so nothing is generated. Confidence is the product of the two probabilities. Training uses one combined loss over the three heads.`);
}

// ---------- 13. Methodology ----------
pres.addSection({ title: "Plan" });
{
  const s = content("Methodology and training", "Plan");
  const hdr = (t) => ({ text: t, options: { bold: true, color: P.muted, fill: { color: P.surface }, fontSize: 11 } });
  const cell = (t, o = {}) => ({ text: t, options: { color: P.text, fontSize: 12, ...o } });
  s.addTable([
    [hdr("Module"), hdr("What it does"), hdr("Tool")],
    [cell("DOM Extractor", { color: P.green }), cell("Web page → numbered element list"), cell("Playwright")],
    [cell("Dataset Preparation"), cell("Mind2Web → (instruction, elements, action) samples"), cell("Python")],
    [cell("Decision Model"), cell("Encoder + 3 heads; training and inference"), cell("PyTorch, HuggingFace")],
    [cell("Execution Engine"), cell("Performs the action, scrolls, reads the new page"), cell("Playwright")],
    [cell("Planner Interface"), cell("Goal → steps; controls the loop"), cell("LLM API")],
  ], { x: 0.5, y: 1.15, w: 9, colW: [2.1, 4.9, 2.0], rowH: 0.36, border: { type: "solid", color: P.line, pt: 0.75 }, margin: 0.06, valign: "middle", objectName: "modules-table" }); // no animation: fork targets the wrong id for tables

  const steps = [["Mind2Web", "dataset", P.purple], ["Preprocess", "training samples", P.purple], ["Train", "cloud GPU (Colab)", P.green], ["Checkpoint", "saved weights", P.green], ["Evaluate", "test splits", P.blue], ["Deploy", "laptop CPU", P.amber]];
  const bw = 1.38, gap = 0.14, y = 3.75;
  steps.forEach(([t, sub, c], i) => {
    const x = 0.5 + i * (bw + gap);
    box(s, { x, y, w: bw, h: 0.8, text: t, sub, line: c, fontSize: 13, animation: fly("left", i === 0 ? "onClick" : "afterPrevious", { duration: 300 }) });
    if (i < steps.length - 1) arrow(s, { x1: x + bw, y1: y + 0.4, x2: x + bw + gap, y2: y + 0.4, animation: fade("withPrevious", { duration: 150 }) });
  });
  const ex = 0.5 + 4 * (bw + gap) + bw / 2, px = 0.5 + 1 * (bw + gap) + bw / 2;
  s.addShape(pres.shapes.LINE, { x: ex, y: y + 0.8, w: 0, h: 0.2, line: { color: P.line, width: 1.5, dashType: "dash" }, objectName: "tune-down", animation: wipe("top") });
  s.addShape(pres.shapes.LINE, { x: px, y: y + 1.0, w: ex - px, h: 0, line: { color: P.line, width: 1.5, dashType: "dash" }, objectName: "tune-across", animation: wipe("right") });
  arrow(s, { x1: px, y1: y + 1.0, x2: px, y2: y + 0.8, dashed: true, animation: wipe("bottom") });
  label(s, { x: 3.2, y: y + 1.03, w: 3, h: 0.25, text: "tune", fontSize: 10, italic: true, align: "center", animation: fade("withPrevious") });
  label(s, { x: 0.5, y: 3.4, w: 9, h: 0.3, text: "TRAINING PIPELINE — no GPU on my laptop: train in the cloud, run on a CPU", fontSize: 11, bold: true, color: P.muted, animation: fade("withPrevious") });
  notes(s, `
Five modules. The extractor, which exists. Dataset preparation converts Mind2Web into our format. The model in PyTorch and HuggingFace. The execution engine in Playwright. And the planner interface. Training runs on a free cloud GPU, Google Colab or Kaggle, because my laptop has no GPU. The finished model is small and runs on a normal laptop CPU.`);
}

// ---------- 14. Evaluation ----------
{
  const s = content("Evaluation plan", "Plan");
  const rows = [
    ["Element Accuracy", "correct element chosen"],
    ["Operation F1", "correct action type and typed text"],
    ["Step Success Rate", "element and action both correct"],
    ["Task Success Rate", "whole task completed"],
    ["Latency", "ms per step on a laptop CPU, vs baseline"],
  ];
  rows.forEach(([m, d], i) => {
    const y = 1.2 + i * 0.55;
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 0.5, y, w: 5.6, h: 0.47, rectRadius: 0.05, fill: { color: P.surface }, line: { color: P.line, width: 0.75 }, objectName: `metric-${i}`, animation: fly("left", "onClick", { duration: 300 }) });
    label(s, { x: 0.7, y, w: 2.3, h: 0.47, text: m, fontSize: 14, bold: true, color: P.blue, valign: "middle", animation: fade("withPrevious") });
    label(s, { x: 3.0, y, w: 3.0, h: 0.47, text: d, fontSize: 13, color: P.text, valign: "middle", animation: fade("withPrevious") });
  });
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: 6.4, y: 1.2, w: 3.1, h: 2.7, rectRadius: 0.08, fill: { color: P.surface }, line: { color: P.red, width: 1.5 }, objectName: "baseline-card", animation: fly("right", "onClick") });
  label(s, { x: 6.6, y: 1.35, w: 2.7, h: 0.3, text: "BASELINE", fontSize: 11, bold: true, color: P.red, animation: fade("withPrevious") });
  label(s, { x: 6.6, y: 1.7, w: 2.7, h: 1.0, text: "A screenshot-based LLM agent on the same tasks", fontSize: 14, color: P.text, animation: fade("withPrevious") });
  label(s, { x: 6.6, y: 2.6, w: 2.7, h: 0.3, text: "TEST SPLITS (Mind2Web)", fontSize: 11, bold: true, color: P.purple, animation: fade("withPrevious") });
  label(s, { x: 6.6, y: 2.9, w: 2.7, h: 0.95, text: "cross-task · cross-website · cross-domain — increasing difficulty", fontSize: 13, color: P.text, animation: fade("withPrevious") });
  label(s, { x: 0.5, y: 4.3, w: 9, h: 0.5, text: "Same metrics as the Mind2Web paper, plus speed. Reported per split, honestly.", fontSize: 15, color: P.muted, italic: true, animation: fade("onClick") });
  notes(s, `
Evaluation uses the standard Mind2Web metrics. Element accuracy, operation F1, step success and task success. Plus latency, milliseconds per step on a CPU, compared with a screenshot-based agent on the same tasks. Mind2Web has three test splits of increasing difficulty: new tasks, new websites, new domains. I will report all three honestly.`);
}

// ---------- 15. Outcomes + status ----------
{
  const s = content("Expected outcomes and current status", "Plan");
  const outs = [
    "A trained browser decision model that runs on a normal CPU",
    "Much lower time per step than screenshot-based agents",
    "Structured actions with confidence scores; no text parsing",
    "A working demo completing multi-step tasks on real websites",
  ];
  label(s, { x: 0.5, y: 1.15, w: 4.6, h: 0.3, text: "EXPECTED OUTCOMES", fontSize: 11, bold: true, color: P.muted, animation: fade("onClick") });
  outs.forEach((t, i) => {
    const y = 1.5 + i * 0.7;
    s.addText(String(i + 1), { x: 0.5, y, w: 0.45, h: 0.45, shape: pres.shapes.OVAL, fill: { color: P.green }, color: P.bg, fontSize: 15, bold: true, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: `out-num-${i}`, animation: anim("zoom", i === 0 ? "withPrevious" : "afterPrevious", { duration: 250 }) });
    label(s, { x: 1.1, y, w: 4.0, h: 0.6, text: t, fontSize: 14, color: P.text, valign: "middle", animation: fade("withPrevious") });
  });

  label(s, { x: 5.6, y: 1.15, w: 3.9, h: 0.3, text: "STATUS · ROADMAP", fontSize: 11, bold: true, color: P.muted, animation: fade("onClick") });
  const phases = [["0", "Setup", true], ["1", "DOM Extractor", true], ["2", "Dataset prep", "next"], ["3", "Model + training", false], ["4", "Evaluation", false], ["5", "Runtime loop", false], ["6", "Planner link", false], ["7", "Report + demo", false]];
  phases.forEach(([n, t, done], i) => {
    const y = 1.5 + i * 0.4;
    const c = done === true ? P.green : done === "next" ? P.amber : P.line;
    s.addShape(pres.shapes.OVAL, { x: 5.6, y: y + 0.07, w: 0.22, h: 0.22, fill: { color: c }, line: { color: c, width: 0 }, objectName: `ph-dot-${i}`, animation: fade("afterPrevious", { duration: 200 }) });
    if (i < phases.length - 1) s.addShape(pres.shapes.LINE, { x: 5.71, y: y + 0.29, w: 0, h: 0.18, line: { color: P.line, width: 1 }, objectName: `ph-ln-${i}`, animation: fade("withPrevious", { duration: 200 }) });
    label(s, { x: 6.0, y, w: 3.5, h: 0.36, text: `Phase ${n} · ${t}${done === true ? "   ✓ done" : done === "next" ? "   ← next" : ""}`, fontSize: 13, color: done ? P.text : P.muted, bold: done === "next", valign: "middle", animation: fade("withPrevious", { duration: 200 }) });
  });
  label(s, { x: 0.5, y: 4.55, w: 9, h: 0.5, text: "Thank you. Questions?", fontSize: 22, bold: true, color: P.green, align: "left", valign: "middle", animation: fade("onClick") });
  notes(s, `
Expected outcomes: a trained model on CPU, much lower time per step, structured output, and a working demo. Status: synopsis submitted, environment set up, DOM extractor working. Next is dataset preparation from Mind2Web, then training on Colab. Thank you. I am happy to take questions.

Q&A PREP
- Why not just use the Jev API? Project requirement is our own model; also Jev is closed and general, ours is browser-specific and open.
- Why not train from scratch? Language understanding needs huge data/compute; fine-tuning a pretrained encoder is standard and feasible for a student.
- Why no screenshots? Speed; and Mind2Web shows text element lists are enough for grounding.
- What if the page has hundreds of elements? Cap candidates by simple text overlap before the model.
- What about SCROLL? Mind2Web has no scroll labels; the execution engine scrolls the target into view automatically.
- Dataset size? ~2,350 tasks, 137 websites, 31 domains; each task has multiple steps.
- Hardware? Train on Colab/Kaggle free GPU; inference on laptop CPU.
- How is confidence used? Below a threshold, DOMPilot reports back to the planner instead of acting.

REFERENCES
Deng et al. 2023 Mind2Web (NeurIPS) · Zhou et al. 2024 WebArena (ICLR) · Zheng et al. 2024 SeeAct (ICML) · He et al. 2021 DeBERTa (ICLR) · Wang et al. 2020 MiniLM (NeurIPS) · TypeSafe AI 2026 Jev · Vaswani et al. 2017 Transformer · Kahneman 2011 · Playwright`);
}

// =====================================================================
// Timing XML generator (ECMA-376 21.1.2 / PowerPoint main sequence).
//   onClick       -> new click group (starts on click)
//   withPrevious  -> same start time as the previous effect
//   afterPrevious -> starts when the previous effect ends
// A slide whose first effect is not onClick gets an auto-start group (runs on slide entry).
function buildTiming(xml, effects, file) {
  if (!effects.length) return "";
  const idOf = {};
  for (const m of xml.matchAll(/<p:cNvPr id="(\d+)" name="([^"]*)"/g)) idOf[m[2]] = m[1];
  const isPic = new Set([...xml.matchAll(/<p:pic>\s*<p:nvPicPr>\s*<p:cNvPr id="(\d+)"/g)].map((m) => m[1]));
  let id = 2;
  const next = () => ++id;

  const effectXml = (e, spid, nodeType) => {
    const dur = e.duration || 500;
    const tgt = `<p:tgtEl><p:spTgt spid="${spid}"/></p:tgtEl>`;
    const setVis = `<p:set><p:cBhvr><p:cTn id="${next()}" dur="1" fill="hold"><p:stCondLst><p:cond delay="0"/></p:stCondLst></p:cTn>${tgt}<p:attrNameLst><p:attrName>style.visibility</p:attrName></p:attrNameLst></p:cBhvr><p:to><p:strVal val="visible"/></p:to></p:set>`;
    let preset, cls = "entr", sub = 0, body;
    const t = (e.type || "fadein").toLowerCase();
    if (t === "fadein") {
      preset = 10;
      body = setVis + `<p:animEffect transition="in" filter="fade"><p:cBhvr><p:cTn id="${next()}" dur="${dur}"/>${tgt}</p:cBhvr></p:animEffect>`;
    } else if (t === "wipe") {
      preset = 22;
      const d = { left: [8, "wipe(right)"], right: [2, "wipe(left)"], top: [1, "wipe(down)"], bottom: [4, "wipe(up)"] }[e.direction || "left"];
      sub = d[0];
      body = setVis + `<p:animEffect transition="in" filter="${d[1]}"><p:cBhvr><p:cTn id="${next()}" dur="${dur}"/>${tgt}</p:cBhvr></p:animEffect>`;
    } else if (t === "zoom") {
      preset = 23;
      body = setVis + `<p:animEffect transition="in" filter="fade"><p:cBhvr><p:cTn id="${next()}" dur="${dur}"/>${tgt}</p:cBhvr></p:animEffect>` +
        `<p:animScale><p:cBhvr><p:cTn id="${next()}" dur="${dur}" fill="hold"/>${tgt}</p:cBhvr><p:from x="0" y="0"/><p:to x="100000" y="100000"/></p:animScale>`;
    } else if (t === "floatin") {
      preset = 42; sub = 4;
      body = setVis + `<p:animEffect transition="in" filter="fade"><p:cBhvr><p:cTn id="${next()}" dur="${dur}"/>${tgt}</p:cBhvr></p:animEffect>` +
        `<p:anim calcmode="lin" valueType="num"><p:cBhvr><p:cTn id="${next()}" dur="${dur}" fill="hold"/>${tgt}<p:attrNameLst><p:attrName>ppt_y</p:attrName></p:attrNameLst></p:cBhvr><p:tavLst><p:tav tm="0"><p:val><p:strVal val="#ppt_y+.1"/></p:val></p:tav><p:tav tm="100000"><p:val><p:strVal val="#ppt_y"/></p:val></p:tav></p:tavLst></p:anim>`;
    } else if (t === "pulse") {
      preset = 26; cls = "emph";
      body = `<p:animEffect transition="out" filter="fade"><p:cBhvr><p:cTn id="${next()}" dur="${dur}" tmFilter="0, 0; .2, .5; .8, .5; 1, 0"/>${tgt}</p:cBhvr></p:animEffect>` +
        `<p:animScale><p:cBhvr><p:cTn id="${next()}" dur="${Math.round(dur / 2)}" autoRev="1" fill="hold"/>${tgt}</p:cBhvr><p:by x="105000" y="105000"/></p:animScale>`;
    } else {
      throw new Error(`unsupported animation type ${t} (${file})`);
    }
    return `<p:par><p:cTn id="${next()}" presetID="${preset}" presetClass="${cls}" presetSubtype="${sub}" fill="hold" grpId="0" nodeType="${nodeType}"><p:stCondLst><p:cond delay="${e.delay || 0}"/></p:stCondLst><p:childTnLst>${body}</p:childTnLst></p:cTn></p:par>`;
  };

  // group effects: [{ auto, pars: [{ delay, effects: [xml] }] }]
  const groups = [];
  let cur = null, par = null, parStart = 0, lastEnd = 0;
  effects.forEach((e, i) => {
    const spid = idOf[e.name];
    if (!spid) throw new Error(`no shape named ${e.name} in ${file}`);
    const trig = e.trigger || "afterPrevious";
    const dur = e.duration || 500, delay = e.delay || 0;
    let nodeType;
    if (trig === "onClick" || !cur) {
      cur = { auto: trig !== "onClick", pars: [] }; groups.push(cur);
      par = { delay: 0, effects: [] }; cur.pars.push(par); parStart = 0;
      nodeType = trig === "onClick" ? "clickEffect" : (trig === "withPrevious" ? "withEffect" : "afterEffect");
    } else if (trig === "withPrevious") {
      nodeType = "withEffect";
    } else { // afterPrevious: new par starting when the previous effect ended
      par = { delay: lastEnd, effects: [] }; cur.pars.push(par); parStart = lastEnd;
      nodeType = "afterEffect";
    }
    par.effects.push(effectXml(e, spid, nodeType));
    lastEnd = Math.max(lastEnd, parStart + delay + dur);
  });

  const groupXml = groups.map((g) => {
    const cond = g.auto
      ? `<p:cond delay="indefinite"/><p:cond evt="onBegin" delay="0"><p:tn val="2"/></p:cond>`
      : `<p:cond delay="indefinite"/>`;
    const pars = g.pars.map((p) => `<p:par><p:cTn id="${next()}" fill="hold"><p:stCondLst><p:cond delay="${p.delay}"/></p:stCondLst><p:childTnLst>${p.effects.join("")}</p:childTnLst></p:cTn></p:par>`).join("");
    return `<p:par><p:cTn id="${next()}" fill="hold"><p:stCondLst>${cond}</p:stCondLst><p:childTnLst>${pars}</p:childTnLst></p:cTn></p:par>`;
  }).join("");

  const bld = [...new Set(effects.map((e) => idOf[e.name]))].filter((s) => !isPic.has(s)).map((s) => `<p:bldP spid="${s}" grpId="0"/>`).join("");
  return `<p:timing><p:tnLst><p:par><p:cTn id="1" dur="indefinite" restart="never" nodeType="tmRoot"><p:childTnLst>` +
    `<p:seq concurrent="1" nextAc="seek"><p:cTn id="2" dur="indefinite" nodeType="mainSeq"><p:childTnLst>${groupXml}</p:childTnLst></p:cTn>` +
    `<p:prevCondLst><p:cond evt="onPrev" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:prevCondLst>` +
    `<p:nextCondLst><p:cond evt="onNext" delay="0"><p:tgtEl><p:sldTgt/></p:tgtEl></p:cond></p:nextCondLst></p:seq>` +
    `</p:childTnLst></p:cTn></p:par></p:tnLst><p:bldLst>${bld}</p:bldLst></p:timing>`;
}

// =====================================================================
// write, theme, then inject slide transitions (fork has none)
(async () => {
  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);

  const zip = await JSZip.loadAsync(fs.readFileSync(OUT));
  const files = Object.keys(zip.files).filter((f) => /^ppt\/slides\/slide\d+\.xml$/.test(f));
  const TRANSITION = '<p:transition spd="med"><p:fade/></p:transition>';
  let problems = 0;
  for (const f of files) {
    let xml = await zip.file(f).async("string");

    // Fork bug workaround: tables (graphicFrame) and the slide-number placeholder get ids that
    // collide with animated shapes. Neither is animated, so give them unique high ids.
    let hi = 9000;
    xml = xml.replace(/(<p:graphicFrame>\s*<p:nvGraphicFramePr>\s*<p:cNvPr id=")\d+(")/g, (_, a, b) => `${a}${hi++}${b}`);
    xml = xml.replace(/(<p:cNvPr id=")\d+(" name="Slide Number Placeholder[^"]*")/g, (_, a, b) => `${a}${hi++}${b}`);

    // self-check: shape ids unique
    const ids = [...xml.matchAll(/<p:cNvPr id="(\d+)"/g)].map((m) => m[1]);
    const dup = ids.filter((id, i) => ids.indexOf(id) !== i);
    if (dup.length) { problems++; console.error(f, "duplicate ids:", dup); }

    // our own timing tree replaces whatever the fork wrote
    const no = +f.match(/slide(\d+)\.xml/)[1];
    xml = xml.replace(/<p:timing>[\s\S]*?<\/p:timing>/, "");
    const timing = buildTiming(xml, ANIM[no] || [], f);
    if (timing) xml = xml.replace("</p:sld>", timing + "</p:sld>");

    if (!xml.includes("<p:transition")) {
      // ECMA-376 order: cSld, clrMapOvr, transition, timing
      if (xml.includes("</p:clrMapOvr>")) xml = xml.replace("</p:clrMapOvr>", "</p:clrMapOvr>" + TRANSITION);
      else if (xml.includes("<p:timing>")) xml = xml.replace("<p:timing>", TRANSITION + "<p:timing>");
      else xml = xml.replace("</p:sld>", TRANSITION + "</p:sld>");
    }
    zip.file(f, xml);
  }
  if (problems) { console.error("id problems on", problems, "slides"); process.exit(1); }
  fs.writeFileSync(OUT, await zip.generateAsync({ type: "nodebuffer", compression: "DEFLATE" }));
  console.log("wrote", OUT, "slides:", files.length);
})().catch((e) => { console.error(e); process.exit(1); });
