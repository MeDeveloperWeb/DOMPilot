# Localhost bench (DOMPilot)

Seven small web apps that behave like real React/Vue projects, plus 35 tasks over them. Plain HTML/JS, no
network, no CDN. They stand in for the kind of app Prakash will test: his own projects on `localhost`.

```
.venv\Scripts\python bench\local\serve.py --port 8765       # open http://localhost:8765/
.venv\Scripts\python bench\local\validate.py                # every reference must pass (about 3 min)
.venv\Scripts\python bench\local\validate.py --probe        # + which steps DOMPilot's collector cannot see
.venv\Scripts\python bench\local\validate.py --only shop admin-delete --repeat 3 -v
```

`validate.py` starts its own server on a free port, unless you pass `--port`. It opens one headless Chromium
(desktop Chrome UA, `--disable-http2`, 1280x800) and gives every run a new context.

## Files

| Path | What |
|---|---|
| `serve.py` | Static server for `apps/`. Serves `/<app>/index.html` for extension-less client routes. Listens on 127.0.0.1 and ::1. |
| `apps/_kit/` | Shared mini "framework": pushState router, toasts, modals, div dropdowns, sessionStorage state, fixed clock |
| `apps/shop/` | **Kartly** shop: search with autocomplete, category pages with a custom sort dropdown, Load more (lazy list), sizes and colour swatches, quantity steppers, cart, coupons, checkout, order page |
| `apps/admin/` | **Acme Admin**, behind a login: users table (47 users, 10 per page, search, two div dropdown filters, icon-only Edit/Delete per row, edit/delete/invite modals), orders (tabs, kebab `role=menu`, refund modal) |
| `apps/signup/` | **Joinly** 4-step signup wizard: async "email taken" check, password rules, country combobox, plan cards, terms |
| `apps/settings/` | **Nimbus** settings: switches, theme radiogroup, profile form with an unsaved-changes guard, hover-only photo actions, typed-confirmation disconnect, and a **shadow-DOM** API-token component (`tokens.js`) |
| `apps/booking/` | **CareClinic**: doctor autocomplete, calendar date picker (month arrows, disabled days), time slots (some booked), manage / reschedule / cancel a booking |
| `apps/tasky/` | **Tasky** kanban: sortable `role=button` cards, hover-only card menu, add-card composers, card detail overlay route |
| `apps/helpdesk/` | **HelpHub** help center: search, paginated article lists, FAQ accordion, feedback form, and a chat widget in a **cross-origin iframe** (`widget.html` on 127.0.0.1 inside a localhost page) |
| `tasks.json` | The 35 tasks |
| `validate.py` | Runs each reference and evaluates each check |

Fixture accounts and data: `admin@acme.test / Admin@123`, `support@acme.test / Support@123`,
`viewer@acme.test / Viewer@123` (read-only). The signup emails `prakash@test.dev`, `riya@test.dev`, `admin@test.dev`,
`test@test.dev` and `hello@test.dev` count as "already registered". Coupons: `SAVE10` (10%, at most Rs 500),
`FLAT200` (minimum order Rs 1,500), `WELCOME20` (expired). Bookings: BK-2093 / 9876501234, BK-2117 / 9123456780,
BK-2140 / 9988776655, BK-2155 / 9090909090.

## What a runner must do

- Replace `{port}` in `url` (and in `goto` steps) with the server port.
- Use a **new browser context for every run**. All app state is in sessionStorage, so a fresh context starts from
  the seed data. Reusing a tab carries the last run's cart, users and so on into the next run.
- Checks: `url_contains` / `url_regex` test the final URL. `text_present` / `text_absent` test the visible text
  (`body` innerText), plus every frame when `frames` is true. `js` is an expression run in the main frame and passes
  when truthy (an exception counts as a fail). `visited_distinct` needs at least `min` distinct main-frame URLs
  that match the regex. The apps change pages with `history.pushState`, so count same-document navigations too
  (Playwright's `framenavigated` fires for them).
- Some `js` checks compare against fixture globals that the app defines on every page: `ACME_SEED_USERS`,
  `ACME_SEED_ORDERS` (admin) and `TASKY_SEED` (tasky). This makes "change exactly one row" checks possible.
- The apps use a fixed clock: today is Tue 1 Dec 2026. Nothing is random. Booked time slots come from a hash.
- Reference selectors are Playwright selectors. Iframe steps use the frame-entering form
  `iframe#hh-widget >> internal:control=enter-frame >> #w-name`, which `page.locator()` accepts. Shadow-DOM
  steps rely on Playwright's CSS piercing open shadow roots (`api-tokens #new`).
- Extra field `variant_references`: reference steps for each variant. Only the validator uses it. Every variant
  check is validated the same way as the main check.
- Some goals ask for a report ("tell me the new total"). The check only looks at the end state. The expected
  values are in the task `notes`.

## How every task was validated

For the goal and for each variant:

1. **null**: load the start URL and do nothing. The check must FAIL, so no task is done before it starts.
2. **ref**: run the reference steps. The check must PASS, and the page must throw no JS error.
3. **cross** (warning only): after one reference, the task's other checks should fail, so the checks tell the
   variants apart.

Result: 35/35 tasks pass. The run used `--repeat 2`, so 210 reference runs (35 tasks x 3 references x 2) plus
35 null runs: 0 failures and 0 cross-check warnings. An extra one-off check confirmed the traps: the 9:00 slot is disabled, hover-only buttons
are hidden until hover, the shadow buttons are invisible to `document.querySelectorAll`, the error texts
appear, and the login and wizard guards redirect. A crawl of 47 routes showed no console or page errors.

Difficulty mix: 10 easy (d1-2, 29%), 14 medium (d3, 40%), 11 hard (d4-5, 31%). Every hard reference has 6-17 steps.

## Tasks

| id | d | ref steps | check | goal |
|---|---|---|---|---|
| shop-search-open | 2 | 3 | url_contains | search for running shoes and open the Nike Revolution 7 |
| shop-category | 1 | 1 | url_contains | open the Bags category |
| shop-category-sort | 3 | 4 | url_contains | open Footwear, sort by price high to low, open the most expensive one |
| shop-add-variant | 3 | 6 | js | add Levi's 511 Slim Fit Jeans in size 32, colour Black to my cart |
| shop-load-more | 3 | 4 | js | keep loading more products until the Milton flask appears, add it to the cart |
| shop-coupon-recovery | 4 | 10 | js | add 2 kettles, apply WELCOME20, if it fails use FLAT200, tell me the total |
| shop-checkout | 5 | 12 | js | buy the Wildcraft backpack, express delivery, COD, full address |
| admin-login | 1 | 3 | js | log in with admin@acme.test / Admin@123 |
| admin-open-profile | 3 | 5 | url_contains | log in and open the profile of Rahul Verma (page 4) |
| admin-filter-users | 3 | 7 | url_contains | log in and show only suspended Engineering users |
| admin-invite-user | 3 | 10 | js | log in and invite Neha Bansal as an Editor in Marketing |
| admin-change-role | 4 | 8 | js | log in and change Priya Sharma's role to Editor (only her row may change) |
| admin-delete-user | 4 | 6 | js | log in and delete Karan Malhotra (next to Karan Mehta) |
| admin-refund-order | 5 | 8 | js | log in and refund ORD-1043, reason Damaged item |
| signup-wizard | 3 | 14 | js | create a Joinly account (email, password, name, country, persona, plan) |
| signup-recovery | 4 | 17 | js | sign up; if the email is already registered use another one |
| settings-toggle | 2 | 2 | js | turn off marketing emails |
| settings-theme | 1 | 2 | js | switch to the dark theme |
| settings-profile-save | 3 | 3 | js | change display name and bio, then save |
| settings-disconnect-app | 3 | 4 | js | disconnect Old Portfolio (type the name to confirm) |
| settings-avatar-hover | 3 | 3 | js | remove my profile photo (hover-only button) |
| settings-api-token | 5 | 6 | js | create API token ci-bot, read only, 90 days (shadow DOM) |
| booking-doctor-profile | 2 | 3 | url_contains | find cardiologist Dr. Suresh Menon and open his profile |
| booking-cancel | 3 | 7 | js | cancel BK-2117 (mobile 9123456780), reason schedule conflict |
| booking-appointment | 5 | 9 | js | book Dr. Neha Kapoor, 15 Dec 2026 10:30 AM, patient details |
| booking-reschedule | 4 | 9 | js | reschedule BK-2093 to 18 Dec 2026 4:00 PM |
| tasky-open-card | 1 | 1 | url_contains | open the card Update README |
| tasky-add-card | 2 | 3 | js | add a card 'Write project report' to To do |
| tasky-move-card | 3 | 3 | js | move Fix login bug to Done (no other card may move) |
| tasky-card-details | 4 | 6 | js | open API rate limiting: assign Riya, add Backend label, add a checklist item |
| helpdesk-search-article | 2 | 3 | url_contains | search for refund and open 'How do I request a refund?' |
| helpdesk-faq | 1 | 1 | text_present | open the FAQ 'Do you offer student discounts?' |
| helpdesk-browse-articles | 3 | 6 | visited_distinct | open three different Account articles |
| helpdesk-feedback | 3 | 6 | js | mark 'Resetting your password' not helpful: steps are outdated |
| helpdesk-widget-ticket | 4 | 7 | text_present (frames) | message support through the cross-origin chat widget |

Each task has 2 variants of the same kind on the same site, with different values (for memory transfer). For
example, `admin-delete-user` also deletes Sneha Reddy (next to Sneha Rao) and Vikram Singh (next to Vikram Sethi).

## What today's collector cannot see (`--probe`)

`--probe` runs `dompilot/collect.js` before every reference step, the same way `extractor.py` does, and checks that
the step's target got a `data-dompilot` stamp. It only reads that file. These patterns are deliberate. They are
common in real component libraries:

| Pattern | Where | Why it is missed | Effect |
|---|---|---|---|
| `role=option` items with `tabindex=-1` (div dropdown) | shop sort, admin Team/Status filters | `[role=option]` is not in the collector's SELECTOR | `admin-filter-users` blocked. `shop-category-sort` can only finish by reading prices |
| `role=menuitem` divs (kebab menu) | admin orders | `[role=menuitem]` is not in SELECTOR | `admin-refund-order` goal and v2 blocked. v1 path (order page, "Issue refund" button) works |
| radio card with a visually hidden input (sr-only, 1px) | shop checkout "Express delivery" | the input fails `visible()` and `<label>` is not collected | `shop-checkout` goal and v2 blocked (standard delivery works) |
| `<button role=switch aria-labelledby>` with no text | settings privacy switches | the label comes only from `aria-labelledby`, so it is empty and skipped | `settings-toggle` v2 blocked |
| controls inside an open shadow root | settings API tokens | `document.querySelectorAll` does not enter shadow trees | `settings-api-token` blocked (every step) |
| display:none until `:hover` | settings photo actions, tasky card menu | the executor has no hover action | `settings-avatar-hover` blocked. Tasky has a non-hover path |

On the goal commands, 4 tasks are fully blocked by perception (`shop-checkout`, `admin-filter-users`,
`settings-avatar-hover`, `settings-api-token`) and 2 more need the other path. The other 29 are reachable today.
Hard parts the collector does see, but the planner and executor must still handle: identical labels in every
row ("Edit", "Delete", "Disconnect", "Add to cart", "+ Add a card"), near-duplicate names, pagination, async
validation, error-text branching, modals over the page, client routes, a cross-origin iframe, and toggling
label chips (clicking a label that is already on removes it).

## Fixes and decisions while building

- No task was dropped. Every task kept passes with its reference and all its variant references.
- Fixed: `.plan-card:has-text('Pro')` also matched "10 **pro**jects" (Playwright strict mode). The selector now
  matches the plan name exactly.
- Fixed in the probe: on lazy lists it read the page before the third batch had rendered. It now waits for the
  target to exist first.
- `settings-avatar-hover` was re-rated from d4 to d3. It is short; it is hard only because of hover.
- Not used as checks: toasts. They disappear after 5-15 s, and the executor runs at about 1.6 s per decision.
  Every check reads persistent state (sessionStorage), the URL, or text that stays on the page.
- Left out on purpose: drag and drop (the plan language has no drag), file upload or download (house rule), real
  payments (the checkout is cash on delivery only), and time-limited actions.
- Later (not now): E2E record/replay could reuse `reference` lists as the recorded form of a test.
