p='film/film.js'; s=open(p,encoding='utf8').read()
def rep(a,b):
    global s
    assert a in s, a[:70]; s=s.replace(a,b)
rep("const vis3 = (p) => (p > 0.3 ? 1 : 0);\n  const grow = (p) => ({ o: vis3(p), s: 0.85 + 0.15 * p });", "const vis3 = (p) => (p > 0.45 ? 1 : 0);\n  const grow = (p) => ({ o: vis3(p), s: 0.9 + 0.1 * p });")
rep("rise(t, S.head2, ['hook_w3', beatOf('hook_w3') + 0.08]);", "rise(t, S.head2, [beatOf('hook_w3') - 0.22, beatOf('hook_w3') - 0.14]);")
rep("const rp = sp(t, 'hook_cursor', 'default');", "const rp = sp(t, beatOf('hook_cursor') + 0.12, 'default');")
rep("const pulse = spHit(t, hb, 'snappy') - sp(t, hb + 0.7, 'default');", "const pulse = sp(t, hb + 0.08, 'snappy') - sp(t, hb + 0.8, 'default');")
rep("beatOf('end_sub') - 0.12", "beatOf('end_sub') - 0.25"); rep("beatOf('end_name') - 0.12", "beatOf('end_name') - 0.25"); rep("beatOf('end_guide') - 0.12", "beatOf('end_guide') - 0.25"); rep("beatOf('end_dept') - 0.12", "beatOf('end_dept') - 0.25"); rep("beatOf('end_next') - 0.12", "beatOf('end_next') - 0.25")
# proof: highlight boxes drawn over the real capture as each output line lands (element rects measured on the 1280x800 capture)
rep("S.lines = OUT_LINES.map((s, i) => reg(el('div', { class: 'abs mono', style: `left:${PAD + 760}px;top:${455 + i * 54}px;font-size:36px;color:var(--ink)` }, root, ''), { o: 0 }));",
    """S.lines = OUT_LINES.map((s, i) => reg(el('div', { class: 'abs mono', style: `left:${PAD + 760}px;top:${455 + i * 54}px;font-size:36px;color:var(--ink)` }, root, ''), { o: 0 }));
      const K = 704 / 1280, RECTS = [[464, 189, 352, 36], [464, 270, 352, 36], [706, 244, 110, 20], [464, 324, 352, 40], [464, 426, 352, 38], [464, 474, 352, 38]];
      S.hl = RECTS.map(([x, y, w, h], i) => {
        const d = el('div', { class: 'abs', style: `left:${x * K - 4}px;top:${y * K - 4}px;width:${w * K + 8}px;height:${h * K + 8}px;border:3px solid var(--accent);border-radius:6px;transform-origin:50% 50%` }, S.card);
        el('div', { class: 'abs ui', style: `left:-44px;top:-6px;width:36px;height:28px;border-radius:6px;background:var(--accent);color:#0F1419;font-size:20px;font-weight:600;text-align:center;line-height:28px` }, d, String(i));
        return reg(d, { o: 0 });
      });""")
rep("put(ln, { o: n > 0 ? 1 : 0, text: s.slice(0, n) + (n < s.length && n > 0 ? '▍' : '') });\n      });",
    """put(ln, { o: n > 0 ? 1 : 0, text: s.slice(0, n) + (n < s.length && n > 0 ? '▍' : '') });
      });
      S.hl.forEach((d, i) => { const k = sp(t, b0 + i * per + 0.1, 'snappy'); put(d, { o: vis(k), s: 1.25 - 0.25 * k }); });""")
open(p,'w',encoding='utf8').write(s); print('r3 patch ok')
