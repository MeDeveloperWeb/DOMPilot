// DOMPilot explainer — 44 s, 16:9, 120 BPM. Built from docs/shotlist.md (APPROVED).
// Pure function of time: no timers, no Math.random, nothing mutated in run().
// Diagrams are the synopsis figures rebuilt element by element in DOM (no PDF screenshots).
(() => {
  const { W, H, pick, put, reg, el, scene, canvas, sp, spHit, trk, seg, clamp, lerp, ease, bt, beatOf, mulberry32 } = C;
  const { line, rise, type } = TYPE;
  C.fonts = ['650 100px Display', '500 40px UI', '500 40px Mono'];
  const PAD = 140;
  const INK = '#E6EDF3', INK2 = '#8B98A5', ACC = '#4CC38A', LINE = '#263040', BAD = '#E5534B', PLAN = '#5B9CF6', EXEC = '#F2A541';

  // ---------------------------------------------------------------- helpers
  const vis = (p) => (p > 0.001 ? 1 : 0);
  const vis3 = (p) => (p > 0.03 ? 1 : 0);
  const grow = (p) => ({ o: vis3(p), s: 0.72 + 0.28 * p * (1 + 0.04 * (1 - p)) });
  function eyebrow(root, text, y = 150) {
    const e = el('div', { class: 'abs eyebrow', style: `left:${PAD}px;top:${y}px` }, root, text);
    e.style.fontSize = '32px';
    return reg(e, { o: 0 });
  }
  function box(root, label, sub, x, y, w, h, tint = null, fs = 40) {
    const b = el('div', { class: 'box', style: `left:${x}px;top:${y}px;width:${w}px;height:${h}px;font-size:${fs}px` }, root,
      `<div class="lbl">${label}</div>${sub ? `<div class="sub">${sub}</div>` : ''}`);
    if (tint) { b.style.background = `color-mix(in srgb, ${tint} 14%, var(--card))`; b.style.borderColor = `color-mix(in srgb, ${tint} 60%, var(--line))`; }
    b._geo = { x, y, w, h, cx: x + w / 2, cy: y + h / 2 };
    return reg(b, { o: 0 });
  }
  function pill(root, text, x, y, fs = 40) {
    const p = el('div', { class: 'abs ui', style: `left:${x}px;top:${y}px;padding:14px 34px;border:2px solid var(--line);border-radius:999px;background:var(--card);font-size:${fs}px;color:var(--ink);white-space:nowrap;transform-origin:0 50%` }, root, text);
    return reg(p, { o: 0 });
  }
  function mono(root, text, x, y, fs = 34, color = INK) {
    const m = el('div', { class: 'abs mono', style: `left:${x}px;top:${y}px;font-size:${fs}px;line-height:1.45;color:${color}` }, root, text);
    return reg(m, { o: 0 });
  }
  // arrow on a canvas: from (x0,y0) to (x1,y1), drawn 0..1, with a head when complete enough
  function arrow(g, x0, y0, x1, y1, p, color = INK2, w = 3, dash = null) {
    if (p <= 0) return;
    const x = lerp(x0, x1, p), y = lerp(y0, y1, p);
    g.save(); g.strokeStyle = color; g.fillStyle = color; g.lineWidth = w; g.lineCap = 'round';
    if (dash) g.setLineDash(dash);
    g.beginPath(); g.moveTo(x0, y0); g.lineTo(x, y); g.stroke();
    g.setLineDash([]);
    if (p > 0.6) {
      const a = Math.atan2(y1 - y0, x1 - x0), L = 14 * clamp((p - 0.6) / 0.4);
      g.beginPath(); g.moveTo(x, y);
      g.lineTo(x - L * Math.cos(a - 0.5), y - L * Math.sin(a - 0.5));
      g.lineTo(x - L * Math.cos(a + 0.5), y - L * Math.sin(a + 0.5));
      g.closePath(); g.fill();
    }
    g.restore();
  }
  function label(g, text, x, y, color = INK, size = 34, align = 'center') {
    g.save(); g.fillStyle = color; g.font = `500 ${size}px UI`; g.textAlign = align; g.textBaseline = 'middle'; g.fillText(text, x, y); g.restore();
  }
  // typewriter whose characters land on the SFX tick grid (every `step` beats) so ticks and glyphs coincide
  function qtype(b, text, b0, b1, step = 0.25) {
    const steps = Math.round((beatOf(b1) - beatOf(b0)) / step);
    const k = clamp((Math.floor((b - beatOf(b0) - 0.45) / step + 1e-6) + 1) / steps);   // chunk 1 lands at b0 + 0.45, on the first tick
    if (b < beatOf(b0) + 0.45 - 1e-6) return 0;
    return Math.floor(k * text.length + 1e-6);
  }
  const push = (S, t, b0, b1, k = 0.04) => put(S.root, { s: 1 + k * ease.inOut(seg(t, b0, b1)) });

  // ---------------------------------------------------------------- 1. hook  (0 → pipe)
  scene({
    name: 'hook', from: 'hook', to: 'pipe',
    build(root, S) {
      S.head = line(root, 'AI agents can already', { x: PAD, y: 250, size: 150 });
      S.head2 = line(root, 'operate websites.', { x: PAD, y: 410, size: 150, accent: [0, 1] });
      // real page capture (assets/cap/demo_ixigo.png, 1280×800) rises as a card from the bottom right
      S.card = el('div', { class: 'card', style: `left:${PAD + 60}px;top:0;width:1600px;height:1000px;overflow:hidden;border-radius:18px` }, root);
      el('img', { src: '../assets/cap/demo_ixigo.png', style: 'width:1600px;height:1000px;display:block' }, S.card);
      reg(S.card, { o: 0 });
      S.cursor = el('div', { class: 'abs', style: 'width:34px;height:34px;border-radius:50%;background:#111;border:4px solid #fff;box-shadow:0 6px 16px rgba(0,0,0,.45);margin:-17px 0 0 -17px' }, root); reg(S.cursor, { o: 0 });
      S.ring = el('div', { class: 'abs', style: 'width:80px;height:80px;border-radius:50%;border:4px solid var(--accent);margin:-40px 0 0 -40px;transform-origin:50% 50%' }, root); reg(S.ring, { o: 0 });
    },
    run(t, b, S) {
      push(S, t, 0, 8, 0.03);
      rise(t, S.head, [-0.4, -0.32, -0.24, beatOf('hook_w2') - 0.15]);
      rise(t, S.head2, [beatOf('hook_w3') - 0.22, beatOf('hook_w3') - 0.14]);
      const up = spHit(t, 'hook_card', 'default');
      put(S.head.el, { y: -90 * up, s: 1 - 0.04 * up });
      put(S.head2.el, { y: -90 * up, s: 1 - 0.04 * up });
      const cy = lerp(H + 60, 520, up);
      put(S.card, { o: vis(up), y: cy, r: -2.5 * (1 - up) });
      // cursor: enters from the right at b5, lands on the Search button (1160/1280, 268/800 of the capture) at b6
      const sx = PAD + 60 + 1160 * 1.25, sy = cy + 268 * 1.25;
      const cp = trk(t, [[0, 0], [beatOf('hook_cursor') - 1.2, 1, 'default']]);
      const cxp = lerp(sx + 420, sx, cp), cyp = lerp(sy + 260, sy, cp);
      const cs = sp(t, beatOf('hook_cursor') + 0.15, 'snappy');
      put(S.cursor, { o: b > 4.6 ? 1 : 0, x: cxp, y: cyp, s: 1 - 0.25 * cs + 0.25 * sp(t, beatOf('hook_cursor') + 0.3, 'snappy') });
      const rp = sp(t, beatOf('hook_cursor') + 0.12, 'default');
      put(S.ring, { o: rp > 0.001 && rp < 0.98 ? 1 - rp : 0, x: sx, y: sy, s: 0.4 + 1.4 * rp });
    },
  });

  // ---------------------------------------------------------------- 2. the problem  (pipe → turn)
  const STAGES = ['Web page', 'Screenshot', 'Vision LLM', 'Text reply', 'Parse', 'Action'];
  const STAGE_AT = ['pipe_1', 'pipe_2', 'pipe_3', 'pipe_4', 'pipe_5', 'pipe_6'];
  scene({
    name: 'pipe', from: 'pipe', to: 'turn',
    build(root, S) {
      S.ctx = canvas(root);
      S.eye = eyebrow(root, '0 · The problem', 120);
      S.head = line(root, 'Every step pays twice.', { x: PAD, y: 200, size: 96 });
      const bw = 240, gap = 40;
      S.boxes = STAGES.map((s, i) => box(root, s, null, PAD + i * (bw + gap), 400, bw, 170, i >= 1 && i <= 4 ? BAD : null, 38));
      S.brace = el('div', { class: 'abs ui', style: `top:640px;font-size:36px;color:var(--ink-2);white-space:nowrap;text-align:center;width:560px` }, root, 'seconds per step'); reg(S.brace, { o: 0 });
      S.words = ['Slow.', 'Costly.', 'Brittle.'].map((w, i) => line(root, w, { x: PAD + [0, 420, 940][i], y: 760, size: 150, accent: i === 2 ? [0] : [] }));
    },
    run(t, b, S) {
      push(S, t, 8, 20, 0.03);
      put(S.eye, { o: sp(t, 'pipe', 'snappy') > 0.5 ? 1 : 0 });
      rise(t, S.head, 'pipe', 'gap', { stagger: 0.06 });
      const g = S.ctx; g.clearRect(0, 0, W, H);
      S.boxes.forEach((bx, i) => {
        if (i === 0) put(bx, grow(sp(t, beatOf('pipe') + 0.35, 'snappy')));   // after the headline clears its mask
        else put(bx, grow(sp(t, STAGE_AT[i], 'snappy')));
        if (i > 0) {
          const a = S.boxes[i - 1]._geo, c = bx._geo;
          arrow(g, a.x + a.w + 6, a.cy, c.x - 6, c.cy, sp(t, beatOf(STAGE_AT[i]) - 0.5, 'snappy'));
        }
      });
      // brace under the four slow stages: leading edge stretches, label settles
      const x0 = S.boxes[1]._geo.x, x1 = S.boxes[4]._geo.x + S.boxes[4]._geo.w;
      const xr = (i) => S.boxes[i]._geo.x + S.boxes[i]._geo.w;
      const ind = Motion.indicator(t, [[0, x0, x0], [bt('pipe_2') + 0.1, x0, xr(1)], [bt('pipe_3'), x0, xr(2)], [bt('pipe_4'), x0, xr(3)], [bt('pipe_5'), x0, xr(4)]]);
      if (ind.size > 1) {
        g.save(); g.strokeStyle = BAD; g.lineWidth = 3; g.lineCap = 'round';
        g.beginPath(); g.moveTo(ind.start, 600); g.lineTo(ind.start, 616); g.lineTo(ind.start + ind.size, 616); g.lineTo(ind.start + ind.size, 600); g.stroke(); g.restore();
      }
      const bp = sp(t, beatOf('pipe_3') + 0.4, 'snappy');
      put(S.brace, { o: vis(bp), x: (x0 + x1) / 2 - 280, y: 8 * (1 - bp) });
      S.words.forEach((L, i) => rise(t, L, ['slow', 'costly', 'brittle'][i], 'gap', { stagger: 0, preset: 'heavy' }));
    },
  });

  // ---------------------------------------------------------------- 3. the turn  (turn → dom)
  scene({
    name: 'turn', from: 'turn', to: 'dom',
    build(root, S) {
      S.head = line(root, 'DOMPilot does it', { x: PAD, y: 300, size: 176, accent: [0] });
      S.head2 = line(root, 'differently.', { x: PAD, y: 490, size: 176 });
      S.rule = el('div', { class: 'abs', style: 'top:700px;height:10px;background:var(--accent);border-radius:5px' }, root); reg(S.rule, { o: 0 });
    },
    run(t, b, S) {
      push(S, t, 20, 24, 0.04);
      rise(t, S.head, ['turn', 'turn_w2', beatOf('turn_w2') + 0.1]);
      rise(t, S.head2, [beatOf('turn_w3') + 0.1]);
      const ind = Motion.indicator(t, [[0, PAD, PAD], [bt(22.5), PAD, PAD + 720]]);
      put(S.rule, { o: ind.size > 1 ? 1 : 0, x: ind.start, css: { width: Math.max(0, ind.size) + 'px' } });
    },
  });

  // ---------------------------------------------------------------- 4. page → element list  (dom → model)
  const HTML_SRC = [
    '<span class=t>&lt;nav&gt;&lt;a</span> href="/"<span class=t>&gt;</span>Home<span class=t>&lt;/a&gt;&lt;/nav&gt;</span>',
    '<span class=t>&lt;div</span> class="row col-6 mt-3"<span class=t>&gt;</span>',
    '  <span class=t>&lt;input</span> id="src"',
    '    placeholder="Where from?"<span class=t>&gt;</span>',
    '  <span class=t>&lt;input</span> id="dst"',
    '    placeholder="Where to?"<span class=t>&gt;</span>',
    '  <span class=t>&lt;button</span> class="btn"<span class=t>&gt;</span>Search',
    '  <span class=t>&lt;/button&gt;&lt;/div&gt;</span>',
  ].join('\n');
  const LIST = ['[0] link   "Home"', '[1] input  "Where from?"', '[2] input  "Where to?"', '[3] button "Search"'];
  scene({
    name: 'dom', from: 'dom', to: 'model',
    build(root, S) {
      S.ctx = canvas(root);
      S.eye = eyebrow(root, '1 · Page representation', 120);
      S.head = line(root, 'The page becomes a short list.', { x: PAD, y: 200, size: 96, accent: [5] });
      S.html = el('div', { class: 'card', style: `left:${PAD}px;top:360px;width:760px;height:500px;transform-origin:50% 50%` }, root);
      el('style', {}, S.html, '.t{color:#8B98A5}');
      el('div', { class: 'abs mono', style: 'left:36px;top:30px;font-size:38px;line-height:1.34;color:var(--ink)' }, S.html, HTML_SRC);
      el('div', { class: 'abs ui', style: 'left:36px;top:450px;font-size:30px;color:var(--ink-2)' }, S.html, 'Raw HTML');
      reg(S.html, { o: 0 });
      S.list = el('div', { class: 'card', style: `left:${PAD + 880}px;top:360px;width:760px;height:500px;transform-origin:50% 50%` }, root);
      S.lines = LIST.map((s, i) => reg(el('div', { class: 'abs mono', style: `left:36px;top:${40 + i * 80}px;font-size:40px;color:var(--ink)` }, S.list, s), { o: 0 }));
      S.lines.forEach((ln, i) => { if (i) return; });
      el('div', { class: 'abs ui', style: 'left:36px;top:440px;font-size:30px;color:var(--accent)' }, S.list, 'Model input');
      reg(S.list, { o: 0 });
      S.note = line(root, 'Thousands of nodes → a few dozen lines. Index, role, label.', { x: PAD, y: 915, size: 50, cls: 'ui' });
    },
    run(t, b, S) {
      push(S, t, 24, 36, 0.03);
      put(S.eye, { o: sp(t, 'dom', 'snappy') > 0.5 ? 1 : 0 });
      rise(t, S.head, 'dom', null, { stagger: 0.06 });
      const hp = sp(t, 'dom_html', 'default');
      put(S.html, { o: vis(hp), y: 60 * (1 - hp), s: 0.96 + 0.04 * hp });
      const ap = sp(t, 'dom_arrow', 'snappy');
      // the HTML card collapses as it is read
      put(S.html, { o: vis(hp) * (1 - 0.45 * ap), y: 60 * (1 - hp), s: (0.96 + 0.04 * hp) * (1 - 0.06 * ap) });
      const g = S.ctx; g.clearRect(0, 0, W, H);
      arrow(g, PAD + 770, 615, PAD + 870, 615, ap, ACC, 4);
      if (ap > 0.7) label(g, 'extract', PAD + 820, 578, ACC, 26);
      const lp = sp(t, beatOf('dom_arrow') + 0.2, 'default');
      put(S.list, { o: vis(lp), x: 40 * (1 - lp) });
      S.lines.forEach((ln, i) => { const p = sp(t, 'dom_l' + i, 'snappy'); put(ln, { o: vis(p), x: 24 * (1 - p), sx: 0.96 + 0.04 * p }); });
      rise(t, S.note, 'dom_note', null, { stagger: 0.04, preset: 'default' });
    },
  });

  // ---------------------------------------------------------------- 5. the model  (model → loop)
  const JSON_OUT = '{ "op": "TYPE", "target": 1, "value": "Delhi", "confidence": 0.94 }';
  scene({
    name: 'model', from: 'model', to: 'loop',
    build(root, S) {
      S.ctx = canvas(root);
      S.eye = eyebrow(root, '2 · Decision model', 120);
      S.pair = el('div', { class: 'abs mono', style: `left:${PAD}px;top:190px;padding:18px 30px;border:2px solid var(--line);border-radius:14px;background:var(--card);font-size:36px;color:var(--ink)` }, root,
        '<span style="color:#8B98A5">[CLS]</span> type <span style="color:var(--accent)">Delhi</span> in origin <span style="color:#8B98A5">[SEP]</span> [1] input "Where from?"');
      reg(S.pair, { o: 0 });
      S.pairNote = el('div', { class: 'abs ui', style: `left:${W - PAD - 380}px;top:120px;font-size:30px;color:var(--ink-2)` }, root, 'one pair per element i = 0 … N'); reg(S.pairNote, { o: 0 });
      S.enc = box(root, 'Pretrained encoder', 'MiniLM / DeBERTa · fine-tuned', PAD, 360, 1640, 130, ACC, 40);
      const hw = 520, hg = 40;
      S.heads = [['Element head', 'score + softmax → target'], ['Operation head', 'CLICK · TYPE · SELECT · SCROLL · DONE'], ['Value head', 'span start / end in the instruction']]
        .map(([l, s], i) => box(root, l, s, PAD + i * (hw + hg), 580, hw, 150, null, 40));
      S.out = el('div', { class: 'card', style: `left:${PAD}px;top:820px;width:1640px;height:110px;border-radius:16px` }, root); reg(S.out, { o: 0 });
      S.outText = el('span', { class: 'abs mono', style: 'left:36px;top:33px;font-size:36px;color:var(--ink)' }, S.out, ''); reg(S.outText);
      S.caret = el('span', { class: 'abs', style: 'top:28px;width:4px;height:54px;background:var(--accent)' }, S.out); reg(S.caret, { o: 0 });
      S.hl = el('div', { class: 'abs', style: 'top:22px;height:66px;border-radius:10px;background:color-mix(in srgb, var(--accent) 22%, transparent);border:2px solid var(--accent)' }, S.out); reg(S.hl, { o: 0 });
      S.outLbl = el('div', { class: 'abs ui', style: `left:${PAD}px;top:950px;font-size:34px;color:var(--accent)` }, root, 'Typed action · nothing generated, nothing to parse'); reg(S.outLbl, { o: 0 });
    },
    run(t, b, S) {
      push(S, t, 36, 48, 0.04);
      put(S.eye, { o: sp(t, 'model', 'snappy') > 0.5 ? 1 : 0 });
      const pp = sp(t, 'model_pair', 'default');
      put(S.pair, { o: vis(pp), y: 30 * (1 - pp) });
      put(S.pairNote, { o: sp(t, beatOf('model_pair') + 0.6, 'snappy') > 0.5 ? 1 : 0 });
      const ep = sp(t, 'model_enc', 'default');
      put(S.enc, { o: vis(ep), sx: 0.6 + 0.4 * ep, sy: 0.85 + 0.15 * ep });
      const g = S.ctx; g.clearRect(0, 0, W, H);
      arrow(g, W / 2, 262, W / 2, 352, sp(t, beatOf('model_enc') - 0.5, 'snappy'));
      S.heads.forEach((h, i) => {
        const p = sp(t, 'head_' + (i + 1), 'snappy');
        put(h, grow(p));
        arrow(g, h._geo.cx, 496, h._geo.cx, 572, sp(t, beatOf('head_' + (i + 1)) - 0.4, 'snappy'));
        arrow(g, h._geo.cx, 726, h._geo.cx, 812, sp(t, beatOf('out') - 0.6, 'snappy'));
      });
      if (sp(t, beatOf('head_1') - 0.4, 'snappy') > 0.9) { label(g, 'h₀ … hₙ', S.heads[0]._geo.cx + 90, 534); label(g, 'hₜ', S.heads[1]._geo.cx + 50, 534); label(g, 'tokens of q', S.heads[2]._geo.cx + 110, 534); }
      const op = sp(t, 'out', 'default');
      put(S.out, { o: vis(op), y: 30 * (1 - op) });
      const n = qtype(b, JSON_OUT, 'out', 'out_end');
      put(S.outText, { text: JSON_OUT.slice(0, n) });
      put(S.caret, { o: n > 0 && n < JSON_OUT.length ? 1 : 0 });
      put(S.caret, { x: 40 + n * 21.6 });
      put(S.outLbl, { o: n >= JSON_OUT.length ? 1 : 0 });
      // confidence value highlighted on out_conf: "0.94" starts at char 62 (mono 40 px ≈ 24 px per char)
      const i0 = JSON_OUT.indexOf('0.94');
      const cp = sp(t, 'out_conf', 'snappy');
      put(S.hl, { o: vis(cp), x: 36 + i0 * 21.6 - 10, css: { width: 4 * 21.6 + 20 + 'px' }, s: 0.9 + 0.1 * cp });
    },
  });

  // ---------------------------------------------------------------- 6. the loop  (loop → proof)
  scene({
    name: 'loop', from: 'loop', to: 'proof',
    build(root, S) {
      S.ctx = canvas(root);
      S.eye = eyebrow(root, '3 · Planner–executor loop', 120);
      S.head = line(root, 'The LLM plans. DOMPilot acts.', { x: PAD, y: 170, size: 80, accent: [3] });
      const bw = 390, bh = 150;
      S.plan = box(root, 'LLM Planner', 'plans once per task', PAD, 400, bw, bh, PLAN, 40);
      S.dp = box(root, 'DOMPilot', 'one pass per step', PAD + 625, 400, bw, bh, ACC, 40);
      S.exec = box(root, 'Execution Engine', 'Playwright', PAD + 1250, 400, bw, bh, EXEC, 40);
      S.page = box(root, 'Web page', 'Chrome', PAD + 1250, 760, bw, bh, null, 40);
      S.ext = box(root, 'DOM Extractor', 'numbered element list', PAD + 625, 760, bw, bh, EXEC, 40);
      S.token = el('div', { class: 'abs', style: 'width:44px;height:44px;border-radius:50%;background:var(--accent);margin:-22px 0 0 -22px;box-shadow:0 0 0 10px color-mix(in srgb, var(--accent) 28%, transparent)' }, root); reg(S.token, { o: 0 });
    },
    run(t, b, S) {
      push(S, t, 48, 60, 0.03);
      put(S.eye, { o: sp(t, 'loop', 'snappy') > 0.5 ? 1 : 0 });
      rise(t, S.head, 'loop', null, { stagger: 0.05 });
      const order = [['loop_plan', S.plan], ['loop_dp', S.dp], ['loop_exec', S.exec], ['loop_page', S.page], ['loop_ext', S.ext]];
      order.forEach(([m, bx]) => put(bx, grow(sp(t, m, 'snappy'))));
      // each hop lights the box it lands on: a scale pulse and an accent border for one beat
      const hopBoxes = [S.dp, S.exec, S.page, S.ext, S.dp, S.exec];
      hopBoxes.forEach((bx, i) => {
        const hb = beatOf('loop_run') + i;
        const pulse = sp(t, hb + 0.2, 'snappy') - sp(t, hb + 0.9, 'default');
        if (pulse > 0.01) put(bx, { s: 1 + 0.06 * pulse, css: { borderColor: `color-mix(in srgb, var(--accent) ${Math.round(100 * pulse)}%, var(--line))` } });
      });
      const g = S.ctx; g.clearRect(0, 0, W, H);
      const P = S.plan._geo, D = S.dp._geo, E = S.exec._geo, G = S.page._geo, X = S.ext._geo;
      const a1 = sp(t, beatOf('loop_dp') - 0.5, 'snappy'); arrow(g, P.x + P.w + 6, P.cy, D.x - 6, D.cy, a1); if (a1 > 0.9) label(g, 'instruction', (P.x + P.w + D.x) / 2, P.cy - 36, INK, 34);
      const a2 = sp(t, beatOf('loop_exec') - 0.5, 'snappy'); arrow(g, D.x + D.w + 6, D.cy, E.x - 6, E.cy, a2); if (a2 > 0.9) label(g, 'typed action', (D.x + D.w + E.x) / 2, D.cy - 36, ACC, 34);
      const a3 = sp(t, beatOf('loop_page') - 0.5, 'snappy'); arrow(g, E.cx, E.y + E.h + 6, G.cx, G.y - 6, a3); if (a3 > 0.9) label(g, 'click / type / select', E.cx + 24, (E.y + E.h + G.y) / 2, INK, 34, 'left');
      const a4 = sp(t, beatOf('loop_ext') - 0.5, 'snappy'); arrow(g, G.x - 6, G.cy, X.x + X.w + 6, X.cy, a4); if (a4 > 0.9) label(g, 'page state', (G.x + X.x + X.w) / 2, G.cy - 36, INK, 34);
      const a5 = sp(t, beatOf('loop_ext') + 0.5, 'snappy'); arrow(g, X.cx, X.y - 6, D.cx, D.y + D.h + 6, a5, ACC); if (a5 > 0.9) label(g, 'elements', X.cx + 24, (X.y + D.y + D.h) / 2, ACC, 34, 'left');
      const a6 = sp(t, beatOf('loop_ext') + 1, 'default');
      if (a6 > 0) { // dashed return: engine → planner, over the top
        g.save(); g.strokeStyle = INK2; g.lineWidth = 3; g.setLineDash([10, 10]); g.beginPath();
        const y = 330, len = (E.cx - P.cx) + (E.y - y) * 2, d = len * a6;
        g.moveTo(E.cx, E.y - 6); let used = 0;
        const segs = [[E.cx, E.y - 6, E.cx, y], [E.cx, y, P.cx, y], [P.cx, y, P.cx, P.y - 6]];
        for (const [x0, y0, x1, y1] of segs) { const L = Math.hypot(x1 - x0, y1 - y0); const k = clamp((d - used) / L); if (k <= 0) break; g.lineTo(lerp(x0, x1, k), lerp(y0, y1, k)); used += L; }
        g.stroke(); g.restore();
        if (a6 > 0.95) label(g, 'step result / done', (E.cx + P.cx) / 2, y - 28, INK, 34);
      }
      // the token hops one box per beat: plan → dp → exec → page → ext → dp
      const hops = [[0, P], ['loop_run', D], [beatOf('loop_run') + 1, E], [beatOf('loop_run') + 2, G], [beatOf('loop_run') + 3, X], [beatOf('loop_run') + 4, D], [beatOf('loop_run') + 5, E]];
      const tx = trk(t, hops.map(([bb, q]) => [bb, q.cx, 'snappy'])), ty = trk(t, hops.map(([bb, q]) => [bb, q.cy, 'snappy']));
      const tp = sp(t, beatOf('loop_run') - 0.5, 'snappy');
      put(S.token, { o: vis(tp), x: tx, y: ty - 80, s: tp });
    },
  });

  // ---------------------------------------------------------------- 7. proof  (proof → end)
  const OUT_LINES = ['[0] input  "Username or email address"', '[1] input  "Password"', '[2] link   "Forgot password?"', '[3] button "Sign in"',
    '[4] button "Continue with Google"', '[5] button "Continue with Apple"', '…'];
  scene({
    name: 'proof', from: 'proof', to: 'end',
    build(root, S) {
      S.eye = eyebrow(root, 'Status · October 2026', 110);
      S.head = line(root, 'Phase 1 is built.', { x: PAD, y: 160, size: 80, accent: [0, 1] });
      S.pills = [['Training data: Mind2Web', 0], ['2,000+ real tasks · 137 websites', 560], ['Runs on a laptop CPU', 1220]].map(([s, x]) => pill(root, s, PAD + x, 290, 34));
      S.cmd = el('div', { class: 'abs mono', style: `left:${PAD}px;top:400px;font-size:30px;color:var(--ink-2)` }, root, '$ python dompilot/extractor.py https://github.com/login'); reg(S.cmd, { o: 0 });
      // real capture: assets/cap/demo_github.png (1280×800) at 0.64 → 819×512
      S.card = el('div', { class: 'card', style: `left:${PAD}px;top:455px;width:704px;height:440px;overflow:hidden;border-radius:14px;transform-origin:50% 50%` }, root);
      el('img', { src: '../assets/cap/demo_github.png', style: 'width:704px;height:440px;display:block' }, S.card); reg(S.card, { o: 0 });
      S.flash = OUT_LINES.map((s, i) => reg(el('div', { class: 'abs', style: `left:${PAD + 744}px;top:${455 + i * 54 - 2}px;width:${W - PAD - (PAD + 744)}px;height:50px;border-radius:8px;background:color-mix(in srgb, var(--accent) 30%, transparent)` }, root), { o: 0 }));
      S.lines = OUT_LINES.map((s, i) => reg(el('div', { class: 'abs mono', style: `left:${PAD + 760}px;top:${455 + i * 54}px;font-size:36px;color:var(--ink)` }, root, ''), { o: 0 }));
      const K = 704 / 1280, RECTS = [[464, 189, 352, 36], [464, 270, 352, 36], [706, 244, 110, 20], [464, 324, 352, 40], [464, 426, 352, 38], [464, 474, 352, 38]];
      S.hl = RECTS.map(([x, y, w, h], i) => {
        const d = el('div', { class: 'abs', style: `left:${x * K - 4}px;top:${y * K - 4}px;width:${w * K + 8}px;height:${h * K + 8}px;border:3px solid var(--accent);border-radius:6px;transform-origin:50% 50%` }, S.card);
        el('div', { class: 'abs ui', style: `left:${i === 2 ? w * K + 16 : -44}px;top:-6px;width:36px;height:28px;border-radius:6px;background:var(--accent);color:#0F1419;font-size:20px;font-weight:600;text-align:center;line-height:28px` }, d, String(i));
        return reg(d, { o: 0 });
      });
      S.count = el('div', { class: 'abs ui', style: `left:${PAD + 760}px;top:${455 + 7 * 54 + 16}px;font-size:38px;color:var(--accent)` }, root, '14 interactive elements found'); reg(S.count, { o: 0 });
    },
    run(t, b, S) {
      push(S, t, 60, 72, 0.03);
      put(S.eye, { o: sp(t, 'proof', 'snappy') > 0.5 ? 1 : 0 });
      rise(t, S.head, 'proof', null, { stagger: 0.05 });
      S.pills.forEach((p, i) => { const k = sp(t, ['proof_a', 'proof_b', 'proof_c'][i], 'snappy'); put(p, { o: vis(k), s: 0.9 + 0.1 * k, y: 14 * (1 - k) }); });
      const cp = sp(t, 'demo_card', 'default');
      put(S.cmd, { o: vis(cp), y: 16 * (1 - cp) });
      put(S.card, { o: vis(cp), y: 80 * (1 - cp), s: (0.97 + 0.03 * cp) * (1 + 0.06 * ease.inOut(seg(t, 'demo', 'end'))) });
      // output types one line per 4/9 beat between demo_type and demo_type_end
      const b0 = beatOf('demo_type'), per = (beatOf('demo_type_end') - b0) / OUT_LINES.length;
      S.lines.forEach((ln, i) => {
        const s = OUT_LINES[i], n = qtype(b, s, b0 + i * per, b0 + (i + 1) * per);
        put(ln, { o: n > 0 ? 1 : 0, text: s.slice(0, n) + (n < s.length && n > 0 ? '▍' : '') });
      });
      S.hl.forEach((d, i) => { const k = sp(t, b0 + i * per + 0.1, 'snappy'); put(d, { o: vis(k), s: 1.25 - 0.25 * k }); });
      // a wide accent flash behind each line as it starts, gone within a third of a beat
      S.flash.forEach((f, i) => { const a = sp(t, b0 + i * per + 0.45, 'snappy') - sp(t, b0 + i * per + 0.7, 'default'); put(f, { o: a > 0.02 && b >= b0 + i * per + 0.45 ? a : 0 }); });
      const kp = sp(t, 'demo_count', 'snappy');
      put(S.count, { o: vis(kp), y: 12 * (1 - kp) });
    },
  });

  // ---------------------------------------------------------------- 8. end card  (end → done)
  scene({
    name: 'end', from: 'end', to: 'done',
    build(root, S) {
      S.logo = line(root, 'DOMPilot', { x: PAD, y: 230, size: 230, accent: [] });
      S.rule = el('div', { class: 'abs', style: 'top:470px;height:12px;background:var(--accent);border-radius:6px' }, root); reg(S.rule, { o: 0 });
      S.sub = line(root, 'A Lightweight Decision Model for Low-Latency Browser Automation by AI Agents', { x: PAD, y: 525, size: 42, cls: 'ui' });
      S.name = line(root, 'Prakash Chaurasia · Roll No. 2510015015011', { x: PAD, y: 630, size: 44, cls: 'ui' });
      S.guide = line(root, 'Guide: Prof. Dr. S. P. Kannojia', { x: PAD, y: 695, size: 44, cls: 'ui' });
      S.dept = line(root, 'Department of Computer Science · University of Lucknow · Session 2026–27', { x: PAD, y: 800, size: 44, cls: 'ui' });
      S.next = line(root, 'Next: Mind2Web dataset prep → model training → evaluation', { x: PAD, y: 920, size: 40, cls: 'ui', color: INK2, accent: [0] });
      S.lu = el('div', { class: 'abs', style: `left:${W - PAD - 200}px;top:230px;width:200px;height:200px;border-radius:50%;overflow:hidden;background:#fff;transform-origin:50% 50%` }, root);
      el('img', { src: '../assets/brand/LU_Logo.jpg', style: 'width:200px;height:200px;object-fit:cover;display:block' }, S.lu); reg(S.lu, { o: 0 });
      S.sweep = el('div', { class: 'abs', style: 'top:868px;height:5px;background:var(--accent)' }, root); reg(S.sweep, { o: 0 });
      S.step = el('div', { class: 'abs', style: 'top:972px;height:8px;border-radius:4px;background:var(--accent)' }, root); reg(S.step, { o: 0 });
    },
    run(t, b, S) {
      push(S, t, 72, 88, 0.05);
      rise(t, S.logo, 'end', null, { stagger: 0.05 });
      const u = sp(t, beatOf('end') + 0.5, 'default');
      put(S.rule, { o: vis(u), x: PAD + 6, css: { width: 1080 * u + 'px' } });
      rise(t, S.sub, beatOf('end_sub'), null, { stagger: 0.02, preset: 'snappy' });
      rise(t, S.name, beatOf('end_name'), null, { stagger: 0.03, preset: 'snappy' });
      rise(t, S.guide, beatOf('end_guide'), null, { stagger: 0.03, preset: 'snappy' });
      rise(t, S.dept, beatOf('end_dept'), null, { stagger: 0.02, preset: 'snappy' });
      rise(t, S.next, beatOf('end_next'), null, { stagger: 0.02, preset: 'snappy' });
      const lp = sp(t, 'end_lu', 'default');
      put(S.lu, { o: vis(lp), s: 0.8 + 0.2 * lp });
      // the hold is re-lit every 2 beats: a sweep under the department line (enter left, exit right)
      const cw = 1500, sw = Motion.indicator(t, [[0, PAD, PAD], [bt(82), PAD, PAD + cw], [bt(83), PAD + cw, PAD + cw], [bt(84), PAD, PAD + cw], [bt(85), PAD + cw, PAD + cw], [bt(86), PAD, PAD + cw], [bt(87), PAD + cw, PAD + cw]]);
      put(S.sweep, { o: sw.size > 0.5 ? 1 : 0, x: sw.start, css: { width: sw.size + 'px' } });
      // b82–84: an underline steps phrase by phrase under the Next line (dataset prep → model training → evaluation)
      const seg3 = [[PAD + 118, PAD + 585], [PAD + 640, PAD + 1030], [PAD + 1085, PAD + 1310]];
      const st = Motion.indicator(t, [[0, seg3[0][0], seg3[0][0]], [bt(79.2), seg3[0][0], seg3[0][1]], [bt(80.2), seg3[1][0], seg3[1][1]], [bt(81.2), seg3[2][0], seg3[2][1]], [bt(83), seg3[2][1], seg3[2][1]]]);
      put(S.step, { o: st.size > 1 ? 1 : 0, x: st.start, css: { width: Math.max(0, st.size) + 'px' } });
      // b86: the LU logo and lockup punch once
      // b84: the university seal grows to a large size at the right while the lockup punches once (the final state holds 2 s)
      const gr = sp(t, 83, 'default'), pk = sp(t, 83, 'snappy') - sp(t, 83.8, 'default');
      put(S.lu, { o: vis(lp), s: (0.8 + 0.2 * lp) * (1 + 0.5 * gr), x: -60 * gr, y: -30 * gr });
      put(S.logo.el, { s: 1 + 0.03 * pk, x: -PAD * 0.03 * pk });
    },
  });

  C.start();
})();
