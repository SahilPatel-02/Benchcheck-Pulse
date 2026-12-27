// Screen test: plain colours, pictures, and a burn tool with moving colours that clear temporary burn.
// Loaded before tests.js. The photos are public domain (see scenes/README.md).
'use strict';

const SCREEN_COLOURS = [
  { bg: '#ffffff', name: 'White', look: 'Yellow lines or a yellow tint, black dots (dead pixels), blemishes and dark patches.' },
  { bg: '#000000', name: 'Black', look: 'Bright dots (stuck pixels) and light leaking from the edges.' },
  { bg: '#ff0000', name: 'Red', look: 'Dots of another colour and uneven patches.' },
  { bg: '#00ff00', name: 'Green', look: 'Dots of another colour and uneven patches.' },
  { bg: '#0000ff', name: 'Blue', look: 'Dots of another colour, and yellow or dark burn marks.' },
  { bg: '#808080', name: 'Grey', look: 'Burn: a faint outline of a taskbar, icons or a window. Also lines and cloudy patches.' },
  { bg: '#404040', name: 'Dark grey', look: 'Burn marks that did not show on the lighter grey, and bright patches.' },
];

const SCREEN_PICTURES = [
  { img: 'scenes/desert.jpg', name: 'Desert', look: 'Burn marks, lines and blemishes in the smooth sky and sand.' },
  { img: 'scenes/mountains.jpg', name: 'Mountains', look: 'A yellow tint in the snow, and marks in the blue sky.' },
  { img: 'scenes/city.jpg', name: 'City', look: 'Stuck dots and bright patches in the dark water.' },
  { img: 'scenes/green-hills.jpg', name: 'Green hills', look: 'Dull or faded areas where a burn mark sits.' },
  { img: 'scenes/flowers.jpg', name: 'Flowers', look: 'Washed-out blue, and bright patches in the dark background.' },
  { img: 'scenes/sunset.jpg', name: 'Sunset', look: 'Steps or stripes in the soft sky. It should fade smoothly.' },
  { img: 'scenes/colosseum.jpg', name: 'Colosseum', look: 'Marks and lines in the sky, and lost detail in the stone.' },
  { img: 'scenes/otter.jpg', name: 'Otter', look: 'Fur should look natural, not pink, green or yellow.' },
  { img: 'scenes/spiral.jpg', name: 'Black and white', look: 'Any colour at all: this picture has none, so a tint is a fault.' },
  { img: 'scenes/saturn.jpg', name: 'Saturn', look: 'Light leaking from the edges and corners into the black.' },
];

const BURN_COLOURS = [
  { bg: '#808080', name: 'Mid grey', look: 'Best for burn. Look for a faint taskbar, icons, a window or a logo.' },
  { bg: '#404040', name: 'Dark grey', look: 'Marks that hide on brighter screens, and cloudy patches.' },
  { bg: '#ffffff', name: 'White', look: 'Yellowish or darker areas, mostly along the bottom edge.' },
  { bg: '#ff0000', name: 'Red', look: 'Darker shapes where the red is worn.' },
  { bg: '#00ff00', name: 'Green', look: 'Darker shapes where the green is worn.' },
  { bg: '#0000ff', name: 'Blue', look: 'Blue wears first, so a mark is often clearest here.' },
];

const stepBackground = (s) => s.bg || `#000 center/cover no-repeat url(${s.img})`;

// A full-screen layer with a small bar that fades away, so it never hides a fault for long.
function fullScreen(onKey, onTap) {
  const bar = h('div', { class: 'scrbar', onpointerdown: (e) => { e.stopPropagation(); wake(); } });
  const el = h('div', { class: 'colorscreen' }, bar);
  let idle = null;
  const wake = () => {
    el.classList.remove('quiet');
    clearTimeout(idle);
    idle = setTimeout(() => el.classList.add('quiet'), 3000);
  };
  const key = (e) => { e.preventDefault(); e.stopPropagation(); if (!e.repeat) onKey(e.key); };
  el.addEventListener('pointerdown', () => onTap(wake));
  el.addEventListener('pointermove', wake);
  addEventListener('keydown', key, true);
  document.body.append(el);
  wake();
  return { el, bar, wake, close: () => { clearTimeout(idle); removeEventListener('keydown', key, true); el.remove(); } };
}

// Steps through colours or pictures. Next: tap, Space or right arrow. Back: left arrow. Close: Esc.
// Auto moves on by itself every few seconds.
const AUTO_SECONDS = 4;
function runScreenSteps(steps, start = 0) {
  let i = start, auto = null;
  const go = (d) => { i = Math.max(0, i + d); if (i >= steps.length) finish(); else show(); };
  const layer = fullScreen((k) => {
    if (k === 'Escape') finish();
    else if (k === 'ArrowLeft' || k === 'Backspace') go(-1);
    else go(1);
  }, () => go(1));
  const finish = () => { clearInterval(auto); layer.close(); };
  const name = h('b'), look = h('span', { class: 'look' }), count = h('span', { class: 'count' });
  const autoBtn = h('button', { onclick: () => {
    if (auto) { clearInterval(auto); auto = null; } else auto = setInterval(() => go(1), AUTO_SECONDS * 1000);
    autoBtn.classList.toggle('on', !!auto);
  } }, 'Auto');
  layer.bar.append(h('button', { onclick: () => go(-1), title: 'Back' }, '‹'),
    h('div', { class: 'scrtext' }, h('div', {}, name, count), look),
    h('button', { onclick: () => go(1), title: 'Next' }, '›'), autoBtn, h('button', { onclick: finish }, 'Close'));
  const show = () => {
    layer.el.style.background = stepBackground(steps[i]);
    name.textContent = steps[i].name;
    look.textContent = steps[i].look;
    count.textContent = `${i + 1} of ${steps.length}`;
    layer.wake();
  };
  show();
}

// ---------------- Burn tool: find a mark, clear it with moving colours, then check it again ----------------
const BURN_MINUTES = [2, 5, 10, 30];
const BURN_SPEED = { min: 60, max: 960, value: 240 };        // pixels a second

// done(kind): 'Temporary burn', 'Permanent burn', '' for no mark, or null when closed without an answer.
function runBurnTool(done) {
  const st = { tab: 'find', colour: 0, cycle: false, pattern: 'strips', speed: BURN_SPEED.value, minutes: 2, left: 120, cleared: false };
  let clock = null, cycler = null;
  const finish = (kind) => { clearInterval(clock); clearInterval(cycler); layer.close(); done(kind); };
  const layer = fullScreen((k) => {
    if (k === 'Escape') finish(null);
    else if (st.tab !== 'clear' && (k === 'ArrowRight' || k === ' ')) pick(st.colour + 1);
    else if (st.tab !== 'clear' && k === 'ArrowLeft') pick(st.colour - 1);
    else layer.wake();
  }, (wake) => { if (!layer.el.classList.contains('quiet') && st.tab !== 'clear') pick(st.colour + 1); wake(); });
  layer.el.classList.add('burn');
  const moving = h('div', { class: 'burnmove', hidden: true });
  layer.el.prepend(moving);

  const seg = (opts, now, set) => h('div', { class: 'seg' }, opts.map(([v, label]) => h('button', { class: v === now ? 'on' : '', onclick: () => set(v) }, label)));
  const pick = (n) => { st.colour = (n + BURN_COLOURS.length) % BURN_COLOURS.length; draw(); };
  const setTab = (t) => { st.tab = t; if (t === 'clear') st.left = st.minutes * 60; st.cycle = false; draw(); };
  const applySpeed = () => { moving.style.animationDuration = `${(innerWidth / st.speed).toFixed(2)}s`; };
  const time = () => `${Math.floor(st.left / 60)}:${String(st.left % 60).padStart(2, '0')}`;
  const timeEl = h('b', { class: 'burntime' });

  const draw = () => {
    const clearing = st.tab === 'clear', colour = BURN_COLOURS[st.colour];
    clearInterval(clock); clearInterval(cycler);
    moving.hidden = !clearing;
    moving.className = `burnmove ${st.pattern}`;
    applySpeed();
    layer.el.style.background = clearing ? '#000' : colour.bg;
    const tabs = h('div', { class: 'bsteps' }, [['find', '1  Find'], ['clear', '2  Clear'], ['check', '3  Check']].map(([v, label]) => h('button', { class: v === st.tab ? 'on' : '', onclick: () => setTab(v) }, label)));
    const dots = h('div', { class: 'bdots' }, BURN_COLOURS.map((c, i) => h('button', { class: i === st.colour ? 'on' : '', title: c.name, 'aria-label': c.name, style: `background:${c.bg}`, onclick: () => pick(i) })));
    let row;
    if (clearing) {
      const speed = h('input', { type: 'range', min: BURN_SPEED.min, max: BURN_SPEED.max, step: 60, value: st.speed, 'aria-label': 'Speed' });
      speed.addEventListener('input', () => { st.speed = +speed.value; applySpeed(); layer.wake(); });
      timeEl.textContent = time();
      row = [timeEl, seg([['strips', 'Strips'], ['gradient', 'Gradient']], st.pattern, (v) => { st.pattern = v; draw(); }),
        seg(BURN_MINUTES.map((m) => [m, `${m} min`]), st.minutes, (v) => { st.minutes = v; st.left = v * 60; draw(); }),
        h('label', { class: 'bspeed' }, 'Slow', speed, 'Fast')];
      clock = setInterval(() => { st.left--; st.cleared = true; timeEl.textContent = time(); if (st.left <= 0) setTab('check'); }, 1000);
    } else {
      row = [dots, h('div', { class: 'scrtext' }, h('b', {}, colour.name), h('div', { class: 'look' }, st.tab === 'check' ? 'Look at the same spot as before. Is the mark gone?' : colour.look)),
        h('button', { class: st.cycle ? 'on' : '', onclick: () => { st.cycle = !st.cycle; draw(); } }, 'Auto')];
      if (st.cycle) cycler = setInterval(() => { st.colour = (st.colour + 1) % BURN_COLOURS.length; draw(); }, 3000);
    }
    const answers = { find: [h('button', { onclick: () => finish('') }, 'No mark'), h('button', { class: 'primary', onclick: () => setTab('clear') }, 'I see a mark')],
      clear: [h('button', { class: 'primary', onclick: () => setTab('check') }, 'Check now')],
      check: [h('button', { onclick: () => finish('Temporary burn') }, 'Gone or lighter'), h('button', { onclick: () => finish('Permanent burn') }, 'Still there'), h('button', { onclick: () => setTab('clear') }, 'Clear longer')] }[st.tab];
    layer.bar.replaceChildren(h('div', { class: 'brow' }, tabs, h('div', { class: 'grow' }), answers, h('button', { onclick: () => finish(null) }, '✕ Close')), h('div', { class: 'brow' }, row));
  };
  draw();
}
