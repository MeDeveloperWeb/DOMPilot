r"""
RESEARCH E41 (public-suite root causes, group P1): what the collector must see and say on the public pages that
failed in e38_public - rich-text editors, calendars, autocomplete and react-select fields, broken <label for>,
sortable tables, JS-only tabs (cursor:pointer), tree toggles, sliders, number chips, page chrome, custom dialogs,
and the new Element fields `chrome`, `state` and `options` (the shared element contract).
Offline pages that copy the live markup, real Chromium (one browser for the module), no model.
    .venv\Scripts\python -m pytest tests\test_e41_collector.py -q
"""

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dompilot"))
from extractor import Element, extract, locate                            # noqa: E402


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        yield b
        b.close()


@pytest.fixture
def page(browser):
    pg = browser.new_page(viewport={"width": 1280, "height": 800})
    yield pg
    pg.close()


def read(page, html, wait=50):
    page.set_content(html)
    page.wait_for_timeout(wait)
    return extract(page)


def by_label(els, text):
    return next((e for e in els if e.label.strip() == text), None)


def labels(els):
    return [e.label for e in els]


# --- ti-tinymce-iframe: a rich-text editor's editing host is a field ----------------------------------------------

TINY = """<html><body><h3>An iFrame containing the TinyMCE WYSIWYG Editor</h3>
<iframe id="mce_0_ifr" title="Rich Text Area" width="600" height="220" srcdoc='<html><body id="tinymce"
  contenteditable="true" aria-label="Rich Text Area. Press ALT-0 for help."><p>Your content goes here.</p></body></html>'>
</iframe></body></html>"""


def test_tinymce_editing_host_is_an_input_named_by_its_aria_label(page):
    els = read(page, TINY, wait=300)
    ed = by_label(els, "Rich Text Area. Press ALT-0 for help.")
    assert ed is not None and ed.role == "input" and ed.frame          # was button "Your content goes here."
    assert by_label(els, "Your content goes here.") is None
    locate(page, ed).fill("Hello from DOMPilot")                        # Playwright fill() replaces the content
    body = page.frames[1].evaluate("document.body.innerText")
    assert body.strip() == "Hello from DOMPilot"


EDITORS = """<html><body>
<div class="ProseMirror" contenteditable="true" data-placeholder="Write a comment"
     style="width:400px;height:80px;border:1px solid #ccc"><p>Draft <a href="/x">a link</a> here</p></div>
<div contenteditable="plaintext-only" aria-label="Notes" style="width:400px;height:40px;border:1px solid #ccc"></div>
<div contenteditable="" style="width:400px;height:40px;border:1px solid #ccc">Edited text</div>
</body></html>"""


def test_contenteditable_hosts_are_inputs_and_their_children_are_not(page):
    els = read(page, EDITORS)
    assert by_label(els, "Write a comment").role == "input"            # the placeholder, not the draft text
    assert by_label(els, "Notes").role == "input"                      # contenteditable="plaintext-only"
    assert by_label(els, "Edited text").role == "input"                # contenteditable="" (no name: its text)
    assert by_label(els, "a link").role == "link"                      # a link inside the editor stays a link
    assert sum(1 for e in els if e.role == "input") == 3               # the <p> inside the host is not a field


# --- et-iframe-counter + pta-exceptions: a broken <label for> still names the field next to it; value is content --

COUNTER = """<html><body>
<label for="total">Total Value:</label><input type="number" id="total" value="0" readonly>
<label for="incBy">+= Amount:</label><input type="number" id="incField" value="5">
<button>Add Amount</button>
<p>This paragraph is a long instruction that explains the page and is not the name of anything at all.</p>
<input type="text" value="hello">
</body></html>"""


def test_value_is_not_a_name_and_a_broken_label_for_still_names_its_field(page):
    els = read(page, COUNTER)
    assert by_label(els, "Total Value:") is not None
    amount = by_label(els, "+= Amount:")
    assert amount is not None and amount.role == "input"                 # was input "5" (its value)
    assert by_label(els, "5") is None
    assert by_label(els, "hello") is not None          # nothing else names it: the value is a last resort, not dropped


ROWS = """<html><body>
<div id="row1"><label for="row_input">Row 1</label><input type="text" class="input-field" value="Pizza" disabled>
  <button name="Edit">Edit</button></div>
<div id="row2"><label for="row_input">Row 2</label><input type="text" class="input-field"><button name="Save">Save</button></div>
</body></html>"""


def test_rows_with_a_label_for_a_missing_id_are_named_by_that_label(page):
    els = read(page, ROWS)
    r1, r2 = by_label(els, "Row 1"), by_label(els, "Row 2")
    assert r2 is not None and r2.role == "input"                        # was dropped (no name)
    assert r1 is not None and "disabled" in r1.state.split(",")         # was input "Pizza"
    assert "disabled" not in r2.state.split(",")
    locate(page, r2).fill("Burger")
    assert page.evaluate("document.querySelector('#row2 input').value") == "Burger"


# --- dq-autocomplete + dq-practice-form: react-select inputs and column labels ------------------------------------

AUTOCOMPLETE = """<html><body>
<div id="autoCompleteMultiple"><span>Type multiple color names</span>
  <div class="auto-complete__control" id="autoCompleteMultipleContainer">
    <div class="auto-complete__value-container">
      <div class="auto-complete__placeholder" id="react-select-2-placeholder"></div>
      <div class="auto-complete__input-container" data-value=""><input class="auto-complete__input" autocomplete="off"
        id="autoCompleteMultipleInput" type="text" role="combobox" aria-autocomplete="list" aria-expanded="false"
        aria-haspopup="true" aria-describedby="react-select-2-placeholder" value="" style="width:200px"></div>
    </div><div class="auto-complete__indicators"><span class="sep"></span></div></div></div>
<div id="autoCompleteSingle"><span>Type single color name</span>
  <div class="auto-complete__control"><div class="auto-complete__value-container">
    <div class="auto-complete__input-container"><input id="autoCompleteSingleInput" type="text" role="combobox"
      value="" style="width:200px"></div></div></div></div>
</body></html>"""


def test_react_select_input_is_named_by_the_text_before_its_widget(page):
    els = read(page, AUTOCOMPLETE)
    multi, single = by_label(els, "Type multiple color names"), by_label(els, "Type single color name")
    assert multi is not None and multi.role == "input"                  # was dropped: no input on the page
    assert single is not None and single.role == "input"


FORM = """<html><body><form id="userForm">
<div class="mt-2 row"><div class="col-md-3"><label id="dateOfBirth-label">Date of Birth</label></div>
  <div class="col-md-9"><div class="react-datepicker-wrapper"><div class="react-datepicker__input-container">
    <input type="text" id="dateOfBirthInput" class="form-control" value="28 Nov 2026"></div></div></div></div>
<div class="mt-2 row"><div class="col-md-3"><label id="subjects-label">Subjects</label></div>
  <div class="col-md-9"><div class="subjects-auto-complete__control"><div class="subjects-auto-complete__value-container">
    <div class="subjects-auto-complete__input-container"><input id="subjectsInput" type="text" autocomplete="off"
      value="" style="width:200px"></div></div></div></div></div>
<div class="mt-2 row" id="stateCity-wrapper"><div class="col-md-3"><label id="stateCity-label">State and City</label></div>
  <div class="col-md-4"><div id="state"><div class="css-control"><div class="css-value">
    <div class="css-placeholder" id="react-select-3-placeholder">Select State</div>
    <div class="css-input"><input id="react-select-3-input" type="text" aria-describedby="react-select-3-placeholder"
      value="" style="width:150px"></div></div></div></div></div>
  <div class="col-md-4"><div id="city"><div class="css-control"><div class="css-value">
    <div class="css-placeholder" id="react-select-4-placeholder">Select City</div>
    <div class="css-input"><input id="react-select-4-input" type="text" aria-describedby="react-select-4-placeholder"
      value="" style="width:150px"></div></div></div></div></div></div>
<button type="submit" id="submit">Submit</button>
</form></body></html>"""


def test_a_hidden_description_does_not_name_a_field(page):
    els = read(page, """<html><body><p>Enter your code</p><input id="c" aria-describedby="err" style="width:120px">
                        <div id="err" style="display:none">This code is not valid</div></body></html>""")
    assert by_label(els, "Enter your code") is not None and by_label(els, "This code is not valid") is None


def test_practice_form_fields_get_their_column_labels(page):
    els = read(page, FORM)
    dob = by_label(els, "Date of Birth")
    assert dob is not None and dob.role == "input"                       # was "28 Nov 2026" (changes every day)
    assert by_label(els, "28 Nov 2026") is None
    assert by_label(els, "Subjects") is not None and by_label(els, "Subjects").role == "input"   # was dropped
    assert by_label(els, "Select State") is not None                     # aria-describedby: was dropped
    assert by_label(els, "Select City") is not None


# --- dq-date-picker: every day of a calendar, not only the roving-tabindex one ------------------------------------

def _calendar():
    days = []
    for d in range(1, 32):
        wd = ["Thursday", "Friday", "Saturday", "Sunday", "Monday", "Tuesday", "Wednesday"][(d - 1) % 7]
        suf = "th" if 11 <= d <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(d % 10, "th")
        tab = "0" if d == 28 else "-1"
        dis = ' aria-disabled="true"' if d == 31 else ' aria-disabled="false"'
        days.append(f'<div class="react-datepicker__day react-datepicker__day--{d:03d}" tabindex="{tab}" role="gridcell"'
                    f' aria-label="Choose {wd}, May {d}{suf}, 2025"{dis} data-d="{d}">{d}</div>')
    weeks = "".join('<div class="react-datepicker__week" role="row">' + "".join(days[i:i + 7]) + "</div>"
                    for i in range(0, 31, 7))
    return ('<html><head><style>.react-datepicker__day{display:inline-block;width:30px}</style></head><body>'
            '<div class="react-datepicker__month" role="grid" aria-label="month 2025-05">' + weeks + "</div>"
            # React's listeners are not attributes: one delegated handler, like react-datepicker
            "<script>document.querySelector('.react-datepicker__month').addEventListener('click', (e) => "
            "document.body.dataset.day = e.target.dataset.d);</script></body></html>")


def test_every_calendar_day_is_collected_with_its_aria_label(page):
    els = read(page, _calendar())
    day = by_label(els, "Choose Tuesday, May 20th, 2025")
    assert day is not None                                               # was missing: only the tabindex=0 day (28th)
    assert by_label(els, "Choose Saturday, May 31st, 2025") is None      # aria-disabled days are not offered
    assert sum(1 for e in els if e.label.startswith("Choose ")) == 30
    locate(page, day).click(timeout=3000)
    assert page.evaluate("document.body.dataset.day") == "20"


DATA_GRID = ("""<html><body><div role="grid" class="ag-root" aria-label="Users">""" + "".join(
    f'<div role="row" class="ag-row">' + "".join(
        f'<div role="gridcell" class="ag-cell" tabindex="{0 if (r, c) == (0, 0) else -1}">{r * 10 + c}</div>'
        for c in range(6)) + "</div>" for r in range(20)) + "</div></body></html>")


def test_data_grid_cells_are_not_listed_like_calendar_days(page):
    cells = [e for e in read(page, DATA_GRID) if e.path.endswith("div.ag-cell")]
    assert len(cells) <= 1                                               # only the focused cell, as before


ROVING = """<html><body>
<div role="toolbar" aria-label="Format"><div class="tool" tabindex="0">Bold</div><div class="tool" tabindex="-1">Italic</div>
  <div class="tool" tabindex="-1">Underline</div><span class="sep" tabindex="-1">|</span></div>
<div class="sentinel" tabindex="-1">Focus trap start</div>
</body></html>"""


def test_roving_tabindex_items_of_a_widget_are_collected(page):
    els = read(page, ROVING)
    assert by_label(els, "Italic") is not None and by_label(els, "Underline") is not None
    assert not any("|" in e.label for e in els)                          # not like the widget's focusable item
    assert by_label(els, "Focus trap start") is None                     # tabindex=-1 outside a widget: as before


# --- dq-date-picker/year-select: a select carries its options; an unlabeled one is named by its code words -------

YEARS = "".join(f"<option value='{y}'>{y}</option>" for y in range(1900, 2101))
MONTHS = "".join(f"<option>{m}</option>" for m in ["January", "February", "March", "April", "May", "June", "July",
                                                    "August", "September", "October", "November", "December"])
SELECTS = f"""<html><body>
<div class="react-datepicker__header"><div class="react-datepicker__current-month">May 2025</div>
<div class="react-datepicker__header__dropdown">
  <div class="react-datepicker__month-dropdown-container"><select class="react-datepicker__month-select">{MONTHS}</select></div>
  <div class="react-datepicker__year-dropdown-container"><select class="react-datepicker__year-select">{YEARS}</select></div>
</div></div>
<label for="many">Many</label><select id="many">{"".join(f"<option>Option number {i} " + "x" * 90 + "</option>" for i in range(400))}</select>
<select class="form-select"><option>Small</option><option>Large</option></select>
<button>Go</button>
</body></html>"""


def test_selects_carry_their_options(page):
    els = read(page, SELECTS)
    year = next(e for e in els if e.role == "select" and "2025" in e.options)
    assert len(year.options) == 201 and year.options[0] == "1900" and year.options[-1] == "2100"
    many = by_label(els, "Many")
    assert len(many.options) == 300 and all(len(o) <= 80 for o in many.options)
    assert by_label(els, "Go").options == []


def test_unlabeled_selects_are_named_by_their_code_words(page):
    els = read(page, SELECTS)
    assert by_label(els, "datepicker year select") is not None           # was "1900 1901 1902 ..." (cut at 80)
    assert by_label(els, "datepicker month select") is not None          # not "May 2025": a value, not a name
    assert by_label(els, "Small Large") is not None                      # form-select says nothing: options, as before


# --- pta-table-filter: control state; a listbox trigger says its name and its current choice ----------------------

FILTERS = """<html><body>
<fieldset><legend>Language</legend>
  <label><input type="radio" name="lang" value="Any" checked> Any</label>
  <label><input type="radio" name="lang" value="Java"> Java</label></fieldset>
<fieldset><legend>Level</legend>
  <label><input type="checkbox" name="level" value="Beginner" checked> Beginner</label>
  <label><input type="checkbox" name="level" value="Intermediate" checked> Intermediate</label>
  <label><input type="checkbox" name="level" value="Advanced"> Advanced</label></fieldset>
<fieldset><legend>Min enrollments</legend>
  <div class="dropdown" id="enrollDropdown" data-value="any" tabindex="0" role="listbox" aria-label="Minimum enrollments">
    <div class="dropdown-button" role="button" tabindex="0" aria-expanded="false"><span class="dropdown-label">Any</span></div>
    <ul class="dropdown-menu" role="listbox" style="display:none">
      <li role="option" data-value="any" aria-selected="true">Any</li><li role="option" data-value="5000">5,000+</li></ul>
  </div></fieldset>
<div role="tablist"><button role="tab" aria-selected="true">Overview</button><button role="tab" aria-selected="false">Reviews</button></div>
<button aria-pressed="true">Bold</button><button aria-expanded="true">Menu open</button><button disabled>Can't press</button>
<div role="switch" aria-checked="false" tabindex="0">Wi-Fi</div>
<input type="checkbox" id="mix"><label for="mix">Some selected</label>
<script>document.getElementById('mix').indeterminate = true;</script>
</body></html>"""


def test_state_says_checked_selected_disabled_expanded(page):
    els = read(page, FILTERS)
    st = {e.label: set(e.state.split(",")) - {""} for e in els}
    assert st["Beginner"] == {"checked"} and st["Intermediate"] == {"checked"} and st["Advanced"] == {"unchecked"}
    assert st["Any"] == {"checked"} and st["Java"] == {"unchecked"}
    assert st["Overview"] == {"selected"} and st["Reviews"] == set()
    assert st["Bold"] == {"checked"} and st["Menu open"] == {"expanded"} and st["Can't press"] == {"disabled"}
    assert st["Wi-Fi"] == {"unchecked"} and st["Some selected"] == {"mixed"}


def test_labels_do_not_change_with_state(page):
    els = read(page, FILTERS)
    assert {"Beginner", "Intermediate", "Advanced", "Any", "Java"} <= set(labels(els))


def test_listbox_trigger_is_named_by_its_aria_label_and_current_choice(page):
    els = read(page, FILTERS)
    trig = [e for e in els if e.label == "Minimum enrollments: Any"]
    assert trig                                                          # was button "Any" (twice)
    assert [e.label for e in els if e.label == "Any"] == ["Any"]         # only the Language radio is "Any" now
    assert set(trig[-1].state.split(",")) >= {"collapsed"}


def test_click_state_is_read_live(page):
    els = read(page, FILTERS)
    locate(page, by_label(els, "Advanced")).click(timeout=3000)
    assert by_label(extract(page), "Advanced").state == "checked"


# --- ti-checkboxes (F13): an unlabeled checkbox is named by the text next to it -----------------------------------

CHECKBOXES = """<html><body><h3>Checkboxes</h3>
<form id="checkboxes"><input type="checkbox"> checkbox 1<br><input type="checkbox" checked=""> checkbox 2</form>
<table><tr><td><input type="checkbox" name="pick"></td><td>Alice</td><td><button>Edit</button></td></tr>
       <tr><td><input type="checkbox" name="pick"></td><td>Bob</td><td><button>Edit</button></td></tr></table>
<p>Name: <input type="text" name="n2" style="width:100px"></p>
</body></html>"""


def test_unlabeled_checkboxes_are_named_by_adjacent_text(page):
    els = read(page, CHECKBOXES)
    c1, c2 = by_label(els, "checkbox 1"), by_label(els, "checkbox 2")
    assert c1 is not None and c1.role == "checkbox" and c1.state == "unchecked"   # was dropped (F13)
    assert c2 is not None and c2.state == "checked"
    assert by_label(els, "Alice").role == "checkbox" and by_label(els, "Bob").role == "checkbox"   # not "pick"
    locate(page, c1).click(timeout=3000)
    assert page.evaluate("document.querySelectorAll('#checkboxes input')[0].checked") is True


def test_text_field_with_a_name_attribute_keeps_it(page):
    els = read(page, CHECKBOXES)
    assert by_label(els, "n2") is not None                               # unchanged: name before nearby text


# --- ti-slider: an unlabeled range input is a slider with its bounds ----------------------------------------------

SLIDER = """<html><body><div class="example"><h3>Horizontal Slider</h3>
<h4 class="subheader">Set the focus on the slider (by clicking on it) and use the arrow keys to move it right and left.
Or click and drag the slider with your mouse. It will indicate the value of the slider to the right.</h4>
<div class="sliderContainer"><input type="range" min="0.0" max="5.0" step="0.5" value="0"
  onchange="document.getElementById('range').textContent = this.value"><span id="range">0</span></div></div>
<div role="slider" tabindex="0" aria-valuemin="1" aria-valuemax="10" aria-valuenow="3" style="width:200px;height:10px"></div>
<div role="slider" tabindex="0" aria-label="Volume" aria-valuemin="0" aria-valuemax="100" style="width:200px;height:10px"></div>
</body></html>"""


def test_slider_is_collected_with_its_range_and_can_be_set(page):
    els = read(page, SLIDER)
    s = by_label(els, "slider (0-5)")
    assert s is not None and s.role == "input"                           # was dropped (no name, value "0" is junk)
    # an ARIA slider div stays a button: fill() cannot set it (YouTube's "Seek slider" kept its role, live E41 check)
    assert by_label(els, "slider (1-10)").role == "button"               # was dropped (no name)
    assert by_label(els, "Volume").role == "button"
    locate(page, s).fill("3.5")
    assert page.evaluate("document.getElementById('range').textContent") == "3.5"


# --- ti-table-sort: sortable column headers -----------------------------------------------------------------------

TABLES = """<html><body>
<h3>Example 1</h3><table id="table1" class="tablesorter"><thead><tr><th class="header"><span>Last Name</span></th>
  <th class="header"><span>Due</span></th></tr></thead><tbody><tr><td>Smith</td><td>$50.00</td></tr></tbody></table>
<h3>Example 2</h3><table id="table2" class="tablesorter"><thead><tr><th class="header"><span class="last-name">Last Name</span></th>
  <th class="header"><span class="dues">Due</span></th></tr></thead><tbody><tr><td>Doe</td><td>$100.00</td></tr></tbody></table>
<table id="dt"><thead><tr><th class="sorting">Office</th><th aria-sort="ascending">Age</th><th>Notes</th></tr></thead></table>
<table id="plain"><thead><tr><th>Plain header</th></tr></thead><tbody><tr><td>x</td></tr></tbody></table>
<script>document.querySelectorAll('#table2 th').forEach((th, i) => th.addEventListener('click', () =>
  document.body.dataset.sorted = 'table2-' + i));</script>
</body></html>"""


def test_sortable_column_headers_are_buttons(page):
    els = read(page, TABLES)
    dues = [e for e in els if e.label == "Due"]
    assert len(dues) == 2 and all(e.role == "button" for e in dues)      # was: no headers at all
    assert by_label(els, "Office") is not None and by_label(els, "Age") is not None
    assert by_label(els, "Plain header") is None                         # a table that does not sort: as before
    locate(page, dues[1]).click(timeout=3000)
    assert page.evaluate("document.body.dataset.sorted") == "table2-1"


# --- ak-dub: JS tabs and server buttons that only a pointer cursor reveals ----------------------------------------

TABS = """<html><head><style>.tab, .server { cursor: pointer; display: inline-block; padding: 4px; }</style></head><body>
<div class="player-tabs"><span class="tab" data-id="sub">Soft Sub</span><span class="tab" data-id="dub">Dub</span></div>
<div class="servers"><span class="server" data-s="1"><i class="ico"></i> Server 1</span>
  <span class="server" data-s="2"><i class="ico"></i> Server 2</span></div>
<a href="/watch/2"><span style="cursor:pointer">Episode 2</span></a>
<div style="cursor:pointer">A long promotional paragraph that is far more than forty characters long and names nothing.</div>
<label style="cursor:pointer" for="rm">Remember me</label><input type="checkbox" id="rm">
<div style="cursor:pointer;display:none">Hidden tab</div>
<div style="cursor:pointer"><button>Real button</button></div>
<script>document.querySelectorAll('.tab').forEach(t => t.addEventListener('click', () => document.body.dataset.tab = t.dataset.id));
document.querySelectorAll('.server').forEach(t => t.addEventListener('click', () => document.body.dataset.server = t.dataset.s));</script>
</body></html>"""


def test_pointer_cursor_elements_are_collected_as_buttons(page):
    els = read(page, TABS)
    for name in ("Soft Sub", "Dub", "Server 1", "Server 2"):
        e = by_label(els, name)
        assert e is not None and e.role == "button", name                # were never collected
    locate(page, by_label(els, "Dub")).click(timeout=3000)
    locate(page, by_label(els, "Server 2")).click(timeout=3000)
    assert page.evaluate("[document.body.dataset.tab, document.body.dataset.server]") == ["dub", "2"]


def test_pointer_pass_is_bounded(page):
    els = read(page, TABS)
    assert labels(els).count("Episode 2") == 1                           # inside a link: the link only
    assert not any(e.label.startswith("A long promotional") for e in els)
    assert [e.role for e in els if e.label == "Remember me"] == ["checkbox"]   # a label is its input
    assert by_label(els, "Hidden tab") is None
    assert labels(els).count("Real button") == 1                         # a wrapper of a real control
    assert not any(e.label == "" for e in els)


TILES = """<html><head><style>.cat-tile{cursor:pointer;display:inline-block;padding:8px}</style></head><body>
<nav class="catnav"><a href="/shop/c/bags">Bags</a></nav>
<div class="cat-tiles"><div class="cat-tile" data-href="/shop/c/bags">Bags</div></div></body></html>"""


def test_js_tile_exposes_its_data_href_so_it_is_the_same_choice_as_the_link(page):
    els = read(page, TILES)
    link, tile = by_label(els, "Bags"), [e for e in els if e.label == "Bags"][-1]
    assert (link.role, tile.role) == ("link", "button")                 # the bench shop's category tiles
    assert tile.href == link.href and tile.href.endswith("/shop/c/bags")
    from runtime import Runtime                                          # E34's exact path: copies to one place
    assert Runtime.exact_match('click "Bags"', els)[1] is link


MANY_POINTERS = ("<html><head><style>.chip{cursor:pointer;display:inline-block}</style></head><body>"
                 + "".join(f'<span class="chip">Chip {i}</span>' for i in range(300)) + "</body></html>")


def test_pointer_pass_adds_at_most_a_cap(page):
    chips = [e for e in read(page, MANY_POINTERS) if e.label.startswith("Chip ")]
    assert 0 < len(chips) <= 50 and chips[0].label == "Chip 0"


LINKS_WITH_POINTER_SPANS = ("<html><body>" + "".join(
    f'<a href="/v/{i}" style="cursor:pointer"><span>Video {i}</span><span>1.2M views</span><span>3 days ago</span></a>'
    for i in range(400)) + "</body></html>")


def test_elements_inside_collected_links_cost_no_style_lookup(page):
    page.set_content(LINKS_WITH_POINTER_SPANS)
    page.evaluate("""() => { const g = window.getComputedStyle; window.__calls = 0;
                             window.getComputedStyle = function (...a) { window.__calls++; return g.apply(this, a); }; }""")
    assert len(extract(page)) == 400
    assert page.evaluate("window.__calls") <= 400 + 40          # visible() of each link; nothing for what is inside


# --- yt-playback-speed/number-labels: a number that is the whole content names the element ------------------------

CHIPS = """<html><body><div class="ytp-variable-speed-panel-chips">
<button class="ytp-button ytp-variable-speed-panel-preset-button"><span>1.0</span></button>
<button class="ytp-button ytp-variable-speed-panel-preset-button"><span>1.25</span></button>
<button class="ytp-button ytp-variable-speed-panel-preset-button"><span>1.5</span></button>
<button class="ytp-button ytp-variable-speed-panel-preset-button"><span>2.0</span></button></div>
<nav><a class="page-link" href="?p=3"><span>3</span></a></nav>
<a class="cart-link" href="/cart" style="display:inline-block;width:32px;height:32px"><svg width="16" height="16"></svg><span>2</span></a>
</body></html>"""


def test_number_chips_are_named_by_their_number(page):
    els = read(page, CHIPS)
    assert {"1.0", "1.25", "1.5", "2.0", "3"} <= set(labels(els))        # was "ytp (1.5)" etc.
    assert by_label(els, "cart (2)") is not None                         # next to an icon it is still a badge


# --- dq-checkbox-tree: rc-tree's expand toggles -------------------------------------------------------------------

TREE = """<html><head><style>.rc-tree-switcher{display:inline-block;width:16px;height:16px;cursor:pointer;background:#ccc}
.rc-tree-checkbox{display:inline-block;width:14px;height:14px;border:1px solid #333}
.rc-tree-treenode{padding:2px}</style></head><body>
<div role="tree" class="rc-tree" id="tree"></div>
<script>
const KIDS = { Home: ['Desktop', 'Documents', 'Downloads'], Desktop: ['Notes', 'Commands'] };
const open = new Set();
function row(name, depth) {
  const d = document.createElement('div');
  d.className = 'rc-tree-treenode'; d.setAttribute('role', 'treeitem');
  if (KIDS[name]) d.setAttribute('aria-expanded', String(open.has(name)));
  d.innerHTML = '<span aria-hidden="true" class="rc-tree-indent">' + '<span class="rc-tree-indent-unit"></span>'.repeat(depth) +
    '</span>' + (KIDS[name] ? '<span class="rc-tree-switcher"></span>' : '<span class="rc-tree-switcher-noop"></span>') +
    '<span class="rc-tree-checkbox" role="checkbox" aria-checked="false" aria-label="Select ' + name + '"></span>' +
    '<span title="' + name + '" class="rc-tree-node-content-wrapper"><span class="rc-tree-title">' + name + '</span></span>';
  const sw = d.querySelector('.rc-tree-switcher');
  if (sw) sw.addEventListener('click', () => { open.has(name) ? open.delete(name) : open.add(name); render(); });
  d.querySelector('.rc-tree-checkbox').addEventListener('click', (e) => e.target.setAttribute('aria-checked', 'true'));
  return d;
}
function render() {
  const t = document.getElementById('tree'); t.innerHTML = '';
  const walk = (name, depth) => { t.appendChild(row(name, depth)); if (open.has(name)) (KIDS[name] || []).forEach(k => walk(k, depth + 1)); };
  walk('Home', 0);
}
render();
</script></body></html>"""


def test_tree_toggles_are_buttons_and_dead_rows_are_not_listed(page):
    els = read(page, TREE)
    exp = by_label(els, "Expand Home")
    assert exp is not None and exp.role == "button" and exp.state == "collapsed"   # the bare switcher span
    assert by_label(els, "Home") is None                                 # the row does nothing when clicked
    assert by_label(els, "Select Home").role == "checkbox"
    locate(page, exp).click(timeout=3000)
    els = extract(page)
    assert by_label(els, "Collapse Home").state == "expanded"
    assert by_label(els, "Expand Desktop") is not None and by_label(els, "Select Documents") is not None
    locate(page, by_label(els, "Expand Desktop")).click(timeout=3000)
    assert by_label(extract(page), "Select Notes") is not None


# --- yt-channel-tab (F11): page chrome --------------------------------------------------------------------------

CHROME = """<html><body>
<header><a href="/">Logo home</a></header>
<ytd-mini-guide-renderer role="navigation" style="display:block"><a href="/shorts/">Shorts</a></ytd-mini-guide-renderer>
<main><article><header><a href="/post">Post title</a></header><p>Body</p></article>
  <div role="tablist"><yt-tab-shape role="tab" tabindex="0" style="display:inline-block">Shorts</yt-tab-shape></div>
  <div role="complementary"><button>Player button</button></div></main>
<footer><a href="/about">About us</a></footer>
<div role="contentinfo"><a href="/terms">Terms</a></div>
<host-x></host-x>
<script>customElements.define('host-x', class extends HTMLElement { connectedCallback() {
  this.attachShadow({ mode: 'open' }).innerHTML = '<nav><button>Shadow nav item</button></nav>'; } });</script>
</body></html>"""


def test_chrome_flags_navigation_banner_and_footer_only(page):
    els = read(page, CHROME)
    ch = {(e.role, e.label): e.chrome for e in els}
    assert ch[("link", "Shorts")] is True and ch[("button", "Shorts")] is False
    assert ch[("link", "Logo home")] is True and ch[("link", "About us")] is True and ch[("link", "Terms")] is True
    assert ch[("link", "Post title")] is False                           # an article's header is not page chrome
    assert ch[("button", "Player button")] is False                      # aside/complementary is not chrome
    assert ch[("button", "Shadow nav item")] is True                     # through shadow roots


# --- yt-filter-upload-date (F12): custom dialog elements and fixed overlays ---------------------------------------

YT_FILTERS = """<html><body>
<div id="contents"><a href="/@Telusko/playlists">Playlist</a><a href="/watch?v=1">Space news today</a></div>
<tp-yt-paper-dialog style="position:fixed;top:150px;left:340px;width:600px;height:400px;z-index:2202;background:#fff;display:block">
  <ytd-search-filter-options-dialog-renderer style="display:block"><button>Playlist</button><button>This week</button>
  </ytd-search-filter-options-dialog-renderer></tp-yt-paper-dialog>
</body></html>"""


def test_custom_dialog_element_is_a_modal_dialog(page):
    els = read(page, YT_FILTERS)
    pop = next(e for e in els if e.label == "Playlist" and e.role == "button")
    link = next(e for e in els if e.label == "Playlist" and e.role == "link")
    assert (pop.dialog, pop.modal) == (True, True)                       # was (False, False)
    assert (link.dialog, link.modal) == (False, False)
    assert by_label(els, "This week").modal is True


CORNER_DIALOG = """<html><body><button>Page button</button>
<cookie-dialog style="position:fixed;bottom:0;right:0;width:300px;height:100px;display:block;background:#fff">
  <button>Accept cookies</button></cookie-dialog></body></html>"""


def test_custom_dialog_away_from_the_centre_is_not_modal(page):
    els = read(page, CORNER_DIALOG)
    assert (by_label(els, "Accept cookies").dialog, by_label(els, "Accept cookies").modal) == (True, False)
    assert by_label(els, "Page button").dialog is False


OVERLAY = """<html><body><button>Page button</button>
<div id="modal" style="position:fixed;top:200px;left:400px;width:480px;height:300px;z-index:1000;background:#fff">
  <p>Special offer</p><button>Close</button></div></body></html>"""

BACKDROP = """<html><body><button>Page button</button>
<div style="position:fixed;inset:0;background:rgba(0,0,0,.5);z-index:50"></div>
<div style="position:fixed;inset:0;z-index:51"><div style="margin:300px auto;width:300px;height:200px;background:#fff">
  <button>Got it</button></div></div></body></html>"""


@pytest.mark.parametrize("html,name", [(OVERLAY, "Close"), (BACKDROP, "Got it")])
def test_fixed_overlay_above_the_page_is_a_modal_dialog(page, html, name):
    els = read(page, html)
    assert (by_label(els, name).dialog, by_label(els, name).modal) == (True, True)
    assert (by_label(els, "Page button").dialog, by_label(els, "Page button").modal) == (False, False)


NOT_OVERLAYS = """<html><body style="margin:0">
<header style="position:fixed;top:0;left:0;right:0;height:56px;z-index:10;background:#fff"><a href="/">Home</a></header>
<div style="position:fixed;inset:0;top:56px;background:#fff;overflow:auto"><div style="padding:300px 500px">
  <button>Inside the app shell</button></div></div>
<button style="position:fixed;right:20px;bottom:20px;z-index:60">Chat with us</button>
<div style="position:fixed;left:0;top:56px;bottom:0;width:200px;z-index:5;background:#eee"><a href="/s">Sidebar link</a></div>
</body></html>"""


def test_headers_launchers_sidebars_and_app_shells_are_not_dialogs(page):
    els = read(page, NOT_OVERLAYS)
    for name in ("Home", "Inside the app shell", "Chat with us", "Sidebar link"):
        e = by_label(els, name)
        assert e is not None and (e.dialog, e.modal) == (False, False), name


# --- the shared element contract reaches every reader -------------------------------------------------------------

def test_element_has_the_contract_fields_with_defaults():
    e = Element(index=0, role="button", label="OK", selector="")
    assert (e.chrome, e.state, e.options) == (False, "", [])
    assert Element(index=1, role="button", label="x", selector="").options is not e.options   # no shared list


def test_extractor_fills_the_contract_fields(page):
    els = read(page, FILTERS + "<nav><a href='/'>Top</a></nav><select aria-label='Size'><option>S</option><option>M</option></select>")
    size = by_label(els, "Size")
    assert size.role == "select" and size.options == ["S", "M"]
    assert by_label(els, "Top").chrome is True
    assert isinstance(by_label(els, "Beginner").state, str)


def test_extension_reader_carries_the_contract_fields(page):
    src = (ROOT / "extension" / "panel.js").read_text(encoding="utf-8")
    funcs = "".join(re.search(rf"async function {n}\(.*?\n}}\n", src, re.S).group(0) for n in ("collectFrames", "readPage"))
    page.set_content("<html><body></body></html>")
    out = page.evaluate("""(funcs) => {
      const chrome = { tabs: { get: async () => ({ url: 'u', title: 't' }) }, scripting: { executeScript: async (o) =>
        o.files ? [] : o.target.allFrames ? [{ frameId: 0, result: [
            { role: 'select', label: 'Year', options: ['2024', '2025'], state: 'disabled', chrome: true },
            { role: 'button', label: 'Page' }] }]
          : [{ result: 'text' }] } };
      let frameOf = [];
      return eval(funcs + '; readPage(1)');
    }""", funcs)
    got = [(e["label"], e["chrome"], e["state"], e["options"]) for e in out["elements"]]
    assert got == [("Year", True, "disabled", ["2024", "2025"]), ("Page", False, "", [])]


def test_server_carries_the_contract_fields():
    from server import ExtensionEnv
    env = ExtensionEnv({"elements": [{"index": 0, "role": "select", "label": "Year", "chrome": True, "state": "disabled",
                                      "options": ["2024", "2025"]},
                                     {"index": 1, "role": "button", "label": "Page"}]})
    assert [(e.chrome, e.state, e.options) for e in env.elements] == [(True, "disabled", ["2024", "2025"]),
                                                                      (False, "", [])]


def test_server_step_mode_carries_the_contract_fields(monkeypatch):
    import server
    seen = {}

    class RT:
        history = []

        def decide(self, _ctx, _goal, els):
            seen["els"] = els
            return {"status": "defer", "reason": "test", "confidence": 0.0, "top": []}

    monkeypatch.setattr(server, "RT", RT())
    server.decide_step({"goal": "x", "use_planner": False,
                        "elements": [{"index": 0, "role": "checkbox", "label": "A", "state": "checked", "chrome": True,
                                      "dialog": True, "modal": True}]})
    e = seen["els"][0]
    assert (e.state, e.chrome, e.dialog, e.modal) == ("checked", True, True, True)


def test_extension_collector_is_still_the_same_file():
    assert (ROOT / "extension" / "collect.js").read_bytes() == (ROOT / "dompilot" / "collect.js").read_bytes()


# --- re-review of P1 ----------------------------------------------------------------------------------------------

# 1. data-href is the href of a JS-only control (a pointer-pass tile), not of a real control. data-url / data-link name
#    endpoints that many buttons share (the item id is in another attribute): copies stay copies (E30).
ENDPOINTS = """<html><head><style>.tile{cursor:pointer;display:inline-block;padding:6px}</style></head><body>
<table><tr><td>Shirt</td><td><button class="rm" data-url="/cart/change" data-line="1">Remove</button></td></tr>
       <tr><td>Hat</td><td><button class="rm" data-url="/cart/change" data-line="2">Remove</button></td></tr>
       <tr><td>Socks</td><td><button class="rm" data-url="/cart/change" data-line="3">Remove</button></td></tr></table>
<div class="card"><a href="/p/a">Alpha mug</a><button data-href="/cart/add" data-id="1">Add to cart</button></div>
<div class="card"><a href="/p/b">Beta mug</a><button data-href="/cart/add" data-id="2">Add to cart</button></div>
<div class="card"><a href="/p/c">Gamma mug</a><button data-href="/cart/add" data-id="3">Add to cart</button></div>
<div role="button" tabindex="0" data-href="/cart/clear">Clear cart</div>
<span class="tile" data-url="/api/like">Like</span><span class="tile" data-link="/api/save">Save</span>
</body></html>"""


def test_data_url_and_data_href_of_real_controls_are_no_href(page):
    els = read(page, ENDPOINTS)
    removes = [e for e in els if e.label == "Remove"]
    adds = [e for e in els if e.label == "Add to cart"]
    assert len(removes) == 3 and len(adds) == 3
    assert all(e.href == "" for e in removes + adds)                     # were /cart/change, /cart/add: "one choice"
    assert by_label(els, "Clear cart").href == ""                        # a listed control: its data-href is not read
    assert by_label(els, "Like").href == "" and by_label(els, "Save").href == ""   # data-url / data-link: endpoints
    from runtime import Runtime
    assert Runtime.exact_match('click "Remove"', els) is None            # 3 copies: never guess one (E30)
    assert Runtime.exact_match('click "Add to cart"', els) is None
    import plan_lang as pl
    assert len({pl.element_key(e, els) for e in adds}) == 3              # `next "Add to cart"` walks all three


# 2. F12: a panel docked to the viewport's side (split-view map, detail pane) that reaches the middle is no popup
SPLIT_VIEW = """<html><body style="margin:0">
<div style="width:600px;padding:80px 20px"><input placeholder="Search homes"><button>Search</button><button>Share</button>
  <a href="/h/1">12 Oak Street</a><a href="/h/2">4 Elm Road</a></div>
<div style="position:fixed;top:60px;right:0;bottom:0;width:50%;z-index:5;background:#ddd">
  <button>Zoom in</button><button>Zoom out</button><button>Search this area</button><button>Share map</button></div>
</body></html>"""

LEFT_PANE = """<html><body style="margin:0">
<div style="position:fixed;top:0;left:0;bottom:0;width:55%;z-index:3;background:#eee;overflow:auto">
  <button>Show details</button><a href="/item/7">Item 7</a></div>
<div style="margin-left:60%;padding:40px"><button>Page action</button></div></body></html>"""

DRAWER = """<html><body style="margin:0"><button>Page button</button>
<div style="position:fixed;inset:0;background:rgba(0,0,0,.4);z-index:40"></div>
<div style="position:fixed;top:0;right:0;bottom:0;width:60%;z-index:41;background:#fff"><button>Apply filters</button></div>
</body></html>"""


@pytest.mark.parametrize("html", [SPLIT_VIEW, LEFT_PANE])
def test_side_panels_reaching_the_middle_are_not_dialogs(page, html):
    els = read(page, html)
    assert els and all((e.dialog, e.modal) == (False, False) for e in els), [(e.label, e.dialog, e.modal) for e in els]


def test_a_side_panel_does_not_take_a_page_click(page):
    # with the panel read as a modal, plan_lang decided among it first and clicked "Share map" for `click "Share"`
    sys.path.insert(0, str(ROOT / "tests"))
    from test_plan_lang import ActEnv
    from test_plan_lang_e39 import ExactRT, interp
    els = read(page, SPLIT_VIEW)
    env = ActEnv({"p": [(e.role, e.label, e.href) for e in els]}, "p",
                 dialog={e.label for e in els if e.dialog}, modal={e.label for e in els if e.modal})
    interp(env, rt=ExactRT()).run('click "Share"\ndone "x"')
    assert env.actions == [("CLICK", "Share", "", False)]


def test_a_drawer_over_a_backdrop_is_a_modal_dialog(page):
    els = read(page, DRAWER)
    assert (by_label(els, "Apply filters").dialog, by_label(els, "Apply filters").modal) == (True, True)
    assert by_label(els, "Page button").dialog is False


# 3. the cursor:pointer pass is bounded in work, not only in output
MANY_TEXTS = ("<html><body>" + "".join(
    f'<div class="card"><span>Title {i}</span><span>By author {i}</span><p>Short blurb {i}</p></div>'
    for i in range(7000)) + "</body></html>")


def test_pointer_pass_on_a_big_text_page_is_bounded(page):
    page.set_content(MANY_TEXTS)
    page.evaluate("""() => { const g = window.getComputedStyle; window.__calls = 0;
                             window.getComputedStyle = function (...a) { window.__calls++; return g.apply(this, a); }; }""")
    extract(page)
    assert page.evaluate("window.__calls") <= 2500                       # was 28,001 (one+ per short element)


WRAPPED_TABS = ("""<html><head><style>.tab{cursor:pointer;display:inline-block;padding:4px}</style></head><body>"""
                + "".join(f"<p>Paragraph {i} of the synopsis.</p>" for i in range(500))
                + """<div class="tabs"><div class="tab" data-id="sub"><i class="ico"></i><span>Soft Sub</span></div>
<div class="tab" data-id="dub"><span>Dub</span></div></div>
<script>document.querySelectorAll('.tab').forEach(t => t.addEventListener('click', () => document.body.dataset.tab = t.dataset.id));
</script></body></html>""")


def test_pointer_controls_whose_text_is_in_a_child_are_found_through_it(page):
    els = read(page, WRAPPED_TABS)
    dub = by_label(els, "Dub")
    assert dub is not None and dub.role == "button" and dub.path.endswith("div.tab")   # the tab, not its <span>
    assert labels(els).count("Soft Sub") == 1
    locate(page, dub).click(timeout=3000)
    assert page.evaluate("document.body.dataset.tab") == "dub"


# 4. an unlabeled <select> next to a heading is still named by its options (field_fits: "a <select> whose label lists
#    the option fits"); its developer's words and a <label> beside it still name it first
SHIPPING = """<html><body><div class="col"><h5>Shipping method</h5>
<select class="form-select"><option>Standard</option><option>Express</option></select></div></body></html>"""


def test_unlabeled_select_after_a_heading_keeps_its_option_text(page):
    import plan_lang as pl
    sel = next(e for e in read(page, SHIPPING) if e.role == "select")
    assert sel.label == "Standard Express" and sel.options == ["Standard", "Express"]
    assert pl.field_fits("Delivery", sel.label, "SELECT", "Express")    # was refused: label "Shipping method"


# 5. a custom dropdown's container and the toggle inside it are one control: listed once
def test_listbox_container_and_its_toggle_are_listed_once(page):
    from runtime import Runtime
    els = read(page, FILTERS)
    trig = [e for e in els if e.label == "Minimum enrollments: Any"]
    assert len(trig) == 1 and trig[0].path.endswith("div.dropdown-button")
    assert Runtime.exact_match('click "Minimum enrollments: Any"', els)[1] is trig[0]
