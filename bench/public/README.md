# DOMPilot benchmark: public sites

45 tasks on real public sites, in the categories Prakash really uses: YouTube (logged out), video/anime
players, demo shops, and practice forms. Every task has 2-3 **variants** (the same kind of task on the same
site with different values), so the benchmark can measure **memory transfer**: does the second and third task
of a kind on a site need fewer LLM calls than the first?

Files:

- `tasks.json`: the tasks (format below).
- `validate.py`: runs every task's hand-written reference solution in Playwright and checks that the task's
  check passes afterwards. It also checks that the check **fails on the untouched start page** (a negative
  control: a check that is already true before doing anything measures nothing).

The DOMPilot runs themselves are done by `bench/run.py` (`--suite public`). That runner starts every variant
from the task's `url` too, so all variants begin on the same start page.

## Running the validator

```
.venv\Scripts\python bench\public\validate.py                            all tasks + variants, 2 browsers
.venv\Scripts\python bench\public\validate.py --ids ak-dub,ti-slider --repeat 3
.venv\Scripts\python bench\public\validate.py --category video --no-negative
.venv\Scripts\python bench\public\validate.py --out runs\bench_public_validate.json --debug-dir runs\bench_public_debug
```

`--debug-dir` saves a screenshot and a page summary for every failed reference: the most common custom tags,
which show the YouTube layout, and any open dialogs.

It does not load Laya and makes no LLM calls. It uses at most 2 headless Chromium at once (`--jobs`, capped at
2), and before each run it waits for free RAM (≥ 1.5 GB) and CPU (≤ 85 %) using `dompilot/resources.py`.
It prints one line per run (`PASS`/`FAIL` for references, `ok`/`WEAK` for negative controls), then a summary.
The exit code is 0 only when every task is fully valid.

The browser matches `plan_run.run_task`: headless Chromium, `--disable-http2`, 1280x800, the desktop Chrome UA
from `runtime.py`, a fresh context per run, `goto` (domcontentloaded) and then 1 s. Like `run_task`, the
validator stays on the first tab and never follows pop-ups. It closes pop-up tabs (animekai opens ad tabs) and
dismisses JS dialogs.

## Task format

```json
{"id": "...", "category": "youtube|shopping|forms|video", "difficulty": 1-5,
 "url": "<start url>", "goal": "<command as Prakash would type it>",
 "variants": ["<2-3 goals of the same kind, other values>"],
 "check": {"type": "...", "value": "...", "min": 3, "frames": true},
 "variant_checks": [<one check per variant>],
 "reference": [<steps that solve the goal>],
 "variant_references": [[<steps for variant 1>], ...],
 "notes": "what makes it hard"}
```

`variant_references` is an addition to the original spec. It means the variant checks are validated too, not
only the main goal.

**Checks.** The semantics are the same as `check()` in `bench/run.py`. When that file exists, the validator
also runs its `check()` and prints any disagreement as `drift`. It reads only that function from the file and
never runs the file's other code, which may load the model.

| type | passes when |
|---|---|
| `url_contains` | `value` is a substring of the final URL |
| `url_regex` | `re.search(value, final URL)` |
| `text_present` / `text_absent` | `value` is / is not in the visible text (`inner_text("body")`, whitespace collapsed, case-insensitive); with `"frames": true` the text of every frame is included |
| `js` | `() => Boolean(<value>)` is truthy in the **main frame** (an IIFE is fine). Same-origin iframes can be read through `contentDocument`; cross-origin ones cannot |
| `visited_distinct` | at least `min` distinct main-frame URLs (full URL, query kept) visited during the run match the regex `value` |

**Reference steps.** These are the ones in the spec: `{"goto": url}`, `{"click": sel}`, `{"fill": [sel, text]}`,
`{"press": [sel, key]}`, `{"select": [sel, label]}`, `{"wait": ms}`, `{"hover": sel}` and `{"back": true}`.
A few tasks need extensions:

- `{"type": [sel, text]}` types key by key, for autocomplete widgets.
- `{"wait_for": sel}` waits until the element is visible.
- `{"scroll": sel}` runs `scrollIntoView`, inner scroll boxes included.
- `{"eval": js}` runs JS in the main frame. It is used only to fast-forward YouTube pre-roll ads in the
  references (see the caveats below). A reference only has to prove that the end state can be reached and
  that the check recognises it; DOMPilot itself has to wait for the ad or press Skip.

Any step can also take these keys:

- `"frame": "<iframe selector>"`: run the step inside that iframe.
- `"nth": n`
- `"timeout": ms`
- `"force": true`
- `"optional": true`: a failure is ignored. This is only used for YouTube's "Skip ad" button, which may or may
  not appear.

Selectors are Playwright selectors and must match exactly one element (strict mode) unless `nth` is given.

## The tasks

Difficulty: 12 easy (1-2), 17 medium (3), 16 hard (4-5). Categories: youtube 7, video 7 (YouTube player
settings + animekai), shopping 13, forms 18.

| id | cat | d | what makes it hard |
|---|---|---|---|
| `yt-search` | youtube | 1 | baseline: one search box |
| `yt-open-first-video` | youtube | 2 | channel cards, shelves and shorts appear above the first plain video |
| `yt-channel-tab` | youtube | 3 | 2 pages; the channel card is not the first result; tabs are custom elements |
| `yt-filter-upload-date` | youtube | 3 | filter dialog behind a "Filters" button; one link among ~25 similar ones |
| `yt-shorts-next` | youtube | 3 | loop on an icon-only button (aria-label only); the URL changes without a page load |
| `yt-open-playlist` | youtube | 3 | filter dialog + a card with 3 clickable parts |
| `yt-open-3-videos` | youtube | 4 | loop with go back; the list re-renders after back (the E31 failure); no repeats |
| `ak-search` | video | 1 | baseline on an ad-heavy site |
| `ak-open-episode` | video | 3 | near-identical titles (seasons, movies, specials); episode number grid |
| `ak-season-episode` | video | 3 | season 2 is a separate entry with a longer title |
| `yt-playback-speed` | video | 4 | controls hidden until the mouse moves (E31), icon-only gear, 2-level menu, pre-roll ads |
| `ak-dub` | video | 4 | Sub/Dub are span tabs; a pop-under ad eats the first click on JS controls; a server must be picked |
| `yt-subtitles-language` | video | 5 | YouTube twin of E31's Thai captions: search, open, wake controls, gear, Subtitles/CC, a 55-item list |
| `ak-episode-range` | video | 5 | the right show is 8th of 9 similar titles; episodes 101+ sit behind a custom range dropdown |
| `books-category` | shopping | 1 | 50 sidebar links |
| `sauce-open-product` | shopping | 2 | login, then a grid of 6 cards |
| `books-pagination` | shopping | 2 | counted loop on "next" |
| `ws-subcategory` | shopping | 2 | subcategories appear only after opening the category |
| `pst-search` | shopping | 2 | Angular SPA; the URL does not change |
| `sauce-sort` | shopping | 3 | select wording differs from the goal |
| `demoblaze-category-product` | shopping | 3 | JS category links (`href=#`) re-render the grid in place |
| `ws-static-pagination` | shopping | 3 | numbered pages (a bare "3"), truncated titles |
| `books-first-n` | shopping | 4 | open-next + back loop; the check names the exact first N books |
| `pst-filter-sort` | shopping | 4 | checkbox filter + sort + pick by rank; titles may carry a badge ("ECO") |
| `pst-cart-quantity` | shopping | 4 | number input, a toast instead of a page change, icon-only cart |
| `sauce-checkout-overview` | shopping | 5 | 11-12 steps over 4 pages; the total proves the exact items; must not press Finish |
| `books-deep-page` | shopping | 5 | category + counted pagination + ordinal pick, 6 pages deep |
| `dq-radio` | forms | 1 | hidden radio input, the label is the target |
| `ti-checkboxes` | forms | 1 | unlabeled checkboxes; #2 starts ticked |
| `formy-components-menu` | forms | 2 | dropdown items are hidden until the menu opens |
| `uitp-sample-app` | forms | 2 | placeholder-only fields; one variant is a failing login on purpose |
| `dq-date-picker` | forms | 3 | custom calendar, field prefilled with today, neighbouring-month days |
| `dq-autocomplete` | forms | 3 | each value must be picked from a suggestion list |
| `ti-wait-for-result` | forms | 3 | 44 links; the result appears ~5 s after the click |
| `ti-hovers` | forms | 3 | profile links are invisible until hover; 3 identical links |
| `ti-table-sort` | forms | 3 | two identical tables; descending needs 2 clicks |
| `pta-exceptions` | forms | 3 | row appears after ~5 s; identical per-row buttons; Edit before typing |
| `uitp-overlapped` | forms | 3 | field in a 100 px scroll box, half covered; the page ignores typing unless the field's centre is on top |
| `ti-tinymce-iframe` | forms | 3 | the editor is the `<body>` of an iframe (contenteditable); replace, not append |
| `dq-checkbox-tree` | forms | 4 | targets do not exist until 3 tree levels are expanded with icon-only toggles |
| `dq-web-tables` | forms | 4 | modal form with 6 fields behind a generic "Add", then search |
| `ti-slider` | forms | 4 | range input: arrow keys or drag, not click/type |
| `pta-table-filter` | forms | 4 | levels start ticked ("only Intermediate or Advanced" means unticking Beginner) + a custom listbox |
| `et-iframe-counter` | forms | 4 | 2 iframes; prefilled number inputs; a counted loop inside the frame |
| `dq-practice-form` | forms | 5 | 13 fields, 18+ steps: calendar, autocomplete chip, hidden radios/checkboxes, 2 dependent react-selects |

`notes` in `tasks.json` has the full reason for each task.

## Hosts (checked 2026-11-28 from this network)

All the hosts used here resolve and load in headless Chromium: youtube.com, animekai.be (its player is on
megaplay.buzz), saucedemo.com, books.toscrape.com, demoblaze.com, webscraper.io, practicesoftwaretesting.com,
demoqa.com, the-internet.herokuapp.com, practicetestautomation.com, formy-project.herokuapp.com,
uitestingplayground.com (**http only**: its HTTPS certificate is invalid) and testpages.eviltester.com.

## Dropped, and why

| what | why |
|---|---|
| automationexercise.com | headless Chromium gets a bot check ("One moment, please... your request is being verified") that never clears (watched for 18 s). DOMPilot runs headless too |
| Magento demo (magento.softwaretestingboard.com) | HTTP 526 (the Cloudflare origin certificate is broken), so it cannot be reached |
| practice-test-automation.com | does not resolve (DNS). The real site is practicetestautomation.com, which is used |
| animekai: "play X with Thai captions" (E31) | JW Player is in a **cross-origin** iframe (megaplay.buzz). Its caption state can only be read with `jwplayer()` inside that frame, `js` checks run in the main frame only, and the visible text does not show the selected track. It is replaced by `yt-subtitles-language` (same skill, checkable through `movie_player.getOption('captions','track')`). To bring it back, `bench/run.py` would need a `js` check that runs in every frame when `"frames": true` |
| demoblaze add to cart | fires `window.alert("Product added")`, and the brief says to avoid alerts |
| formy `/form` | Submit is a plain link to `/thanks`, so it "succeeds" with empty fields and the check could not prove anything |
| practicesoftwaretesting Thor Hammer x3 | the shop allows only one Thor Hammer per cart: at quantity 3, "Add to cart" never succeeds (the Sledgehammer is used instead) |
| uitestingplayground progress bar ("stop at 75 %") | the page script picks a random speed each run (0-499 ms per 1 %), so whether an executor that takes ~1.6 s per decision stops it within ±5 % is luck, not skill |
| the-internet jQuery UI menu | the only reachable leaf that is not a download is "Back to JQuery UI", so there are no variants. The other leaves download files (PDF/CSV/Excel) |

These passed validation but were **cut to keep the suite at about 45** (redundant with a kept task):
`yt-channel-latest-video` (its check could only verify the channel, not "newest"), `yt-video-quality` (same menu
path as speed), `sauce-cart-remove`, `books-category-page2-first` (a shorter `books-deep-page`),
`demoblaze-next-page`, `ti-dynamic-controls`, `ti-add-remove` and `ti-login-messages` (both close to the
16 practice tasks), `uitp-text-input`, `uitp-wait-for-data` (15-35 s waits) and `uitp-mouseover`.

## Known variance and caveats

- **YouTube** varies in four ways:
  1. **Two result layouts at random (A/B).** Some sessions get `ytd-video-renderer` / `ytd-channel-renderer`
     cards, others get `yt-lockup-view-model` cards for everything. The first reference set assumed the old
     layout and failed in 13 of 168 YouTube runs (5 of 24 in the last batch: the newer layout became more
     common during the day). The references now use selectors that match both: a video title
     link in either card, or the channel's `/@handle` link. DOMPilot reads the page as an element list, so it
     should not care, but its element lists will differ between runs of the same task.
  2. **Results differ between sessions.** Checks name a keyword, the channel or the player state, never a
     fixed video. The exception is `yt-subtitles-language`, which uses a fixed TED talk with 52 caption tracks,
     found by searching its title. `yt-open-first-video` accepts the 3Blue1Brown channel as well as the
     title, because the top result is sometimes a different 3Blue1Brown video.
  3. **Pre-roll ads.** During an ad the settings menu shows almost nothing, and one ad outlasted a 90 s wait.
     The references fast-forward the ad's video element (`eval`), click "Skip ad" when it shows, and wait for
     `#movie_player:not(.ad-showing)`.
  4. **A typed search is lost in the first ~1 s after load**, so the references wait 2 s first.

  `visited_distinct` counts full URLs, so the same video opened twice with different `pp=` parameters would
  count twice. That is lenient, but it is the spec.
- **TinyMCE** (`ti-tinymce-iframe`): text written before the editor has finished loading is wiped when it
  starts (2 of 3 runs of one variant failed this way). The references wait for `.tox-tinymce` first.
- **animekai.** On each page, the first click on a JS control (tabs, the range dropdown) goes to a pop-under
  ad: it opens an ad tab and the click is lost. Link clicks still work. The references therefore click
  something neutral first, or click the idempotent tab twice. DOMPilot will meet this as a "click did nothing"
  and must retry. `run_task` does not close the ad tabs; the validator does.
- **practicesoftwaretesting.com** reseeds its database, and product IDs change (seen during this work). The
  checks use product names, not IDs.
- **demoqa.com** shows Google ad iframes. They did not block any reference click in these runs.
- **Logins** are only on demo sites with published demo credentials. There are no purchases: the shops stop at
  the cart or at the overview, before Finish. There are no downloads.

## Validation results (2026-11-28)

The final run used the final `tasks.json`: every reference 3 times, plus a negative control for every goal and
variant (`--repeat 3`, 2 browsers, 43 min).

| category | references passed | negative controls (check false at start) | median s / run | max s |
|---|---|---|---|---|
| youtube | 63/63 | 21/21 | 14 | 22 |
| video | 63/63 | 21/21 | 11 | 28 |
| shopping | 115/117 | 39/39 | 6 | 28 |
| forms | 162/162 | 54/54 | 5 | 11 |
| **all** | **403/405** | **135/135** | | |

- The validator and `bench/run.py`'s `check()` never disagreed (no `drift`). No check was already true at the
  start (no `WEAK`). The animekai runs opened 54 pop-up ad tabs (`ak-dub` 17, `ak-episode-range` 17, `ak-season-episode` 11,
  `ak-open-episode` 9), and the validator closed all of them.
- **The 2 misses** were `pst-filter-sort` (goal and variant 1) in the 3rd round. The product grid was empty
  after filtering (see the screenshot from `--debug-dir`), at the same time as the site reseeded (the product
  IDs changed). Re-runs then exposed a real reference race: the grid re-renders 1-2 s after the sort, and
  clicking the first card before that opens the default first product. The reference now waits until the
  expected product is first. After the fix: 12/12 references + 3/3 negative controls.
- **practicesoftwaretesting.com outage.** During one later re-run the site briefly stopped answering: a page
  load timed out and the category labels did not render. Its database is reseeded too (product IDs changed 3 times
  during this work). A failure on this site should be confirmed with a re-run before it is blamed on
  DOMPilot.
- **Slowest references:** `yt-subtitles-language` and `yt-playback-speed` (~27 s, mostly ad handling),
  `yt-open-3-videos` (18 s). A DOMPilot run will be slower: about 1.6 s per Laya decision plus the LLM calls.

Earlier rounds found and fixed these problems. None of them changed what a task asks; three changed a check,
listed last.

- YouTube's second result layout (13 of 168 runs).
- An ad that outlasted a 90 s wait.
- A filter link matched by its text that also matched a video title. It is now matched by its `sp=` code.
- The TinyMCE load race.
- animekai's lost first click.
- `uitp-overlapped`: the page drops input unless the field's centre is on top.
- `uitp-mouseover`: Playwright's own click kept retrying on the replaced link until it timed out. The task was
  later cut.
- Three checks:
  - the Construction Helmet title carries an "ECO" badge, so the check matches the start of the title;
  - the removed PTA row stays in the DOM, hidden, so the check also accepts a hidden row;
  - `yt-open-first-video` now also accepts any 3Blue1Brown video, because the top result changes between
    sessions.
