"""QR labels for the parts of a unit.

Every part (the unit itself, battery, RAM, drive, detachable keyboard...) gets a label whose QR
code holds one line:   P/N:<part number>-S/N:<serial number>
Scanning that label later (Parts screen, "Scan") fills the part number and serial number back in.
"""
import html
import io
import os
import re
import time

from . import report

_EMPTY = {"", "none", "unknown", "to be filled by o.e.m.", "default string", "not specified", "n/a", "0", "00000000",
          "system serial number", "system product name", "o.e.m.", "not applicable", "serial number", "part number"}


def clean(v) -> str:
    v = str(v or "").strip()
    return "" if v.lower() in _EMPTY else v


def label_text(pn: str, sn: str) -> str:
    """The text inside the QR code. Dashes and spaces are kept as typed."""
    return f"P/N:{clean(pn)}-S/N:{clean(sn)}"


def qr_svg(text: str) -> str:
    import qrcode
    import qrcode.image.svg
    qr = qrcode.QRCode(border=2, error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=10)
    qr.add_data(text)
    qr.make(fit=True)
    buf = io.BytesIO()
    qr.make_image(image_factory=qrcode.image.svg.SvgPathImage).save(buf)
    svg = buf.getvalue().decode("utf-8")
    return re.sub(r"^<\?xml[^>]*\?>\s*", "", svg)


def collect_parts(system: dict, battery: dict, storage: dict) -> list:
    """The parts the unit can tell us about, then the ones the tech fills in by hand."""
    dmi = system.get("dmi", {})
    parts = []

    def add(name, pn="", sn="", auto=True, note=""):
        parts.append({"part": name, "pn": clean(pn), "sn": clean(sn), "auto": auto and bool(clean(pn) or clean(sn)), "note": note})

    model = " ".join(x for x in (clean(dmi.get("sys_vendor")), clean(dmi.get("product_name"))) if x)
    add(f"Unit: {model}" if model else "Unit", dmi.get("product_sku") or dmi.get("product_name"), dmi.get("product_serial"))
    add("Motherboard", " ".join(x for x in (clean(dmi.get("board_name")), clean(dmi.get("board_version"))) if x), dmi.get("board_serial"))
    for i, m in enumerate(system.get("memory", {}).get("modules", []), 1):
        add(f"RAM {m.get('size', '')} (slot {i})", m.get("part"), m.get("serial"))
    packs = battery.get("packs", [])
    for i, p in enumerate(packs, 1):
        add("Battery" if len(packs) == 1 else f"Battery {i}", p.get("model"), p.get("serial"))
    for i, d in enumerate(storage.get("drives", []), 1):
        add(f"Drive {i}", d.get("model"), d.get("serial"))
    for name in ("Detachable keyboard", "Screen", "Charger", "Wi-Fi card"):
        add(name, auto=False)
    return parts


def sheet_html(unit: str, parts: list) -> str:
    """A page of labels to print (Ctrl+P) on a normal computer. Parts without any number are skipped."""
    cells = []
    for p in parts:
        pn, sn = clean(p.get("pn")), clean(p.get("sn"))
        if not (pn or sn):
            continue
        cells.append(f'<div class="l">{qr_svg(label_text(pn, sn))}<b>{html.escape(str(p.get("part", "")))}</b>'
                     f'<span>P/N {html.escape(pn) or "—"}</span><span>S/N {html.escape(sn) or "—"}</span></div>')
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Part labels</title><style>
body{{font:13px system-ui,sans-serif;margin:16px}} h1{{font-size:16px;margin:0 0 12px}}
.g{{display:grid;grid-template-columns:repeat(auto-fill,52mm);gap:4mm}}
.l{{border:1px solid #999;border-radius:3mm;padding:3mm;display:flex;flex-direction:column;gap:1mm;break-inside:avoid}}
.l svg{{width:36mm;height:36mm;align-self:center}} .l span{{font-family:monospace;font-size:11px;word-break:break-all}}
</style></head><body><h1>{html.escape(unit)} — part labels ({html.escape(time.strftime("%Y-%m-%d"))})</h1>
<div class="g">{"".join(cells)}</div></body></html>"""


def save_sheet(unit: str, parts: list, folder_name: str) -> dict:
    target = report.find_target()
    folder = os.path.join(target["dir"], folder_name)
    os.makedirs(folder, exist_ok=True)
    name = f"{folder_name}_labels_{time.strftime('%Y%m%d-%H%M%S')}.html"
    path = os.path.join(folder, name)
    with open(path, "w", encoding="utf-8") as f:
        f.write(sheet_html(unit, parts))
    if hasattr(os, "sync"):
        os.sync()
    return {"file": f"{folder_name}/{name}", "where": target["where"], "persistent": target["persistent"]}
