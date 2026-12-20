// Reads a JSON list of strings on stdin, prints the parsed {sn, pn, how} for each (used by tests/test_qr_scan.py).
const { parsePartCode } = require('../../ui/parts-scan.js');
let buf = '';
process.stdin.on('data', (c) => { buf += c; });
process.stdin.on('end', () => console.log(JSON.stringify(JSON.parse(buf).map((t) => { const p = parsePartCode(t); return { sn: p.sn, pn: p.pn, how: p.how }; }))));
