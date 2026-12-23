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
  { img: 'scenes/mountains.jpg', name: 'Mountains', look: 'A yellow tint in the snow, and marks in the blue sky.' },
  { img: 'scenes/city.jpg', name: 'City', look: 'Stuck dots and bright patches in the dark water.' },
  { img: 'scenes/green-hills.jpg', name: 'Green hills', look: 'Dull or faded areas where a burn mark sits.' },
];

// The same two screens again after the moving colours, to see whether the mark went away.
const BURN_CHECK = [
  { ...SCREEN_COLOURS[5], look: 'Is the burn mark still there? Look at the same spot as before.' },
  { ...SCREEN_COLOURS[0], look: 'Look at the same spot again, then close and pick the result.' },
];

const stepBackground = (s) => s.bg || `center/cover no-repeat url(${s.img})`;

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
function runScreenSteps(steps, start = 0, done = null) {
  let i = start;
  const go = (d) => { i = Math.max(0, i + d); if (i >= steps.length) finish(); else show(); };
  const layer = fullScreen((k) => {
    if (k === 'Escape') finish();
    else if (k === 'ArrowLeft' || k === 'Backspace') go(-1);
    else go(1);
  }, () => go(1));
  const finish = () => { layer.close(); if (done) done(); };
  const name = h('b'), look = h('span', { class: 'look' }), count = h('span', { class: 'count' });
  layer.bar.append(h('button', { onclick: () => go(-1), title: 'Back' }, '‹'),
    h('div', { class: 'scrtext' }, h('div', {}, name, count), look),
    h('button', { onclick: () => go(1), title: 'Next' }, '›'), h('button', { onclick: finish }, 'Close'));
  const show = () => {
    layer.el.style.background = stepBackground(steps[i]);
    name.textContent = steps[i].name;
    look.textContent = steps[i].look;
    count.textContent = `${i + 1} of ${steps.length}`;
    layer.wake();
  };
  show();
}

const BURN_SPEEDS = { Slow: 24, Normal: 12, Fast: 6 }; // seconds for the colours to cross the screen
const BURN_MINUTES = [2, 5, 10];

// Moves strips or a gradient of every colour across the screen, then calls done(true).
// Esc or Close stops early and calls done(false).
function runBurnClear({ pattern, speed, minutes }, done) {
  let left = minutes * 60, timer = null;
  const finish = (complete) => { clearInterval(timer); layer.close(); done(complete); };
  const layer = fullScreen((k) => { if (k === 'Escape') finish(false); else layer.wake(); }, (wake) => wake());
  const colours = h('div', { class: `burnmove ${pattern}` });
  const clock = h('span', { class: 'count' });
  const draw = () => { clock.textContent = `${Math.floor(left / 60)}:${String(left % 60).padStart(2, '0')} left`; };
  const speeds = h('div', { class: 'seg' });
  const setSpeed = (s) => {
    colours.style.animationDuration = `${BURN_SPEEDS[s]}s`;
    speeds.replaceChildren(...Object.keys(BURN_SPEEDS).map((x) => h('button', { class: x === s ? 'on' : '', onclick: () => setSpeed(x) }, x)));
  };
  setSpeed(speed);
  draw();
  layer.el.prepend(colours);
  layer.bar.append(h('div', { class: 'scrtext' }, h('div', {}, h('b', {}, 'Clearing burn marks'), clock)), speeds,
    h('button', { onclick: () => finish(true) }, 'Check now'), h('button', { onclick: () => finish(false) }, 'Close'));
  timer = setInterval(() => { left--; draw(); if (left <= 0) finish(true); }, 1000);
}
