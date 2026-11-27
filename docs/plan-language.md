# DOMPilot plan language (v0)

The LLM writes a short **program**; our runtime runs it; DOMPilot does every action.
The LLM is asked again only when the program says `report`, or when DOMPilot is unsure
(an **exception**). Idea and motivation: `docs/ideas/2026-11-13-plan-language.md`.

The program is text in our own small grammar, parsed by `dompilot/plan_lang.py`.
**It is never executed as Python.** Anything that doesn't parse is rejected.

## Lines

One statement per line. Blocks (`repeat`, `if found`, `else`) end with `:` and their body is
indented (any consistent indent, e.g. 4 spaces). `#` starts a comment. Text goes in
double quotes; `\"` inside text is a quote.

| Statement | What happens |
|---|---|
| `search "<query>"` | DOMPilot finds the page's search box, types the query, presses Enter |
| `click "<what>"` | DOMPilot clicks the element that best matches the description |
| `open "<what>"` | same as `click` (reads better for links and results) |
| `click "<what>" near "<anchor>"` / `open ... near ...` | for **identical elements** (6 × "Add to cart", 2 × "love"): take the copy closest in page order to the anchor (e.g. the product title). DOMPilot finds both; the choice between copies is page structure |
| `type "<text>" into "<field>"` | DOMPilot types into the matching field |
| `select "<option>" from "<field>"` | DOMPilot picks the option in the matching dropdown |
| `click next "<item>"` / `open next "<item>"` | walks **a list**: name one item exactly as shown (e.g. the first result's title, or "Add to cart"); each call takes the next item of the same list (same place in the page structure) **not used before in this run**, in page order. Links: any item of the list; buttons: same label only (a clicked "Add to cart" that turned into "Remove" is skipped). Vague descriptions ("a book title") are an exception: DOMPilot grounds labels, not categories |
| `open next result` | the next item of the page's **main result list** (search results, product grid, video list), found from page structure: the group of links sharing one place in the page with >= 3 different targets and title-like labels (avg >= 3 words). Needs no item name, so it can be planned before seeing the page; skips items already opened |
| `do "<sub-goal>"` | a small multi-step goal ("log in as tom with password x"). v0: the LLM expands it into lines once; the expansion is **remembered** and reused (in loops, and later runs on the same site) |
| `if found "<what>":` … `else:` … | DOMPilot checks the page: is there an element matching the description, confidently? |
| `if text "<words>":` … `else:` … | does the page's visible text contain these words? (confirmation messages, results). Plain text search, no model — the way to verify an outcome without asking the LLM |
| `repeat <N>:` | run the block N times (1–20) |
| `go back` | browser back |
| `report "<message>"` | hand back to the LLM: it sees the page and what happened, and writes the next lines |
| `done "<message>"` | the task is finished |
| `ask "<message>"` | stop and tell the **user** something only they can do (sign in, solve a captcha, decide); the run ends. (`report` only shows the page to the LLM.) |
| `pick <number> "<what>"` | **only in a patch after an exception**: act on element number N from the list the LLM was shown |

## Exceptions

If DOMPilot's calibrated confidence for an action is below the threshold (RESEARCH E5), the
line is not run. The runtime sends the LLM the goal, the program with the failing line
marked, the reason, the numbered element list and the log. The LLM replies with lines that
**replace** the failing line (often a clearer description, or `pick N "..."`), and the run
continues. Errors from the browser (element gone, page changed) are handled the same way.

## Limits (safety)

- At most 30 actions and 12 LLM calls per task (settable); `repeat` at most 20; 4 LLM calls in a
  row without any action = "stuck" (stop and say so).
- Pressing the same submit/save/confirm/... button twice on one page stops the run.
- Actions whose element or command looks irreversible (buy, pay, place order, checkout,
  delete, send, post, publish, transfer, confirm, …) need permission: on the command line
  `--allow-irreversible`; in the extension, a confirm step. Default: stop and report.
- Live tests run on practice sites or logged out.

## Example

```
# "open the first three books in the Poetry category"
open "Poetry"
repeat 3:
    open next "You can't bury them all: Poems"     # one item of the list, as shown
    go back
done "opened three Poetry books"
```
