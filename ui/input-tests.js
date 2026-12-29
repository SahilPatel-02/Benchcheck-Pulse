// Full-screen input tests: touch screen and pen, mouse and touchpad. Loaded after tests.js.
'use strict';

// A black full-screen layer with a bar on top that always has a way out. onKey gets every key press.
function inputScreen({ title, onKey, onClose }) {
  const stats = h('span', { class: 'istats' }), tools = h('div', { class: 'itools' });
  const canvas = h('canvas');
  const bar = h('div', { class: 'ibar' }, h('b', {}, title), stats, h('div', { class: 'grow' }), tools,
    h('button', { class: 'exit', onclick: () => close() }, '✕ Exit'));
  const el = h('div', { class: 'iscreen' }, canvas, bar);
  document.body.append(el);
  const W = innerWidth, H = innerHeight, dpr = devicePixelRatio || 1;
  canvas.width = Math.round(W * dpr); canvas.height = Math.round(H * dpr);
  const ctx = canvas.getContext('2d');
  ctx.scale(dpr, dpr);
  const key = (e) => { e.preventDefault(); e.stopPropagation(); if (!e.repeat) onKey(e); };
  addEventListener('keydown', key, true);
  function close() { if (!el.isConnected) return; removeEventListener('keydown', key, true); el.remove(); onClose?.(); renderTiles(); }
  return { el, bar, stats, tools, canvas, ctx, W, H, close };
}

// ---------------- Touch / pen ----------------
const TOUCH_IDLE = 90;               // seconds without a touch after which the test closes by itself
TESTS.touch = () => {
  let idle = 0;
  const s = inputScreen({ title: 'Touch & pen',
    onKey: () => s.close(),          // a dead touch screen may leave only the unit's own buttons, so any key gets out
    onClose: () => clearInterval(timer) });
  const { ctx, W, H, canvas } = s;
  const COLS = W >= H ? 16 : 10, ROWS = Math.max(6, Math.round(COLS * H / W)), cw = W / COLS, ch = H / ROWS, total = COLS * ROWS;
  const hit = new Set(), active = new Map();
  let maxTouch = 0, pressure = 0, penSeen = false, penButtons = '';
  const cell = (c, r) => {
    ctx.fillStyle = hit.has(`${c},${r}`) ? '#1f6b4f' : '#0c0f13'; ctx.fillRect(c * cw, r * ch, cw, ch);
    ctx.strokeStyle = '#2b3441'; ctx.lineWidth = 1; ctx.strokeRect(c * cw, r * ch, cw, ch);
  };
  const grid = () => { for (let c = 0; c < COLS; c++) for (let r = 0; r < ROWS; r++) cell(c, r); };
  const hint = h('div', { class: 'ihint' });
  s.el.append(hint);
  const draw = () => {
    const pct = Math.floor(hit.size / total * 100);
    s.stats.textContent = `${pct}% covered · ${maxTouch} finger${maxTouch === 1 ? '' : 's'} at once` + (penSeen ? ` · pen pressure ${Math.round(pressure * 100)}%${penButtons}` : '');
    hint.replaceChildren(...(hit.size === total ? [h('b', { class: 'good' }, 'The whole screen responds'), h('span', {}, 'Press Pass, or try more fingers and the pen.')]
      : hit.size ? [] : [h('b', {}, 'Paint the whole screen with your finger'), h('span', {}, 'Squares turn green where touch works. Then put several fingers down together, and draw with the pen if there is one.'),
        h('span', { class: 'muted' }, 'Touch does not react? Press any key or button on the unit to get out.')]));
  };
  const point = (e) => {
    idle = 0;
    const steps = [], prev = active.get(e.pointerId);
    for (const q of e.getCoalescedEvents?.().length ? e.getCoalescedEvents() : [e]) steps.push([q.clientX, q.clientY]);
    for (const [x, y] of steps) {
      const c = Math.min(COLS - 1, Math.max(0, Math.floor(x / cw))), r = Math.min(ROWS - 1, Math.max(0, Math.floor(y / ch)));
      if (!hit.has(`${c},${r}`)) { hit.add(`${c},${r}`); cell(c, r); }
    }
    if (e.pointerType === 'pen') {
      penSeen = true; pressure = e.pressure;
      penButtons = (e.buttons & 2 ? ' · side button' : '') + (e.buttons & 32 ? ' · eraser' : '');
      if (prev) { ctx.strokeStyle = '#7fb2ff'; ctx.lineWidth = 1 + e.pressure * 10; ctx.lineCap = 'round'; ctx.beginPath(); ctx.moveTo(prev.x, prev.y); ctx.lineTo(e.clientX, e.clientY); ctx.stroke(); }
    }
    active.set(e.pointerId, { x: e.clientX, y: e.clientY, type: e.pointerType });
    maxTouch = Math.max(maxTouch, [...active.values()].filter((a) => a.type === 'touch').length);
    draw();
  };
  // While a finger is down the bar steps aside, so the squares under it can be reached too.
  canvas.addEventListener('pointerdown', (e) => { if (e.pointerType === 'mouse') return; s.el.classList.add('drawing'); point(e); });
  canvas.addEventListener('pointermove', (e) => { if (active.has(e.pointerId)) point(e); });
  const up = (e) => { active.delete(e.pointerId); if (!active.size) s.el.classList.remove('drawing'); };
  canvas.addEventListener('pointerup', up); canvas.addEventListener('pointercancel', up);
  const finish = (status) => {
    setResult('touch', status, `${Math.floor(hit.size / total * 100)}% of the screen · ${maxTouch} fingers` + (penSeen ? ' · pen works' : ''));
    s.close();
  };
  s.tools.append(h('button', { onclick: () => { hit.clear(); maxTouch = 0; grid(); draw(); } }, 'Clear'),
    h('button', { onclick: () => finish('na') }, 'Not fitted'), h('button', { class: 'fail', onclick: () => finish('fail') }, 'Fail'),
    h('button', { class: 'pass', onclick: () => finish('pass') }, 'Pass'));
  const timer = setInterval(() => { if (++idle >= TOUCH_IDLE) s.close(); }, 1000);
  grid(); draw();
};

// ---------------- Mouse / touchpad ----------------
const MOUSE_STEPS = [
  ['move', 'Move', 'Move the pointer into all four corners.'],
  ['left', 'Left click', 'Press the left button.'],
  ['right', 'Right click', 'Press the right button, or the bottom right of the touchpad.'],
  ['double', 'Double click', 'Press the left button twice, quickly.'],
  ['drag', 'Drag', 'Hold the left button and move.'],
  ['vscroll', 'Scroll up and down', 'Slide two fingers up, then down. With a mouse, turn the wheel.'],
  ['hscroll', 'Scroll sideways', 'Slide two fingers left and right. A normal mouse cannot do this.', true],
  ['middle', 'Middle button', 'Press the middle button or the wheel, if there is one.', true],
];
TESTS.trackpad = () => {
  const s = inputScreen({ title: 'Mouse & touchpad', onKey: (e) => { if (e.key === 'Escape') s.close(); }, onClose: () => clearInterval(fade) });
  const { ctx, W, H, canvas } = s;
  const done = new Set(), corners = new Set(), scroll = new Set();
  let last = null, moved = 0, downAt = null, lastAction = 'nothing yet', scrolled = 0;
  const need = MOUSE_STEPS.filter((x) => !x[3]);
  const list = h('div', { class: 'msteps' }), art = h('div', { class: 'mart' }), hint = h('div', { class: 'ihint low' });
  const cornerEls = ['tl', 'tr', 'bl', 'br'].map((c) => h('i', { class: `mcorner ${c}` }));
  s.el.append(...cornerEls, h('div', { class: 'mpanel' }, art, list), hint);
  const pressed = new Set();
  const draw = () => {
    list.replaceChildren(...MOUSE_STEPS.map(([k, name, , optional]) => h('div', { class: 'mstep' + (done.has(k) ? ' done' : '') }, h('i', {}, done.has(k) ? '✓' : ''), name, optional ? h('small', {}, 'if fitted') : null)));
    art.innerHTML = `<svg viewBox="0 0 200 150" aria-hidden="true"><rect x="4" y="4" width="192" height="142" rx="14"/>
      <rect class="b ${pressed.has(0) ? 'on' : done.has('left') ? 'ok' : ''}" x="4" y="104" width="80" height="42" rx="10"/>
      <rect class="b ${pressed.has(1) ? 'on' : done.has('middle') ? 'ok' : ''}" x="86" y="104" width="28" height="42" rx="6"/>
      <rect class="b ${pressed.has(2) ? 'on' : done.has('right') ? 'ok' : ''}" x="116" y="104" width="80" height="42" rx="10"/>
      <path class="s ${done.has('vscroll') ? 'ok' : ''}" d="M100 28v52M92 38l8-10 8 10M92 70l8 10 8-10"/>
      <path class="s ${done.has('hscroll') ? 'ok' : ''}" d="M62 54h76M72 46l-10 8 10 8M128 46l10 8-10 8"/></svg>`;
    s.stats.textContent = `Last: ${lastAction} · moved ${Math.round(moved / 100) / 10}k px · scrolled ${Math.round(scrolled)} px`;
    const next = need.find(([k]) => !done.has(k));
    hint.replaceChildren(...(next ? [h('b', {}, next[2])] : [h('b', { class: 'good' }, 'Everything works'), h('span', {}, 'Look at the line you drew: gaps or jumps mean a bad spot. Then press Pass.')]));
    cornerEls.forEach((c, i) => c.classList.toggle('done', corners.has(i)));
  };
  const mark = (k, words) => { lastAction = words; done.add(k); draw(); };
  ctx.lineCap = 'round';
  canvas.addEventListener('pointermove', (e) => {
    if (e.pointerType === 'touch') return;
    const x = e.clientX, y = e.clientY;
    if (last) {
      const d = Math.hypot(x - last.x, y - last.y);
      moved += d;
      ctx.strokeStyle = e.buttons & 1 ? '#34b58a' : '#5b8def'; ctx.lineWidth = e.buttons & 1 ? 5 : 2.5;
      ctx.beginPath(); ctx.moveTo(last.x, last.y); ctx.lineTo(x, y); ctx.stroke();
      if (downAt && Math.hypot(x - downAt.x, y - downAt.y) > 80 && !done.has('drag')) mark('drag', 'drag');
    }
    last = { x, y };
    const mx = Math.min(90, W * 0.08), my = Math.min(90, H * 0.12), top = s.bar.offsetHeight;
    const cx = x < mx ? 0 : x > W - mx ? 1 : -1, cy = y < top + my ? 0 : y > H - my ? 2 : -1;
    if (cx >= 0 && cy >= 0 && !corners.has(cx + cy)) { corners.add(cx + cy); if (corners.size === 4) mark('move', 'reached all corners'); else draw(); }
  });
  s.bar.addEventListener('pointerenter', () => { last = null; });
  canvas.addEventListener('pointerdown', (e) => {
    if (e.pointerType === 'touch') return;
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener('mousedown', (e) => {
    e.preventDefault(); pressed.add(e.button);
    if (e.button === 0) { downAt = { x: e.clientX, y: e.clientY }; mark('left', 'left click'); }
    else if (e.button === 1) mark('middle', 'middle button');
    else if (e.button === 2) mark('right', 'right click');
  });
  canvas.addEventListener('mouseup', (e) => { pressed.delete(e.button); if (e.button === 0) downAt = null; draw(); });
  canvas.addEventListener('dblclick', () => mark('double', 'double click'));
  canvas.addEventListener('wheel', (e) => {
    e.preventDefault();
    scrolled += Math.abs(e.deltaY) + Math.abs(e.deltaX);
    if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) { mark('hscroll', 'scroll sideways'); return; }
    scroll.add(Math.sign(e.deltaY)); lastAction = e.deltaY < 0 ? 'scroll up' : 'scroll down';
    if (scroll.has(1) && scroll.has(-1)) mark('vscroll', lastAction); else draw();
  }, { passive: false });
  const finish = (status) => { setResult('trackpad', status, `${need.filter(([k]) => done.has(k)).length} of ${need.length} actions work`); s.close(); };
  s.tools.append(h('button', { onclick: () => { ctx.clearRect(0, 0, W, H); done.clear(); corners.clear(); scroll.clear(); moved = scrolled = 0; lastAction = 'nothing yet'; draw(); } }, 'Start again'),
    h('button', { onclick: () => finish('na') }, 'Not fitted'), h('button', { class: 'fail', onclick: () => finish('fail') }, 'Fail'),
    h('button', { class: 'pass', onclick: () => finish('pass') }, 'Pass'));
  // Old lines fade slowly, so the picture stays readable.
  const fade = setInterval(() => { ctx.save(); ctx.globalCompositeOperation = 'destination-out'; ctx.fillStyle = 'rgba(0,0,0,.03)'; ctx.fillRect(0, 0, W, H); ctx.restore(); }, 400);
  draw();
};
