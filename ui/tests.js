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
    ['Graphics', s.gpu.join(', ')], ['Displays', s.displays.map((x) => `${/^(eDP|LVDS|DSI)/.test(x.connector) ? 'Built-in screen' : x.connector.replace(/(-[A-Z])?-\d+$/, '')} ${x.resolution}`).join(', ')],
  ]);
  const ref = openModal({ title: 'System', body: h('div', {}, info) });
  return ref;
};

// ---------------- Company locks: MDM, Autopilot, BitLocker, Absolute ----------------
const LOCK_TEXT = {
  locked: ['bad', 'Locked', 'A company still owns this unit in its system.'],
  possible: ['warnc', 'Possible lock', 'There is a trace that is also found on units that are free.'],
  managed: ['warnc', 'Windows belongs to a school or company', 'This is in Windows, not in the unit itself.'],
  account: ['good', 'Not locked', 'Someone added a school or work account to Windows. That does not lock the unit.'],
  none: ['good', 'No signs of a lock found', ''],
  unknown: ['warnc', 'Could not check for a lock', ''],
};
const lockTags = (l) => h('div', { class: 'ltags' }, (l.tags || []).map((t) => h('span', { class: 'ltag ' + t.state }, t.label)));
TESTS.locks = () => {
  const body = h('div');
  const draw = () => {
    const l = S.locks;
    if (!l) { body.replaceChildren(h('p', { class: 'muted' }, 'Reading the drive…')); return; }
    const [cls, title, sub] = LOCK_TEXT[l.verdict] || LOCK_TEXT.unknown;
    const bios = l.bios || {}, serial = S.summary.system.dmi.product_serial;
    const facts = [...l.findings.map((f) => [f.title, h('div', {}, f.detail || 'Found', f.meaning ? h('div', { class: 'muted small' }, f.meaning) : null)]), l.windows.length && ['Windows on the drive', l.windows.join(', ')],
      bios.absolute && ['Absolute (Computrace) setting in the BIOS', bios.absolute.replace(/([a-z])([A-Z])/g, '$1 $2')]].filter(Boolean);
    body.replaceChildren(...[
      h('div', { class: 'lockhead ' + cls }, h('b', {}, title), sub ? h('p', {}, sub) : null, lockTags(l)),
      l.next ? h('div', { class: 'section' }, h('h4', {}, 'Next step'), h('p', {}, h('b', {}, l.next.title)),
        h('ol', { class: 'steps' }, l.next.steps.map((t) => h('li', {}, t))), serial ? h('p', { class: 'muted' }, `Serial number of this unit: ${serial}`) : null) : null,
      facts.length ? h('div', { class: 'section' }, h('h4', {}, 'What was found'), kv(facts)) : null,
      ...[...l.problems, ...l.notes].map((t) => h('p', { class: 'muted small' }, t)),
    ].filter(Boolean));
  };
  draw();
  const ref = openModal({ title: 'Locks & MDM', body });
  const again = h('button', { onclick: async () => { again.disabled = true; S.locks = null; draw(); await loadLocks(true); draw(); again.disabled = false; } }, 'Check again');
  const set = (status, summary) => { setResult('locks', status, summary); ref.close(); };
  ref.el.append(h('div', { class: 'mf' }, again, h('div', { class: 'grow' }), h('span', { class: 'muted small' }, 'After Windows setup:'),
    h('button', { class: 'fail', onclick: () => set('fail', 'Locked to a company' + (S.locks?.findings.length ? ': ' + S.locks.findings.map((f) => f.detail || f.title).join(', ') : '')) }, 'It is locked'),
    h('button', { class: 'pass', onclick: () => set('pass', 'Windows setup with internet was clean') }, 'Setup was clean')));
  if (!S.locks) { const t = setInterval(() => { if (S.locks || !ref.el.isConnected) { clearInterval(t); draw(); } }, 500); }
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

const duration = (min) => (min >= 60 ? `${Math.floor(min / 60)} h ${min % 60} min` : `${min} min`);
JOB_DONE.charge_test = () => {};
const chargeText = () => { const r = S.jobs.charge?.result; return r?.avg_w ? `charges at ${Math.round(r.avg_w)} W${r.max_w ? ` (${r.max_w} W charger)` : ''}` : ''; };

// The power going into the battery during the test, one bar a second.
function powerChart(series, top) {
  const max = Math.max(10, top || 0, ...series);
  return h('div', { class: 'powerchart', role: 'img', 'aria-label': `Power into the battery, now ${series[series.length - 1] || 0} watts` },
    series.map((w) => h('i', { style: `height:${Math.max(2, Math.max(0, w) / max * 100)}%` })));
}

TESTS.battery = () => {
  const now = h('div'), test = h('div'), packs = h('div');
  const stat = (k, v, cls = '') => h('div', { class: 'bstat' }, h('div', { class: 'k' }, k), h('div', { class: `v ${cls}` }, v));
  const draw = () => {
    const b = S.summary.battery, many = b.packs.length > 1;
    if (!b.packs.length) { now.replaceChildren(h('p', { class: 'bad' }, 'No battery found.')); return; }
    now.replaceChildren(...b.packs.map((p, i) => h('div', { class: `bnow ${p.state || ''}` }, many ? h('h4', {}, batteryName(i, 2)) : null,
      h('div', { class: 'bstats' }, stat('Health', `${p.health_pct ?? '?'}%`, { good: 'good', warn: 'warnc', bad: 'bad' }[p.verdict]), stat('Charge', `${p.charge_pct ?? '?'}%`),
        stat({ Charging: 'Going in', Discharging: 'Coming out' }[p.status] || 'Power', p.watts ? `${p.watts} W` : '0 W'), stat('Cycles', p.cycles ?? 'Not reported')),
      h('div', { class: 'bmeter' }, h('i', { style: `width:${p.charge_pct || 0}%` })),
      h('p', { class: 'bstate' }, `${p.state_text || p.status}.`, p.minutes ? ` About ${duration(p.minutes)} until ${p.status === 'Charging' ? 'full' : 'empty'}.` : ''))),
      h('p', {}, h('b', {}, 'Charger: '), b.charger?.text || (b.ac_online ? 'Connected' : 'Not connected')));

    const j = S.jobs.charge, r = j?.result;
    const start = h('button', { class: 'primary', disabled: !b.ac_online, onclick: async () => { try { await startJob('charge', 'charge_test'); } catch (_) {} draw(); } }, j ? 'Test again' : 'Start charging test');
    test.replaceChildren(...(j?.status === 'running'
      ? [progressBar(j), h('p', {}, h('b', {}, j.message)), powerChart(j.series || [], b.charger?.max_w), h('button', { class: 'fail', onclick: () => stopJob('charge') }, 'Stop')]
      : [r && !r.error && r.series?.length ? powerChart(r.series.slice(-120), r.max_w) : null,
        r ? h('p', { class: r.error ? 'warnc' : vClass(r.verdict) }, h('b', {}, r.error || r.text)) : null,
        r?.lifted ? h('p', { class: 'small muted' }, 'The battery saver was switched off for the test and is on again.') : null,
        h('p', { class: 'muted' }, b.ac_online ? 'Measures for one minute how much power goes into the battery. To compare chargers, test with one, swap, then test again.' : 'Plug a charger in to start.'), start].filter(Boolean)));

    packs.replaceChildren(...b.packs.map((p, i) => h('div', {}, many ? h('h4', {}, batteryName(i, 2)) : null, kv([
      ['Capacity now / when new', `${p.full ?? '?'} / ${p.design ?? '?'} ${p.unit}`], ['Charge', `${p.now ?? '?'} ${p.unit}`],
      ['Voltage', p.voltage_v ? `${p.voltage_v} V now${p.design_voltage_v ? `, ${p.design_voltage_v} V rated` : ''}` : 'Not reported'],
      ['Battery pack', [p.manufacturer, p.model].filter(Boolean).join(' ') || 'Not reported'], p.technology && ['Type', p.technology],
      p.serial && ['Serial number', p.serial], p.made_on && ['Made on', p.made_on],
    ]), p.note ? h('p', { class: 'warnc small' }, p.note) : null)));
  };
  draw();
  const t = setInterval(async () => { try { S.summary.battery = await api('/api/battery'); } catch (_) { return; } if (!pressing) draw(); }, 1500);
  const ref = openModal({ title: 'Battery', body: h('div', {}, now, h('div', { class: 'card' }, h('h4', {}, 'Charging speed'), test),
    h('div', { class: 'section' }, h('h4', {}, 'Details'), packs),
    h('p', { class: 'small muted' }, 'Health is what the battery holds now compared with when it was new. 80% or more is good, below 60% replace it.')), onClose: () => clearInterval(t) });
  ref.el.append(h('div', { class: 'mf' }, verdictButtons('battery', () => joinFacts(S.summary.battery.packs.map((p, i, a) => `${a.length > 1 ? batteryName(i, a.length) + ' ' : ''}${p.cycles != null ? p.cycles + ' cycles' : 'Tested'}`).join(', '), chargeText()), ref)));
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
    let line = `${driveName(d, (S.storage?.drives || []).indexOf(d))}: ${({ good: 'healthy', warn: 'check', bad: 'FAILING', unknown: 'health unknown' })[d.verdict] || d.verdict}`;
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
      'Self-test: the drive checks itself (about 2 minutes). Quick scan: Pulse reads 512 spots across the whole drive (1-3 minutes). ' +
      'Full scan: reads every sector (SSD about 5-20 minutes, hard disk 1-3 hours).'),
    ...ds.map((d) => {
      const k = DISK_KEYS(d.device);
      const busy = [k.selftest, k.scan].some((x) => S.jobs[x]?.status === 'running');
      return h('div', { class: 'section' }, h('h4', {}, driveName(d, ds.indexOf(d))), kv([
        ['Verdict', h('b', { class: vClass(d.verdict) }, ({ good: 'HEALTHY', warn: 'CHECK', bad: 'FAILING', unknown: 'UNKNOWN' })[d.verdict])],
        d.reasons?.length && ['Why', h('ul', { class: 'guide' }, d.reasons.map((r) => h('li', {}, r)))],
        d.kernel_errors?.length && ['Read errors', `The system reported ${d.kernel_errors.length} error(s) while reading this drive. Details are in Troubleshoot (Ctrl+Alt+T).`],
        ['Model', d.model], ['Serial', d.serial], ['Size', d.size], ['Type', driveType(d)], ['Firmware', d.firmware],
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

// Readable names for keys that are not drawn on the board (Fn combinations, side buttons).
const KEY_NAMES = {
  VOLUMEUP: 'Volume up', VOLUMEDOWN: 'Volume down', MUTE: 'Mute', MICMUTE: 'Microphone mute', BRIGHTNESSUP: 'Brightness up',
  BRIGHTNESSDOWN: 'Brightness down', KBDILLUMUP: 'Keyboard light up', KBDILLUMDOWN: 'Keyboard light down', KBDILLUMTOGGLE: 'Keyboard light',
  SWITCHVIDEOMODE: 'Display switch', WLAN: 'Wi-Fi', RFKILL: 'Airplane mode', POWER: 'Power button', SLEEP: 'Sleep', FN: 'Fn',
  TOUCHPAD_TOGGLE: 'Touchpad on/off', CALC: 'Calculator', PLAYPAUSE: 'Play / pause', PREVIOUSSONG: 'Previous track', NEXTSONG: 'Next track',
  PROG1: 'Maker key 1', PROG2: 'Maker key 2', '102ND': 'Extra < > key',
};
const keyName = (code) => {
  const k = code.replace(/^(KEY|BTN)_/, '');
  if (KEY_NAMES[k]) return KEY_NAMES[k];
  if (/^(CODE_|\d+$)/.test(k)) return 'Special key';
  return k.charAt(0) + k.slice(1).toLowerCase().replace(/_/g, ' ');
};

TESTS.keyboard = async () => {
  let layout;
  try { layout = await (await fetch(`layouts/${S.profile.keyboard_layout || 'full-us'}.json`)).json(); }
  catch (_) { layout = await (await fetch('layouts/laptop-us.json')).json(); }
  const lay = parseLayout(layout);
  const keyEls = {}, tested = new Set(), others = new Set();
  const progress = h('b', { class: 'kbcount' });
  const bar = h('i');
  const othersEl = h('div', { class: 'others' });
  const note = h('div', { class: 'statusline muted' });
  // One key unit is as wide as the screen allows (limited by height too), so the keyboard fills the window.
  const kb = h('div', { class: 'kb' });
  const place = () => {
    const availW = Math.max(300, (kb.parentElement ? kb.parentElement.clientWidth : innerWidth) - 8), availH = Math.max(200, innerHeight * 0.62);
    const u = Math.floor(Math.min(availW / lay.w, availH / lay.h));
    kb.style.width = `${Math.round(lay.w * u)}px`; kb.style.height = `${Math.round(lay.h * u)}px`;
    kb.style.setProperty('--u', u + 'px');
  };
  for (const k of lay.keys) {
    const el = h('div', { class: 'key' + (k.label.length > 3 ? ' long' : ''),
      style: `left:calc(var(--u) * ${k.x});top:calc(var(--u) * ${k.y});width:calc(var(--u) * ${k.w} - 5px);height:calc(var(--u) * ${k.h} - 5px)` }, k.label);
    keyEls[k.code] = el;
    kb.append(el);
  }
  addEventListener('resize', place);
  const total = lay.keys.length;
  const upd = () => {
    const done = [...tested].filter((c) => keyEls[c]).length;
    progress.textContent = `${done} of ${total} keys work`;
    bar.style.width = `${done / total * 100}%`;
  };
  upd();
  let escTimes = [];
  const ws = new WebSocket(`ws://${location.host}/ws/keyboard`);
  ws.onmessage = (m) => {
    const ev = JSON.parse(m.data);
    if (ev.t !== 'key') return;
    if (ev.key === 'KEY_ESC' && ev.v === 1) {              // Esc 3x quickly closes (no touch/mouse needed)
      const now = Date.now(); escTimes = escTimes.filter((t) => now - t < 1500).concat(now);
      if (escTimes.length >= 3) { ref.close(); return; }
    }
    const el = keyEls[ev.key];
    if (el) {
      if (ev.v === 1) { el.classList.add('down'); tested.add(ev.key); }
      else if (ev.v === 0) { el.classList.remove('down'); el.classList.add('ok'); }
    } else if (ev.v === 1 && !ev.key.startsWith('BTN_')) {
      others.add(keyName(ev.key));
      othersEl.replaceChildren(h('b', {}, 'Extra keys that also work: '), ...[...others].map((k) => h('span', {}, k)));
    }
    upd();
  };
  ws.onerror = () => { note.className = 'statusline bad'; note.textContent = 'The keyboard cannot be read. Open Troubleshoot (Ctrl+Alt+T).'; };
  const body = h('div', {},
    h('p', { class: 'muted' }, 'Press every key. Blue = held down, green = works. A key that stays blue is stuck. Press Esc three times quickly to close.'),
    h('div', { class: 'kbprog' }, progress, h('div', { class: 'meter2' }, bar)), kb, othersEl, note);
  const ref = openModal({ title: 'Keyboard test', body, full: true, onClose: () => { ws.close(); removeEventListener('resize', place); } });
  requestAnimationFrame(place);
  ref.el.append(h('div', { class: 'mf' }, verdictButtons('keyboard', () => {
    const missing = lay.keys.filter((k) => !tested.has(k.code)).map((k) => k.label);
    return `${total - missing.length} of ${total} keys work` + (missing.length && missing.length < 15 ? ` · not pressed: ${missing.join(' ')}` : '');
  }, ref, [h('button', { onclick: () => { tested.clear(); others.clear(); othersEl.replaceChildren(); Object.values(keyEls).forEach((e) => e.classList.remove('ok', 'down')); upd(); } }, 'Start again')])));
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

// ---------------- Screen ----------------
const SCREEN_DEFECTS = ['Blemishes', 'Dead pixels', 'Yellow lines / tint', 'Temporary burn', 'Permanent burn', 'Lines', 'Pressure marks',
  'Light leaking at edges', 'Flicker', 'Scratches', 'Cracked glass'];

TESTS.screen = () => {
  const leds = S.summary.leds.screen;
  const defects = new Set(S.grade.defects.filter((d) => SCREEN_DEFECTS.includes(d)));
  const chips = h('div', { class: 'chips' });
  const drawChips = () => chips.replaceChildren(...SCREEN_DEFECTS.map((d) => h('button', { class: defects.has(d) ? 'on' : '', onclick: () => { defects.has(d) ? defects.delete(d) : defects.add(d); drawChips(); } }, d)));
  drawChips();
  const gradeChips = h('div', { class: 'chips' });
  const drawGrade = () => gradeChips.replaceChildren(...GRADES.map((g) => h('button', { class: S.grade.screen === g ? 'on' : '', onclick: () => { S.grade.screen = S.grade.screen === g ? '' : g; drawGrade(); } }, g)));
  drawGrade();

  const swatches = (steps) => h('div', { class: 'swatches' }, ...steps.map((s, i) => h('button', { class: 'swatch', onclick: () => runScreenSteps(steps, i) },
    h('i', { style: `background:${stepBackground(s)}` }), h('span', {}, s.name))));
  const card = (title, text, ...rest) => h('div', { class: 'scrcard' }, h('h4', {}, title), h('p', { class: 'muted' }, text), ...rest);

  const result = h('p', { class: 'small muted' });
  const startBurn = () => runBurnTool((kind) => {
    if (kind === null) return;                       // closed without an answer
    defects.delete('Temporary burn'); defects.delete('Permanent burn');
    if (kind) defects.add(kind);
    drawChips();
    result.textContent = { 'Temporary burn': 'Noted: temporary burn. It got lighter.', 'Permanent burn': 'Noted: permanent burn. It did not change.' }[kind] || 'Noted: no burn.';
  });

  const panel = (S.summary.system.displays || [])[0];
  const body = h('div', {},
    panel ? h('p', { class: 'muted' }, joinFacts(panel.inches && `${panel.inches.toFixed(1)} inch`, panel.resolution.replace('x', ' × '), panel.hz && `up to ${panel.hz} Hz`,
      joinFacts([panel.maker, panel.model].filter(Boolean).join(' ')), panel.type && `${panel.type} panel`, panel.bits && `${panel.bits}-bit colour`, panel.made && `made in ${panel.made}`)) : null,
    h('div', { class: 'scrgrid' },
      card('1. Colours', 'Look for blemishes, dead pixels, yellow lines and burn marks.', swatches(SCREEN_COLOURS),
        h('button', { class: 'primary', onclick: () => runScreenSteps(SCREEN_COLOURS) }, 'Start colours')),
      card('2. Pictures', 'Calm pictures where marks stand out. Not sure? Press Flip: a fault stays where it is, the picture moves.', swatches(SCREEN_PICTURES),
        h('button', { class: 'primary', onclick: () => runScreenSteps(SCREEN_PICTURES) }, 'Start pictures')),
      card('3. Clear burn', 'Seen a mark? Moving colours clear a temporary one in a few minutes. A permanent one stays.',
        h('div', { class: 'burnpreview' }, h('div', { class: 'burnmove strips' })),
        h('button', { class: 'primary', onclick: startBurn }, 'Start moving colours'), result)),
    leds.length ? h('div', { class: 'section' }, h('h4', {}, 'Brightness (test at full)'), ...leds.map((l) => {
      const slider = h('input', { type: 'range', min: 5, max: 100, value: Math.round(l.value / l.max * 100) });
      slider.addEventListener('input', () => api('/api/backlight', { method: 'POST', body: { name: l.name, percent: +slider.value } }));
      return slider;
    })) : h('p', { class: 'muted' }, 'Set the brightness to full with the keyboard first.'),
    h('div', { class: 'section' }, h('h4', {}, 'What did you see?'), chips),
    h('div', { class: 'section' }, h('h4', {}, 'Screen grade'), gradeChips));
  const save = () => { S.grade.defects = [...new Set([...S.grade.defects.filter((d) => !SCREEN_DEFECTS.includes(d)), ...defects])]; };
  const ref = openModal({ title: 'Screen test', body, onClose: save });
  ref.el.append(h('div', { class: 'mf' }, verdictButtons('screen', () => { save(); return [S.grade.screen && `Screen grade ${S.grade.screen}`, [...defects].join(', ') || 'no defects'].filter(Boolean).join(' · '); }, ref)));
};

// ---------------- Camera ----------------
// The rear camera delivers NV12: a brightness plane, then a half-size colour plane.
function drawNv12(canvas, raw, w, hgt) {
  canvas.width = w; canvas.height = hgt;
  const ctx = canvas.getContext('2d'), img = ctx.createImageData(w, hgt), out = img.data;
  for (let y = 0, o = 0; y < hgt; y++) for (let x = 0; x < w; x++, o += 4) {
    const c = w * hgt + (y >> 1) * w + (x & ~1), Y = raw[y * w + x], u = raw[c] - 128, v = raw[c + 1] - 128;
    out[o] = Y + 1.402 * v; out[o + 1] = Y - 0.344 * u - 0.714 * v; out[o + 2] = Y + 1.772 * u; out[o + 3] = 255;
  }
  ctx.putImageData(img, 0, 0);
}

TESTS.camera = async () => {
  const video = h('video', { autoplay: true, playsinline: true, muted: true });
  const list = h('div', { class: 'chips' });
  const info = h('p', { class: 'muted' }, 'Looking for cameras…');
  const extra = h('div');
  let stream = null, cams = [], rear = '';
  const stop = () => { if (stream) stream.getTracks().forEach((t) => t.stop()); stream = null; };
  const start = async (id) => {
    stop();
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: { deviceId: { exact: id }, width: { ideal: 1920 } } });
      video.srcObject = stream;
      const s = stream.getVideoTracks()[0].getSettings();
      const at = cams.findIndex((c) => c.deviceId === id);
      info.textContent = `Showing ${camName(cams[at], at)} at ${s.width}×${s.height}`;
    } catch (e) { info.textContent = 'Camera failed to start: ' + e.message; }
  };
  const camName = (c, n) => (c?.label || '').replace(/\s*\([0-9a-f]{4}:[0-9a-f]{4}\)/i, '').replace(/_/g, ' ') || `Camera ${n + 1}`;
  const ref = openModal({ title: 'Camera test', body: h('div', {}, info, list, video, extra), onClose: stop });
  ref.el.append(h('div', { class: 'mf' }, verdictButtons('camera', () => `${cams.length} camera(s): ${cams.map(camName).join(', ')}` + (rear ? ` · Rear camera: ${rear}` : ''), ref)));
  // A rear camera wired to the Intel imaging chip gives a picture only with the Windows driver.
  api('/api/cameras').then((c) => {
    if (!c.windows_only) return;
    rear = 'not tested';
    const chips = h('div', { class: 'chips' });
    const draw = () => chips.replaceChildren(...['works in Windows', 'does not work in Windows', 'not tested'].map((x) => h('button', { class: rear === x ? 'on' : '', onclick: () => { rear = x; draw(); } }, x[0].toUpperCase() + x.slice(1))));
    draw();
    const saved = h('p', { class: 'muted' });
    const save = h('button', { onclick: async () => {
      save.disabled = true; saved.textContent = 'Saving…';
      try {
        const r = await api('/api/cameras/details', { method: 'POST' });
        saved.textContent = `Saved ${r.file} (${r.where}).` + (r.persistent ? '' : ' This is not on the pen drive and is lost at shutdown.');
      } catch (_) { saved.textContent = 'Saving did not work. Try again.'; }
      save.disabled = false;
    } }, 'Save camera details');
    const picture = h('canvas', { class: 'rearpic', hidden: true }), rearText = h('p', { class: 'muted' });
    const tryRear = h('button', { class: 'primary', onclick: async () => {
      tryRear.disabled = true;
      let j;
      try {
        j = await api('/api/jobs/rear_camera', { method: 'POST', body: {} });
        while (j.status === 'running') { rearText.textContent = j.message; await new Promise((r) => setTimeout(r, 500)); j = await api(`/api/jobs/${j.id}`); }
        if (j.result?.verdict !== 'good') throw new Error(j.result?.error || j.message);
        const raw = new Uint8Array(await (await fetch('/api/cameras/rear.nv12')).arrayBuffer());
        drawNv12(picture, raw, j.result.width, j.result.height);
        picture.hidden = false; rear = 'works in Pulse';
        rearText.textContent = 'This picture comes from the rear camera. Press the button again for a new one.';
      } catch (e) { rearText.textContent = `${e.message} Press Save camera details and send the file, so it can be fixed.`; }
      tryRear.disabled = false;
    } }, 'Try the rear camera');
    const rearCard = c.rear ? h('div', { class: 'card' }, h('div', { class: 'cardhead' }, h('h4', {}, 'Rear camera'), h('span', { class: 'tag' }, 'Experimental')),
      h('p', {}, 'Pulse has test drivers for this model. The wiring comes from two similar tablets, not from Panasonic, so there is a small risk for the camera. Try it on a unit that you can spare first.'),
      c.rear.secure_boot ? h('p', { class: 'warnc' }, 'Secure Boot is on and blocks these drivers. Turn it off in the BIOS setup for this test, then turn it on again.') : tryRear, rearText, picture) : null;
    extra.replaceChildren(rearCard || '', h('div', { class: 'card warnbox' }, h('b', {}, c.rear ? 'Other way: test the rear camera in Windows' : 'This unit has a camera that Pulse cannot show yet'),
      h('p', {}, `Usually the rear camera. It is wired to the Intel imaging chip${c.windows_only.sensors.length ? ` (sensor ${c.windows_only.sensors.join(', ')})` : ''}${c.rear ? '. ' : ", and Pulse does not know this model's wiring yet. "}A missing picture here is not a fault.`),
      h('p', {}, 'To test it: start Windows, open the Camera app and tap the switch camera button. Then pick the result:'), chips,
      h('p', {}, 'To help add this camera to Pulse, save its details to the pen drive. No personal data is included.'), save, saved));
  }).catch(() => {});
  try {
    const tmp = await navigator.mediaDevices.getUserMedia({ video: true });  // unlocks device labels
    tmp.getTracks().forEach((t) => t.stop());
  } catch (_) {}
  cams = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === 'videoinput');
  if (!cams.length) { info.textContent = 'No camera that works in Pulse was found.'; video.remove(); return; }
  cams.forEach((c, n) => list.append(h('button', { onclick: () => start(c.deviceId) }, camName(c, n))));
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
  const vol = h('input', { type: 'range', min: 0, max: 100, value: 70, 'aria-label': 'Volume' });
  const volText = h('span', { class: 'muted' }, '70%');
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
    h('p', { class: 'small muted' }, 'Headphone jack: plug headphones in and play the sound again. Listen for crackle or buzzing, and check that left and right are on the correct sides.'));
  const ref = openModal({ title: 'Sound test', body, onClose: () => { alive = false; clearInterval(timer); if (current) api(`/api/jobs/${current.id}/cancel`, { method: 'POST' }).catch(() => {}); } });
  ref.el.append(h('div', { class: 'mf' }, verdictButtons('audio', () => `Speakers ${spoke ? 'played' : 'not played'}${micResult ? '; microphone: ' + micResult.verdict : ''}`, ref)));
};

// ---------------- Ports ----------------
const PORT_ICONS = {
  usb: '<path d="M12 3v14M12 17a2 2 0 1 0 0 4 2 2 0 0 0 0-4zM8 7l4-4 4 4M7 10v3l5 3M17 9v3l-5 3"/>',
  usbc: '<rect x="3" y="8" width="18" height="8" rx="4"/><path d="M7 12h10"/>',
  ethernet: '<path d="M4 4h16v13h-4v3H8v-3H4zM8 8v3M11 8v3M13 8v3M16 8v3"/>',
  video: '<path d="M3 8h18v5l-3 4H6l-3-4zM7 11h10"/>',
  sd: '<path d="M7 3h10a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V7zM10 6v3M13 6v3"/>',
  jack: '<path d="M4 15v-3a8 8 0 0 1 16 0v3M4 15h3v5H5a1 1 0 0 1-1-1zM20 15h-3v5h2a1 1 0 0 0 1-1z"/>',
  smartcard: '<rect x="3" y="6" width="18" height="12" rx="2"/><rect x="6" y="10" width="5" height="4"/>',
  serial: '<path d="M3 8h18l-2 8H5zM8 11h.01M12 11h.01M16 11h.01M10 13.5h.01M14 13.5h.01"/>',
};
TESTS.ports = () => {
  const manual = new Set();
  let data = { ports: [] }, alive = true;
  const grid = h('div', { class: 'portgrid' }), head = h('div', { class: 'kbprog' }), count = h('div', { class: 'portcount' });
  const isOk = (p) => p.ok || manual.has(p.id);
  const send = async (path, body) => { try { data = await api(path, { method: 'POST', body }); S.ports = data; } catch (_) { return; } if (alive) draw(); };
  const fix = (body) => send('/api/ports/correct', body);
  const draw = () => {
    const ok = data.ports.filter(isOk).length;
    head.replaceChildren(h('b', { class: 'kbcount' }, `${ok} of ${data.ports.length} ports work`),
      h('div', { class: 'meter2' }, h('i', { style: `width:${data.ports.length ? ok / data.ports.length * 100 : 0}%` })));
    count.replaceChildren(h('div', {}, h('b', {}, 'How many normal USB ports does this unit have?'),
      h('div', { class: 'small muted' }, data.usb_corrected ? 'Set by you and remembered for this model.' : 'Laptops often report this wrong. Count them, and Pulse remembers it for this model.')),
      h('div', { class: 'stepper' }, h('button', { 'aria-label': 'One less', disabled: data.usb_count <= 0, onclick: () => fix({ usb: data.usb_count - 1 }) }, '−'), h('b', {}, data.usb_count ?? '…'),
        h('button', { 'aria-label': 'One more', onclick: () => fix({ usb: data.usb_count + 1 }) }, '+')),
      data.hidden ? h('button', { class: 'ghost', onclick: () => fix({ show_all: true }) }, `Show ${plural(data.hidden, 'removed port')}`) : '');
    grid.replaceChildren(...data.ports.map((p) => h('div', { class: 'port' + (isOk(p) ? ' ok' : '') + (p.manual ? ' manual' : ''), 'data-id': p.id,
      onclick: p.manual ? () => { manual.has(p.id) ? manual.delete(p.id) : manual.add(p.id); draw(); } : null },
      h('span', { class: 'ico', html: `<svg viewBox="0 0 24 24" aria-hidden="true">${PORT_ICONS[p.kind] || PORT_ICONS.usb}</svg>` }),
      h('div', {}, h('div', { class: 'pname' }, p.name), h('div', { class: 'pdetail' }, p.detail)),
      isOk(p) || p.kind === 'usb' ? h('span', { class: 'state' }, isOk(p) ? '✓ Works' : 'Waiting')
        : h('div', { class: 'pside' }, h('span', { class: 'state' }, p.manual ? 'Tap when OK' : 'Waiting'),
          h('button', { class: 'plain', onclick: (e) => { e.stopPropagation(); fix({ hide: p.id }); } }, 'Not on this unit')))));
  };
  const load = async () => { let d; try { d = await api('/api/ports'); } catch (_) { return; } if (!alive || pressing) return; S.ports = data = d; draw(); };
  load();
  const timer = setInterval(load, 1200);
  const body = h('div', {},
    h('p', { class: 'muted' }, 'Move a USB stick from port to port. Each port turns green once it works and stays green. USB ports are numbered in the order you test them.'),
    head, grid, count);
  const ref = openModal({ title: 'Ports test', body, onClose: () => { alive = false; clearInterval(timer); } });
  ref.el.append(h('div', { class: 'mf' }, verdictButtons('ports', () => {
    const missing = data.ports.filter((p) => !isOk(p)).map((p) => p.name);
    return `${data.ports.length - missing.length} of ${data.ports.length} work` + (missing.length ? ` · not tested: ${missing.join(', ')}` : '');
  }, ref, [h('button', { onclick: () => { manual.clear(); send('/api/ports/reset'); } }, 'Start again')])));
};

// ---------------- Wireless ----------------
const bars = (dbm) => (dbm == null ? '' : dbm > -55 ? 'strong' : dbm > -70 ? 'good signal' : 'weak');
TESTS.radios = () => {
  const results = {};
  let alive = true;
  const radio = (key, title, fmt) => {
    const state = h('span', { class: 'state' }), out = h('div', { class: 'rbody' });
    const card = h('div', { class: 'radio' }, h('div', { class: 'cardhead' }, h('h4', {}, title), state), out);
    const run = async () => {
      card.className = 'radio busy'; state.textContent = 'Checking…'; out.replaceChildren(h('p', { class: 'muted' }, 'Up to 30 seconds'));
      let r;
      try { r = await api(`/api/radios/${key}`); } catch (e) { r = { ok: false, error: 'The check did not run.' }; }
      if (!alive) return;
      results[key] = r;
      const absent = !r.ok && /no .*(detected|found|data)/i.test(r.error || '');
      card.className = 'radio ' + (r.ok ? 'ok' : absent ? 'absent' : 'bad');
      state.textContent = r.ok ? '✓ Works' : absent ? 'Not found' : 'Problem';
      out.replaceChildren(r.ok ? fmt(r) : h('p', { class: 'muted' }, absent ? 'None detected. Fine if this unit does not have it.' : r.error || 'Failed'),
        h('button', { class: 'ghost', onclick: run }, 'Check again'));
    };
    run();
    return card;
  };
  const list = (rows) => h('ul', { class: 'rlist' }, rows.map(([a, b]) => h('li', {}, h('span', {}, a), h('span', { class: 'muted' }, b))));
  const body = h('div', {},
    S.summary.rfkill.some((r) => r.hard_blocked) ? h('div', { class: 'card warnbox' }, 'Wireless is switched off by a switch or the BIOS. Turn it on, then check again.') : null,
    h('div', { class: 'radiogrid' },
      radio('wifi', 'Wi-Fi', (r) => h('div', {}, h('p', {}, `${r.count} networks found`), list((r.networks || []).slice(0, 4).map((n) => [n.ssid, bars(n.signal)])))),
      radio('bluetooth', 'Bluetooth', (r) => h('div', {}, h('p', {}, r.count ? `${r.count} devices nearby` : 'Adapter works. No devices nearby.'),
        list((r.devices || []).filter((d) => d.name && !/^[0-9A-F-]{17}$/i.test(d.name)).slice(0, 4).map((d) => [d.name, ''])))),
      radio('wwan', 'Mobile data', (r) => h('div', {}, ...(r.modems || []).map((m) => list([['Modem', m.model || 'Found'], ['SIM card', m.sim ? 'Inserted' : 'None'],
        ['IMEI', m.imei || '—'], ['Signal', m.signal_pct != null ? `${m.signal_pct}%` : '—']])))),
      radio('gps', 'GPS', (r) => h('div', {}, ...r.receivers.map((g) => h('div', {}, list([
        ['GPS chip', g.chip], ['Where', g.where], g.firmware && ['Firmware', g.firmware],
        ['Receiver', g.silent ? 'Found, but sends no data' : 'Sending data'],
        ['Satellites in view', g.systems.join(', ') || String(g.satellites)],
        ['Used for the position', String(g.used)],
        g.best_signal && ['Best signal', `${g.best_signal} dB (${g.best_signal >= 35 ? 'good' : g.best_signal >= 25 ? 'fair' : 'weak'})`],
        ['Position', g.fix && g.lat != null ? `${g.lat}, ${g.lon}` : 'Not yet'],
        g.fix && g.altitude_m && ['Height', `${g.altitude_m} m`], g.utc && ['Satellite time', g.utc],
      ].filter(Boolean)))),
        h('p', { class: 'muted small' }, r.receivers.some((g) => g.fix) ? 'The position comes from satellites through this chip, not from Wi-Fi.'
          : 'A position needs a view of the sky and can take a few minutes. It only comes from satellites through this chip, never from Wi-Fi.')))));
  const ref = openModal({ title: 'Wireless test', body, onClose: () => { alive = false; } });
  const label = { wifi: 'Wi-Fi', bluetooth: 'Bluetooth', wwan: 'Mobile data', gps: 'GPS' };
  ref.el.append(h('div', { class: 'mf' }, verdictButtons('radios', () => Object.entries(results).map(([k, r]) => `${label[k]} ${r.ok ? 'works' : 'not working'}`).join(' · '), ref)));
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
  const tag = h('input', { type: 'text', placeholder: 'Unit or order number (optional, helps you find it later)', value: G.tag || '' });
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
    h('div', { class: 'section' }, h('h4', {}, 'Unit number, tech and notes'), tag, h('div', { style: 'height:8px' }), tech, h('div', { style: 'height:8px' }), notes),
    h('div', { class: 'section' }, h('h4', {}, 'Test results'), summaryTbl), out);
  const sync = () => { G.tag = tag.value.trim(); G.tech = tech.value; G.notes = notes.value; };
  const ref = openModal({ title: 'Grade & save report', body, onClose: sync });
  const saveBtn = h('button', { class: 'primary', onclick: async () => {
    sync(); saveBtn.disabled = true;
    try {
      const r = await api('/api/report', { method: 'POST', body: { results: autoResults(), grade: G, components: S.parts.filter((x) => x.pn || x.sn) } });
      out.replaceChildren(h('p', { class: r.persistent ? 'good' : 'bad' }, `Saved ${r.file} to ${r.where}.` + (r.persistent ? ' To look up any unit later, open FIND-A-UNIT.html in the REPORTS folder.' : ' Plug in a USB stick and save again to keep it.')));
    } catch (e) { out.replaceChildren(h('p', { class: 'bad' }, 'Save failed: ' + e.message)); }
    saveBtn.disabled = false;
  } }, 'Save report');
  ref.el.append(h('div', { class: 'mf' }, h('span', { class: 'muted small grow' }, 'Saving a report is optional: grades are kept on screen until shutdown.'), saveBtn));
};
