"""Model, serial, BIOS, CPU, RAM, GPU and display facts."""
import re
import shlex

from ..util import listdir, p, read, run
from . import edid

DMI_FIELDS = [
    "sys_vendor", "product_name", "product_version", "product_serial", "product_sku",
    "product_family", "board_vendor", "board_name", "board_version", "board_serial",
    "bios_vendor", "bios_version", "bios_date", "chassis_type", "chassis_serial",
]

CHASSIS = {
    "3": "Desktop", "8": "Portable", "9": "Laptop", "10": "Notebook", "14": "Sub Notebook",
    "30": "Tablet", "31": "Convertible", "32": "Detachable",
}


def dmi():
    d = {f: (read(f"/sys/class/dmi/id/{f}", "") or "") for f in DMI_FIELDS}
    d["chassis_name"] = CHASSIS.get(d["chassis_type"], d["chassis_type"] or "Unknown")
    return d


def cpu():
    txt = read("/proc/cpuinfo", "") or ""
    models = [l.split(":", 1)[1].strip() for l in txt.splitlines() if l.startswith("model name")]
    cores = set()
    for block in txt.split("\n\n"):
        f = {k.strip(): v.strip() for k, v in (l.split(":", 1) for l in block.splitlines() if ":" in l)}
        if "core id" in f:
            cores.add((f.get("physical id"), f["core id"]))
    return {"model": models[0] if models else "Unknown", "threads": len(models), "cores": len(cores) or None}


def parse_dmidecode_memory(text: str):
    modules = []
    for block in text.split("\n\n"):
        if "Memory Device" not in block:
            continue
        fields = {}
        for line in block.splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                fields[k.strip()] = v.strip()
        size = fields.get("Size", "")
        if not size or "No Module" in size or size == "0":
            continue
        modules.append({
            "slot": fields.get("Locator", ""),
            "size": size,
            "type": fields.get("Type", ""),
            "speed": fields.get("Speed", ""),
            "manufacturer": fields.get("Manufacturer", ""),
            "part": fields.get("Part Number", ""),
            "serial": fields.get("Serial Number", ""),
        })
    return modules


def module_gb(size: str) -> float:
    """'8 GB' / '8192 MB' / '16 GB' from dmidecode -> gigabytes."""
    m = re.match(r"\s*(\d+)\s*(GB|MB|TB)", size or "", re.I)
    if not m:
        return 0.0
    n, unit = int(m.group(1)), m.group(2).upper()
    return n * {"MB": 1 / 1024, "GB": 1, "TB": 1024}[unit]


def memory():
    total_kb = 0
    for line in (read("/proc/meminfo", "") or "").splitlines():
        if line.startswith("MemTotal:"):
            total_kb = int(re.findall(r"\d+", line)[0])
    _, out, _ = run(["dmidecode", "-t", "17"])
    modules = parse_dmidecode_memory(out or "")
    installed = round(sum(module_gb(m["size"]) for m in modules))
    # total_gb is what Linux can use; installed_gb is what is fitted (the graphics chip reserves some)
    return {"total_gb": round(total_kb / 1024 / 1024, 1), "installed_gb": installed or None, "modules": modules}


def clean_gpu(name: str) -> str:
    """'Intel Corporation UHD Graphics [8086:9bc4] (rev 05)' -> 'Intel UHD Graphics'."""
    name = re.sub(r"\s*\[[0-9a-f]{4}(:[0-9a-f]{4})?\]|\s*\(rev \w+\)", "", name)
    name = re.sub(r"\s+(Corporation|Inc\.|Co\.)(?=\s|$)", "", name)
    return re.sub(r"\s+", " ", name).strip()


def gpu():
    _, out, _ = run(["lspci", "-mm"])
    gpus = []
    for line in (out or "").splitlines():
        try:
            f = shlex.split(line)
        except ValueError:
            continue
        if len(f) >= 4 and any(x in f[1] for x in ("VGA", "3D", "Display")):
            gpus.append(clean_gpu(f"{f[2]} {f[3]}"))
    return gpus


def displays():
    """Connected screens, the built-in one first."""
    out = []
    for d in listdir("/sys/class/drm"):
        if "-" not in d:
            continue
        if read(f"/sys/class/drm/{d}/status") != "connected":
            continue
        modes = (read(f"/sys/class/drm/{d}/modes", "") or "").splitlines()
        try:
            with open(p(f"/sys/class/drm/{d}/edid"), "rb") as f:
                about = edid.parse(f.read())
        except OSError:
            about = {}
        connector = d.split("-", 1)[1]
        out.append({"connector": connector, "resolution": modes[0] if modes else "",
                    "built_in": connector.startswith(("eDP", "LVDS", "DSI")), **about})
    return sorted(out, key=lambda x: not x["built_in"])


def collect():
    return {"dmi": dmi(), "cpu": cpu(), "memory": memory(), "gpu": gpu(), "displays": displays()}
