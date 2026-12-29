"""Builds the optional HTML report and saves it to the pen drive.

Where reports go, in order:
  1. the PULSEREPORT partition on the Pulse stick (made by build.sh)
  2. any other USB stick with a FAT/exFAT/NTFS partition
  3. /tmp/pulse-reports (lost at shutdown; the UI warns about this)
"""
import json
import os
import re
import time

from jinja2 import Environment, select_autoescape

from .util import live_medium_disk, parent_disk, run

LABEL = "PULSEREPORT"
FALLBACK = "/tmp/pulse-reports"


def _mount(dev: str, where: str):
    os.makedirs(where, exist_ok=True)
    if os.path.ismount(where):
        return where
    rc, _, _ = run(["mount", "-o", "rw,uid=0,gid=0", dev, where])
    return where if rc == 0 else None


def find_target():
    if os.path.exists(f"/dev/disk/by-label/{LABEL}"):
        mp = _mount(f"/dev/disk/by-label/{LABEL}", "/mnt/bcreports")
        if mp:
            return {"dir": os.path.join(mp, "REPORTS"), "where": "Pulse pen drive (PULSEREPORT)", "persistent": True}
    _, out, _ = run(["lsblk", "-J", "-o", "NAME,FSTYPE,LABEL,RM,TRAN,TYPE"])
    try:
        devs = json.loads(out or "{}").get("blockdevices", [])
    except json.JSONDecodeError:
        devs = []
    skip = live_medium_disk()
    for disk in devs:
        if disk.get("tran") != "usb" or disk["name"] == skip:
            continue
        for part in disk.get("children", []) or [disk]:
            if part.get("fstype") in ("vfat", "exfat", "ntfs") and parent_disk(part["name"]) != skip:
                mp = _mount(f"/dev/{part['name']}", f"/mnt/usb-{part['name']}")
                if mp:
                    return {"dir": os.path.join(mp, "REPORTS"), "persistent": True,
                            "where": f"USB stick {part.get('label') or part['name']}"}
    return {"dir": FALLBACK, "where": "temporary memory (NOT saved at shutdown)", "persistent": False}


TEMPLATE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>{{ dmi.product_name }} {{ dmi.product_serial }}</title>
<style>
 body{font:14px/1.45 system-ui,Segoe UI,Arial,sans-serif;margin:24px;color:#1b1f24;max-width:960px}
 h1{font-size:22px;margin:0} h2{font-size:16px;border-bottom:1px solid #ccd;padding-bottom:4px;margin-top:26px}
 table{border-collapse:collapse;width:100%} td,th{border:1px solid #d5d9e0;padding:4px 8px;text-align:left;vertical-align:top}
 th{background:#f2f4f7;width:28%} .pass{color:#0a7d32;font-weight:600}.fail{color:#c62828;font-weight:600}
 .warn{color:#b26a00;font-weight:600}.untested{color:#777} .meta{color:#555}
</style></head><body>
<div class="meta" style="font-weight:700;letter-spacing:.05em">PULSE · hardware diagnostics by Sahil Patel</div>
<h1>{{ dmi.sys_vendor }} {{ dmi.product_name }}</h1>
<div class="meta">Serial {{ dmi.product_serial or "n/a" }} · Profile {{ profile.name }} · Tested {{ when }}{% if grade.tech %} · Tech {{ grade.tech }}{% endif %}</div>

<h2>Grade</h2>
<table>
<tr><th>Overall</th><td><b>{{ grade.overall or "—" }}</b></td></tr>
<tr><th>Screen</th><td>{{ grade.screen or "—" }}</td></tr>
<tr><th>Case</th><td>{{ grade.case or "—" }}</td></tr>
<tr><th>Defects noted</th><td>{{ grade.defects|join(", ") if grade.defects else "None" }}</td></tr>
<tr><th>Notes</th><td>{{ grade.notes or "" }}</td></tr>
</table>

<h2>Test results</h2>
<table>
{% for key, r in results.items() %}
<tr><th>{{ r.label or key }}</th><td><span class="{{ r.status }}">{{ r.status|upper }}</span>{% if r.summary %} — {{ r.summary }}{% endif %}</td></tr>
{% endfor %}
</table>

<h2>System</h2>
<table>
<tr><th>Model / version</th><td>{{ dmi.product_name }} {{ dmi.product_version }}</td></tr>
<tr><th>SKU / board</th><td>{{ dmi.product_sku }} / {{ dmi.board_name }} {{ dmi.board_version }}</td></tr>
<tr><th>BIOS</th><td>{{ dmi.bios_vendor }} {{ dmi.bios_version }} ({{ dmi.bios_date }})</td></tr>
<tr><th>Chassis</th><td>{{ dmi.chassis_name }}</td></tr>
<tr><th>CPU</th><td>{{ system.cpu.model }} ({{ system.cpu.threads }} threads)</td></tr>
<tr><th>Memory</th><td>{{ system.memory.installed_gb or system.memory.total_gb }} GB{% for m in system.memory.modules %}<br>{{ m.slot }}: {{ m.size }} {{ m.type }} {{ m.speed }} {{ m.part }}{% endfor %}</td></tr>
<tr><th>Graphics</th><td>{{ system.gpu|join("<br>"|safe) }}</td></tr>
<tr><th>Display</th><td>{% for d in system.displays %}{{ d.connector }} {{ d.resolution }} {% endfor %}</td></tr>
</table>

<h2>Battery</h2>
<table>
{% for b in battery.packs %}
<tr><th>{{ b.name }}</th><td><span class="{{ {'good':'pass','warn':'warn','bad':'fail'}.get(b.verdict,'untested') }}">Health {{ b.health_pct if b.health_pct is not none else "?" }}%</span>
 · {{ b.full }} / {{ b.design }} {{ b.unit }} · Cycles {{ b.cycles if b.cycles is not none else "n/a" }} · Charge {{ b.charge_pct }}% {{ b.status }}
 <br><span class="meta">{{ b.manufacturer }} {{ b.model }} SN {{ b.serial }}</span></td></tr>
{% else %}<tr><td>No battery detected</td></tr>{% endfor %}
</table>

{% if components %}
<h2>Parts (scanned serial and part numbers)</h2>
<table>
<tr><th>Part</th><td><b>Serial number</b></td><td><b>Part number</b></td></tr>
{% for c in components %}<tr><th>{{ c.part }}</th><td>{{ c.sn or "—" }}</td><td>{{ c.pn or "—" }}</td></tr>
{% endfor %}</table>
{% endif %}

<h2>Storage</h2>
<table>
{% for d in storage.drives %}
<tr><th>{{ d.device }}</th><td><span class="{{ {'good':'pass','warn':'warn','bad':'fail'}.get(d.verdict,'untested') }}">{{ d.verdict|upper }}</span>
 · {{ d.model }} {{ d.size }} · SN {{ d.serial }} · {{ d.power_on_hours if d.power_on_hours is not none else "?" }} h
 {% if d.reallocated is not none %}· Reallocated {{ d.reallocated }}{% endif %}{% if d.nvme_used_pct is not none %} · Wear {{ d.nvme_used_pct }}%{% endif %}</td></tr>
{% else %}<tr><td>No internal drive detected</td></tr>{% endfor %}
</table>

{% if locks %}
<h2>Company locks and MDM</h2>
<table>
<tr><th>Automatic check</th><td><span class="{{ {'locked':'fail','possible':'warn','managed':'warn'}.get(locks.verdict,'untested') }}">{{ {'locked':'STRONG SIGNS OF A LOCK','possible':'POSSIBLE LOCK, CHECK IN WINDOWS SETUP','managed':'WINDOWS JOINED TO A SCHOOL OR COMPANY (NOT A LOCK ON THE UNIT)','account':'NOT LOCKED, SCHOOL OR WORK ACCOUNT ADDED','none':'NO LOCAL SIGNS FOUND'}.get(locks.verdict,'COULD NOT CHECK') }}</span></td></tr>
{% if locks.tags %}<tr><th>Tags</th><td>{{ locks.tags|map(attribute="label")|join(" · ") }}</td></tr>{% endif %}
{% if locks.next %}<tr><th>Next step</th><td><b>{{ locks.next.title }}.</b> {{ locks.next.steps|join(" ") }}</td></tr>{% endif %}
{% for f in locks.findings %}<tr><th>{{ f.title }}</th><td>{{ f.detail }}</td></tr>
{% endfor %}{% if locks.windows %}<tr><th>Windows read</th><td>{{ locks.windows|join(", ") }}</td></tr>{% endif %}
{% if locks.problems or locks.notes %}<tr><th>Notes</th><td>{{ (locks.problems + locks.notes)|join(" ") }}</td></tr>{% endif %}
</table>
<p class="meta">This reads what is on the unit. Autopilot registration is kept by Microsoft, so only Windows setup with internet can confirm that a unit is free.</p>
{% endif %}
<p class="meta">Generated by Pulse · by Sahil Patel</p>
</body></html>"""

_env = Environment(autoescape=select_autoescape(default=True))
_tmpl = _env.from_string(TEMPLATE)


def _safe(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", s or "").strip("-")[:40] or "unknown"


def save(payload: dict, system: dict, battery: dict, storage: dict, profile: dict, locks: dict = None):
    dmi = system.get("dmi", {})
    when = time.strftime("%Y-%m-%d %H:%M")
    html = _tmpl.render(dmi=dmi, system=system, battery=battery, storage=storage, profile=profile,
                        results=payload.get("results", {}), grade=payload.get("grade", {}), when=when, locks=locks,
                        components=[c for c in payload.get("components", []) if isinstance(c, dict)])
    target = find_target()
    os.makedirs(target["dir"], exist_ok=True)
    stem = f"{_safe(dmi.get('product_name'))}_{_safe(dmi.get('product_serial'))}_{time.strftime('%Y%m%d-%H%M%S')}"
    path = os.path.join(target["dir"], stem + ".html")
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    with open(os.path.join(target["dir"], stem + ".json"), "w", encoding="utf-8") as f:
        json.dump({"when": when, "system": system, "battery": battery, "storage": storage, "locks": locks,
                   "profile": profile.get("id"), **payload}, f, indent=1, default=str)
    if hasattr(os, "sync"):  # flush to the stick so pulling it out right after is safe
        os.sync()
    return {"path": path, "file": stem + ".html", "where": target["where"], "persistent": target["persistent"]}
