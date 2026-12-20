// BootPulse dashboard: state, tiles, modal helper. Interactive tests are in tests.js.
'use strict';

const S = {
  summary: null, profile: null, storage: null,
  results: {},                       // tileKey -> {status, summary, label}
  components: [],                    // scanned parts: {part, sn, pn, raw, when}
  jobs: {},                          // 'memory' | 'cpu' | 'selftest:sda' | 'scan:sda' -> latest job state
  grade: { defects: [], screen: '', case: '', overall: '', tech: '', notes: '' },
};
const TESTS = {};                    // tileKey -> open() function (filled by tests.js)

const TILE_LABELS = {
  system: 'System', battery: 'Battery', storage: 'Storage', memory: 'Memory (RAM)', cpu: 'CPU & cooling', keyboard: 'Keyboard', kbdlight: 'Keyboard light',
  trackpad: 'Trackpad', touch: 'Touch / pen', screen: 'Screen', camera: 'Camera', audio: 'Audio',
  ports: 'Ports', radios: 'Radios',
};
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
  if (!tiles.includes(key) && key !== 'system') return false;
  const ex = TILE_EXPECT[key] ? expect(TILE_EXPECT[key]) : 'auto';
  return ex !== 'no';
}

// Status + summary lines a tile shows before (or without) a manual verdict.
function autoState(key) {
  const sm = S.summary;
  if (!sm) return { status: 'untested', lines: 'Loading…' };
  if (TILE_DEVICE[key]) {
    const found = devices(TILE_DEVICE[key]);
    const pens = devices('pen');
    const ex = expect(TILE_EXPECT[key]);
    const extra = key === 'touch' && pens.length ? `\nPen: ${pens.map((d) => d.name).join(', ')}` : '';
    if (found.length) return { status: 'untested', lines: found.map((d) => d.name).join('\n') + extra + '\nTap to test' };
    if (ex === 'yes') return { status: 'fail', lines: 'Expected, but NOT detected' + extra };
    if (ex === 'detachable') return { status: 'warn', lines: 'Not detected: dock the keyboard, then tap Rescan' };
    return { status: 'na', lines: 'Not detected (not fitted?)' + extra };
  }
  switch (key) {
    case 'system': {
      const d = sm.system.dmi;
      return { status: 'pass', lines: `${d.sys_vendor} ${d.product_name}\nSN ${d.product_serial || 'n/a'} · BIOS ${d.bios_version}\n${sm.system.cpu.model}\n${sm.system.memory.total_gb} GB RAM` };
    }
    case 'battery': {
      const b = sm.battery; const packs = b.packs || [];
      const min = Number(expect('batteries_min')) || 0;
      if (!packs.length) return { status: min ? 'fail' : 'warn', lines: 'No battery detected' + (b.ac_online ? '\nOn AC power' : '') };
      const order = { bad: 3, warn: 2, unknown: 1, good: 0 };
      const worst = packs.reduce((a, p) => (order[p.verdict] > order[a] ? p.verdict : a), 'good');
      let status = { good: 'pass', warn: 'warn', bad: 'fail', unknown: 'warn' }[worst];
      if (packs.length < min) status = 'fail';
      const lines = packs.map((p) => `${p.name}: health ${p.health_pct ?? '?'}% · ${p.cycles ?? '?'} cycles · ${p.charge_pct ?? '?'}% ${p.status}`);
      lines.push(b.ac_online === null ? '' : b.ac_online ? 'AC connected' : 'On battery');
      return { status, lines: lines.join('\n') };
    }
    case 'storage': {
      if (!S.storage) return { status: 'untested', lines: 'Reading SMART…' };
      const ds = S.storage.drives;
      if (!ds.length) return { status: 'warn', lines: 'No internal drive detected' };
      const order = { bad: 3, warn: 2, unknown: 1, good: 0 };
      const worst = ds.reduce((a, d) => (order[d.verdict] > order[a] ? d.verdict : a), 'good');
      const busy = Object.entries(S.jobs).filter(([k, j]) => k.includes(':') && j.status === 'running')
        .map(([k, j]) => `\nRunning ${k.split(':')[0]} on ${j.target}: ${j.progress}%`).join('');
      return { status: { good: 'pass', warn: 'warn', bad: 'fail', unknown: 'warn' }[worst],
        lines: ds.map((d) => `${d.model || d.device} ${d.size}\n${d.verdict.toUpperCase()} · ${d.power_on_hours ?? '?'} h`).join('\n') + busy };
    }
    case 'memory': return jobState('memory', 'Tap to test the RAM');
    case 'cpu': return jobState('cpu', 'Stress test: heat, fan, throttling');
    case 'kbdlight': {
      const k = sm.leds.keyboard;
      return { status: 'untested', lines: k.length ? `Control: ${k.map((x) => x.name).join(', ')}` : 'No software control: test with the Fn key' };
    }
    case 'screen':
      return { status: 'untested', lines: (sm.system.displays || []).map((d) => `${d.connector} ${d.resolution}`).join('\n') + '\nColors, burn-in, brightness' };
    case 'camera': return { status: 'untested', lines: 'Live preview of each camera' };
    case 'audio': return { status: 'untested', lines: 'Left / right speakers, microphone' };
    case 'ports': return { status: 'untested', lines: 'Plug a USB stick into every port' };
    case 'radios': return { status: 'untested', lines: `Wi-Fi: ${sm.wifi.length ? sm.wifi.join(', ') : 'none'}\nBluetooth, LTE, GPS` };
  }
  return { status: 'untested', lines: '' };
}

function renderTiles() {
  const root = $('#tiles');
  root.replaceChildren();
  for (const key of Object.keys(TILE_LABELS)) {
    if (!tileVisible(key)) continue;
    const auto = autoState(key);
    const manual = S.results[key];
    const status = manual ? manual.status : auto.status;
    const lines = manual?.summary ? `${manual.summary}\n${auto.lines}` : auto.lines;
    const badge = { pass: 'Pass', fail: 'Fail', warn: 'Check', na: 'N/A', untested: 'Not tested' }[status];
    root.append(h('div', { class: `tile st-${status}`, onclick: () => (TESTS[key] ? TESTS[key]() : null) },
      h('h3', {}, TILE_LABELS[key], h('span', { class: 'badge' }, badge)),
      h('div', { class: 'lines' }, lines)));
  }
}

// Auto tiles also feed the report, unless the tech overrode them.
function autoResults() {
  const out = {};
  for (const key of Object.keys(TILE_LABELS)) {
    if (!tileVisible(key)) continue;
    const a = autoState(key);
    out[key] = S.results[key] || { status: a.status, summary: a.lines.replace(/\nTap to test$/, '').replace(/\n/g, ' · '), label: TILE_LABELS[key] };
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
  const d = S.summary.system.dmi;
  $('#unit-model').textContent = `${d.sys_vendor} ${d.product_name}`.trim() || 'Unknown unit';
  $('#unit-sub').textContent = `SN ${d.product_serial || 'n/a'} · ${S.profile.name} · ${d.chassis_name}`;
  const notes = $('#notes');
  notes.hidden = !S.profile.notes;
  notes.textContent = S.profile.notes || '';
  renderTiles();
}

async function init() {
  try { await loadSummary(); } catch (e) { $('#unit-model').textContent = 'Backend not reachable: ' + e.message; return; }
  api('/api/storage').then((s) => { S.storage = s; renderTiles(); }).catch(() => { S.storage = { drives: [] }; renderTiles(); });
  setInterval(async () => {                         // battery charge/AC state changes
    try { S.summary.battery = await api('/api/battery'); if (!modalStack.length) renderTiles(); } catch (_) {}
  }, 10000);
}

$('#btn-rescan').onclick = async () => {
  S.summary.inputs = await api('/api/inputs');
  S.summary.battery = await api('/api/battery');
  renderTiles();
};
$('#btn-grade').onclick = () => TESTS.grade();
$('#btn-off').onclick = () => { if (confirm('Shut down this unit?')) api('/api/power/poweroff', { method: 'POST' }); };
$('#btn-reboot').onclick = () => { if (confirm('Reboot this unit?')) api('/api/power/reboot', { method: 'POST' }); };
document.addEventListener('contextmenu', (e) => e.preventDefault());
init();
