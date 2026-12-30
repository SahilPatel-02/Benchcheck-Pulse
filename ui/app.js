// Pulse dashboard: state, tiles, modal helper. Interactive tests are in tests.js.
'use strict';

const S = {
  summary: null, profile: null, storage: null, locks: null, facts: null, ports: null,
  results: {},                       // tileKey -> {status, summary, label}
  parts: [],                         // parts with QR labels: {part, pn, sn, auto}
  jobs: {},                          // 'memory' | 'cpu' | 'selftest:sda' | 'scan:sda' -> latest job state
  grade: { defects: [], screen: '', case: '', overall: '', tech: '', notes: '' },
};
const TESTS = {};                    // tileKey -> open() function (filled by tests.js)

const TILE_LABELS = {
  battery: 'Battery', storage: 'Storage', memory: 'Memory', cpu: 'Processor & cooling',
  keyboard: 'Keyboard', kbdlight: 'Keyboard light', trackpad: 'Mouse & touchpad', touch: 'Touch & pen',
  screen: 'Screen', camera: 'Camera', audio: 'Sound', ports: 'Ports', radios: 'Wireless',
  locks: 'Locks & MDM', system: 'System details', parts: 'Parts & QR labels',
};
// The tests for every unit come first, in the order a technician works. The rest is for when it is needed.
const GROUPS = [
  ['Main tests', 'main', ['locks', 'screen', 'touch', 'keyboard', 'trackpad', 'kbdlight', 'battery', 'storage', 'ports', 'radios', 'camera', 'audio']],
  ['When needed', 'extra', ['memory', 'cpu', 'system', 'parts']],
];
const OPTIONAL_TILES = new Set(['memory', 'cpu']);   // long tests: not part of the progress or the Next button
const INFO_TILES = new Set(['system', 'parts']);     // records, not pass/fail tests
const ICONS = {                                      // simple 24x24 line icons
  battery: '<rect x="2" y="7" width="17" height="10" rx="2"/><path d="M22 11v2M6 10v4M10 10v4"/>',
  storage: '<rect x="3" y="4" width="18" height="16" rx="3"/><path d="M3 14h18M7 17h.01"/>',
  memory: '<rect x="2" y="7" width="20" height="9" rx="1.5"/><path d="M6 16v3M10 16v3M14 16v3M18 16v3M6 10v3M11 10v3M16 10v3"/>',
  cpu: '<rect x="6" y="6" width="12" height="12" rx="2"/><rect x="9.5" y="9.5" width="5" height="5"/><path d="M9 2v4M15 2v4M9 18v4M15 18v4M2 9h4M2 15h4M18 9h4M18 15h4"/>',
  keyboard: '<rect x="2" y="6" width="20" height="12" rx="2"/><path d="M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10"/>',
  kbdlight: '<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-4 10.5c.7.7 1 1.4 1 2.5h6c0-1.1.3-1.8 1-2.5A6 6 0 0 0 12 3z"/>',
  trackpad: '<rect x="3" y="5" width="18" height="14" rx="3"/><path d="M3 15h18M12 15v4"/>',
  touch: '<path d="M9 11V5a2 2 0 0 1 4 0v5l4 1a2 2 0 0 1 1.5 2.3L17.5 19a2 2 0 0 1-2 1.5H11a2 2 0 0 1-1.6-.8L5 13.5a1.8 1.8 0 0 1 2.7-2.3z"/>',
  screen: '<rect x="2" y="4" width="20" height="13" rx="2"/><path d="M8 21h8M12 17v4"/>',
  camera: '<path d="M4 8h3l2-3h6l2 3h3a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1z"/><circle cx="12" cy="13" r="3.5"/>',
  audio: '<path d="M4 9v6h4l5 4V5L8 9H4zM16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12"/>',
  ports: '<path d="M12 3v12M8 7l4-4 4 4M5 21h14M8 21v-3h8v3"/>',
  radios: '<path d="M5 12.5a10 10 0 0 1 14 0M8.5 16a5 5 0 0 1 7 0M12 19.5h.01M2 9a14.5 14.5 0 0 1 20 0"/>',
  locks: '<rect x="5" y="11" width="14" height="9" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3M12 15v2"/>',
  system: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M2 20h20M9 16v4M15 16v4"/>',
  parts: '<path d="M4 4h6v6H4zM14 4h6v6h-6zM4 14h6v6H4zM14 14h2v2h-2zM18 14h2v2h-2zM14 18h2v2h-2zM18 18h2v2h-2z"/>',
};
const icon = (key) => h('span', { class: 'ico', html: `<svg viewBox="0 0 24 24" aria-hidden="true">${ICONS[key] || ''}</svg>` });
const memoryLabel = (m) => `${m.installed_gb || m.total_gb} GB`;      // what is fitted, not what Linux can use
const driveType = (d) => (/nvme/.test(d.device) ? 'NVMe SSD' : /mmcblk/.test(d.device) ? 'Built-in flash (eMMC)' : d.transport === 'sata' || d.transport === 'ata' ? 'SATA drive' : 'Drive');
const driveName = (d, i) => `Drive ${i + 1} · ${driveType(d)}`;
const batteryName = (i, n) => (n > 1 ? `Battery ${i + 1}` : 'Battery');
const shortCpu = (m) => String(m || '').replace(/\((R|TM|tm|r)\)/g, '').replace(/\s*(CPU|Processor)\b/gi, '').replace(/\s*@.*$/, '').replace(/\s+/g, ' ').trim();
// which detected input kind makes a tile "present"
const TILE_DEVICE = { keyboard: 'keyboard', trackpad: 'touchpad', touch: 'touchscreen' };
const TILE_EXPECT = { keyboard: 'keyboard', trackpad: 'touchpad', touch: 'touchscreen' };

// ---------- tiny DOM helper ----------
function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (k === 'class') el.className = v;
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'html') el.innerHTML = v;
    else if (v !== false && v != null) el.setAttribute(k, v === true ? '' : v);
  }
  for (const c of kids.flat()) if (c != null && c !== false) el.append(c.nodeType ? c : document.createTextNode(String(c)));
  return el;
}
// A list that redraws itself must wait while a finger or button is down, or the click gets lost.
let pressing = false;
addEventListener('pointerdown', () => { pressing = true; }, true);
for (const e of ['pointerup', 'pointercancel']) addEventListener(e, () => setTimeout(() => { pressing = false; }, 50), true);
const $ = (s) => document.querySelector(s);
async function api(path, opts = {}) {
  const r = await fetch(path, { headers: { 'Content-Type': 'application/json' }, ...opts,
    body: opts.body && typeof opts.body !== 'string' ? JSON.stringify(opts.body) : opts.body });
  if (!r.ok) throw new Error(`${path}: ${r.status}`);
  return r.json();
}
function kv(rows) {
  return h('table', { class: 'kv' }, rows.filter(Boolean).map(([k, v]) => h('tr', {}, h('th', {}, k), h('td', {}, v ?? '—'))));
}

// ---------- modal ----------
let modalStack = [];
function openModal({ title, body, full = false, footer = [], onClose }) {
  const back = h('div', { class: 'modal-back' });
  const m = h('div', { class: 'modal' + (full ? ' full' : '') },
    h('div', { class: 'mh' }, h('h2', {}, title), h('button', { onclick: () => close() }, 'Close')),
    h('div', { class: 'mb' }, body),
    footer.length ? h('div', { class: 'mf' }, footer) : null);
  back.append(m);
  $('#modal-root').append(back);
  const entry = { back, onClose };
  modalStack.push(entry);
  function close() {
    if (!back.isConnected) return;
    back.remove();
    modalStack = modalStack.filter((e) => e !== entry);
    if (onClose) onClose();
    renderTiles();
  }
  return { close, el: m, body: m.querySelector('.mb') };
}
// Standard Pass / Fail / N-A footer that records a result and closes.
function verdictButtons(key, getSummary, closeRef, extra = []) {
  const set = (status) => { setResult(key, status, getSummary ? getSummary() : ''); closeRef.close(); };
  return [...extra, h('div', { class: 'grow' }),
    h('button', { onclick: () => set('na') }, 'Not fitted'),
    h('button', { class: 'fail', onclick: () => set('fail') }, 'Fail'),
    h('button', { class: 'pass', onclick: () => set('pass') }, 'Pass')];
}

function setResult(key, status, summary) {
  S.results[key] = { status, summary: summary || '', label: TILE_LABELS[key] || key };
  renderTiles();
}

// ---------- expectations from the profile ----------
function expect(name) { return (S.profile?.expect || {})[name] ?? 'auto'; }
function devices(kind) { return (S.summary?.inputs || []).filter((d) => d.kind === kind); }

function tileVisible(key) {
  const tiles = S.profile?.tiles || Object.keys(TILE_LABELS);
  if (!tiles.includes(key) && key !== 'system' && key !== 'parts') return false;
  const ex = TILE_EXPECT[key] ? expect(TILE_EXPECT[key]) : 'auto';
  return ex !== 'no';
}

const plural = (n, one, many = one + 's') => `${n} ${n === 1 ? one : many}`;
const joinFacts = (...a) => a.filter(Boolean).join(' · ');

// What a tile says: `fact` is the main thing to know about the part, `sub` one quieter line under it.
const TILE_FACTS = {
  screen: (sm) => {
    const all = sm.system.displays || [], d = all[0];
    if (!d) return [];
    return [joinFacts(d.inches && `${d.inches.toFixed(1)} inch`, d.resolution.replace('x', ' × ')),
      joinFacts(d.hz && `${d.hz} Hz`, (d.maker || d.type) && `${[d.maker, d.type].filter(Boolean).join(' ')} panel`, all.length > 1 && plural(all.length - 1, 'extra screen'))];
  },
  touch: () => {
    const t = devices('touchscreen')[0], pen = devices('pen').length > 0;
    if (!t && !pen) return [];
    return [t ? 'Touch screen' : 'Pen', joinFacts(t?.fingers > 1 && `Up to ${t.fingers} fingers`, t && pen && 'pen supported')];
  },
  keyboard: () => {
    // 0x11 is the keyboard's own connection inside a laptop. One USB keyboard often reports several times.
    const all = devices('keyboard'), own = all.filter((d) => d.bus === 0x11 || d.bus === 0x18);
    const usb = new Set(all.filter((d) => d.bus === 3).map((d) => d.phys.split('/')[0]));
    return !all.length ? [] : own.length ? ['Built-in keyboard', usb.size ? `${plural(usb.size, 'USB keyboard')} or receiver too` : 'Tests all 104 keys']
      : ['Keyboard found', 'Tests all 104 keys'];
  },
  trackpad: () => {
    const pads = devices('touchpad').length, mice = new Set(devices('mouse').filter((d) => d.bus === 3 || d.bus === 5).map((d) => d.phys.split('/')[0])).size;
    return !pads && !mice ? [] : [pads ? 'Touchpad' : 'Mouse', pads && mice ? 'External mouse too' : 'Move, click, drag, scroll'];
  },
  kbdlight: (sm) => (sm.leds.keyboard.length ? [plural(sm.leds.keyboard[0].max, 'brightness level'), 'Controlled from Pulse'] : ['Test by hand', 'Use the Fn key']),
  camera: () => {
    const c = S.facts?.cameras;
    if (!c) return [];
    const names = [...new Set(c.usb.map((n) => n.split(':')[0].trim()))];
    return names.length ? [plural(names.length, 'camera'), names[0] + (c.windows_only ? ' · rear: see test' : '')] : [c.windows_only ? 'Rear camera only' : 'No camera found', ''];
  },
  audio: () => (S.facts && !S.facts.sound ? ['No sound chip found', 'Tap to check'] : ['Speakers and microphone', S.facts?.sound || '']),
  ports: () => {
    const all = S.ports?.ports;
    if (!all) return [];
    const n = (k) => all.filter((x) => x.kind === k).length, others = all.filter((x) => !['usb', 'usbc'].includes(x.kind) && !/dock/.test(x.name));
    return [joinFacts(n('usb') && `${n('usb')} USB`, n('usbc') && `${n('usbc')} USB-C`) || plural(all.length, 'port'),
      [...new Set(others.map((x) => ({ jack: 'Headphones', sd: 'Card reader', smartcard: 'Smart card', serial: 'Serial', ethernet: 'Ethernet' }[x.kind] || x.name)))].join(' · ')];
  },
  radios: () => {
    const f = S.facts;
    if (!f) return [];
    return [joinFacts(f.wifi.gen, f.bluetooth && 'Bluetooth', f.modem && 'Mobile data', f.gps && 'GPS') || 'Nothing found', f.wifi.card || ''];
  },
  memory: (sm) => {
    const m = sm.system.memory, mods = m.modules || [];
    const same = mods.length && mods.every((x) => x.size === mods[0].size);
    return [memoryLabel(m), mods.length ? joinFacts(same ? `${mods.length} × ${mods[0].size}` : mods.map((x) => x.size).join(' + '), [mods[0].type, (mods[0].speed || '').replace(/ MT\/s| MHz/, '')].filter(Boolean).join('-')) : ''];
  },
  cpu: (sm) => [shortCpu(sm.system.cpu.model), joinFacts(sm.system.cpu.cores && plural(sm.system.cpu.cores, 'core'), plural(sm.system.cpu.threads, 'thread'))],
};

// Status + the two lines a tile shows before (or without) a manual verdict.
function autoState(key) {
  const a = rawState(key), [fact, sub] = (S.summary && TILE_FACTS[key]?.(S.summary)) || [];
  const busy = S.jobs[key]?.status === 'running';
  if (fact && !busy && a.status !== 'fail' && a.status !== 'warn') Object.assign(a, { fact, sub: sub || '' });
  a.fact ??= a.lines.split('\n')[0];
  a.sub ??= a.lines.split('\n').slice(1).join('\n');
  return { ...a, lines: [a.fact, a.sub].filter(Boolean).join('\n') };
}
function rawState(key) {
  const sm = S.summary;
  if (!sm) return { status: 'untested', lines: 'Loading…' };
  if (TILE_DEVICE[key]) {
    const found = devices(TILE_DEVICE[key]);
    const pens = devices('pen');
    const ex = expect(TILE_EXPECT[key]);
    const extra = key === 'touch' && pens.length ? ' + pen' : '';
    if (found.length) return { status: 'untested', lines: (found.length > 1 ? `${found.length} detected` : 'Detected') + extra };
    if (ex === 'yes') return { status: 'fail', lines: 'Expected, but not detected' + extra };
    if (ex === 'detachable') return { status: 'warn', lines: 'Not detected. Dock the keyboard, then Rescan' };
    return { status: 'na', lines: 'Not detected' + extra };
  }
  switch (key) {
    case 'system': {
      const d = sm.system.dmi;
      return { status: 'untested', lines: [d.bios_version && `BIOS ${d.bios_version}`, d.chassis_name].filter(Boolean).join(' · ') || 'Model, BIOS, board' };
    }
    case 'parts': return { status: 'untested', lines: S.parts.some((p) => p.pn || p.sn) ? `${S.parts.filter((p) => p.pn || p.sn).length} parts recorded` : 'Part and serial numbers, QR labels' };
    case 'battery': {
      const b = sm.battery; const packs = b.packs || [];
      const min = Number(expect('batteries_min')) || 0;
      if (!packs.length) return { status: min ? 'fail' : 'warn', lines: 'No battery found' + (b.ac_online ? ' · on mains power' : '') };
      const order = { bad: 3, warn: 2, unknown: 1, good: 0 };
      const worst = packs.reduce((a, p) => (order[p.verdict] > order[a] ? p.verdict : a), 'good');
      let status = { good: 'pass', warn: 'warn', bad: 'fail', unknown: 'warn' }[worst];
      if (packs.length < min) status = 'fail';
      const flow = packs.some((p) => p.status === 'Charging') ? `Charging${packs[0].watts ? ` at ${Math.round(packs.reduce((n, p) => n + (p.watts || 0), 0))} W` : ''}`
        : b.ac_online ? 'Plugged in' : 'On battery';
      return { status, lines: '', fact: packs.map((p) => (p.health_pct != null ? `${Math.round(p.health_pct)}%` : '?')).join(' + ') + ' health',
        sub: joinFacts(packs.map((p) => (p.cycles != null ? p.cycles : '?')).join(' + ') + ' cycles', packs.map((p) => `${p.charge_pct ?? '?'}%`).join(' + ') + ' full', flow) };
    }
    case 'storage': {
      if (!S.storage) return { status: 'untested', lines: 'Reading drives…' };
      const ds = S.storage.drives;
      if (!ds.length) return { status: 'warn', lines: S.storage.hidden ? 'Hidden by a BIOS setting. Tap to fix' : 'No drive found. Tap to see why' };
      const order = { bad: 3, warn: 2, unknown: 1, good: 0 };
      const worst = ds.reduce((a, d) => (order[d.verdict] > order[a] ? d.verdict : a), 'good');
      const busy = Object.entries(S.jobs).filter(([k, j]) => k.includes(':') && j.status === 'running')
        .map(([k, j]) => `\n${k.split(':')[0] === 'scan' ? 'Scanning' : 'Testing'} drive: ${j.progress}%`).join('');
      const types = [...new Set(ds.map(driveType))], trouble = ds.find((d) => d.verdict !== 'good');
      return { status: { good: 'pass', warn: 'warn', bad: 'fail', unknown: 'warn' }[worst], lines: '',
        fact: joinFacts(ds.map((d) => d.size || d.model).join(' + '), types.length === 1 ? types[0] : ''),
        sub: (trouble ? trouble.reasons?.[0] || trouble.error || 'Health not reported' : joinFacts(ds.length > 1 ? 'All drives healthy' : 'Healthy',
          ds.length === 1 && ds[0].nvme_used_pct != null && `${ds[0].nvme_used_pct}% worn`, ds.length === 1 && ds[0].power_on_hours != null && `${ds[0].power_on_hours.toLocaleString('en')} h used`)) + busy };
    }
    case 'memory': return jobState('memory', `${memoryLabel(sm.system.memory)} installed`);
    case 'cpu': return jobState('cpu', `${shortCpu(sm.system.cpu.model)}`);
    case 'locks': {
      const l = S.locks;
      if (!l) return { status: 'untested', lines: 'Looking for company locks…' };
      const tags = l.tags || [], pick = (st) => tags.filter((t) => t.state === st).map((t) => t.label);
      const first = { none: ['No signs of a lock found'], unknown: ['Could not check for MDM'], account: ['Not locked'] }[l.verdict] || [];
      const lines = [...first, ...pick('bad'), ...pick('info'), ...pick('warn')].slice(0, 2).join('\n');
      return { status: { locked: 'fail', none: 'untested', account: 'untested' }[l.verdict] || 'warn', lines: (lines || 'Tap to see the result').replace('School or work account: ', 'Account: ') };
    }
    case 'kbdlight': return { status: 'untested', lines: sm.leds.keyboard.length ? 'Backlight levels' : 'Test with the Fn key' };
    case 'screen': return { status: 'untested', lines: (sm.system.displays || []).map((d) => d.resolution).filter(Boolean).join(' · ') || 'Colours, burn-in, defects' };
    case 'camera': return { status: 'untested', lines: 'Live preview' };
    case 'audio': return { status: 'untested', lines: 'Speakers and microphone' };
    case 'ports': return { status: 'untested', lines: 'USB, network, video out' };
    case 'radios': return { status: 'untested', lines: 'Wi-Fi, Bluetooth, mobile data' };
  }
  return { status: 'untested', lines: '' };
}

function renderTiles() {
  const root = $('#tiles');
  root.replaceChildren();
  for (const [title, name, keys] of GROUPS) {
    const shown = keys.filter(tileVisible);
    if (!shown.length) continue;
    root.append(h('section', { class: `group ${name}` }, h('h2', {}, title), h('div', { class: 'tiles' }, shown.map((key) => {
      const auto = autoState(key);
      const manual = S.results[key];
      const status = manual ? manual.status : auto.status;
      const sub = manual?.summary || auto.sub;
      const badge = { pass: 'Pass', fail: 'Fail', warn: 'Check', na: 'N/A', untested: '' }[status];
      return h('div', { class: `tile st-${status}`, role: 'button', tabindex: 0, onclick: () => (TESTS[key] ? TESTS[key]() : null) },
        icon(key), h('div', { class: 'txt' }, h('h3', {}, TILE_LABELS[key], h('span', { class: 'badge' }, badge)), h('div', { class: 'fact' }, auto.fact), h('div', { class: 'lines' }, sub)));
    }))));
  }
  renderHero();
}

// The overview at the top: what the unit is, its main specs, and how far the testing has got.
function renderHero() {
  const sm = S.summary, hero = $('#hero');
  if (!sm) { hero.replaceChildren(h('div', { class: 'unit' }, h('h1', {}, 'Detecting unit…'))); return; }
  const d = sm.system.dmi;
  const drives = S.storage?.drives || [];
  const packs = sm.battery?.packs || [];
  const health = packs.length ? packs.map((p) => (p.health_pct != null ? Math.round(p.health_pct) + '%' : '?')).join(' + ') + ' health' : 'None found';
  const specs = [
    ['Processor', shortCpu(sm.system.cpu.model)],
    ['Memory', memoryLabel(sm.system.memory)],
    ['Storage', S.storage ? (drives.length ? drives.map((x) => x.size).filter(Boolean).join(' + ') || `${drives.length} drive(s)` : 'None found') : 'Reading…'],
    ['Display', (sm.system.displays || [])[0]?.resolution || '—'],
    ['Battery', health],
  ];
  const keys = GROUPS.flatMap(([, , k]) => k).filter((k) => tileVisible(k) && !INFO_TILES.has(k) && !OPTIONAL_TILES.has(k));
  const done = keys.filter((k) => S.results[k]), failed = Object.keys(S.results).filter((k) => S.results[k].status === 'fail');
  const next = keys.find((k) => !S.results[k] && autoState(k).status !== 'na');     // the guided order
  const passed = done.filter((k) => S.results[k].status !== 'fail');
  // Lenovo keeps the name people know ("Legion 5 16IRX9") in the version field and a code in the name field
  const lenovo = /lenovo/i.test(d.sys_vendor || '') && /[a-z]{3}/i.test(d.product_version || '');
  const maker = (d.sys_vendor || '').replace(/\s+(Corporation|Corp\.?|Inc\.?|Co\.,? ?Ltd\.?|Ltd\.?)$/i, '');
  const model = lenovo ? `Lenovo ${d.product_version.replace(/^lenovo\s+/i, '')}` : `${maker} ${d.product_name || ''}`.trim();
  hero.replaceChildren(
    h('div', { class: 'unit' }, h('h1', {}, model || 'Unknown unit'), d.product_serial ? h('span', { class: 'sn' }, `S/N ${d.product_serial}`) : null,
      { locked: h('span', { class: 'lockflag' }, 'Company lock found'), possible: h('span', { class: 'lockflag maybe' }, 'Possible lock'), managed: h('span', { class: 'lockflag maybe' }, 'School or company Windows') }[S.locks?.verdict] || null),
    h('div', { class: 'specs' }, specs.map(([k, v]) => h('div', { class: 'spec' }, h('div', { class: 'k' }, k), h('div', { class: 'v' }, v)))),
    h('div', { class: 'prog' }, h('div', { class: 'big' }, `${done.length}`, h('small', {}, ` of ${keys.length} checked`)),
      h('div', { class: 'meter2' }, h('i', { class: 'p', style: `width:${keys.length ? passed.length / keys.length * 100 : 0}%` }), h('i', { class: 'f', style: `width:${keys.length ? done.filter((k) => S.results[k].status === 'fail').length / keys.length * 100 : 0}%` })),
next ? h('button', { class: 'primary next', onclick: () => TESTS[next]() }, `Next: ${TILE_LABELS[next]}`)
        : h('button', { class: 'primary next', onclick: () => TESTS.grade() }, 'All checked: Grade & Save'),
      failed.length ? h('div', { class: 'sub bad' }, `Failed: ${failed.map((k) => TILE_LABELS[k]).join(', ')}`) : null));
}

// Auto tiles also feed the report, unless the tech overrode them.
function autoResults() {
  const out = {};
  for (const key of Object.keys(TILE_LABELS)) {
    if (!tileVisible(key) || key === 'parts') continue;
    const a = autoState(key);
    out[key] = S.results[key] || { status: a.status, summary: a.lines.replace(/\n/g, ' · '), label: TILE_LABELS[key] };
  }
  return out;
}

// ---------- long tests (RAM, CPU, drive self-test / scan) run on the backend as jobs ----------
const VERDICT_STATUS = { good: 'pass', warn: 'warn', bad: 'fail' };
const JOB_DONE = {};                 // kind -> function(job) that records the tile result (tests.js)

function jobState(key, idle) {
  const j = S.jobs[key];
  if (j && j.status === 'running') return { status: 'untested', lines: `Running… ${j.progress}%\n${j.message}` };
  return { status: 'untested', lines: idle };
}
async function startJob(key, kind, params = {}) {
  S.jobs[key] = await api(`/api/jobs/${kind}`, { method: 'POST', body: params });
  const timer = setInterval(async () => {
    let j;
    try { j = await api(`/api/jobs/${S.jobs[key].id}`); } catch (_) { return; }
    S.jobs[key] = j;
    if (j.status !== 'running') {
      clearInterval(timer);
      if (j.status === 'done' && JOB_DONE[kind]) JOB_DONE[kind](j, key);
    }
    if (!modalStack.length) renderTiles();
  }, 1000);
  return S.jobs[key];
}
function stopJob(key) {
  const j = S.jobs[key];
  if (j && j.status === 'running') api(`/api/jobs/${j.id}/cancel`, { method: 'POST' });
}
function progressBar(j) {
  return h('div', { class: 'bar' }, h('i', { style: `width:${j ? j.progress : 0}%` }));
}

// ---------- startup ----------
async function loadSummary() {
  S.summary = await api('/api/summary');
  S.profile = S.summary.profile;
  const notes = $('#notes');
  notes.hidden = !S.profile.notes;
  notes.textContent = S.profile.notes || '';
  renderTiles();
}

async function loadLocks(fresh = false) {
  try { S.locks = await api('/api/locks' + (fresh ? '?fresh=true' : '')); }
  catch (_) { S.locks = { verdict: 'unknown', findings: [], windows: [], notes: [], problems: ['The check did not finish.'] }; }
  if (!modalStack.length) renderTiles();
}

async function loadFacts() {
  await Promise.all([['facts', '/api/facts'], ['ports', '/api/ports']].map(async ([k, url]) => { try { S[k] = await api(url); } catch (_) {} }));
  if (!modalStack.length) renderTiles();
}

async function init() {
  try { await loadSummary(); } catch (e) { $('#hero').replaceChildren(h('div', { class: 'unit' }, h('h1', {}, 'The test program is not responding'), h('span', { class: 'sn' }, e.message))); return; }
  api('/api/storage').then((s) => { S.storage = s; renderTiles(); }).catch(() => { S.storage = { drives: [] }; renderTiles(); });
  loadLocks();
  loadFacts();
  setInterval(async () => {                         // battery charge/AC state changes
    try { S.summary.battery = await api('/api/battery'); if (!modalStack.length) renderTiles(); } catch (_) {}
  }, 10000);
}

$('#btn-rescan').onclick = async () => {
  S.summary.inputs = await api('/api/inputs');
  S.summary.battery = await api('/api/battery');
  S.summary.system.displays = await api('/api/displays');
  loadFacts();
  S.storage = null; renderTiles();                    // drives are read again too
  try { S.storage = await api('/api/storage'); } catch (_) { S.storage = { drives: [] }; }
  renderTiles();
};
$('#btn-grade').onclick = () => TESTS.grade();
$('#btn-off').onclick = () => { if (confirm('Shut down this unit?')) api('/api/power/poweroff', { method: 'POST' }); };
$('#btn-reboot').onclick = () => { if (confirm('Reboot this unit?')) api('/api/power/reboot', { method: 'POST' }); };
// The pointer shows only while a mouse or touchpad moves, so touch units have no arrow in the way.
let pointerTimer = 0;
document.documentElement.classList.add('nopointer');
addEventListener('pointermove', (e) => {
  if (e.pointerType !== 'mouse' || (!e.movementX && !e.movementY)) return;
  document.documentElement.classList.remove('nopointer');
  clearTimeout(pointerTimer);
  pointerTimer = setTimeout(() => document.documentElement.classList.add('nopointer'), 5000);
}, true);
addEventListener('pointerdown', (e) => { if (e.pointerType !== 'mouse') document.documentElement.classList.add('nopointer'); }, true);
document.addEventListener('contextmenu', (e) => e.preventDefault());
init();
