# Brief

| Input | Value |
|---|---|
| Product | DOMPilot — a lightweight decision model for low-latency browser automation by AI agents (University of Lucknow minor project, Prakash Chaurasia, guide Prof. Dr. S. P. Kannojia) |
| URL | none (no site). Source material: `synopsis/synopsis.tex`, `presentation/content.md`, real extractor captures in `assets/cap/` |
| One-line promise | An AI agent says what to do; DOMPilot turns it into a typed browser action in one pass — no screenshots, no generated text. |
| Audience / platform | Standalone explainer: portfolio / GitHub README / sharing with faculty. Sound on, but readable sound-off. |
| Duration (s) | 44 (22 bars at 120 BPM) |
| Formats | 16x9 only |
| Brand colours | Presentation dark theme: bg #0F1419, card #1A2029, ink #E6EDF3, ink-2 #8B98A5, accent #4CC38A (green). Secondary semantic tints allowed only where the synopsis uses them: slow/bad #E5534B (shot 2), planner #5B9CF6 and executor #F2A541 (loop shot), desaturated and never on type. |
| Fonts | Inter (variable, OFL) display + UI; JetBrains Mono (variable, OFL) for code/element lists. Files in `assets/fonts/`. |
| Reference film | none — rhythm from house rules |
| Music | `synth` (scripts/music.py), 120 BPM, minimal, clean |
| Voiceover | Open-source TTS: Piper `en_US-ryan-medium` (ONNX, CPU, MIT). Alternative tested: `en_US-lessac-medium`. ~2.7 words/s. |
| CTA / end card | DOMPilot lockup + full title + "Minor Project · Dept. of Computer Science · University of Lucknow" + name/guide + LU logo |
| Must show | (1) the screenshot-agent problem, (2) page → element list (real extractor output), (3) one encoder + three heads → typed JSON action, (4) planner–executor loop, (5) Phase 1 extractor working on a real site |
| Must avoid | Jev API usage claims; made-up benchmark numbers (nothing is trained yet); gradients; flashy effects |

## Messages, in order
1. AI agents already operate websites, but every click goes through a screenshot, a vision model and a text reply: slow, costly, brittle.
2. DOMPilot reads a short list of page elements and returns a typed action in one forward pass — no image, no generated text.
3. A big LLM plans; DOMPilot executes. Trained on Mind2Web, runs on a laptop CPU, and the extractor already works on real sites.

## Notes
- Plain, professional. No gradients. Synopsis diagrams rebuilt element by element in DOM (no screenshots of PDFs).
- Real UI: `assets/cap/demo_github.png` + `demo_github.json` (actual extractor output, 14 elements).
- Pipeline scripts run with system `python` (has numpy/scipy/soundfile/librosa). Piper lives in `../../.venv`.
