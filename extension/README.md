# DOMPilot test panel (browser extension)

A side panel: type a goal or a command, press **Run**, and DOMPilot works on the tab you are on.
The extension reads the page and clicks/types; the decisions come from the Python server.

## Setup (once)

1. Open `chrome://extensions` (Brave: `brave://extensions`).
2. Turn on **Developer mode** (top right).
3. **Load unpacked** → choose this `extension` folder.
4. Pin the DOMPilot icon (puzzle-piece menu → pin).

## Every time

1. Start the server and leave the window open:
   ```
   cd D:\re-light\minor-project
   .venv\Scripts\python dompilot\server.py
   ```
   Wait for `DOMPilot server ready`.
2. Open the page you want, click the DOMPilot icon → the side panel opens.
3. Type, press **Run** (or Ctrl+Enter). **Stop** halts it.

Pick a mode:
- **Plan** (default): your text is a goal. The LLM (`claude -p`) writes a short program once (`docs/plan-language.md`); DOMPilot runs it and the LLM is asked again only when DOMPilot is unsure, on `report`, or the first time a `do "..."` sub-goal appears. Irreversible-looking actions (buy, pay, delete, send, ...) stop the run.
- **Step**: your text is a goal. The LLM writes the next command before every action; DOMPilot does it.
- **One command**: your text is one command ("click sign in"). DOMPilot alone, no LLM, one action.

If the server prints `updated extension/collect.js`, press the refresh icon on the DOMPilot card in the extensions page once.

## Safety

It clicks and types in your **real** browser. Test on practice sites (saucedemo.com,
the-internet.herokuapp.com, books.toscrape.com, demoqa.com …) or while logged out.
Max 10 actions per run. The server only answers this extension, not websites.

## Limits (v1)

Reads every visible frame (video players are often another site's iframe) and wakes video players whose
controls hide while playing (script-made mouse moves); clicks send the events of a real click
(pointer/mouse down-up, then a positioned click). Presses Enter only for the plan language's `search`
(synthetic key event + form submit);
Reads open shadow roots (web components), dialogs (modal flag), element state (checked / selected / expanded) and clickable JS-only elements (cursor:pointer). Menus that open only on CSS hover are reachable from Playwright runs (MCP / plan_run) but not from the extension (a script cannot trigger CSS :hover); some sites ignore script-made clicks or check `isTrusted`.
