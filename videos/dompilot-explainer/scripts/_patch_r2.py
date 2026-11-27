import json
p = 'film/film.js'; s = open(p, encoding='utf8').read()
def rep(a, b):
    global s
    assert a in s, a[:70]; s = s.replace(a, b)
# pops: visible later so they READ on the beat
rep("const grow = (p) => ({ o: vis(p), s: 0.85 + 0.15 * p });", "const vis3 = (p) => (p > 0.3 ? 1 : 0);\n  const grow = (p) => ({ o: vis3(p), s: 0.85 + 0.15 * p });")
rep("const e = el('div', { class: 'abs eyebrow', style: `left:${PAD}px;top:${y}px` }, root, text);", "const e = el('div', { class: 'abs eyebrow', style: `left:${PAD}px;top:${y}px` }, root, text);\n    e.style.fontSize = '32px';")
rep("function label(g, text, x, y, color = INK2, size = 26, align = 'center') {", "function label(g, text, x, y, color = INK2, size = 30, align = 'center') {")
# hook: dark cursor, earlier word 2, click without lead
rep("style: 'width:26px;height:26px;border-radius:50%;background:var(--ink);border:3px solid var(--bg);box-shadow:0 4px 14px rgba(0,0,0,.5);margin:-13px 0 0 -13px' }", "style: 'width:34px;height:34px;border-radius:50%;background:#111;border:4px solid #fff;box-shadow:0 6px 16px rgba(0,0,0,.45);margin:-17px 0 0 -17px' }")
rep("rise(t, S.head, [-0.4, -0.32, -0.24, 'hook_w2']);", "rise(t, S.head, [-0.4, -0.32, -0.24, beatOf('hook_w2') - 0.15]);")
rep("const cs = spHit(t, 'hook_cursor', 'snappy');", "const cs = sp(t, 'hook_cursor', 'snappy');")
# eyebrow rows consistent
rep("S.eye = eyebrow(root, 'Today: screenshot-based agents');", "S.eye = eyebrow(root, 'Today: screenshot-based agents', 120);")
rep("S.eye = eyebrow(root, '1 · Page representation');", "S.eye = eyebrow(root, '1 · Page representation', 120);")
# turn: hard cut, no exit, rule stays
rep("rise(t, S.head, ['turn', 'turn_w2', beatOf('turn_w2') + 0.1], 23.6);\n      rise(t, S.head2, ['turn_w3'], 23.6);", "rise(t, S.head, ['turn', 'turn_w2', beatOf('turn_w2') + 0.1]);\n      rise(t, S.head2, ['turn_w3']);")
rep("[bt(22.5), PAD, PAD + 720], [bt(23.6), PAD + 720, PAD + 720]]);", "[bt(22.5), PAD, PAD + 720]]);")
# dom: 8 shorter lines at 33 px, note with index/role/label
rep("""    '<span class=t>&lt;div</span> class="hdr"<span class=t>&gt;&lt;nav&gt;</span>',
    '  <span class=t>&lt;a</span> href="/"<span class=t>&gt;</span>Home<span class=t>&lt;/a&gt;</span>',
    '<span class=t>&lt;/nav&gt;&lt;/div&gt;</span>',
""", """    '<span class=t>&lt;nav&gt;&lt;a</span> href="/"<span class=t>&gt;</span>Home<span class=t>&lt;/a&gt;&lt;/nav&gt;</span>',
""")
rep("font-size:27px;line-height:1.4;color:var(--ink)' }, S.html, HTML_SRC);\n      el('div', { class: 'abs ui', style: 'left:36px;top:418px;font-size:26px;", "font-size:33px;line-height:1.4;color:var(--ink)' }, S.html, HTML_SRC);\n      el('div', { class: 'abs ui', style: 'left:36px;top:412px;font-size:30px;")
rep("el('div', { class: 'abs ui', style: 'left:36px;top:410px;font-size:26px;color:var(--accent)' }, S.list, 'Model input · index, role, label');", "el('div', { class: 'abs ui', style: 'left:36px;top:412px;font-size:30px;color:var(--accent)' }, S.list, 'Model input');")
rep("S.note = line(root, 'Thousands of nodes → a few dozen lines.', { x: PAD, y: 900, size: 52, cls: 'ui' });", "S.note = line(root, 'Thousands of nodes → a few dozen lines. Index, role, label.', { x: PAD, y: 900, size: 50, cls: 'ui' });")
# model: pair line & subs bigger
rep("border-radius:14px;background:var(--card);font-size:34px;color:var(--ink)` }, root,", "border-radius:14px;background:var(--card);font-size:36px;color:var(--ink)` }, root,")
rep(".map(([l, s], i) => box(root, l, s, PAD + i * (hw + hg), 580, hw, 140, null, 38));", ".map(([l, s], i) => box(root, l, s, PAD + i * (hw + hg), 580, hw, 150, null, 40));")
rep("style: `left:${PAD}px;top:950px;font-size:30px;color:var(--accent)` }, root, 'Typed action", "style: `left:${PAD}px;top:950px;font-size:34px;color:var(--accent)` }, root, 'Typed action")
# loop: bigger token, active box lights up
rep("style: 'width:30px;height:30px;border-radius:50%;background:var(--accent);margin:-15px 0 0 -15px;box-shadow:0 0 0 6px color-mix(in srgb, var(--accent) 25%, transparent)' }", "style: 'width:44px;height:44px;border-radius:50%;background:var(--accent);margin:-22px 0 0 -22px;box-shadow:0 0 0 10px color-mix(in srgb, var(--accent) 28%, transparent)' }")
rep("order.forEach(([m, bx]) => put(bx, grow(spHit(t, m, 'snappy'))));", """order.forEach(([m, bx]) => put(bx, grow(spHit(t, m, 'snappy'))));
      // each hop lights the box it lands on: a scale pulse and an accent border for one beat
      const hopBoxes = [S.dp, S.exec, S.page, S.ext, S.dp, S.exec];
      hopBoxes.forEach((bx, i) => {
        const hb = beatOf('loop_run') + i;
        const pulse = spHit(t, hb, 'snappy') - sp(t, hb + 0.7, 'default');
        if (pulse > 0.01) put(bx, { s: 1 + 0.06 * pulse, css: { borderColor: `color-mix(in srgb, var(--accent) ${Math.round(100 * pulse)}%, var(--line))` } });
      });""")
# proof: card earlier, narrower card, bigger output
rep("const cp = spHit(t, 'demo', 'default');", "const cp = spHit(t, 'demo_card', 'default');")
rep("style: `left:${PAD}px;top:455px;width:819px;height:512px;overflow:hidden;border-radius:14px;transform-origin:50% 50%` }, root);\n      el('img', { src: '../assets/cap/demo_github.png', style: 'width:819px;height:512px;display:block' }, S.card);", "style: `left:${PAD}px;top:455px;width:704px;height:440px;overflow:hidden;border-radius:14px;transform-origin:50% 50%` }, root);\n      el('img', { src: '../assets/cap/demo_github.png', style: 'width:704px;height:440px;display:block' }, S.card);")
rep("""const OUT_LINES = ['[0]  input  "Username or email address"', '[1]  input  "Password"', '[2]  link   "Forgot password?"', '[3]  button "Sign in"',
    '[4]  button "Continue with Google"', '[5]  button "Continue with Apple"', '[6]  link   "Create an account"', '[7]  button "Sign in with a passkey"', '…'];""",
"""const OUT_LINES = ['[0] input  "Username or email address"', '[1] input  "Password"', '[2] link   "Forgot password?"', '[3] button "Sign in"',
    '[4] button "Continue with Google"', '[5] button "Continue with Apple"', '…'];""")
rep("style: `left:${PAD + 880}px;top:${455 + i * 48}px;font-size:31px;color:var(--ink)` }, root, ''), { o: 0 }));", "style: `left:${PAD + 760}px;top:${455 + i * 54}px;font-size:36px;color:var(--ink)` }, root, ''), { o: 0 }));")
rep("style: `left:${PAD + 880}px;top:${455 + 9 * 48 + 14}px;font-size:34px;color:var(--accent)` }, root, '14 interactive elements · Phase 1 working');", "style: `left:${PAD + 760}px;top:${455 + 7 * 54 + 16}px;font-size:38px;color:var(--accent)` }, root, '14 interactive elements found');")
# end card: fill earlier, bigger, next-steps line
rep("S.sub = line(root, 'A lightweight decision model for low-latency browser automation by AI agents.', { x: PAD, y: 530, size: 40, cls: 'ui' });\n      S.name = line(root, 'Prakash Chaurasia · Roll No. 2510015015011', { x: PAD, y: 640, size: 40, cls: 'ui', color: INK2 });\n      S.guide = line(root, 'Guide: Prof. Dr. S. P. Kannojia', { x: PAD, y: 700, size: 40, cls: 'ui', color: INK2 });\n      S.dept = line(root, 'Department of Computer Science · University of Lucknow · Session 2026–27', { x: PAD, y: 830, size: 36, cls: 'ui' });",
    "S.sub = line(root, 'A lightweight decision model for low-latency browser automation by AI agents.', { x: PAD, y: 525, size: 42, cls: 'ui' });\n      S.name = line(root, 'Prakash Chaurasia · Roll No. 2510015015011', { x: PAD, y: 630, size: 44, cls: 'ui', color: INK2 });\n      S.guide = line(root, 'Guide: Prof. Dr. S. P. Kannojia', { x: PAD, y: 695, size: 44, cls: 'ui', color: INK2 });\n      S.dept = line(root, 'Department of Computer Science · University of Lucknow · Session 2026–27', { x: PAD, y: 800, size: 44, cls: 'ui' });\n      S.next = line(root, 'Next: Mind2Web dataset prep → model training → evaluation', { x: PAD, y: 920, size: 40, cls: 'ui', color: INK2, accent: [0] });")
rep("S.sweep = el('div', { class: 'abs', style: 'top:890px;height:5px;background:var(--accent)' }, root); reg(S.sweep, { o: 0 });", "S.sweep = el('div', { class: 'abs', style: 'top:868px;height:5px;background:var(--accent)' }, root); reg(S.sweep, { o: 0 });")
rep("rise(t, S.sub, 'end_sub', null, { stagger: 0.02, preset: 'snappy' });\n      rise(t, S.name, 'end_name', null, { stagger: 0.03, preset: 'snappy' });\n      rise(t, S.guide, 'end_guide', null, { stagger: 0.03, preset: 'snappy' });\n      rise(t, S.dept, 'end_lu', null, { stagger: 0.02, preset: 'snappy' });\n      const lp = spHit(t, 'end_lu', 'default');",
    "rise(t, S.sub, beatOf('end_sub') - 0.12, null, { stagger: 0.02, preset: 'snappy' });\n      rise(t, S.name, beatOf('end_name') - 0.12, null, { stagger: 0.03, preset: 'snappy' });\n      rise(t, S.guide, beatOf('end_guide') - 0.12, null, { stagger: 0.03, preset: 'snappy' });\n      rise(t, S.dept, beatOf('end_dept') - 0.12, null, { stagger: 0.02, preset: 'snappy' });\n      rise(t, S.next, beatOf('end_next') - 0.12, null, { stagger: 0.02, preset: 'snappy' });\n      const lp = spHit(t, 'end_lu', 'default');")
open(p, 'w', encoding='utf8').write(s)

h = 'film/index.html'; x = open(h, encoding='utf8').read()
x = x.replace(".box .sub { font-size: 0.6em;", ".box .sub { font-size: 0.72em;")
x = x.replace("box-shadow: 0 2px 6px rgba(0,0,0,.25), 0 30px 80px -20px rgba(0,0,0,.6); }", "box-shadow: 0 2px 6px rgba(0,0,0,.35), 0 40px 90px -20px rgba(0,0,0,.85); }")
x = x.replace(".box { position: absolute; background: var(--card); border: 2px solid var(--line);", ".box { position: absolute; background: var(--card); border: 2px solid var(--line); box-shadow: 0 24px 60px -24px rgba(0,0,0,.8);")
open(h, 'w', encoding='utf8').write(x)

t = json.load(open('timeline.json', encoding='utf8'))
t['marks'].update({'demo_card': 61.5, 'end_sub': 73.5, 'end_name': 75, 'end_guide': 76, 'end_dept': 77.5, 'end_lu': 72, 'end_next': 80})
for e in t['sfx']:
    if e.get('what') == 'github screenshot card rises': e['at'] = 'demo_card'
    if e.get('at') == 'end_lu': e['at'] = 'end_dept'; e['what'] = 'department line'
t['sfx'].append({"at": "end_next", "type": "pop", "gain": 0.5, "what": "next steps line"})
json.dump(t, open('timeline.json', 'w', encoding='utf8'), indent=1, ensure_ascii=False)
v = json.load(open('vo.json', encoding='utf8'))
for ph in v['phrases']:
    if ph['id'] == 'r1': ph['text'] = 'Training data: Mind2Web. Runs on a laptop CPU.'
json.dump(v, open('vo.json', 'w', encoding='utf8'), indent=1, ensure_ascii=False)
print('edits ok')
