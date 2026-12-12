# Using DOMPilot from any AI agent (MCP)

DOMPilot runs as an **MCP server** (Model Context Protocol, stdio). Any MCP client - Claude Code, Claude Desktop,
Cursor, or your own agent - can then use it as its "browser hands":

- **the agent plans** ("search for running shoes", "open the Nike Revolution 7"),
- **DOMPilot acts**: its small local model (Laya, on CPU) finds the right element on the page and clicks / types it.

No screenshots, no CSS selectors and **no second LLM**: the agent that calls DOMPilot is the planner.
DOMPilot also **learns each site**: when the agent confirms a goal was achieved, the steps are remembered, and the
next time the same goal (or one of the same shape) is asked on that site, DOMPilot hands the program back to replay.

## 1. Register the server (once)

Requirements: this repository, its virtual environment (`.venv`, `pip install -r requirements.txt`,
`playwright install chromium`) and the Laya model in `checkpoints/laya-browser`. About 1.7 GB of RAM while it runs.

**Claude Code** (in the project where you want to use it):

```
claude mcp add dompilot -- D:\re-light\minor-project\.venv\Scripts\python.exe D:\re-light\minor-project\dompilot\mcp_server.py
```

**Claude Desktop / Cursor** (`claude_desktop_config.json` or `.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "dompilot": {
      "command": "D:\\re-light\\minor-project\\.venv\\Scripts\\python.exe",
      "args": ["D:\\re-light\\minor-project\\dompilot\\mcp_server.py"],
      "env": {"DOMPILOT_THREADS": "6"}
    }
  }
}
```

The model loads in the background when the server starts (first call waits for it, ~20-30 s on a laptop).

## 2. The tools

| Tool | What it does |
|---|---|
| `dompilot_open(url, goal?)` | Opens a browser session. Returns the page (url, title, text, numbered elements). With `goal`, returns `remembered_program` if DOMPilot already learned it on this site. |
| `dompilot_act(command)` | One or more steps in DOMPilot's plan language, e.g. `click "Add to basket"`, `type "blue lamp" into "Search"`, `select "2" from "Quantity"`, `click "Delete" near "Ravi Kumar"`, `open first result`. Unquoted simple forms (`click Add to basket`) are quoted for you. Stops at the first step it cannot do and says why - it never clicks a guess. |
| `dompilot_read_page()` | The current page again (more text, more elements). |
| `dompilot_close(goal_achieved)` | Ends the session; `true` = remember these steps for this site and goal. |
| `dompilot_run_program(url, program, expect_text)` | A whole program in one call, checked by text on the final page (good for tests). |
| `dompilot_run_test(url, goal, expect_text)` | DOMPilot's own planner writes the program (needs the Claude Code CLI; optional). |
| `dompilot_get_run`, `dompilot_list_runs` | Results and traces (screenshots, every page read, every action) of program / test runs. |

## 3. A session, as the agent sees it

```
dompilot_open  url=http://localhost:<port>/shop/  goal="search for running shoes and open the Nike Revolution 7"
  -> title "Kartly - Online Shopping", 36 elements ...
dompilot_act   type "running shoes" into "Search"
               click "Search"
  -> ok: input "Search for products, brands and more"; button "Search"   (3.8 s)
dompilot_act   click Nike Revolution 7
  -> ok: link "Nike Revolution 7 Running Shoes"                            (3.4 s)
dompilot_close goal_achieved=true          -> learned (the program is stored for this site)

(later, same goal)
dompilot_open  ... goal="search for running shoes and open the Nike Revolution 7"
  -> remembered_program: type "running shoes" into "Search" / click "Search" / click "Nike Revolution 7"
dompilot_act   <the remembered program>     -> ok, all 3 steps from memory (1.9 s)
```

Measured with the real server and model (`bench/mcp_e2e.py`, RESEARCH E52).

## 4. Safety

- A fresh browser profile per session: not signed in anywhere, no cookies.
- Irreversible clicks (buy / pay / delete / send / place order ...) are **not pressed** unless the session was opened
  with `allow_irreversible=true` - use that only on your own test app.
- Typed passwords and other secrets are never stored in the site memory.
- One session and one run at a time (one browser, one model in memory).
