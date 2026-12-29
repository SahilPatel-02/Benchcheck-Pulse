// Screen test: plain colours, pictures, and moving colours that clear temporary burn.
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
  { img: 'scenes/mountains.jpg', name: 'Snow', look: 'A yellow tint in the snow, and marks in the blue sky.' },
  { img: 'scenes/city.jpg', name: 'City', look: 'Stuck dots and bright patches in the dark water.' },
  { img: 'scenes/green-hills.jpg', name: 'Hills', look: 'Dull or faded areas where a burn mark sits.' },
  { img: 'scenes/flowers.jpg', name: 'Flowers', look: 'Washed-out blue, and bright patches in the dark background.' },
  { img: 'scenes/sunset.jpg', name: 'Sunset', look: 'Steps or stripes in the soft sky. It should fade smoothly.' },
  { img: 'scenes/colosseum.jpg', name: 'Rome', look: 'Marks and lines in the sky, and lost detail in the stone.' },
  { img: 'scenes/otter.jpg', name: 'Otter', look: 'Fur should look natural, not pink, green or yellow.' },
  { img: 'scenes/spiral.jpg', name: 'Spiral', look: 'Any colour at all: this picture has none, so a tint is a fault.' },
  { img: 'scenes/saturn.jpg', name: 'Saturn', look: 'Light leaking from the edges and corners into the black.' },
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

// ---------------- Burn tool: moving colours, then one look at plain grey ----------------
const BURN_SPEEDS = [30, 60, 120, 240, 360, 480, 720, 960, 1440, 1920];      // screen pixels a second

// done(kind): 'Temporary burn', 'Permanent burn', '' for no mark, or null when closed without an answer.
function runBurnTool(done) {
  const st = { speed: BURN_SPEEDS.indexOf(240), minutes: 5, left: 300, paused: false, pattern: 'strips', checking: false };
  const finish = (kind) => { clearInterval(clock); layer.close(); done(kind); };
  const layer = fullScreen((k) => {
    if (k === 'Escape') finish(null);
    else if (st.checking) layer.wake();
    else if (k === ' ') pause();
    else if (['+', '=', 'ArrowUp', 'ArrowRight'].includes(k)) speed(1);
    else if (['-', '_', 'ArrowDown', 'ArrowLeft'].includes(k)) speed(-1);
    else layer.wake();
  }, (wake) => wake());
  layer.el.classList.add('burn');
  const moving = h('div', { class: 'burnmove' });
  layer.el.prepend(moving);
  // One loop is one screen width. Changing the rate keeps the colours where they are, so nothing jumps.
  const loop = moving.animate([{ transform: 'translateX(0)' }, { transform: 'translateX(-100vw)' }], { duration: 1000, iterations: Infinity });
  const px = () => innerWidth * devicePixelRatio;

  const time = h('b', { class: 'burntime' }), rate = h('b'), mins = h('b');
  const step = (label, value, less, more) => h('div', { class: 'bstep' }, h('span', {}, label), h('button', { onclick: less, 'aria-label': `${label} down` }, '−'), value, h('button', { onclick: more, 'aria-label': `${label} up` }, '+'));
  const pauseBtn = h('button', { onclick: () => pause() });
  const patterns = [['strips', 'Strips'], ['gradient', 'Gradient']].map(([v, label]) => h('button', { onclick: () => { st.pattern = v; show(); } }, label));
  const speed = (d) => { st.speed = Math.max(0, Math.min(BURN_SPEEDS.length - 1, st.speed + d)); show(); };
  const length = (d) => { const was = st.minutes; st.minutes = Math.max(1, Math.min(60, d > 0 ? was + (was < 5 ? 1 : 5) : was - (was <= 5 ? 1 : 5))); st.left = Math.max(1, st.left + (st.minutes - was) * 60); show(); };
  const pause = () => { st.paused = !st.paused; show(); };
  const show = () => {
    loop.updatePlaybackRate(BURN_SPEEDS[st.speed] / px());
    if (st.paused) loop.pause(); else loop.play();
    moving.className = `burnmove ${st.pattern}`;
    time.textContent = `${Math.floor(st.left / 60)}:${String(st.left % 60).padStart(2, '0')}`;
    rate.textContent = `${BURN_SPEEDS[st.speed]} px/s`;
    mins.textContent = `${st.minutes} min`;
    pauseBtn.textContent = st.paused ? 'Resume' : 'Pause';
    patterns.forEach((b, i) => b.classList.toggle('on', ['strips', 'gradient'][i] === st.pattern));
    layer.wake();
  };
  const run = () => {
    st.checking = false; st.paused = false; st.left = st.minutes * 60;
    moving.hidden = false;
    layer.el.style.background = '#000';
    layer.bar.replaceChildren(h('div', { class: 'brow' }, time, h('div', { class: 'seg' }, patterns), step('Speed', rate, () => speed(-1), () => speed(1)), step('Time', mins, () => length(-1), () => length(1)),
      pauseBtn, h('div', { class: 'grow' }), h('button', { class: 'primary', onclick: check }, 'Look now'), h('button', { onclick: () => finish(null) }, '✕ Close')));
    show();
  };
  const check = () => {
    st.checking = true;
    moving.hidden = true;
    layer.el.style.background = '#808080';
    layer.bar.replaceChildren(h('div', { class: 'brow' }, h('div', { class: 'scrtext' }, h('b', {}, 'Is the mark still there?'), h('div', { class: 'look' }, 'Look at the same spot on this plain grey.')),
      h('button', { onclick: () => finish('Temporary burn') }, 'Gone or lighter'), h('button', { onclick: () => finish('Permanent burn') }, 'Still there'),
      h('button', { onclick: () => finish('') }, 'Never had one'), h('button', { onclick: run }, 'Run again'), h('button', { onclick: () => finish(null) }, '✕ Close')));
    layer.wake();
  };
  const clock = setInterval(() => { if (st.checking || st.paused) return; st.left--; if (st.left <= 0) check(); else time.textContent = `${Math.floor(st.left / 60)}:${String(st.left % 60).padStart(2, '0')}`; }, 1000);
  run();
}
