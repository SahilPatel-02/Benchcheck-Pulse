"""Internal drive health through smartctl's JSON output."""
import json

from ..util import live_medium_disk, run


def parse_smart(j: dict) -> dict:
    attrs = {a.get("id"): a for a in j.get("ata_smart_attributes", {}).get("table", [])}

    def raw(i):
        a = attrs.get(i)
        return a.get("raw", {}).get("value") if a else None

    nvme = j.get("nvme_smart_health_information_log") or {}
    passed = j.get("smart_status", {}).get("passed")
    d = {
        "model": j.get("model_name", ""),
        "serial": j.get("serial_number", ""),
        "firmware": j.get("firmware_version", ""),
        "capacity_gb": round(j.get("user_capacity", {}).get("bytes", 0) / 1e9),
        "smart_passed": passed,
        "power_on_hours": j.get("power_on_time", {}).get("hours"),
        "power_cycles": j.get("power_cycle_count"),
        "temperature_c": j.get("temperature", {}).get("current"),
        "reallocated": raw(5),
        "pending": raw(197),
        "uncorrectable": raw(198),
        "nvme_used_pct": nvme.get("percentage_used"),
        "nvme_media_errors": nvme.get("media_errors"),
    }
    if passed is False or (d["uncorrectable"] or 0) > 0 or (d["nvme_media_errors"] or 0) > 0:
        d["verdict"] = "bad"
    elif (d["reallocated"] or 0) > 0 or (d["pending"] or 0) > 0 or (d["nvme_used_pct"] or 0) >= 80:
        d["verdict"] = "warn"
    elif passed is None:
        d["verdict"] = "unknown"
    else:
        d["verdict"] = "good"
    return d


def list_disks():
    _, out, _ = run(["lsblk", "-J", "-d", "-o", "NAME,MODEL,SIZE,TRAN,TYPE,RM"])
    try:
        devs = json.loads(out or "{}").get("blockdevices", [])
    except json.JSONDecodeError:
        return []
    skip = live_medium_disk()
    return [d for d in devs if d.get("type") == "disk" and d["name"] != skip
            and not d["name"].startswith(("loop", "zram", "sr"))]


def collect():
    drives = []
    for d in list_disks():
        rc, out, err = run(["smartctl", "-j", "-a", f"/dev/{d['name']}"], timeout=30)
        try:
            info = parse_smart(json.loads(out))
        except (json.JSONDecodeError, TypeError):
            info = {"verdict": "unknown", "error": err or "no SMART data"}
        info.update({"device": d["name"], "transport": d.get("tran") or "", "size": d.get("size", "")})
        if not info.get("model"):
            info["model"] = (d.get("model") or "").strip()
        drives.append(info)
    return {"drives": drives}
