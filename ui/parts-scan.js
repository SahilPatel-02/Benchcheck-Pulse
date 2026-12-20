// Scan a QR code (or type / USB-scan a label) to record the serial number (SN) and part number (PN)
// of one component, e.g. a RAM stick or the battery. Needs ui/vendor/jsQR.js (QR decoder, Apache-2.0).
// parsePartCode() is plain code with no screen access, so it is also tested with Node (tests/js).
'use strict';

// ---------- reading SN / PN out of whatever text the QR code holds ----------
const SN_LABELS = ['serial number', 'serial no.', 'serial no', 'serial_number', 'serialnumber', 'seriennummer', 'serial', 's/n', 'sn', 'ser', 's.n.'];
const PN_LABELS = ['part number', 'part no.', 'part no', 'part_number', 'partnumber', 'teilenummer', 'mfr part', 'mpn', 'dpn', 'part', 'p/n', 'pn', 'p.n.'];

function labelRegex(labels) {
  const alt = [...labels].sort((a, b) => b.length - a.length).map((l) => l.replace(/[.*+?^${}()|[\]\\\/]/g, '\\$&')).join('|');
  // label, optional separator, then the value (letters, digits and . _ / -), at least 3 characters
  return new RegExp(`(?:^|[^A-Za-z0-9])(?:${alt})\\s*[:=#]?\\s*["']?([A-Za-z0-9][A-Za-z0-9._/\\-]{2,})`, 'i');
}
const SN_RE = labelRegex(SN_LABELS), PN_RE = labelRegex(PN_LABELS);

function pick(obj, names) {
  for (const k of Object.keys(obj)) {
    if (names.includes(k.toLowerCase().replace(/[\s\-]/g, '_')) && obj[k] != null && String(obj[k]).trim()) return String(obj[k]).trim();
  }
  return '';
}

function parsePartCode(text) {
  const raw = String(text || '').trim();
  const out = { raw, sn: '', pn: '', how: '' };
  if (!raw) return out;
  const snKeys = ['sn', 's/n', 'serial', 'serial_number', 'serialnumber', 'serialno', 'serial_no', 'ser'];
  const pnKeys = ['pn', 'p/n', 'part', 'part_number', 'partnumber', 'partno', 'part_no', 'mpn', 'dpn'];

  // 1. JSON, e.g. {"sn":"ABC123","pn":"XYZ-9"}
  if (raw[0] === '{') {
    try {
      const j = JSON.parse(raw);
      out.sn = pick(j, snKeys); out.pn = pick(j, pnKeys);
      if (out.sn || out.pn) { out.how = 'JSON'; return out; }
    } catch (_) { /* not JSON */ }
  }
  // 2. A web address with ?sn=...&pn=...
  if (/^https?:\/\//i.test(raw)) {
    try {
      const u = new URL(raw);
      const q = {}; u.searchParams.forEach((v, k) => { q[k] = v; });
      out.sn = pick(q, snKeys); out.pn = pick(q, pnKeys);
      if (out.sn || out.pn) { out.how = 'web address'; return out; }
    } catch (_) { /* ignore */ }
  }
  // 3. GS1 style, e.g. (01)00012345678905(21)SERIAL123(240)PARTNO
  const ai = {}; raw.replace(/\((\d{2,4})\)([^(]+)/g, (_, k, v) => { ai[k] = v.trim(); return ''; });
  if (ai['21'] || ai['240']) {
    out.sn = ai['21'] || ''; out.pn = ai['240'] || ai['01'] || '';
    out.how = 'GS1'; return out;
  }
  // 4. Labels in the text: "SN: ABC123 PN: XYZ-9", "S/N ABC123", "Serial Number: ...", one per line or on one line
  const sn = raw.match(SN_RE), pn = raw.match(PN_RE);
  if (sn) out.sn = sn[1];
  if (pn) out.pn = pn[1];
  if (out.sn || out.pn) { out.how = 'labels'; return out; }
  return out;   // nothing recognised: the tech picks which field the text belongs to
}

// ---------- which part is it? ----------
function partChoices() {
  const out = [];
  const sys = S.summary?.system;
  for (const m of sys?.memory?.modules || []) out.push(`RAM ${m.slot}${m.size ? ` (${m.size})` : ''}`);
  if (!(sys?.memory?.modules || []).length) out.push('RAM module');
  for (const p of S.summary?.battery?.packs || []) out.push(`Battery ${p.name}`);
  for (const d of S.storage?.drives || []) out.push(`Drive ${d.device}`);
  out.push('Screen / display', 'Keyboard', 'Motherboard', 'CPU', 'Wi-Fi card', 'Charger', 'Other');
  return [...new Set(out)];
}

// ---------- the scanner window ----------
function scanPartDialog(onSaved) {
  const video = h('video', { autoplay: true, playsinline: true, muted: true, class: 'scanvideo' });
  const canvas = document.createElement('canvas');
  const status = h('p', { class: 'muted' }, 'Starting the camera…');
  const camList = h('div', { class: 'chips' });
  const result = h('div');
  let stream = null, running = false, cams = [];

  const stop = () => { running = false; if (stream) stream.getTracks().forEach((t) => t.stop()); stream = null; };

  const found = (text) => {
    const p = parsePartCode(text);
    const sn = h('input', { type: 'text', value: p.sn, placeholder: 'Serial number (SN)' });
    const pn = h('input', { type: 'text', value: p.pn, placeholder: 'Part number (PN)' });
    const part = h('select', {}, ...partChoices().map((c) => h('option', { value: c }, c)));
    const raw = h('pre', { class: 'out' }, p.raw);
    const note = p.how ? `Read the ${p.how}.` : 'This code has no labels, so choose where the text belongs.';
    result.replaceChildren(
      h('p', { class: p.sn || p.pn ? 'good' : 'warnc' }, `QR code read. ${note}`), raw,
      h('div', { class: 'row-btns' }, h('button', { onclick: () => { sn.value = p.raw; } }, 'Use the text as SN'), h('button', { onclick: () => { pn.value = p.raw; } }, 'Use the text as PN')),
      kv([['Part', part], ['Serial number', sn], ['Part number', pn]]),
      h('div', { class: 'row-btns' },
        h('button', { class: 'pass', onclick: () => {
          S.components.push({ part: part.value, sn: sn.value.trim(), pn: pn.value.trim(), raw: p.raw, when: new Date().toLocaleTimeString() });
          result.replaceChildren(h('p', { class: 'good' }, `Saved ${part.value}. Scan another part, or close this window.`));
          running = true; loop(); if (onSaved) onSaved();
        } }, 'Save this part'),
        h('button', { onclick: () => { result.replaceChildren(); running = true; loop(); } }, 'Scan again')));
    result.scrollIntoView({ block: 'nearest' });
  };

  const loop = () => {
    if (!running || !stream) return;
    if (video.readyState >= 2 && video.videoWidth) {
      const scale = Math.min(1, 960 / video.videoWidth);
      canvas.width = Math.round(video.videoWidth * scale); canvas.height = Math.round(video.videoHeight * scale);
      const ctx = canvas.getContext('2d', { willReadFrequently: true });
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
      const img = ctx.getImageData(0, 0, canvas.width, canvas.height);
      const code = jsQR(img.data, img.width, img.height, { inversionAttempts: 'attemptBoth' });
      if (code && code.data) { running = false; status.textContent = 'Code found.'; found(code.data); return; }
    }
    setTimeout(loop, 120);
  };

  const start = async (id) => {
    stop();
    try {
      stream = await navigator.mediaDevices.getUserMedia({ video: id ? { deviceId: { exact: id }, width: { ideal: 1280 }, height: { ideal: 720 } }
        : { facingMode: 'environment', width: { ideal: 1280 }, height: { ideal: 720 } } });
      video.srcObject = stream;
      status.textContent = 'Hold the QR label 15-25 cm from the camera, steady and well lit, until it is read.';
      running = true; loop();
    } catch (e) { status.textContent = 'The camera could not start: ' + e.message + '. You can still type the numbers below.'; }
    try {
      cams = (await navigator.mediaDevices.enumerateDevices()).filter((d) => d.kind === 'videoinput');
      camList.replaceChildren(...cams.map((c, i) => h('button', { onclick: () => start(c.deviceId) }, c.label || `Camera ${i + 1}`)));
    } catch (_) { /* no list */ }
  };

  // Typing, or a USB barcode/QR scanner (it types the text and presses Enter)
  const typed = h('input', { type: 'text', placeholder: 'Or type / scan here, then press Enter' });
  typed.addEventListener('keydown', (e) => { if (e.key === 'Enter' && typed.value.trim()) { running = false; found(typed.value); typed.value = ''; } });

  const body = h('div', {}, status, video, camList, h('div', { class: 'section' }, h('h4', {}, 'Type or USB scanner'), typed), result);
  openModal({ title: 'Scan a part QR code', body, onClose: stop });
  start();
}

if (typeof module !== 'undefined') module.exports = { parsePartCode };
