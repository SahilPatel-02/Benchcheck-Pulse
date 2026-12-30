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

// Calm pictures: a mark, dot or tint stands out on a smooth area and hides in a busy one.
const SCREEN_PICTURES = [
  { img: 'scenes/fog.jpg', name: 'Fog', look: 'Nearly white. Look for a yellow tint, dark blemishes and dead dots.' },
  { img: 'scenes/pale-sky.jpg', name: 'Pale sky', look: 'Look for dark spots and cloudy patches in the soft sky around the bird.' },
  { img: 'scenes/mountains.jpg', name: 'Snow', look: 'The snow should be white. Yellow snow means a yellow screen.' },
  { img: 'scenes/desert.jpg', name: 'Desert', look: 'Look for lines and burn marks in the smooth blue sky and orange sand.' },
  { img: 'scenes/dawn.jpg', name: 'Soft grey', look: 'Best for burn: look for the outline of a taskbar, icons or a window.' },
  { img: 'scenes/dusk.jpg', name: 'Dusk', look: 'Look for faded or dull patches in the purple and blue sky.' },
  { img: 'scenes/night.jpg', name: 'Night', look: 'Look for bright dots and light patches in the dark sky.' },
  { img: 'scenes/saturn.jpg', name: 'Saturn', look: 'Mostly black. Look for light leaking in from the edges and corners.' },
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
  let i = start, auto = null, flipped = false;
  const view = h('div', { class: 'scrview' });
  const go = (d) => { i = Math.max(0, i + d); if (i >= steps.length) finish(); else show(); };
  const layer = fullScreen((k) => {
    if (k === 'Escape') finish();
    else if (k.toLowerCase() === 'f' && steps[i].img) flip();
    else if (k === 'ArrowLeft' || k === 'Backspace') go(-1);
    else go(1);
  }, () => go(1));
  const finish = () => { clearInterval(auto); layer.close(); };
  layer.el.prepend(view);
  const flip = () => { flipped = !flipped; view.classList.toggle('flipped', flipped); layer.wake(); };
  const flipBtn = h('button', { onclick: flip, title: 'A fault stays where it is. A part of the picture moves to the other side.' }, 'Flip');
  const name = h('b'), look = h('span', { class: 'look' }), count = h('span', { class: 'count' });
  const autoBtn = h('button', { onclick: () => {
    if (auto) { clearInterval(auto); auto = null; } else auto = setInterval(() => go(1), AUTO_SECONDS * 1000);
    autoBtn.classList.toggle('on', !!auto);
  } }, 'Auto');
  layer.bar.append(h('button', { onclick: () => go(-1), title: 'Back' }, '‹'),
    h('div', { class: 'scrtext' }, h('div', {}, name, count), look),
    h('button', { onclick: () => go(1), title: 'Next' }, '›'), steps[0].img ? flipBtn : '', autoBtn, h('button', { onclick: finish }, 'Close'));
  const show = () => {
    view.style.background = stepBackground(steps[i]);
    name.textContent = steps[i].name;
    look.textContent = steps[i].look;
    count.textContent = `${i + 1} of ${steps.length}`;
    layer.wake();
  };
  show();
}

// ---------------- Burn tool: moving colours, then a look at light and dark grey ----------------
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
    const greys = [['#b8b8b8', 'Light grey'], ['#383838', 'Dark grey']].map(([bg, label]) => h('button', { onclick: () => use(bg) }, label));
    const use = (bg) => { layer.el.style.background = bg; greys.forEach((b, i) => b.classList.toggle('on', (i === 0) === (bg === '#b8b8b8'))); layer.wake(); };
    use('#b8b8b8');
    layer.bar.replaceChildren(h('div', { class: 'brow' }, h('div', { class: 'scrtext' }, h('b', {}, 'Is the mark still there?'), h('div', { class: 'look' }, 'Look at the same spot on both greys.')),
      h('div', { class: 'seg' }, greys),
      h('button', { onclick: () => finish('Temporary burn') }, 'Gone or lighter'), h('button', { onclick: () => finish('Permanent burn') }, 'Still there'),
      h('button', { onclick: () => finish('') }, 'Never had one'), h('button', { onclick: run }, 'Run again'), h('button', { onclick: () => finish(null) }, '✕ Close')));
    layer.wake();
  };
  const clock = setInterval(() => { if (st.checking || st.paused) return; st.left--; if (st.left <= 0) check(); else time.textContent = `${Math.floor(st.left / 60)}:${String(st.left % 60).padStart(2, '0')}`; }, 1000);
  run();
}
