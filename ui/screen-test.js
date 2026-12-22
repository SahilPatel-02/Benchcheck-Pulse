// Screen test: full-screen colours and patterns, each with a note on what to look for,
// plus a guide to the usual display faults. Loaded before tests.js.
'use strict';

const SG = (bg, name, look, extra = {}) => ({ bg, name, look, ...extra });

const SCREEN_STEPS = [
  SG('#000000', 'Black',
    'Stuck or bright pixels (a lit dot on black). Backlight bleed: glowing edges or corners. Clouding: bright patches in the middle. Do this one in a dim room.'),
  SG('#ffffff', 'White',
    'Dead pixels (black dots). Dim or yellow/pink patches. Pressure marks and white spots. Dust or dirt under the panel. Brightness that fades toward the edges.'),
  SG('#ff0000', 'Red', 'Dark or off-colour dots (a dead red sub-pixel). Dots that stay lit in other colours. Uneven red, banding.'),
  SG('#00ff00', 'Green', 'Dark or off-colour dots (a dead green sub-pixel). Pink or purple tint across the screen. Uneven patches.'),
  SG('#0000ff', 'Blue', 'Dark dots (a dead blue sub-pixel). Bright dots. Blotchy or uneven blue, light leaking from the edges.'),
  SG('#00ffff', 'Cyan', 'Mixed colours show a single missing sub-pixel as a red-ish dot. Colour should be even everywhere.'),
  SG('#ff00ff', 'Magenta', 'A green-ish dot means a dead green sub-pixel. Look for patches that are a different shade.'),
  SG('#ffff00', 'Yellow', 'A blue-ish dot means a dead blue sub-pixel. Yellow that looks green or orange in places = discolouration.'),
  SG('#1a1a1a', 'Dark grey (10%)', 'Dark clouding and bright corners. Banding in the shadows. Faint ghost outlines of old windows (burn-in).'),
  SG('#333333', 'Grey (20%)', 'Burn-in and image retention show here: faint outlines of taskbars or icons. Uneven brightness, vertical or horizontal bands.'),
  SG('#808080', 'Grey (50%)', 'The best screen for burn-in, image retention and uneven panels (mura). Look for ghost outlines, cloudy patches, lines and stripes. Tilt your head: some faults only show from an angle.'),
  SG('#bfbfbf', 'Light grey (75%)', 'Pressure marks, smudges and light patches. Dirt looks darker here. Even brightness from corner to corner.'),
  SG('linear-gradient(90deg,#000,#fff)', 'Grey ramp', 'Smooth from black to white. Visible steps = banding. A colour tint in the grey = a colour channel problem.'),
  SG('linear-gradient(90deg,#000,#f00)', 'Red ramp', 'Should be smooth. Hard steps or one-sided patches = a weak red channel.'),
  SG('linear-gradient(90deg,#000,#0f0)', 'Green ramp', 'Should be smooth. Hard steps or one-sided patches = a weak green channel.'),
  SG('linear-gradient(90deg,#000,#00f)', 'Blue ramp', 'Should be smooth. Hard steps or one-sided patches = a weak blue channel.'),
  SG('linear-gradient(90deg,#fff 0 14.28%,#ff0 0 28.56%,#0ff 0 42.84%,#0f0 0 57.12%,#f0f 0 71.4%,#f00 0 85.68%,#00f 0)', 'Colour bars',
    'Seven clean bars: white, yellow, cyan, green, magenta, red, blue. Swapped or missing colours point to a cable or board fault. Washed-out colours point to a weak panel or backlight.'),
  SG('#000 repeating-linear-gradient(0deg,#fff 0 1px,transparent 1px 40px),repeating-linear-gradient(90deg,#fff 0 1px,transparent 1px 40px)', 'Grid',
    'All lines straight and evenly spaced. Lines cut off at the edges or bent = scaling or panel fault. Touch units: also check lines near the bezel.'),
  SG('repeating-linear-gradient(0deg,#fff 0 1px,#000 1px 2px)', 'Fine horizontal lines',
    'Steady even grey. Flicker, shimmer, waves or colour fringes = a display driver or panel problem. Do not stare for long if you are sensitive to flicker.'),
  SG('repeating-linear-gradient(90deg,#fff 0 1px,#000 1px 2px)', 'Fine vertical lines', 'Steady even grey. Missing or dark columns, shimmer or colour fringes = a column driver problem.'),
  SG('repeating-conic-gradient(#000 0 25%,#fff 0 50%) 0 0/2px 2px', 'Fine checkerboard', 'Steady grey. Flicker, crawling patterns or lines = pixel-inversion or cable problems.'),
  SG('#ffffff', 'Text sharpness', 'Text in every size must be crisp and even. Smeared letters, missing rows or doubled letters = scaling or panel fault. Check the dark version too.',
    { build: textSample }),
  SG('#202020', 'Moving bar', 'Watch the bar sweep across. It should stay sharp. Smearing, ghost trails, lines or flicker while it moves = slow or damaged panel.',
    { build: movingBar }),
];

// A short run that helps find image retention: bright white for a while, then mid grey.
const RETENTION_STEPS = [
  SG('#ffffff', 'Retention check: white', 'Keep looking at this white screen. It changes to grey by itself.', { auto: 45 }),
  SG('#808080', 'Retention check: grey', 'Look for a faint ghost of the white screen, or outlines of old windows. Ghosts that fade within a minute are image retention (temporary). Outlines that stay are burn-in (permanent).', { auto: 0 }),
];

function textSample(el) {
  const dark = () => (el.style.background === 'rgb(255, 255, 255)' ? '#000' : '#fff');
  const box = h('div', { class: 'textsample' });
  const draw = () => {
    box.style.color = dark();
    box.replaceChildren(...[10, 12, 14, 18, 24, 36, 56].map((px) => h('div', { style: `font-size:${px}px` }, `${px}px  The quick brown fox jumps over the lazy dog 0123456789`)));
  };
  el.append(box);
  draw();
  const flip = h('button', { class: 'flipbtn', onpointerdown: (e) => { e.stopPropagation(); el.style.background = el.style.background === 'rgb(255, 255, 255)' ? '#000' : '#fff'; draw(); } }, 'Switch black / white');
  el.append(flip);
}

function movingBar(el) {
  el.append(h('div', { class: 'movingbar' }));
}

// Runs a list of steps full screen. Next: tap, Space or →. Back: ←. Tips on/off: T. Exit: Esc.
function runScreenSteps(steps, done) {
  let i = 0, timer = null, tips = true;
  const title = h('div', { class: 'ttl' }), look = h('div', { class: 'look' }), count = h('span', { class: 'count' });
  const btn = (label, fn) => h('button', { onpointerdown: (e) => { e.stopPropagation(); fn(); } }, label);
  const panel = h('div', { class: 'tipspanel', onpointerdown: (e) => e.stopPropagation() },
    h('div', { class: 'tiphead' }, count, title),
    look,
    h('div', { class: 'tipbtns' }, btn('◀ Back', () => go(-1)), btn('Next ▶', () => go(1)),
      btn('Hide tips', () => toggleTips()), btn('Exit', () => finish())));
  const tipsBtn = h('button', { class: 'tipsbtn hidden', onpointerdown: (e) => { e.stopPropagation(); toggleTips(); } }, 'Tips');
  const el = h('div', { class: 'colorscreen' }, panel, tipsBtn);
  const toggleTips = () => { tips = !tips; panel.classList.toggle('hidden', !tips); tipsBtn.classList.toggle('hidden', tips); };
  const clear = () => { clearInterval(timer); el.querySelectorAll('.textsample,.movingbar,.flipbtn').forEach((n) => n.remove()); };
  const show = () => {
    clear();
    const s = steps[i];
    el.style.background = s.bg;
    count.textContent = `${i + 1}/${steps.length}`;
    title.textContent = s.name;
    look.textContent = s.look;
    if (s.build) s.build(el);
    if (s.auto) {
      let left = s.auto;
      look.textContent = `${s.look} (${left} s)`;
      timer = setInterval(() => { left--; look.textContent = `${s.look} (${left} s)`; if (left <= 0) go(1); }, 1000);
    }
  };
  const go = (d) => { i += d; if (i < 0) i = 0; if (i >= steps.length) finish(); else show(); };
  const finish = () => { clear(); el.remove(); removeEventListener('keydown', key, true); if (done) done(); };
  const key = (e) => {
    e.preventDefault(); e.stopPropagation();
    if (e.key === 'Escape') finish();
    else if (e.key === 'ArrowLeft' || e.key === 'Backspace') go(-1);
    else if (e.key === 't' || e.key === 'T') toggleTips();
    else go(1);
  };
  el.addEventListener('pointerdown', () => go(1));
  addEventListener('keydown', key, true);
  document.body.append(el);
  show();
}

const SCREEN_GUIDE = [
  ['How to test', ['Dim the room and turn the brightness to 100%. Clean the screen first: smudges look like faults.',
    'Let the unit run for 10-15 minutes first, so the panel is warm. Some faults only show when warm.',
    'Look at each colour for a few seconds, close up and from an angle. Scan the corners and edges slowly.',
    'Write down what you see (the defect buttons below the test) before you move on.']],
  ['Burn-in vs image retention', ['Image retention is temporary: a faint ghost of a bright image that fades in seconds to minutes. It is usually harmless.',
    'Burn-in is permanent: the panel aged unevenly, so an old taskbar, logo or window outline stays visible. It does not fade and cannot be fixed.',
    'How to check: show 50% grey (and 20% grey) and look for outlines. Then run the Retention check: it shows white for 45 seconds and then grey. Ghosts that fade = retention. Outlines that stay = burn-in.',
    'Common spots: where the taskbar, menus, icons or keyboard overlay sit. Check the bottom, the corners and the middle.']],
  ['Dead, stuck and hot pixels', ['Dead pixel: a dot that stays black. Easiest to see on white.',
    'Stuck pixel: a dot that stays one colour (red, green, blue, or white). Easiest to see on black. A stuck pixel is sometimes fixable, a dead one is not.',
    'Sub-pixel fault: a dot that is wrong on only one colour. Use red, green, blue, cyan, magenta and yellow screens to tell which sub-pixel it is.',
    'Count them and note where they are. Pixels in the middle of the screen matter more than pixels at the edge.']],
  ['Backlight bleed and clouding', ['Bleed: light leaking at the edges or corners, seen on a black screen in a dark room. A little is normal. Bright patches that reach into the picture are a defect.',
    'Clouding (mura): soft cloudy patches on grey or black screens. Caused by uneven pressure or an ageing backlight.',
    'Dim areas: parts of the white screen that are darker than the rest. Often a failing backlight strip.']],
  ['Pressure marks and white spots', ['Bright blotches or small bright spots on dark screens, or marks that look like finger pressure on white. Caused by the screen being squeezed or hit.',
    'They do not move or fade. Tap gently on the area (when the unit is off) to see whether the glass is loose.']],
  ['Lines, flicker and colour faults', ['Vertical or horizontal lines that stay the same on every colour = a panel or cable fault.',
    'Flicker or shimmering on the fine line screens = a driver or backlight dimming problem. Test at a few brightness levels.',
    'Yellow, pink or green tint over the whole screen = an ageing panel or a loose cable. Compare white with a known good unit.',
    'Colour bars with swapped or missing colours point to a cable or board fault.']],
  ['Glass and touch layer', ['Bubbles, rainbow patches or a milky area = delamination (layers separating).',
    'Cracks inside the glass, even hairline ones, and deep scratches count as defects. Check with the screen on and off.',
    'On touch units, also use the Touch test to look for dead zones.']],
];

function screenGuide() {
  const body = h('div', {}, h('p', { class: 'muted' }, 'A short field guide to display faults. The Screen test shows what to look for on every colour.'),
    ...SCREEN_GUIDE.map(([title, items]) => h('div', { class: 'section' }, h('h4', {}, title), h('ul', { class: 'guide' }, ...items.map((t) => h('li', {}, t))))));
  openModal({ title: 'Screen guide: what to look for', body });
}
