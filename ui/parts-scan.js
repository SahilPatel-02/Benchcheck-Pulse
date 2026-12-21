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
  // 3b. BootPulse's own labels: "P/N:CF-54J0527VM-S/N:8KTTA82662". The part number may itself contain
  //     dashes, so the text is cut at each "P/N:" / "S/N:" tag (a colon or = must follow the tag).
  const tag = /(^|[\s\-_|;,])(p\/n|s\/n|pn|sn|part number|part no|serial number|serial no|serial)\s*[:=]\s*/gi;
  const marks = []; let m;
  while ((m = tag.exec(raw))) marks.push({ key: m[2].toLowerCase(), start: m.index + m[1].length, end: tag.lastIndex });
  if (marks.length) {
    marks.forEach((mk, i) => {
      const value = raw.slice(mk.end, i + 1 < marks.length ? marks[i + 1].start : raw.length).replace(/[\s\-_|;,]+$/, '').trim();
      if (!value) return;
      const isSn = mk.key === 's/n' || mk.key === 'sn' || mk.key.startsWith('serial');
      if (isSn && !out.sn) out.sn = value; else if (!isSn && !out.pn) out.pn = value;
    });
    if (out.sn || out.pn) { out.how = 'labels'; return out; }
  }
  // 4. Labels in the text: "SN: ABC123 PN: XYZ-9", "S/N ABC123", "Serial Number: ...", one per line or on one line
  const sn = raw.match(SN_RE), pn = raw.match(PN_RE);
  if (sn) out.sn = sn[1];
  if (pn) out.pn = pn[1];
  if (out.sn || out.pn) { out.how = 'labels'; return out; }
  return out;   // nothing recognised: the tech picks which field the text belongs to
}

// ---------- the scanner window ----------
// scanPartDialog(onSaved, row): scan (or type) one code and put its numbers into `row`
// (one entry of S.parts: {part, pn, sn}). Without `row` the tech chooses which part it belongs to.
function scanPartDialog(onSaved, row) {
  const video = h('video', { autoplay: true, playsinline: true, muted: true, class: 'scanvideo' });
  const canvas = document.createElement('canvas');
  const status = h('p', { class: 'muted' }, 'Starting the camera…');
  const camList = h('div', { class: 'chips' });
  const result = h('div');
  let stream = null, running = false, cams = [], ref = null;

  const stop = () => { running = false; if (stream) stream.getTracks().forEach((t) => t.stop()); stream = null; };

  const found = (text) => {
    const p = parsePartCode(text);
    const sn = h('input', { type: 'text', value: p.sn, placeholder: 'Serial number (S/N)' });
    const pn = h('input', { type: 'text', value: p.pn, placeholder: 'Part number (P/N)' });
    const part = row ? null : h('select', {}, ...S.parts.map((c, i) => h('option', { value: i }, c.part)));
    const note = p.how ? `Read the ${p.how}.` : 'This code has no labels, so choose where the text belongs.';
    result.replaceChildren(
      h('p', { class: p.sn || p.pn ? 'good' : 'warnc' }, `QR code read. ${note}`), h('pre', { class: 'out' }, p.raw),
      h('div', { class: 'row-btns' }, h('button', { onclick: () => { sn.value = p.raw; } }, 'Use the text as S/N'), h('button', { onclick: () => { pn.value = p.raw; } }, 'Use the text as P/N')),
      kv([row ? ['Part', row.part] : ['Part', part], ['Part number (P/N)', pn], ['Serial number (S/N)', sn]]),
      h('div', { class: 'row-btns' },
        h('button', { class: 'pass', onclick: () => {
          const target = row || S.parts[Number(part.value)];
          target.pn = pn.value.trim(); target.sn = sn.value.trim();
          if (onSaved) onSaved();
          if (row) { ref.close(); return; }
          result.replaceChildren(h('p', { class: 'good' }, `Saved ${target.part}. Scan another part, or close this window.`));
          running = true; loop();
        } }, 'Save'),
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
  ref = openModal({ title: row ? `Scan: ${row.part}` : 'Scan a part QR code', body, onClose: stop });
  start();
}

if (typeof module !== 'undefined') module.exports = { parsePartCode };
