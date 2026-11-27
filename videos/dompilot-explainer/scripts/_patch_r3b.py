import json
p='film/film.js'; s=open(p,encoding='utf8').read()
def rep(a,b):
    global s
    assert a in s, a[:70]; s=s.replace(a,b)
# quantized typewriter: characters land on the 0.25-beat tick grid
rep("const push = (S, t, b0, b1, k = 0.04) =>", """// typewriter whose characters land on the SFX tick grid (every `step` beats) so ticks and glyphs coincide
  function qtype(b, text, b0, b1, step = 0.25) {
    const steps = Math.round((beatOf(b1) - beatOf(b0)) / step);
    const k = clamp(Math.floor((b - beatOf(b0)) / step + 1e-6) / steps);
    return Math.floor(k * text.length + 1e-6);
  }
  const push = (S, t, b0, b1, k = 0.04) =>""")
rep("const n = type(t, S.outText, JSON_OUT, 'out', 'out_end', S.caret, 'loop');", "const n = qtype(b, JSON_OUT, 'out', 'out_end');\n      put(S.outText, { text: JSON_OUT.slice(0, n) });\n      put(S.caret, { o: b >= beatOf('out') - 0.5 && (n < JSON_OUT.length || Math.floor(b * 2) % 2 === 0) ? 1 : 0 });")
rep("const s = OUT_LINES[i], n = Math.floor(clamp((b - (b0 + i * per)) / per) * s.length + 1e-6);", "const s = OUT_LINES[i], n = qtype(b, s, b0 + i * per, b0 + (i + 1) * per);")
# turn word 3 a touch later
rep("rise(t, S.head2, ['turn_w3']);", "rise(t, S.head2, [beatOf('turn_w3') + 0.1]);")
# eyebrows consistent; pipeline fills its band
rep("S.eye = eyebrow(root, 'Today: screenshot-based agents', 120);", "S.eye = eyebrow(root, '0 · The problem', 120);")
rep("S.boxes = STAGES.map((s, i) => box(root, s, null, PAD + i * (bw + gap), 440, bw, 130, i >= 1 && i <= 4 ? BAD : null, 36));", "S.boxes = STAGES.map((s, i) => box(root, s, null, PAD + i * (bw + gap), 400, bw, 170, i >= 1 && i <= 4 ? BAD : null, 38));")
rep("style: `top:640px;font-size:30px;color:var(--ink-2);white-space:nowrap;text-align:center` }, root, 'seconds per step');", "style: `top:640px;font-size:36px;color:var(--bad);white-space:nowrap;text-align:center;width:560px` }, root, 'image + token-by-token text: seconds per step');")
rep("g.moveTo(ind.start, 600); g.lineTo(ind.start, 612); g.lineTo(ind.start + ind.size, 612); g.lineTo(ind.start + ind.size, 600);", "g.moveTo(ind.start, 600); g.lineTo(ind.start, 616); g.lineTo(ind.start + ind.size, 616); g.lineTo(ind.start + ind.size, 600);")
rep("put(S.brace, { o: vis(bp), x: (x0 + x1) / 2 - 140, y: 8 * (1 - bp) });", "put(S.brace, { o: vis(bp), x: (x0 + x1) / 2 - 280, y: 8 * (1 - bp) });")
# dom: HTML 36 px
rep("style: `left:${PAD}px;top:380px;width:760px;height:470px;transform-origin:50% 50%` }, root);\n      el('style'", "style: `left:${PAD}px;top:360px;width:760px;height:500px;transform-origin:50% 50%` }, root);\n      el('style'")
rep("font-size:33px;line-height:1.4;color:var(--ink)' }, S.html, HTML_SRC);\n      el('div', { class: 'abs ui', style: 'left:36px;top:412px;font-size:30px;", "font-size:36px;line-height:1.38;color:var(--ink)' }, S.html, HTML_SRC);\n      el('div', { class: 'abs ui', style: 'left:36px;top:440px;font-size:30px;")
rep("style: `left:${PAD + 880}px;top:380px;width:760px;height:470px;transform-origin:50% 50%` }, root);", "style: `left:${PAD + 880}px;top:360px;width:760px;height:500px;transform-origin:50% 50%` }, root);")
rep("el('div', { class: 'abs ui', style: 'left:36px;top:412px;font-size:30px;color:var(--accent)' }, S.list, 'Model input');", "el('div', { class: 'abs ui', style: 'left:36px;top:440px;font-size:30px;color:var(--accent)' }, S.list, 'Model input');")
rep("{ x: PAD, y: 900, size: 50, cls: 'ui' });", "{ x: PAD, y: 915, size: 50, cls: 'ui' });")
# loop labels bigger and brighter
rep("function label(g, text, x, y, color = INK2, size = 30, align = 'center') {", "function label(g, text, x, y, color = INK, size = 34, align = 'center') {")
rep("label(g, 'click / type / select', E.cx + 24, (E.y + E.h + G.y) / 2, INK2, 28, 'left');", "label(g, 'click / type / select', E.cx + 24, (E.y + E.h + G.y) / 2, INK, 34, 'left');")
rep("label(g, 'elements', X.cx + 24, (X.y + D.y + D.h) / 2, ACC, 28, 'left');", "label(g, 'elements', X.cx + 24, (X.y + D.y + D.h) / 2, ACC, 34, 'left');")
for a in ["label(g, 'instruction', (P.x + P.w + D.x) / 2, P.cy - 36, INK2, 28);", "label(g, 'typed action', (D.x + D.w + E.x) / 2, D.cy - 36, ACC, 28);", "label(g, 'page state', (G.x + X.x + X.w) / 2, G.cy - 36, INK2, 28);", "label(g, 'step result / done', (E.cx + P.cx) / 2, y - 28, INK2, 28);"]:
    rep(a, a.replace(", INK2, 28)", ", INK, 34)").replace(", ACC, 28)", ", ACC, 34)"))
# end card: name/guide in ink
rep("{ x: PAD, y: 630, size: 44, cls: 'ui', color: INK2 });", "{ x: PAD, y: 630, size: 44, cls: 'ui' });")
rep("{ x: PAD, y: 695, size: 44, cls: 'ui', color: INK2 });", "{ x: PAD, y: 695, size: 44, cls: 'ui' });")
open(p,'w',encoding='utf8').write(s)
t=json.load(open('timeline.json',encoding='utf8'))
t['marks'].update({'demo_type':63,'demo_type_end':67.5,'demo_count':68,'hook_card':3,'hook_cursor':5,'end_sub':73,'end_name':74,'end_guide':75,'end_dept':76,'end_next':78})
json.dump(t,open('timeline.json','w',encoding='utf8'),indent=1,ensure_ascii=False)
print('r3b ok')
