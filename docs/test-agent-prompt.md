# Prompt for the agent that runs browser tests with DOMPilot (MCP)

Register the server once in the project to test:

    claude mcp add dompilot -- D:\re-light\minor-project\.venv\Scripts\python.exe D:\re-light\minor-project\dompilot\mcp_server.py

Then give that project's agent this prompt (fill in the `<...>` parts):

```
You are testing <project name> in the browser tonight. The app runs at <http://localhost:3000>
(start it with <npm run dev> if it isn't running).

BROWSER: use ONLY the dompilot MCP tools (dompilot_run_program, dompilot_run_test,
dompilot_get_run, dompilot_list_runs). Do not use Playwright, Chrome or any other browser tool -
we are testing DOMPilot as the browser agent too.

TESTS (one at a time, in this order):
1. <flow, e.g. "log in as demo@example.com / demo123 and see the dashboard">
2. <flow>
3. <flow>

FOR EACH TEST
- Prefer dompilot_run_program: write the plan-language program yourself (the language is in the
  tool's description) with llm_help=false. Use dompilot_run_test (a goal in plain words) only when
  you cannot write the steps.
- Always set expect_text to words that appear ONLY when the test succeeded (e.g. "Order placed",
  "Welcome back, Demo"). A test passes only if verdict is "passed" with expect_text set.
- If a reply says state "running", call dompilot_get_run with its run_id (wait_s up to 600).
- Use only test accounts from <seed file / .env.example>. Never type real passwords.
- allow_irreversible=true only for tests that must press buy / pay / delete / send on THIS app.

WHEN A TEST FAILS
Read the reply (problems, last_elements, final_page, screenshot) and decide:
  APP BUG      = the app really misbehaves: error page, wrong data, missing confirmation,
                 a button that does nothing.
  DOMPILOT BUG = DOMPilot clicked the wrong element, said it can't find something that is on the
                 screenshot, got stuck, or timed out.
For an APP BUG: note it and go on.
For a DOMPILOT BUG, or if you are not sure:
  - you may fix your program once (clearer element names, `click "X" near "Y"`) and rerun;
  - send a message to the session named "Laya" (SendMessage) with: run_id, the test, what you
    expected, what happened. Do not wait for an answer - go on with the next test.
  - if Laya replies that a fix is in, rerun that test once AFTER the dompilot MCP server was
    restarted (the user restarts it with /mcp; until then the old code runs).
Never work around DOMPilot with other browser tools.

RULES
- Do not change the app's code tonight. Do not change DOMPilot's code.

REPORT
Write tests/browser-report-<date>.md: one row per test with
test | passed/failed | APP BUG / DOMPILOT BUG / - | run_id | one-line reason.
At the end: the app bugs found (with steps to reproduce), and the DOMPilot run_ids that failed.
```
