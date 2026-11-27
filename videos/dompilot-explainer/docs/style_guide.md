# Style guide: DOMPilot explainer

Source material: `presentation/content.md` (theme block), `synopsis/synopsis.tex` (figures 1–5), `assets/cap/demo_github.{png,json}` (real extractor run). No website, no reference film.

## 1. Palette (from the presentation theme, matches the Slidev deck)
| Token | Hex | Source |
|---|---|---|
| `--bg` | #0F1419 | deck background |
| `--ink` | #E6EDF3 | deck text |
| `--ink-2` | #8B98A5 | deck muted |
| `--accent` | #4CC38A | deck accent: DOMPilot / model green. The ONE accent. |
| `--card` | #1A2029 | deck surface |
| `--line` | #263040 | card borders / rules |
| `--bad` | #E5534B | synopsis "slow" red. Only on the four slow pipeline boxes in shot 2, as a tint (12 % fill, 60 % border). Never on type. |
| `--plan` | #5B9CF6 | synopsis planner blue. Loop shot only, as a tint. |
| `--exec` | #F2A541 | synopsis executor amber. Loop shot only, as a tint. |

## 2. Type
- Display: Inter variable (`assets/fonts/display.woff2`), weight 650, tracking -0.035em, sentence case, full stops on headlines.
- UI: Inter variable (`assets/fonts/ui.woff2`), weights 400–500.
- Code: JetBrains Mono variable (`assets/fonts/mono.woff2`), weight 500, for element lists, HTML, JSON, the `[CLS] … [SEP]` pair.
- Sizes at 1080p: hero 150–200 px, section headlines 96–120 px, card labels ≥ 40 px, code ≥ 34 px. Nothing under 28 px.
- Accent on the key word only: "DOMPilot", "typed action", "one pass".

## 3. Rhythm
120 BPM, 0.5 s/beat, 2 s/bar, 22 bars = 44 s. Hard cuts on bar lines (beats 8, 20, 24, 36, 48, 60, 72). Inner events on beats/half-beats. Nothing holds longer than one bar without a new element. Hook reads at frame 0.

## 4. Transitions
Hard cut on the bar (with a shutter) · card rise · collapse-reveal (HTML card collapses into the element list) · push-through into the output card. Never crossfade, spin, glitch.

## 5. Camera
Micro push 1.00 → 1.04 on every held shot. Punch-in on the real screenshot in the demo shot.

## 6. Texture & finish
Clean digital. Cards: flat `--card` fill, 1 px `--line` border, deep soft contact shadow. No glow, no gradients (user rule).

## 7. Text in / out
Enter: rise through a mask (words), type on (code), pop/grow (boxes, pills). Exit: lift through the mask, covered by the next card, hard cut.

## 8. Sound
Synth score at 120 BPM: intro → dark under the problem → build/gap → drop on "DOMPilot does it differently." → dark under dense diagrams → full under the loop → drop + accent on the logo → outro. SFX: pops on boxes, ticks on typing, thumps on Slow/Costly/Brittle and the logo, shutters on cuts. VO: Piper `en_US-ryan-medium`, each line cut to a phrase and placed on a beat.
