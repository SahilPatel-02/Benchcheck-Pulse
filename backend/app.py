"""Pulse backend: serves the dashboard UI and reads the hardware.

Run (as root, on the unit):  python3 -m uvicorn backend.app:app --host 127.0.0.1 --port 8080
"""
import asyncio
import os
import subprocess
import threading
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from fastapi.staticfiles import StaticFiles

from . import doctor, hotkeys, jobs, labels, profiles, report
from .probes import (audio, battery, cameras, cpu_stress, disk_tests, facts, gps, input_events, leds, locks, memtest,  # noqa: F401
                     ports, radios, storage, sysinfo)

UI_DIR = Path(__file__).resolve().parent.parent / "ui"

app = FastAPI(title="Pulse")
_ports = None
_cache = {}
_locks_lock = asyncio.Lock()


@app.on_event("startup")
def _start():
    global _ports
    dmi = sysinfo.dmi()
    _ports = ports.Tracker(settings=ports.Settings(lambda: os.path.join(report.find_target()["dir"], "SETTINGS"),
                                                   f"{dmi['sys_vendor']} {dmi['product_name']}".strip()))
    hotkeys.start()
    threading.Thread(target=gps.find_internal, daemon=True).start()


def _system():
    if "system" not in _cache:  # DMI/CPU/RAM do not change while booted
        _cache["system"] = sysinfo.collect()
    return _cache["system"]


@app.get("/api/summary")
async def summary():
    system = await asyncio.to_thread(_system)
    return {
        "system": system,
        "profile": profiles.match(system["dmi"]),
        "battery": battery.collect(),
        "inputs": input_events.list_devices(),
        "leds": leds.collect(),
        "rfkill": radios.rfkill(),
        "wifi": radios.wifi_interfaces(),
    }


@app.get("/api/facts")
async def get_facts():
    return await asyncio.to_thread(facts.collect)


@app.get("/api/battery")
def get_battery():
    return battery.collect()


@app.get("/api/storage")
async def get_storage():
    _cache["storage"] = await asyncio.to_thread(storage.collect)
    return _cache["storage"]


@app.get("/api/locks")
async def get_locks(fresh: bool = False):
    """Signs of MDM / Autopilot / Absolute. Read once, then kept; ?fresh=true reads the drive again."""
    async with _locks_lock:              # two requests at once must not mount the drive twice
        if fresh or "locks" not in _cache:
            _cache["locks"] = await asyncio.to_thread(locks.collect)
        return _cache["locks"]


@app.get("/api/displays")
def get_displays():
    return sysinfo.displays()


@app.get("/api/cameras")
def get_cameras():
    return cameras.collect()


@app.get("/api/cameras/rear.nv12")
def rear_picture():
    path = cameras.last_frame(cameras.REAR_DIR) if os.path.isdir(cameras.REAR_DIR) else None
    if not path:
        raise HTTPException(404)
    with open(path, "rb") as f:
        return Response(f.read(), media_type="application/octet-stream", headers={"Cache-Control": "no-store"})


@app.post("/api/cameras/details")
async def save_camera_details():
    target = report.find_target()
    unit = report.unit_name((await asyncio.to_thread(_system))["dmi"])
    name = await asyncio.to_thread(cameras.save_details, os.path.join(target["dir"], unit))
    return {"file": f"{unit}/{name}", "where": target["where"], "persistent": target["persistent"]}


@app.get("/api/inputs")
def get_inputs():
    return input_events.list_devices()


@app.post("/api/backlight")
def set_backlight(body: dict = Body(...)):
    if not leds.set_screen(str(body.get("name")), float(body.get("percent", 100))):
        raise HTTPException(400, "could not set screen brightness")
    return {"ok": True}


@app.post("/api/kbd-backlight")
def set_kbd_backlight(body: dict = Body(...)):
    if not leds.set_keyboard(str(body.get("name")), int(body.get("level", 0))):
        raise HTTPException(400, "could not set keyboard backlight")
    return {"ok": True}


@app.get("/api/ports")
def get_ports():
    return _ports.state()


@app.post("/api/ports/reset")
def reset_ports():
    _ports.reset()
    return _ports.state()


@app.post("/api/ports/correct")
def correct_ports(body: dict = Body(...)):
    """The technician corrects the list for this model: {"usb": 3}, {"hide": "video:HDMI"} or {"show_all": true}"""
    _ports.correct(usb=body.get("usb"), hide=body.get("hide"), show_all=bool(body.get("show_all")))
    return _ports.state()


# ---- troubleshooting (Ctrl+Alt+T in the dashboard) ----
@app.get("/api/doctor")
async def doctor_check():
    return await asyncio.to_thread(doctor.check)


@app.get("/api/doctor/details")
async def doctor_details():
    return await asyncio.to_thread(doctor.details)


@app.post("/api/doctor/action")
async def doctor_action(body: dict = Body(...)):
    name = str(body.get("name", ""))
    if name == "save-log":
        return await asyncio.to_thread(doctor.save_log)
    if name not in doctor.ACTIONS:
        raise HTTPException(404, "unknown action")
    subprocess.Popen(doctor.ACTIONS[name])
    return {"ok": True}


@app.get("/api/radios/{which}")
async def get_radio(which: str):
    fn = {"wifi": radios.wifi_scan, "bluetooth": radios.bluetooth_scan,
          "wwan": radios.wwan, "gps": gps.check, "rfkill": radios.rfkill,
          "ethernet": radios.ethernet}.get(which)
    if fn is None:
        raise HTTPException(404)
    return await asyncio.to_thread(fn)


# ---- long tests: RAM, CPU stress, drive self-test and surface scan (see jobs.py) ----
@app.get("/api/jobs")
def list_jobs():
    return jobs.all_jobs()


@app.post("/api/jobs/{kind}")
def start_job(kind: str, body: dict = Body(default={})):
    params = dict(body or {})
    target = str(params.pop("target", "") or "")
    if kind not in jobs.RUNNERS:
        raise HTTPException(404, f"unknown test {kind}")
    try:
        return jobs.start(kind, target, **params).snapshot()
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    except TypeError as e:  # unknown parameter
        raise HTTPException(400, str(e))


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(404)
    return job.snapshot()


@app.post("/api/jobs/{job_id}/cancel")
def cancel_job(job_id: str):
    job = jobs.get(job_id)
    if job is None:
        raise HTTPException(404)
    job.cancel()
    return job.snapshot()


# ---- sound: devices and volume (the tests themselves are jobs: tone, mic, playback) ----
@app.get("/api/audio")
async def get_audio():
    return await asyncio.to_thread(audio.list_devices)


@app.post("/api/audio/volume")
def set_audio_volume(body: dict = Body(...)):
    if not audio.set_volume(float(body.get("percent", 80)), str(body.get("sink") or "")):
        raise HTTPException(400, "could not set the volume")
    return {"ok": True}


@app.get("/api/report/target")
async def report_target():
    return await asyncio.to_thread(report.find_target)


@app.post("/api/report")
async def save_report(payload: dict = Body(...)):
    system = await asyncio.to_thread(_system)
    stor = _cache.get("storage") or await asyncio.to_thread(storage.collect)
    return await asyncio.to_thread(report.save, payload, system, battery.collect(), stor,
                                   profiles.match(system["dmi"]), await get_locks())


# ---- QR labels for the unit's parts ----
@app.get("/api/parts")
async def get_parts():
    system = await asyncio.to_thread(_system)
    stor = _cache.get("storage") or await asyncio.to_thread(storage.collect)
    return labels.collect_parts(system, battery.collect(), stor)


@app.get("/api/qr.svg")
def qr_svg(pn: str = "", sn: str = ""):
    return Response(labels.qr_svg(labels.label_text(pn[:80], sn[:80])), media_type="image/svg+xml")


@app.post("/api/labels")
async def save_labels(body: dict = Body(...)):
    system = await asyncio.to_thread(_system)
    dmi = system.get("dmi", {})
    unit = f"{dmi.get('sys_vendor', '')} {dmi.get('product_name', '')} {dmi.get('product_serial', '')}".strip() or "unit"
    parts = [p for p in body.get("parts", []) if isinstance(p, dict)]
    return await asyncio.to_thread(labels.save_sheet, unit, parts, report.unit_name(dmi))


@app.post("/api/console")
def technician_console():
    """Switch to the text console (tty2) for troubleshooting. Back: Ctrl+Alt+F1, or type  back"""
    rc = subprocess.run(["chvt", "2"], capture_output=True).returncode
    if rc != 0:
        raise HTTPException(500, "could not switch to the text console")
    return {"ok": True}


@app.post("/api/power/{action}")
def power(action: str):
    if action not in ("poweroff", "reboot"):
        raise HTTPException(404)
    jobs.cancel_all()  # stop stress tests and drive scans first
    subprocess.Popen(["systemctl", action])
    return {"ok": True}


@app.websocket("/ws/keyboard")
async def ws_keyboard(ws: WebSocket):
    """Streams raw key events; key devices stay grabbed until the socket closes."""
    await ws.accept()
    session = input_events.KeySession()
    await ws.send_json({"t": "devices", "devices": [d.name for d in session.devices]})

    async def pump():
        async for ev in session.events():
            await ws.send_json(ev)

    task = asyncio.create_task(pump())
    try:
        while True:
            if await ws.receive_text() == "release":
                session.ungrab()
    except WebSocketDisconnect:
        pass
    finally:
        task.cancel()
        session.close()


app.mount("/", StaticFiles(directory=UI_DIR, html=True), name="ui")
