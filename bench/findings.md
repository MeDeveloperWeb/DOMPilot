# Benchmark findings (fix queue for the next round)

Each: where it showed up (bench run / task / phase), the mechanism, the fix, status.

## F1 — custom dropdown options are invisible (collector) and `select` fails on them
- **Seen:** e33_local_v1, `shop-category-sort` cold + warm (6 and 8 LLM calls, stuck).
- **Mechanism:** the app's dropdown (like headless component libraries) is a `role="combobox"` div trigger plus a
  `role="listbox"` popup of `role="option"` divs with `tabindex="-1"`. `collect.js` SELECTOR has no `option` /
  `menuitem` / `tab` roles and excludes `tabindex=-1`, so after opening the menu "Price: High to Low" is not in the
  element list; Laya picks the trigger again. `select "X" from "Sort by"` fails "needs a select" because the trigger is
  an input-like combobox, not a `<select>`.
- **Fix:** (1) collector: add `[role=option]`, `[role=menuitem]`, `[role=menuitemradio]`, `[role=menuitemcheckbox]`,
  `[role=tab]`, `[role=radio]`, `[role=switch]`, `[role=treeitem]`; (2) interpreter: SELECT on a non-`<select>`
  element = click it, re-read, click the option whose label matches the value (exact, then contains); fail clearly
  if no such option.
- **Also:** admin-filter-users (Team / Status dropdowns, all phases), admin-invite-user cold, and signup-wizard cold: "Country" is an AUTOCOMPLETE combobox - `select "India" from "Country"` became plain typing, the suggestion was never chosen, check failed. So the SELECT fallback must handle three kinds: native `<select>` (as now), click-to-open trigger (click, re-read, click the option), and autocomplete input (type the value, re-read, click the matching suggestion; Enter only if none shows).
- **Status:** queued (files under Phase 2 edits: collect.js = package A, plan_lang.py = package B).

## Early learning-curve signal (e33_local_v1, first 3 tasks)
- shop-search-open: cold 1 call 10.9 s → warm 0 calls 4.9 s → variants 0 + 0 calls.
- shop-category: cold 1 → warm 0 (3.3 s) → variants 1, 1 (goal phrasing differed from the template).

## F2 — paraphrased variants miss the template (1 planner call instead of 0)
- **Seen:** e33_local_v1 `shop-category` variants ("show me the Clothing category", "go to Home & Kitchen" after
  "open the Bags category"); the bench's variants are often paraphrases, not same-shape goals.
- **Today:** template regex is exact on the literal words → miss → planner write WITH the site's examples (1 call,
  usually no patch) → the new phrasing is stored as its own template, so the phrasing is learned for next time.
- **Fix idea (strict, measured):** word alignment of the new goal against stored templates (difflib on tokens that keep
  emails / codes whole): slots = the gaps between aligned literals, trimmed of edge stopwords ("as", "with", ","),
  accepted only if every slot is non-empty, slot lengths pass the E33 guards, and the aligned literal content words
  cover >= 60% of the template's (verb synonyms: open/show/go to, log in/sign in). Safety: non-exact fills are flagged
  `fuzzy` in the log; a fuzzy recall that fails demotes the template like any other.
- **Status:** queued until more bench evidence (count how many variant runs would hit).

## F3 — a loop-round patch was stored for every round; `if found` misses plain-text names
- **Seen:** e33_local_v1 `shop-load-more` warm FAIL (replay of the cold run's program).
- **Mechanism:** cold program `repeat 10: if found "Milton Thermosteel Flask 1L": click "Add to cart" near ...; done
  ... else: click "Load more products"`. Round 3: `if found` said NO although the product was on the page - the name is
  plain text, not an element, and `_found` only checks elements -> else branch -> "Load more products" (gone) failed ->
  patch `click "Add to cart" near ...; done`. The effective program then REPLACED the else-branch's "Load more" with
  that patch for every round -> replay round 1 has no "Load more" -> fail.
- **Fix:** (a) `_found(X)`: if no element matches, the page's visible text containing X (normalised) counts as found;
  (b) `_effective`: a statement that also ran successfully on its own (in another loop round) keeps its original
  form; only statements that never succeeded are replaced by their patch.
- **Status:** queued (plan_lang.py, after package B merges).

## F4 — visually-hidden radios / checkboxes inside styled labels are invisible
- **Seen:** e33_local_v1 `shop-checkout` cold/warm/variants (5-8 calls, stuck on "Express delivery").
- **Mechanism:** `<label class="radio-card"><input type="radio" class="sr-only">Express delivery ...</label>`: the input
  is 1x1 px (sr-only), `visible()` drops it (needs > 1 px), and `<label>` is not in the SELECTOR -> the option is not in
  the element list; Laya picks "City". Very common pattern (radio cards, toggle switches, styled checkboxes).
- **Fix:** collector: a radio/checkbox input that is not visible but has a visible label (wrapping `<label>` or
  `label[for=id]`) is collected through that label (stamp on the label, role radio/checkbox, label text).
- Same run: the mobile number was typed into the site search box (field "Mobile number" absent from the planner's
  guess) -> package B's TYPE field-word guard.
- **Status:** queued (collect.js after package A merges).

## F5 — "pressed twice" guard blocks a legitimate retry with new input
- **Seen:** e33_local_v1 `shop-coupon-recovery` cold: "stopped before pressing Apply a second time on this page" - the
  task is to try a second coupon after the first is rejected.
- **Fix:** a COMMIT press is "the same submit again" only if nothing was typed/selected on that page since the last
  press; typing new input re-arms the button.
- **Status:** queued (plan_lang.py, after package B merges). Warm/variant runs of this task said done but failed the
  check - look at them after F5.

## F6 — a guessed `if found "<label>"` silently skips a REQUIRED step -> false "done"
- **Seen:** e33_local_v2 `admin-delete-user` cold + warm: `click "Delete" near "Karan Malhotra"` opened a confirm
  dialog whose button is "Delete user"; the planner had guessed `if found "Confirm": click "Confirm"` -> correctly
  "no" -> skipped -> `done "Deleted user ..."` while the user still exists (the check caught it).
- **Why it matters:** optimistic programs (E30) rely on wrong guesses FAILING so a patch fixes them; inside `if found`
  a wrong guess never fails.
- **Fix:** (1) planner prompt: use `if found` only for OPTIONAL things (cookie banners, pop-ups, "already logged in");
  required steps (confirm dialogs, next/continue buttons) are written as plain lines so a wrong guess is patched;
  (2) interpreter: `if found X` that is "no" while a dialog is open on the page (role=dialog/alertdialog, `<dialog
  open>`, aria-modal) raises StepFailed("a dialog is open: <its buttons>") so the planner can fix it; (3) collector:
  mark elements inside an open dialog (an `in_dialog` flag / path marker) so the interpreter can see it.
- **Status:** queued (plan_run.py prompt, plan_lang.py, collect.js - after the Phase 2 merges).

## F7 — a guessed error-message check misses the real message -> recovery branch skipped
- **Seen:** e37_local `shop-coupon-recovery` (all phases): `if found "Invalid coupon": type "FLAT200" ...` - the page
  says "This coupon has expired" -> "no" -> fallback coupon never applied -> false done (check caught it).
- **Fix (E37):** `if found` / `if text` whose words look like an error message (invalid, expired, error, failed,
  minimum, required ...) and that is "no" while the page DOES show an error-like sentence raises StepFailed with that
  sentence, so the planner sees the real message and picks the branch. Non-error checks stay silent.
- **Status:** fixed (tests: guessed error check, quiet non-error check).

## F8 — `done` right after an action that made the page show an error (false done)
- **Seen:** e37_local `signup-wizard` cold/warm: "Create account" -> "You must accept the Terms of Service to continue"
  (the program never ticked the box) -> `done`.
- **Fix:** before `done`, error-like sentences that are NEW since the last action are shown to the planner (once per
  message); ticking a checkbox/radio or choosing a dropdown option now re-arms the page's submit buttons (F5).

## F9 — with a dialog open, fields of the page behind it were filled
- **Seen:** e37_local `admin-invite-user`: `type "Neha Bansal" into "Name"` went into the page's "Search by name or
  email" while the invite dialog's "Full name" was open.
- **Fix:** with a dialog open, decide among its elements first; the whole page only if nothing in it fits.

## F10 — a native `<select>` elsewhere blocked the custom-dropdown path
- **Seen:** e37_local `admin-invite-user`: `select "Marketing" from "Team"` (a div dropdown) -> Laya picked the native
  select "Role" -> field check refused -> 4 patches, stuck.
- **Fix:** when the decided element is not the field (field check) the custom-dropdown path runs too.

## Public suite (e38_public) - first results
- Memory works on real YouTube (logged out): warm `yt-open-first-video` 0 calls; its variants (new queries) replay the
  learned template with 0 calls; `yt-shorts-next` warm/variant 0 calls; `yt-filter-upload-date` warm 0 calls.

## F11 — a label that is both a site-nav link and a page tab ("Shorts" on a YouTube channel)
- **Seen:** e38_public `yt-channel-tab` cold: `click "Shorts"` -> the left sidebar's "Shorts" link (global Shorts feed)
  instead of the channel's Shorts tab; roles differ (link vs tab) so the duplicate guard does not see two copies.
- **Fix idea:** treat same-label elements of different roles as copies too when one is in navigation (path contains
  nav/aside/sidebar/guide) - prefer the one in the main content, or ask; planner hint: `click "Shorts" near "<channel name>"`.
- **Status:** queued.

## F12 — popups that are not `role=dialog` (YouTube's search filters)
- **Seen:** e38_public `yt-filter-upload-date` variant: "Playlist" filter option vs a "Playlist" result link; YouTube's
  filter popup (tp-yt-paper-dialog) has no role=dialog / aria-modal, so dialog-first (F9) did not apply.
- **Fix idea:** dialog detection also for custom elements named *dialog* (tp-yt-paper-dialog, ytd-*-dialog-renderer)
  and visible fixed-position overlays above the page.
- **Status:** queued. (Also `yt-open-first-video` variant: the first result was a Short (/shorts/), the check wants
  /watch - arguably a correct answer; not a DOMPilot defect.)

## F13 — inputs without a <label> are dropped (the-internet checkboxes)
- **Seen:** e38_public `ti-checkboxes` cold (5 calls, stuck): `<input type="checkbox"> checkbox 1<br>` - the text is a
  sibling text node, not a label; `label()` finds nothing and the collector drops unlabeled elements.
- **Fix:** label a checkbox/radio by the text right after it (next sibling text / inline element), a text field by the
  text right before it ("Name: <input>"), short and trimmed; only when no other label exists.
- **Status:** queued (collect.js is being edited by fix group G3).
- Also failing in all phases, to analyse after the run: ak-dub, pst-cart-quantity, ws-static-pagination.

## F14 — e40_local: two remaining failures
- `shop-checkout` warm: "PIN code" (postal) matched the secret regex (`\bpin\b`) -> the program was stored only as a
  template, and the exact repeat went through it: slots separated by a space only ("Uttar Pradesh 226001") were split
  lazily ("Uttar" | "Pradesh 226001"). **Fixed (E42):** `pin` not followed by "code" is the only secret PIN; whitespace-
  adjacent slots are re-split by the original values' word counts.
- `shop-coupon-recovery` variant: after the real error ("Add items worth Rs 601 more to use FLAT200") the planner raised
  the quantity and applied FLAT200 again -> "pressed twice" guard (G1 re-arms only when an input VALUE changed). **Fix
  (queued until P2 merges, plan_lang.py):** another successful action on the page between the two presses (a stepper
  click) also re-arms.
