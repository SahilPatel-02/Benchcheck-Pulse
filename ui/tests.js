// Interactive tests. Each TESTS[key] opens a modal or full-screen test and ends
// with setResult(key, 'pass' | 'fail' | 'na', summary).
'use strict';

// ---------------- System / Battery / Storage (detail views) ----------------
TESTS.system = () => {
  const s = S.summary.system, d = s.dmi;
  const info = kv([
    ['Vendor / model', `${d.sys_vendor} ${d.product_name}`], ['Version', d.product_version], ['Serial', d.product_serial],
    ['SKU', d.product_sku], ['Family', d.product_family], ['Board', `${d.board_vendor} ${d.board_name} ${d.board_version}`],
    ['BIOS', `${d.bios_vendor} ${d.bios_version} (${d.bios_date})`], ['Chassis', d.chassis_name],
    ['CPU', `${s.cpu.model} · ${s.cpu.threads} threads`],
    ['Memory', h('div', {}, `${s.memory.installed_gb || s.memory.total_gb} GB installed (${s.memory.total_gb} GB usable)`, ...s.memory.modules.map((m) => h('div', { class: 'small muted' }, `${m.slot}: ${m.size} ${m.type} ${m.speed} ${m.manufacturer} ${m.part}`)))],
    ['Graphics', s.gpu.join(', ')], ['Displays', s.displays.map((x) => `${x.connector} ${x.resolution}`).join(', ')],
  ]);
  const ref = openModal({ title: 'System', body: h('div', {}, info) });
  return ref;
};

// ---------------- Parts and QR labels ----------------
// Every part of the unit gets a QR code holding "P/N:<part number>-S/N:<serial number>".
// Print the label sheet, stick the labels on the parts, and scan them later to fill the numbers in.
async function loadParts() {
  if (S.parts.length) return;
  try { S.parts = await api('/api/parts'); } catch (_) { S.parts = []; }
}
TESTS.parts = async () => {
  await loadParts();
  const list = h('div', { class: 'parts' });
  const msg = h('p', { class: 'muted small' });
  const draw = () => {
    list.replaceChildren(...S.parts.map((p, i) => {
      const img = h('img', { class: 'qr', alt: '' });
      const showQr = () => { const has = p.pn || p.sn; img.hidden = !has; if (has) img.src = `/api/qr.svg?pn=${encodeURIComponent(p.pn)}&sn=${encodeURIComponent(p.sn)}`; };
      const input = (key, label) => {
        const el = h('input', { type: 'text', value: p[key], placeholder: label, 'aria-label': `${p.part} ${label}` });
        let t = 0; el.addEventListener('input', () => { p[key] = el.value.trim(); clearTimeout(t); t = setTimeout(showQr, 250); });
        return el;
      };
      showQr();
      return h('div', { class: 'card part' }, img,
        h('div', { class: 'fields' }, h('div', { class: 'partname' }, p.part, p.auto ? h('span', { class: 'tag' }, 'read from the unit') : null),
          h('label', {}, h('span', {}, 'Part number'), input('pn', 'P/N')), h('label', {}, h('span', {}, 'Serial number'), input('sn', 'S/N')),
          h('div', { class: 'row-btns' }, h('button', { onclick: () => scanPartDialog(draw, p) }, 'Scan label'),
            (i >= 4 && !p.auto) ? h('button', { onclick: () => { S.parts.splice(i, 1); draw(); } }, 'Remove') : null)));
    }));
  };
  draw();
  const body = h('div', {}, h('p', { class: 'muted' }, 'Type or scan the part number and serial number of each part. A QR label appears for it. Scan the label later to fill the numbers in again. Format: P/N:partnumber-S/N:serialnumber'), list, msg);
  const ref = openModal({ title: 'Parts and QR labels', body });
  const name = h('input', { type: 'text', placeholder: 'Add another part (e.g. Docking station)' });
  name.addEventListener('keydown', (e) => { if (e.key === 'Enter') addBtn.click(); });
  const addBtn = h('button', { onclick: () => { if (!name.value.trim()) return; S.parts.push({ part: name.value.trim(), pn: '', sn: '', auto: false }); name.value = ''; draw(); } }, 'Add');
  const save = h('button', { class: 'primary', onclick: async () => {
    save.disabled = true; msg.className = 'muted small'; msg.textContent = 'Saving…';
    try {
      const r = await api('/api/labels', { method: 'POST', body: { parts: S.parts } });
      msg.className = 'good small'; msg.textContent = `Saved ${r.file} on ${r.where}. Open it on a normal computer and print it (Ctrl+P).` + (r.persistent ? '' : ' Warning: this is not on the pen drive and is lost at shutdown.');
    } catch (e) { msg.className = 'bad small'; msg.textContent = 'Could not save: ' + e.message; }
    save.disabled = false;
  } }, 'Save label sheet to the pen drive');
  ref.el.append(h('div', { class: 'mf' }, name, addBtn, h('div', { class: 'grow' }), h('button', { onclick: () => scanPartDialog(draw) }, 'Scan any label'), save));
};

TESTS.battery = () => {
  const body = h('div');
  const draw = () => {
    const b = S.summary.battery;
    body.replaceChildren(
      h('p', { class: 'muted' }, 'Health = full-charge capacity ÷ design capacity. 80% or more is good, 60–80% is worn, under 60% should be replaced. To check charging, unplug and replug AC and watch the status change.'),
      h('p', {}, 'AC adapter: ', h('b', { class: b.ac_online ? 'good' : 'warnc' }, b.ac_online === null ? 'unknown' : b.ac_online ? 'connected' : 'not connected')),
      ...(b.packs.length ? b.packs.map((p) => h('div', { class: 'section' }, h('h4', {}, p.name), kv([
        ['Health', h('b', { class: { good: 'good', warn: 'warnc', bad: 'bad' }[p.verdict] || '' }, `${p.health_pct ?? '?'}%`)],
        ['Capacity (full / design)', `${p.full ?? '?'} / ${p.design ?? '?'} ${p.unit}`],
        ['Charge', `${p.charge_pct ?? '?'}% (${p.now ?? '?'} ${p.unit})`], ['Status', p.status],
        ['Cycle count', p.cycles ?? 'not reported'], ['Voltage', p.voltage_v ? `${p.voltage_v} V` : '—'],
        ['Pack', `${p.manufacturer} ${p.model} ${p.technology}`], ['Serial', p.serial],
      ]))) : [h('p', { class: 'bad' }, 'No battery detected.')]));
  };
  draw();
  const t = setInterval(async () => { S.summary.battery = await api('/api/battery'); draw(); }, 3000);
  const ref = openModal({ title: 'Battery', body, onClose: () => clearInterval(t) });
  ref.el.append(h('div', { class: 'mf' }, verdictButtons('battery', () => S.summary.battery.packs.map((p) => `${p.name} ${p.health_pct ?? '?'}%`).join(', '), ref)));
};

// Live-updating modal: draw() is called now and every second until the modal closes.
function liveModal(title, draw, footer) {
  const body = h('div');
  const redraw = () => body.replaceChildren(...[].concat(draw()));
  redraw();
  const t = setInterval(redraw, 1000);
  return openModal({ title, body, footer, onClose: () => clearInterval(t) });
}
const vClass = (v) => ({ good: 'good', warn: 'warnc', bad: 'bad' }[v] || '');

// Progress, Stop button and messages for one job, or nothing if it never ran.
function jobView(key, resultRows) {
  const j = S.jobs[key];
  if (!j) return null;
  if (j.status === 'running') {
    return h('div', {}, progressBar(j), h('div', {}, j.message),
      h('div', { class: 'row-btns' }, h('button', { class: 'fail', onclick: () => stopJob(key) }, 'Stop')));
  }
  const r = j.result || {};
  if (j.status === 'error' || r.error) return h('p', { class: 'bad' }, `Could not run: ${r.error || j.message}`);
  if (j.status === 'cancelled') return h('p', { class: 'warnc' }, `Stopped after ${j.elapsed_s} s. ${j.message}`);
  return h('div', {}, h('p', {}, 'Result: ', h('b', { class: vClass(r.verdict) }, (r.verdict || '?').toUpperCase()),
    ` (${Math.round(j.elapsed_s / 60)} min)`), kv(resultRows(r)));
}

// ---------------- Storage ----------------
const DISK_KEYS = (dev) => ({ selftest: `selftest:${dev}`, scan: `scan:${dev}` });

function storageSummary() {
  // SMART counters plus any finished self-test / scan, worst one wins.
  const order = { bad: 3, warn: 2, unknown: 1, good: 0 };
  let worst = 'good';
  const parts = [];
  for (const d of S.storage?.drives || []) {
    const vs = [d.verdict];
    const k = DISK_KEYS(d.device);
    const st = S.jobs[k.selftest]?.result, sc = S.jobs[k.scan]?.result;
    let line = `${d.device} SMART ${d.verdict}`;
    if (st && !st.error && st.verdict !== 'unknown') { vs.push(st.verdict); line += `, self-test ${st.verdict}`; }
    if (sc && sc.complete) { vs.push(sc.verdict); line += `, ${sc.mode} scan ${sc.bad_count} bad / ${sc.slow_count} slow`; }
    for (const v of vs) if (order[v] > order[worst]) worst = v;
    parts.push(line);
  }
  return { status: VERDICT_STATUS[worst] || 'warn', summary: parts.join('; ') };
}
JOB_DONE.selftest = JOB_DONE.scan = () => { const s = storageSummary(); setResult('storage', s.status, s.summary); };

TESTS.storage = () => {
  const ds = S.storage?.drives || [];
  if (!ds.length) {
    const st = S.storage || {};
    return openModal({ title: 'Storage', body: h('div', {},
      h('div', { class: 'card warnbox' }, h('b', {}, 'No internal drive was found.'), h('p', {}, st.hint || 'Many refurbished units arrive without a drive.')),
      st.controllers?.length ? h('div', { class: 'section' }, h('h4', {}, 'Storage controllers the unit reports'), h('pre', { class: 'out' }, st.controllers.join('\n'))) : null,
      h('p', { class: 'muted small' }, 'If the BIOS showed a hard drive or SMART warning at start-up, the drive is probably failing. Fit a known-good drive to be sure it is not the connector.')) });
  }
  liveModal('Storage', () => [
    h('p', { class: 'muted' }, 'All drive tests only READ the drive. Nothing on it is changed. ' +
      'Self-test: the drive checks itself (about 2 minutes). Quick scan: BootPulse reads 512 spots across the whole drive (1-3 minutes). ' +
      'Full scan: reads every sector (SSD about 5-20 minutes, hard disk 1-3 hours).'),
    ...ds.map((d) => {
      const k = DISK_KEYS(d.device);
      const busy = [k.selftest, k.scan].some((x) => S.jobs[x]?.status === 'running');
      return h('div', { class: 'section' }, h('h4', {}, `/dev/${d.device}`), kv([
        ['Verdict', h('b', { class: vClass(d.verdict) }, ({ good: 'HEALTHY', warn: 'CHECK', bad: 'FAILING', unknown: 'UNKNOWN' })[d.verdict])],
        d.reasons?.length && ['Why', h('ul', { class: 'guide' }, d.reasons.map((r) => h('li', {}, r)))],
        d.kernel_errors?.length && ['Kernel log', h('pre', { class: 'out' }, d.kernel_errors.join('\n'))],
        ['Model', d.model], ['Serial', d.serial], ['Size', d.size], ['Interface', d.transport], ['Firmware', d.firmware],
        ['SMART overall', d.smart_passed === true ? 'PASSED' : d.smart_passed === false ? 'FAILED' : 'n/a'],
        ['Power-on hours', d.power_on_hours], ['Power cycles', d.power_cycles], ['Temperature', d.temperature_c != null ? `${d.temperature_c} °C` : null],
        d.reallocated != null && ['Reallocated sectors', d.reallocated], d.pending != null && ['Pending sectors', d.pending],
        d.uncorrectable != null && ['Uncorrectable', d.uncorrectable], d.nvme_used_pct != null && ['NVMe wear used', `${d.nvme_used_pct}%`],
        d.nvme_media_errors != null && ['NVMe media errors', d.nvme_media_errors], d.error && ['Error', d.error],
      ]),
      h('div', { class: 'row-btns' },
        h('button', { disabled: busy, onclick: () => startJob(k.selftest, 'selftest', { target: d.device, kind: 'short' }) }, 'Self-test'),
        h('button', { disabled: busy, onclick: () => startJob(k.scan, 'scan', { target: d.device, mode: 'quick' }) }, 'Quick scan'),
        h('button', { disabled: busy, onclick: () => startJob(k.scan, 'scan', { target: d.device, mode: 'full' }) }, 'Full scan')),
      S.jobs[k.selftest] ? h('div', {}, h('b', {}, 'Self-test'), jobView(k.selftest, (r) => [['Drive says', r.text]])) : null,
      S.jobs[k.scan] ? h('div', {}, h('b', {}, 'Surface scan'), jobView(k.scan, (r) => [
        ['Read', `${r.read_gb} of ${r.size_gb} GB (${r.mode})`], ['Speed', `${r.speed_mb_s} MB/s`],
        ['Bad sectors', h('span', { class: r.bad_count ? 'bad' : 'good' }, r.bad_count)],
        ['Slow spots (over 1 s)', r.slow_count ? `${r.slow_count}: at ${r.slow_spots.slice(0, 8).map((x) => x.gb + ' GB').join(', ')}` : '0'],
        r.bad_count ? ['Bad sector LBAs', r.bad_sectors.slice(0, 10).join(', ')] : null,
      ])) : null);
    }),
  ]);
};

// ---------------- Memory (RAM) ----------------
JOB_DONE.memory = (j) => {
  const r = j.result || {};
  if (r.error || r.verdict === 'unknown') return;
  setResult('memory', VERDICT_STATUS[r.verdict], `${r.tested_mb} MB tested, ${r.failure_count} errors`);
};

TESTS.memory = () => {
  const busy = () => S.jobs.memory?.status === 'running';
  liveModal('Memory (RAM)', () => [
    h('p', { class: 'muted' }, 'Writes patterns into free RAM and reads them back. Any difference means a faulty memory stick or slot. ' +
      'Linux needs some RAM itself, so about 90% of the free RAM is tested, using every CPU core. ' +
      'Quick: 1 GB, 1-5 minutes. Full: all free RAM, about 1-5 minutes per GB.'),
    h('p', {}, `Installed: ${S.summary.system.memory.installed_gb || S.summary.system.memory.total_gb} GB`),
    h('div', { class: 'row-btns' },
      h('button', { disabled: busy(), onclick: () => startJob('memory', 'memory', { mode: 'quick' }) }, 'Quick test'),
      h('button', { disabled: busy(), onclick: () => startJob('memory', 'memory', { mode: 'full' }) }, 'Full test')),
    jobView('memory', (r) => [['Tested', `${r.tested_mb} MB of ${r.free_mb} MB free`], ['Patterns run', r.tests_done],
      ['Errors', h('span', { class: r.failure_count ? 'bad' : 'good' }, r.failure_count)],
      r.failure_count ? ['First errors', h('pre', { class: 'out' }, r.failures.join('\n'))] : null]),
  ]);
};

// ---------------- CPU & cooling ----------------
JOB_DONE.cpu = (j) => {
  const r = j.result || {};
  if (r.error || r.verdict === 'unknown') return;
  setResult('cpu', VERDICT_STATUS[r.verdict], `max ${r.max_temp_c ?? '?'} °C, ${r.throttle_events} throttle events` +
    (r.reasons.length ? ` (${r.reasons.join('; ')})` : ''));
};

function tempChart(samples) {
  const pts = samples.filter((s) => s.temp_c != null);
  if (pts.length < 2) return h('p', { class: 'muted small' }, 'Temperature graph appears after a few seconds.');
  const W = 600, H = 160, tMax = Math.max(...pts.map((s) => s.t), 1);
  const x = (t) => (t / tMax) * W, y = (c) => H - ((c - 20) / 90) * H;  // 20-110 °C
  const svg = `<svg class="chart" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none">
    <line x1="0" x2="${W}" y1="${y(95)}" y2="${y(95)}" stroke="#d99a1e" stroke-dasharray="6 6"/>
    <polyline stroke="#ff7a7a" points="${pts.map((s) => `${x(s.t)},${y(s.temp_c)}`).join(' ')}"/></svg>`;
  return h('div', {}, h('div', { html: svg }), h('div', { class: 'small muted' }, 'CPU temperature over time (dashed line = 95 °C)'));
}

TESTS.cpu = () => {
  const busy = () => S.jobs.cpu?.status === 'running';
  const go = (sec) => startJob('cpu', 'cpu', { seconds: sec });
  liveModal('CPU & cooling', () => {
    const j = S.jobs.cpu;
    const last = j?.samples?.[j.samples.length - 1];
    return [
      h('p', { class: 'muted' }, 'Runs every CPU core at 100% and checks the answers. Watches temperature, clock speed and fan. ' +
        'Good cooling stays under about 90 °C without slowing down. Dried thermal paste or a dead fan shows up as high heat or "throttling".'),
      h('div', { class: 'row-btns' },
        h('button', { disabled: busy(), onclick: () => go(120) }, '2 minutes'),
        h('button', { disabled: busy(), onclick: () => go(300) }, '5 minutes'),
        h('button', { disabled: busy(), onclick: () => go(900) }, '15 minutes')),
      last ? kv([['Temperature now', last.temp_c != null ? `${last.temp_c} °C` : 'no sensor'],
        ['Clock speed', last.freq_mhz ? `${last.freq_mhz} MHz` : '—'],
        ['Fan', last.fans_rpm.length ? last.fans_rpm.map((f) => `${f} RPM`).join(', ') : 'not reported']]) : null,
      j?.samples ? tempChart(j.samples) : null,
      jobView('cpu', (r) => [['Max temperature', r.max_temp_c != null ? `${r.max_temp_c} °C (started at ${r.idle_temp_c} °C)` : 'no sensor'],
        ['Clock speed', r.max_freq_mhz ? `${r.min_freq_mhz}-${r.max_freq_mhz} MHz` : '—'],
        ['Max fan speed', r.max_fan_rpm != null ? `${r.max_fan_rpm} RPM` : 'not reported'],
        ['Throttle events', r.throttle_events], ['Findings', r.reasons.length ? r.reasons.join('. ') : 'None']]),
    ];
  });
};

// ---------------- Keyboard ----------------
function parseLayout(layout) {
  // Positioned format: {width, height, keys: [[code, label, x, y, w, h, group]]} (units of one key).
  if (layout.keys) return { w: layout.width, h: layout.height, keys: layout.keys.map((k) => ({ code: k[0], label: k[1], x: k[2], y: k[3], w: k[4], h: k[5], group: k[6] || '' })) };
  // Row format (laptop-us.json): "Q" -> KEY_Q; [code, label, width, group]; null / {gap: width} -> spacer.
  const keys = []; let wmax = 0;
  layout.rows.forEach((row, r) => {
    let x = 0;
    for (const k of row) {
      if (k === null) { x += 1; continue; }
      if (!Array.isArray(k) && typeof k === 'object') { x += k.gap; continue; }
      const key = typeof k === 'string' ? { code: 'KEY_' + k.toUpperCase(), label: k, w: 1, group: '' } : { code: k[0], label: k[1], w: k[2] || 1, group: k[3] || '' };
      keys.push({ ...key, x, y: r * 1.1, h: 1 }); x += key.w;
    }
    wmax = Math.max(wmax, x);
  });
  return { w: wmax, h: layout.rows.length * 1.1, keys };
}

TESTS.keyboard = async () => {
  let layout;
  try { layout = await (await fetch(`layouts/${S.profile.keyboard_layout || 'full-us'}.json`)).json(); }
  catch (_) { layout = await (await fetch('layouts/laptop-us.json')).json(); }
  const lay = parseLayout(layout);
  const keyEls = {}, keyGroup = {}, tested = new Set(), others = new Map();
  const need = { numpad: false, media: false, intl: false };      // groups that count as required
  const isRequired = (code) => !keyGroup[code] || need[keyGroup[code]];
  const requiredCodes = () => Object.keys(keyEls).filter(isRequired);
  const progress = h('span', { class: 'muted' });
  const othersEl = h('div', { class: 'others' });
  const scanEl = h('div', { class: 'small muted' });
  const devEl = h('div', { class: 'small muted' });
  // One key unit is as wide as the screen allows (limited by height too), so the keyboard fills the window.
  const kb = h('div', { class: 'kb' });
  const place = () => {
    const availW = Math.max(300, (kb.parentElement ? kb.parentElement.clientWidth : innerWidth) - 8), availH = Math.max(200, innerHeight * 0.58);
    const u = Math.floor(Math.min(availW / lay.w, availH / lay.h));
    kb.style.width = `${Math.round(lay.w * u)}px`; kb.style.height = `${Math.round(lay.h * u)}px`;
    kb.style.setProperty('--u', u + 'px');
  };
  for (const k of lay.keys) {
    const el = h('div', { class: 'key' + (k.group ? ' g-' + k.group : '') + (k.label.length > 3 ? ' long' : ''),
      style: `left:calc(var(--u) * ${k.x});top:calc(var(--u) * ${k.y});width:calc(var(--u) * ${k.w} - 5px);height:calc(var(--u) * ${k.h} - 5px)` }, k.label);
    keyEls[k.code] = el; keyGroup[k.code] = k.group;
    kb.append(el);
  }
  addEventListener('resize', place);
  const toggles = h('div', { class: 'chips' });
  const drawToggles = () => toggles.replaceChildren(...[['numpad', 'Number pad'], ['media', 'Media / Fn keys'], ['intl', 'Extra "< >" key']].filter(([g]) => lay.keys.some((k) => k.group === g)).map(([g, label]) =>
    h('button', { class: need[g] ? 'on' : '', onclick: () => { need[g] = !need[g]; drawToggles(); upd(); } }, `${need[g] ? '✓ Must work: ' : 'Optional: '}${label}`)));
  drawToggles();
  const upd = () => {
    const req = requiredCodes();
    const done = req.filter((c) => tested.has(c)).length, bonus = [...tested].filter((c) => keyEls[c] && !isRequired(c)).length;
    progress.textContent = `${done} / ${req.length} keys` + (bonus ? ` (+${bonus} optional)` : '');
    Object.entries(keyEls).forEach(([c, el]) => el.classList.toggle('opt', !isRequired(c)));
  };
  upd();
  let escTimes = [];
  const ws = new WebSocket(`ws://${location.host}/ws/keyboard`);
  ws.onmessage = (m) => {
    const ev = JSON.parse(m.data);
    if (ev.t === 'devices') { devEl.textContent = 'Listening to: ' + ev.devices.join(', '); return; }
    if (ev.t === 'scan') { scanEl.textContent = `Last scancode ${ev.scan} (${ev.dev})`; return; }
    if (ev.t !== 'key') return;
    if (ev.key === 'KEY_ESC' && ev.v === 1) {              // Esc 3x quickly closes (no touch/mouse needed)
      const now = Date.now(); escTimes = escTimes.filter((t) => now - t < 1500).concat(now);
      if (escTimes.length >= 3) { ref.close(); return; }
    }
    const el = keyEls[ev.key];
    if (el) {
      if (ev.v === 1) { el.classList.add('down'); tested.add(ev.key); }
      else if (ev.v === 0) { el.classList.remove('down'); el.classList.add('ok'); }
    } else if (ev.v === 1) {
      others.set(ev.key, (others.get(ev.key) || 0) + 1);
      othersEl.replaceChildren(h('b', {}, 'Other keys / buttons: '), ...[...others.keys()].map((k) => h('span', {}, k.replace(/^KEY_|^BTN_/, ''))));
    }
    upd();
  };
  ws.onerror = () => { devEl.textContent = 'Could not connect to the key reader.'; };
  const body = h('div', {},
    h('p', { class: 'muted' }, 'Press every key. Keys turn blue while held and green once released. A key that stays blue is stuck. Fn combinations (brightness, volume, etc.) appear under “Other keys”. Press Esc three times quickly to close. Keys are captured, so shortcuts cannot close the app.'),
    toggles, kb, othersEl, scanEl, devEl);
  const ref = openModal({ title: 'Keyboard test', body, full: true, onClose: () => { ws.close(); removeEventListener('resize', place); } });
  requestAnimationFrame(place);
  ref.el.append(h('div', { class: 'mf' }, verdictButtons('keyboard', () => {
    const req = requiredCodes();
    const missing = req.filter((k) => !tested.has(k)).map((k) => k.replace('KEY_', ''));
    return `${req.length - missing.length}/${req.length} keys` + (missing.length && missing.length < 15 ? ` · untested: ${missing.join(' ')}` : '');
  }, ref, [progress, h('button', { onclick: () => { tested.clear(); others.clear(); othersEl.replaceChildren(); Object.values(keyEls).forEach((e) => e.classList.remove('ok', 'down')); upd(); } }, 'Reset')])));
};

// ---------------- Keyboard backlight ----------------
TESTS.kbdlight = () => {
  const leds = S.summary.leds.keyboard;
  const body = h('div');
  if (!leds.length) {
    body.append(h('p', {}, 'This unit does not expose its keyboard backlight to software. Use the Fn backlight key (on Panasonic usually Fn+F2 or a dedicated key) to step through the levels, then choose Pass, Fail or Not fitted.'));
  } else {
    for (const l of leds) {
      const chips = h('div', { class: 'chips' });
      for (let i = 0; i <= l.max; i++) chips.append(h('button', { onclick: () => api('/api/kbd-backlight', { method: 'POST', body: { name: l.name, level: i } }) }, i === 0 ? 'Off' : `Level ${i}`));
      body.append(h('div', { class: 'section' }, h('h4', {}, l.name), chips));
    }
    body.append(h('p', { class: 'muted' }, 'Step through each level and check every key is evenly lit.'));
  }
  const ref = openModal({ title: 'Keyboard backlight', body });
  ref.el.append(h('div', { class: 'mf' }, verdictButtons('kbdlight', null, ref)));
};

// ---------------- Trackpad ----------------
TESTS.trackpad = () => {
  const canvas = h('canvas');
  const pad = h('div', { class: 'pad' }, canvas);
  const items = { move: 'Move', left: 'Left click', right: 'Right click', middle: 'Middle click', vscroll: 'Scroll up/down', hscroll: 'Scroll left/right' };
  const done = new Set();
  const checks = h('div', { class: 'checks' });
  const drawChecks = () => checks.replaceChildren(...Object.entries(items).map(([k, v]) => h('span', { class: done.has(k) ? 'done' : '' }, v)));
  drawChecks();
  let ctx, last = null, dist = 0;
  const mark = (k) => { if (!done.has(k)) { done.add(k); drawChecks(); } };
  requestAnimationFrame(() => {
    canvas.width = pad.clientWidth; canvas.height = pad.clientHeight;
    ctx = canvas.getContext('2d'); ctx.strokeStyle = '#3d7fe0'; ctx.lineWidth = 3; ctx.lineCap = 'round';
  });
  pad.addEventListener('pointermove', (e) => {
    const r = pad.getBoundingClientRect(), x = e.clientX - r.left, y = e.clientY - r.top;
    if (last && ctx) { ctx.beginPath(); ctx.moveTo(last.x, last.y); ctx.lineTo(x, y); ctx.stroke(); dist += Math.hypot(x - last.x, y - last.y); }
    last = { x, y };
    if (dist > 600) mark('move');
  });
  pad.addEventListener('pointerleave', () => { last = null; });
  pad.addEventListener('mousedown', (e) => { mark(['left', 'middle', 'right'][e.button] || 'left'); e.preventDefault(); });
  pad.addEventListener('auxclick', (e) => e.preventDefault());
  pad.addEventListener('wheel', (e) => { if (Math.abs(e.deltaY) > 0) mark('vscroll'); if (Math.abs(e.deltaX) > 0) mark('hscroll'); e.preventDefault(); }, { passive: false });
  const body = h('div', {}, h('p', { class: 'muted' }, 'Inside the box: draw with the trackpad, press the left and right buttons (and tap-to-click), and scroll with two fingers both ways. Look for dead spots or a jumpy cursor. A pointing stick, if fitted, shows up the same way.'), pad, checks);
  const ref = openModal({ title: 'Trackpad test', body });
  ref.el.append(h('div', { class: 'mf' }, verdictButtons('trackpad', () => `${done.size}/${Object.keys(items).length} checks`, ref)));
};

// ---------------- Touch / pen ----------------
TESTS.touch = () => {
  const canvas = h('canvas', { class: 'full' });
  const W = innerWidth, H = innerHeight, COLS = 16, ROWS = Math.max(6, Math.round(COLS * H / W));
  const cw = W / COLS, ch = H / ROWS;
  const hit = new Set(), active = new Map();
  let maxTouch = 0, lastPressure = 0, penSeen = false, penButtons = '';
  canvas.width = W; canvas.height = H;
  const ctx = canvas.getContext('2d');
  const grid = () => {
    ctx.fillStyle = '#000'; ctx.fillRect(0, 0, W, H);
    ctx.strokeStyle = '#333';
    for (let c = 0; c < COLS; c++) for (let r = 0; r < ROWS; r++) {
      if (hit.has(`${c},${r}`)) { ctx.fillStyle = '#1f6b3d'; ctx.fillRect(c * cw, r * ch, cw, ch); }
      ctx.strokeRect(c * cw, r * ch, cw, ch);
    }
  };
  grid();
  const stats = h('span');
  const updStats = () => {
    stats.textContent = `Cells ${hit.size}/${COLS * ROWS} · Max fingers ${maxTouch}` + (penSeen ? ` · Pen pressure ${lastPressure.toFixed(2)}${penButtons}` : '');
  };
  const onPoint = (e) => {
    const c = Math.floor(e.clientX / cw), r = Math.floor(e.clientY / ch), key = `${c},${r}`;
    if (!hit.has(key)) { hit.add(key); ctx.fillStyle = '#1f6b3d'; ctx.fillRect(c * cw, r * ch, cw, ch); ctx.strokeStyle = '#333'; ctx.strokeRect(c * cw, r * ch, cw, ch); }
    if (e.pointerType === 'pen') {
      penSeen = true; lastPressure = e.pressure;
      penButtons = (e.buttons & 2 ? ' · barrel button' : '') + (e.buttons & 32 ? ' · eraser' : '');
      const prev = active.get(e.pointerId);
      ctx.strokeStyle = '#7fb2ff'; ctx.lineWidth = 1 + e.pressure * 10; ctx.lineCap = 'round';
      if (prev) { ctx.beginPath(); ctx.moveTo(prev.x, prev.y); ctx.lineTo(e.clientX, e.clientY); ctx.stroke(); }
    }
    active.set(e.pointerId, { x: e.clientX, y: e.clientY, type: e.pointerType });
    maxTouch = Math.max(maxTouch, [...active.values()].filter((a) => a.type === 'touch').length);
    updStats();
  };
  canvas.addEventListener('pointerdown', onPoint);
  canvas.addEventListener('pointermove', (e) => { if (e.pressure > 0 || e.buttons) onPoint(e); });
  const up = (e) => active.delete(e.pointerId);
  canvas.addEventListener('pointerup', up); canvas.addEventListener('pointercancel', up);
  const bar = h('div', { class: 'toolbar bottom' });
  const finish = (status) => {
    setResult('touch', status, `${hit.size}/${COLS * ROWS} cells · ${maxTouch} fingers` + (penSeen ? ` · pen OK (pressure ${lastPressure.toFixed(2)})` : ''));
    canvas.remove(); bar.remove();
  };
  bar.append(stats,
    h('button', { onclick: () => { const top = bar.classList.contains('top'); bar.classList.toggle('top', !top); bar.classList.toggle('bottom', top); } }, 'Move bar'),
    h('button', { onclick: () => { hit.clear(); maxTouch = 0; grid(); updStats(); } }, 'Clear'),
    h('button', { onclick: () => finish('na') }, 'Not fitted'),
    h('button', { class: 'fail', onclick: () => finish('fail') }, 'Fail'),
    h('button', { class: 'pass', onclick: () => finish('pass') }, 'Pass'));
  updStats();
  document.body.append(canvas, bar);
  // "Move bar" swaps the toolbar between top and bottom so the cells under it can be reached.
};

// ---------------- Screen ----------------
const SCREEN_DEFECTS = ['Dead pixels', 'Stuck / bright pixels', 'Burn-in', 'Image retention', 'Lines', 'Flicker', 'Backlight bleed', 'Clouding / mura',
  'Pressure marks / white spots', 'Discoloration / yellowing', 'Delamination / bubbles', 'Scratches', 'Cracked glass'];

TESTS.screen = () => {
  const leds = S.summary.leds.screen;
  const body = h('div');
  const run = () => runScreenSteps(SCREEN_STEPS);
  const runRetention = () => runScreenSteps(RETENTION_STEPS);
  body.append(
    h('div', { class: 'section' }, h('h4', {}, 'Colour / burn-in test'),
      h('p', { class: 'muted' }, `${SCREEN_STEPS.length} full-screen colours and patterns, each with a note on what to look for. Tap, click or press any key for the next one; Left arrow or Back goes back, T hides the tips, Esc exits. Burn-in and image retention show best on the grey screens. Read the guide first if you are new to this.`),
      h('div', { class: 'row-btns' },
        h('button', { class: 'primary', onclick: run }, `Start screen test (${SCREEN_STEPS.length} screens)`),
        h('button', { onclick: runRetention }, 'Image retention check (1 min)'),
        h('button', { onclick: screenGuide }, 'Screen guide'))),
    leds.length ? h('div', { class: 'section' }, h('h4', {}, 'Brightness'), ...leds.map((l) => {
      const slider = h('input', { type: 'range', min: 5, max: 100, value: Math.round(l.value / l.max * 100) });
      slider.addEventListener('input', () => api('/api/backlight', { method: 'POST', body: { name: l.name, percent: +slider.value } }));
      return h('div', {}, h('div', { class: 'small muted' }, l.name), slider);
    })) : h('p', { class: 'muted' }, 'No software brightness control found: test with the Fn brightness keys.'));
  const defects = new Set(S.grade.defects.filter((d) => SCREEN_DEFECTS.includes(d)));
  const chips = h('div', { class: 'chips' });
  const drawChips = () => chips.replaceChildren(...SCREEN_DEFECTS.map((d) => h('button', { class: defects.has(d) ? 'on' : '', onclick: () => { defects.has(d) ? defects.delete(d) : defects.add(d); drawChips(); } }, d)));
  drawChips();
  const gradeChips = h('div', { class: 'chips' });
  const drawGrade = () => gradeChips.replaceChildren(...GRADES.map((g) => h('button', { class: S.grade.screen === g ? 'on' : '', onclick: () => { S.grade.screen = S.grade.screen === g ? '' : g; drawGrade(); } }, g)));
  drawGrade();
  body.append(h('div', { class: 'section' }, h('h4', {}, 'Defects seen'), chips), h('div', { class: 'section' }, h('h4', {}, 'Screen grade'), gradeChips));
  const save = () => { S.grade.defects = [...new Set([...S.grade.defects.filter((d) => !SCREEN_DEFECTS.includes(d)), ...defects])]; };
  const ref = openModal({ title: 'Screen test', body, onClose: save });
  ref.el.append(h('div', { class: 'mf' }, verdictButtons('screen', () => { save(); return [S.grade.screen && `Screen grade ${S.grade.screen}`, [...defects].join(', ') || 'no defects'].filter(Boolean).join(' · '); }, ref)));
};

// ---------------- Camera ----------------
TESTS.camera = async () => {
  const video = h('video', { autoplay: true, playsinline: true, muted: true });
  const list = h('div', { class: 'chips' });
  const info = h('p', { class: 'muted' }, 'Looking for cameras…');
  let stream = null, cams = [];
  const stop = () => { if (stream) stream.getTracks().forEach((t) => t.stop()); stream = null; };
  const start = async (id) => {
    stop();
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { deviceId: { exact: id }, width: { ideal: 1920 } } });
      video.srcObject = stream;
      const s = stream.getVideoTracks()[0].getSettings();
      info.textContent = `Showing ${cams.find((c) => c.deviceId === id)?.label || id} at ${s.width}×${s.height}`;
    } catch (e) { info.textContent = 'Camera failed to start: ' + e.message; }
  };
  const ref = openModal({ title: 'Camera test', body: h('div', {}, info, list, video), onClose: stop });
  ref.el.append(h('div', { class: 'mf' }, verdictButtons('camera', () => `${cams.length} camera(s): ${cams.map((c) => c.label).join(', ')}`, ref)));
  try {
    const tmp = await navigator.mediaDevices.getUserMedia({ video: true });  // unlocks device labels
    tmp.getTracks().forEach((t) => t.stop());
  } catch (_) {}
  cams = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === 'videoinput');
  if (!cams.length) { info.textContent = 'No camera detected.'; return; }
  cams.forEach((c, n) => list.append(h('button', { onclick: () => start(c.deviceId) }, c.label || `Camera ${n + 1}`)));
  start(cams[0].deviceId);
};

// ---------------- Audio ----------------
TESTS.audio = () => {
  // The sound is played and recorded by the backend (see backend/probes/audio.py), so it
  // works the same on every unit and does not depend on the browser's audio support.
  let alive = true, dev = null, spoke = false, micResult = null, current = null;
  const status = h('div', { class: 'statusline' }, 'Looking for sound devices…');
  const meterBar = h('i');
  const meter = h('div', { class: 'meter' }, meterBar);
  const micText = h('div', { class: 'statusline muted' }, 'Press Record, then talk or tap near the microphone.');
  const spkName = h('div', { class: 'devname' }, '…'), micName = h('div', { class: 'devname' }, '…');
  const vol = h('input', { type: 'range', min: 0, max: 100, value: 85, 'aria-label': 'Volume' });
  const volText = h('span', { class: 'muted' }, '85%');
  const noDev = h('div', { class: 'card warnbox', hidden: true });
  const spkBtns = [], micBtns = [];

  const run = async (kind, params, onTick) => {
    const j0 = await api(`/api/jobs/${kind}`, { method: 'POST', body: params });
    current = j0;
    let j = j0;
    while (alive && j.status === 'running') {
      await new Promise((r) => setTimeout(r, 150));
      try { j = await api(`/api/jobs/${j0.id}`); } catch (_) { break; }
      if (onTick) onTick(j);
    }
    current = null;
    return j;
  };
  const busy = (on) => [...spkBtns, ...micBtns].forEach((b) => { b.disabled = on; });

  const play = async (channel, label) => {
    busy(true); status.className = 'statusline'; status.textContent = `Playing on the ${label}…`;
    const j = await run('tone', { target: channel });
    busy(false);
    if (j.status === 'error' || j.result?.error) { status.className = 'statusline bad'; status.textContent = 'Could not play: ' + (j.message || j.result?.error); return; }
    spoke = true;
    status.className = 'statusline good'; status.textContent = `Played on the ${label}. Did you hear it?`;
  };
  const record = async () => {
    busy(true); meterBar.style.width = '0%'; micResult = null;
    micText.className = 'statusline'; micText.textContent = 'Recording for 4 seconds… talk or tap near the microphone.';
    const j = await run('mic', { seconds: 4 }, (t) => { meterBar.style.width = Math.max(0, Math.min(100, (Number(t.level_db) + 60) / 60 * 100)) + '%'; });
    const r = j.result || {};
    if (j.status !== 'done' || r.error) { busy(false); micText.className = 'statusline bad'; micText.textContent = 'Recording failed: ' + (r.error || j.message); return; }
    micResult = r;
    micText.className = 'statusline ' + { good: 'good', warn: 'warnc', bad: 'bad' }[r.verdict];
    micText.textContent = r.text + ' Playing it back…';
    await run('playback', {});
    busy(false);
    micText.textContent = r.text;
  };
  const stepBtn = (label, fn, cls = '') => { const b = h('button', { class: cls, onclick: fn }, label); return b; };
  spkBtns.push(stepBtn('◀  Left', () => play('left', 'left speaker')), stepBtn('Both', () => play('both', 'speakers'), 'primary'), stepBtn('Right  ▶', () => play('right', 'right speaker')));
  micBtns.push(stepBtn('● Record 4 s and play back', record, 'primary'));

  vol.addEventListener('input', () => { volText.textContent = vol.value + '%'; });
  vol.addEventListener('change', () => api('/api/audio/volume', { method: 'POST', body: { percent: Number(vol.value), sink: dev?.default_sink || '' } }).catch(() => {}));

  const refresh = async () => {
    try { dev = await api('/api/audio'); } catch (_) { return; }
    if (!alive) return;
    const sink = dev.sinks.find((d) => d.name === dev.default_sink) || dev.sinks[0];
    const src = dev.sources.find((d) => d.name === dev.default_source) || dev.sources[0];
    spkName.textContent = sink ? sink.description : 'No speaker found';
    micName.textContent = src ? src.description : 'No microphone found';
    if (sink && sink.volume_pct != null && document.activeElement !== vol) { vol.value = sink.volume_pct; volText.textContent = sink.volume_pct + '%'; }
    spkBtns.forEach((b) => { if (!current) b.disabled = !sink; });
    micBtns.forEach((b) => { if (!current) b.disabled = !src; });
    if (!sink && !src) {
      noDev.hidden = false;
      noDev.replaceChildren(h('b', {}, 'No sound device found.'),
        h('p', { class: 'muted' }, dev.server ? 'The unit has no sound chip that Linux can see. If it should have one, this is a fault (or the sound chip is disabled in the BIOS).' : 'The sound system did not start.'),
        dev.cards ? h('pre', { class: 'out' }, dev.cards) : null);
      status.textContent = '';
    } else {
      noDev.hidden = true;
      if (!spoke && !current) status.textContent = 'Press a button and listen. Use the slider if it is too quiet.';
    }
  };
  refresh();
  const timer = setInterval(() => { if (!current) refresh(); }, 3000);

  const body = h('div', { class: 'audio' },
    noDev,
    h('div', { class: 'card' }, h('div', { class: 'cardhead' }, h('h4', {}, 'Speakers'), spkName),
      h('div', { class: 'chips' }, spkBtns),
      h('div', { class: 'voliline' }, h('span', { class: 'muted' }, 'Volume'), vol, volText), status),
    h('div', { class: 'card' }, h('div', { class: 'cardhead' }, h('h4', {}, 'Microphone'), micName),
      meter, micText, h('div', { class: 'chips' }, micBtns)),
    h('p', { class: 'small muted' }, 'Headphone jack: plug headphones in and play the tones again. Listen for crackle or buzzing, and check that left and right are on the correct sides.'));
  const ref = openModal({ title: 'Sound test', body, onClose: () => { alive = false; clearInterval(timer); if (current) api(`/api/jobs/${current.id}/cancel`, { method: 'POST' }).catch(() => {}); } });
  ref.el.append(h('div', { class: 'mf' }, verdictButtons('audio', () => `Speakers ${spoke ? 'played' : 'not played'}${micResult ? '; microphone: ' + micResult.verdict : ''}`, ref)));
};

// ---------------- Ports ----------------
TESTS.ports = () => {
  const usbEl = h('div'), ethEl = h('div'), dispEl = h('div');
  let state = { seen: [], ports_tested: [] };
  const draw = async () => {
    try { state = await api('/api/usb'); } catch (_) { return; }
    usbEl.replaceChildren(state.seen.length
      ? kv(state.seen.map((s) => [`Port ${s.port}`, `${s.speed} · ${s.manufacturer} ${s.product} (${s.time})`]))
      : h('p', { class: 'muted' }, 'Nothing plugged in yet.'));
  };
  const drawSlow = async () => {
    try {
      const e = await api('/api/radios/ethernet');
      ethEl.replaceChildren(e.ports.length ? kv(e.ports.map((p) => [p.name, h('span', { class: p.link ? 'good' : 'muted' }, p.link ? `Link up ${p.speed_mbps} Mb/s` : 'No link: plug in a live network cable')]))
        : h('p', { class: 'muted' }, 'No wired network port detected.'));
      const ds = await api('/api/displays');
      dispEl.replaceChildren(h('p', {}, ds.map((d) => `${d.connector}: ${d.resolution}`).join(' · ') || 'None'));
    } catch (_) {}
  };
  draw(); drawSlow();
  const t1 = setInterval(draw, 1000), t2 = setInterval(drawSlow, 4000);
  const body = h('div', {},
    h('div', { class: 'section' }, h('h4', {}, 'USB'), h('p', { class: 'muted' }, 'Plug a USB stick (a USB 3 stick shows the port speed best) into each port in turn, including any on a docked keyboard. Every port where it is detected is listed below.'), usbEl,
      h('button', { onclick: async () => { await api('/api/usb/reset', { method: 'POST' }); draw(); } }, 'Clear list')),
    h('div', { class: 'section' }, h('h4', {}, 'Ethernet'), ethEl),
    h('div', { class: 'section' }, h('h4', {}, 'Video out (HDMI / VGA)'), h('p', { class: 'muted small' }, 'Connect an external monitor: a new connected output appears here.'), dispEl),
    h('p', { class: 'small muted' }, 'Serial port, SD reader, smart card and docking connector: check by hand as needed.'));
  const ref = openModal({ title: 'Ports test', body, onClose: () => { clearInterval(t1); clearInterval(t2); } });
  ref.el.append(h('div', { class: 'mf' }, verdictButtons('ports', () => `USB ports OK: ${state.ports_tested.join(', ') || 'none'}`, ref)));
};

// ---------------- Radios ----------------
TESTS.radios = () => {
  const results = {};
  const section = (key, title, desc, fmt) => {
    const out = h('div');
    const btn = h('button', { class: 'primary', onclick: async () => {
      btn.disabled = true; out.replaceChildren(h('p', { class: 'muted' }, 'Running… (up to 30 s)'));
      try { const r = await api(`/api/radios/${key}`); results[key] = r; out.replaceChildren(fmt(r)); }
      catch (e) { out.replaceChildren(h('p', { class: 'bad' }, e.message)); }
      btn.disabled = false;
    } }, `Test ${title}`);
    return h('div', { class: 'section' }, h('h4', {}, title), h('p', { class: 'muted small' }, desc), btn, out);
  };
  const okLine = (r, text) => h('p', { class: r.ok ? 'good' : 'bad' }, r.ok ? text : (r.error || 'Failed'));
  const body = h('div', {},
    S.summary.rfkill.some((r) => r.hard_blocked) ? h('p', { class: 'bad' }, 'A radio is HARD-blocked: turn on the wireless switch or check BIOS settings.') : null,
    section('wifi', 'Wi-Fi', 'Scans for nearby networks.', (r) => h('div', {}, okLine(r, `${r.count} networks seen on ${r.interface} (${r.driver})`),
      r.networks?.length ? kv(r.networks.slice(0, 8).map((n) => [n.ssid, `${n.signal ?? '?'} dBm`])) : null)),
    section('bluetooth', 'Bluetooth', 'Scans for 10 s. Have a phone with Bluetooth visible nearby.', (r) => h('div', {}, okLine(r, `${r.adapter}: ${r.count} devices found`),
      r.devices?.length ? kv(r.devices.slice(0, 8).map((d) => [d.addr, d.name])) : null)),
    section('wwan', 'LTE / WWAN', 'Detects the mobile broadband module and SIM.', (r) => h('div', {}, okLine(r, 'Modem detected'),
      ...(r.modems || []).map((m) => kv([['Modem', `${m.manufacturer} ${m.model}`], ['Firmware', m.firmware], ['IMEI', m.imei], ['State', m.state], ['SIM', m.sim ? 'inserted' : 'none'], ['Signal', m.signal_pct != null ? `${m.signal_pct}%` : '—']])))),
    section('gps', 'GPS', 'Looks for a GPS receiver. A position fix needs a view of the sky.', (r) => h('div', {}, okLine(r, `GPS on ${r.port} @ ${r.baud}: ${r.fix ? 'FIX' : 'no fix yet'} · ${r.satellites} satellites`),
      r.note ? h('p', { class: 'muted small' }, r.note) : null, r.sample ? h('pre', { class: 'out' }, r.sample.join('\n')) : null)),
  );
  const ref = openModal({ title: 'Radios', body });
  ref.el.append(h('div', { class: 'mf' }, verdictButtons('radios', () => Object.entries(results).map(([k, r]) => `${k} ${r.ok ? 'OK' : 'FAIL'}`).join(' · '), ref)));
};

// ---------------- Grade & save ----------------
// Grades from worst to best.
const GRADES = ['True', 'Shopify', 'Amazon'];
TESTS.grade = () => {
  const G = S.grade;
  const chipRow = (field, opts) => {
    const row = h('div', { class: 'chips' });
    const draw = () => row.replaceChildren(...opts.map((o) => h('button', { class: G[field] === o ? 'on' : '', onclick: () => { G[field] = G[field] === o ? '' : o; draw(); } }, o)));
    draw(); return row;
  };
  const defectRow = h('div', { class: 'chips' });
  const allDefects = [...new Set([...(S.profile.checklist || []), ...SCREEN_DEFECTS])];
  const drawDefects = () => defectRow.replaceChildren(...allDefects.map((d) => h('button', { class: G.defects.includes(d) ? 'on' : '',
    onclick: () => { G.defects = G.defects.includes(d) ? G.defects.filter((x) => x !== d) : [...G.defects, d]; drawDefects(); } }, d)));
  drawDefects();
  const tech = h('input', { type: 'text', placeholder: 'Tech initials (optional)', value: G.tech });
  const notes = h('textarea', { rows: 3, placeholder: 'Notes (optional)' }); notes.value = G.notes;
  const out = h('div');
  const summaryTbl = kv(Object.entries(autoResults()).map(([, r]) => [r.label, h('span', { class: { pass: 'good', fail: 'bad', warn: 'warnc' }[r.status] || 'muted' }, r.status.toUpperCase())]));
  const body = h('div', {},
    h('p', { class: 'muted' }, 'Grades, worst to best: True → Shopify → Amazon.'),
    h('div', { class: 'section' }, h('h4', {}, 'Overall grade'), chipRow('overall', [...GRADES, 'Parts only'])),
    h('div', { class: 'section' }, h('h4', {}, 'Screen grade'), chipRow('screen', GRADES)),
    h('div', { class: 'section' }, h('h4', {}, 'Case grade'), chipRow('case', GRADES)),
    h('div', { class: 'section' }, h('h4', {}, 'Cosmetic / physical defects'), defectRow),
    h('div', { class: 'section' }, h('h4', {}, 'Tech and notes'), tech, h('div', { style: 'height:8px' }), notes),
    h('div', { class: 'section' }, h('h4', {}, 'Test results'), summaryTbl), out);
  const sync = () => { G.tech = tech.value; G.notes = notes.value; };
  const ref = openModal({ title: 'Grade & save report', body, onClose: sync });
  const saveBtn = h('button', { class: 'primary', onclick: async () => {
    sync(); saveBtn.disabled = true;
    try {
      const r = await api('/api/report', { method: 'POST', body: { results: autoResults(), grade: G, components: S.parts.filter((x) => x.pn || x.sn) } });
      out.replaceChildren(h('p', { class: r.persistent ? 'good' : 'bad' }, `Saved ${r.file} to ${r.where}.` + (r.persistent ? '' : ' Plug in a USB stick and save again to keep it.')));
    } catch (e) { out.replaceChildren(h('p', { class: 'bad' }, 'Save failed: ' + e.message)); }
    saveBtn.disabled = false;
  } }, 'Save report');
  ref.el.append(h('div', { class: 'mf' }, h('span', { class: 'muted small grow' }, 'Saving a report is optional: grades are kept on screen until shutdown.'), saveBtn));
};
