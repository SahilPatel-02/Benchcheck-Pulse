// node decode_rgba.js <raw RGBA file> <width> <height>: decodes a QR code with the bundled jsQR and prints its text.
const fs = require('fs');
const jsQR = require('../../ui/vendor/jsQR.js');
const [file, w, h] = process.argv.slice(2);
const data = new Uint8ClampedArray(fs.readFileSync(file));
const code = jsQR(data, +w, +h, { inversionAttempts: 'attemptBoth' });
console.log(JSON.stringify({ data: code ? code.data : null }));
