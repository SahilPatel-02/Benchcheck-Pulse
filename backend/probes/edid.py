"""Reads EDID: the data block in which a screen describes itself (maker, size, refresh rate)."""
import re
import struct

MAKERS = {"AUO": "AU Optronics", "BOE": "BOE", "CMN": "Innolux", "INX": "Innolux", "CSO": "CSOT", "CSW": "CSOT", "LGD": "LG Display",
          "LPL": "LG Display", "SDC": "Samsung Display", "SEC": "Samsung", "SHP": "Sharp", "IVO": "InfoVision", "TMX": "Tianma", "TMA": "Tianma",
          "MEI": "Panasonic", "PAN": "Panasonic", "LEN": "Lenovo", "NCP": "NCP", "JDI": "Japan Display", "KDB": "KD", "HSD": "HannStar"}

# A screen does not say whether it is IPS or TN, but most makers put it in the panel's model number.
# Only patterns that are certain are listed. Anything else gives no answer instead of a guess.
PANEL_TYPES = [
    (r"\bATNA\d\d", "OLED"),                                   # Samsung
    (r"\b[BG]\d{3}[A-Z]A[A-Z]\d\d", "IPS"),                     # AU Optronics: size, resolution, A = wide view
    (r"\b[BG]\d{3}[A-Z]T[A-Z]\d\d", "TN"),                      # ... T = TN
    (r"\bLP\d{3}[A-Z0-9]{3}[ -]?\(?S[A-Z]", "IPS"),             # LG Display: S or T after the dash
    (r"\bLP\d{3}[A-Z0-9]{3}[ -]?\(?T[A-Z]", "TN"),
    (r"\bN\d{3}HC[A-Z]", "IPS"), (r"\bN\d{3}(HG|BG)[A-Z]", "TN"),   # Innolux
    (r"\bN[VES]\d{3}[A-Z0-9]{3}", "IPS"), (r"\bNT\d{3}[A-Z0-9]{3}", "TN"),  # BOE (its wide-view type is called ADS)
    (r"\bM\d{3}NWF", "IPS"),                                   # InfoVision
]


def panel_type(*texts) -> str:
    """"IPS", "TN", "OLED", or "" when the model number does not tell."""
    for pattern, kind in PANEL_TYPES:
        if any(re.search(pattern, t or "") for t in texts):
            return kind
    return ""


def _detailed(b):
    """An 18-byte detailed timing -> (width, height, refresh in Hz), or None."""
    clock = struct.unpack_from("<H", b)[0] * 10_000
    if not clock:
        return None
    w, hb = b[2] | (b[4] & 0xF0) << 4, b[3] | (b[4] & 0x0F) << 8
    h, vb = b[5] | (b[7] & 0xF0) << 4, b[6] | (b[7] & 0x0F) << 8
    return (w, h, clock / ((w + hb) * (h + vb))) if w and h else None


def _displayid(b):
    """Timings in a DisplayID extension block. Fast laptop screens list their high refresh rates here."""
    out, i, end = [], 5, min(5 + b[2], 126)
    while i + 3 <= end:
        tag, size = b[i], b[i + 2]
        if tag == 0 and size == 0:
            break
        if tag in (0x03, 0x22):                         # detailed timings, version 1 and version 2
            for k in range(i + 3, min(i + 3 + size, end) - 19, 20):
                clock = (int.from_bytes(b[k:k + 3], "little") + 1) * (10_000 if tag == 0x03 else 1000)
                w, hb = (struct.unpack_from("<H", b, k + n)[0] + 1 for n in (4, 6))
                h, vb = (struct.unpack_from("<H", b, k + n)[0] + 1 for n in (12, 14))
                out.append((w, h, clock / ((w + hb) * (h + vb))))
        i += 3 + size
    return out


def parse(data: bytes) -> dict:
    """{} when the data is damaged. Values that the screen does not give are None or ''."""
    if len(data) < 128 or data[:8] != b"\0\xff\xff\xff\xff\xff\xff\0" or sum(data[:128]) % 256:
        return {}
    code = data[8] << 8 | data[9]
    maker = "".join(chr(64 + (code >> n & 31)) for n in (10, 5, 0))
    modes, texts, name, top = [], [], "", None
    for i in range(54, 126, 18):
        b = data[i:i + 18]
        if b[0] or b[1]:
            modes.append(_detailed(b))
            continue
        text = b[5:].split(b"\n")[0].decode("ascii", "replace").strip()
        if b[3] == 0xFE and text.isprintable():
            texts.append(text)
        elif b[3] == 0xFC:
            name = text
        elif b[3] == 0xFD:
            top = b[6] + (255 if b[4] & 2 else 0)
    first = data[54:72]
    mm = (first[12] | (first[14] & 0xF0) << 4, first[13] | (first[14] & 0x0F) << 8) if modes and modes[0] else (0, 0)
    if min(mm) < 50:
        mm = (data[21] * 10, data[22] * 10)
    for start in range(128, len(data) - 127, 128):
        b = data[start:start + 128]
        if b[0] == 0x02 and b[2] >= 4:
            modes += [_detailed(b[k:k + 18]) for k in range(b[2], 110, 18)]
        elif b[0] == 0x70:
            modes += _displayid(b)
    modes = [m for m in modes if m and 20 <= m[2] <= 600]
    native = modes[0][:2] if modes else None
    rates = [m[2] for m in modes if m[:2] == native]
    digital = data[20] & 0x80
    bits = {1: 6, 2: 8, 3: 10, 4: 12}.get(data[20] >> 4 & 7) if digital and data[19] >= 4 else None
    return {"maker": MAKERS.get(maker, maker), "model": name or (texts[-1] if texts else ""), "bits": bits, "type": panel_type(name, *texts),
            "inches": round((mm[0] ** 2 + mm[1] ** 2) ** 0.5 / 25.4, 1) if min(mm) else None,
            "hz": round(max(rates)) if rates else top, "made": 1990 + data[17] if data[17] > 10 and data[16] != 0xFF else None}
