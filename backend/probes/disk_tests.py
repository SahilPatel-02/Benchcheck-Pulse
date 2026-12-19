"""Drive tests that go further than reading the SMART counters.

selftest:  asks the drive to test itself (SMART "short" self-test, about 2 minutes).
           The drive's own firmware reads its surface and checks its electronics.
scan:      BenchCheck reads the drive itself, start to end ("full") or at 512 spots
           spread across it ("quick"). Read errors mean bad sectors; very slow spots
           mean sectors the drive struggles to read.

Both are READ-ONLY. Nothing on the unit's drive is ever written or changed.
Only drives from storage.list_disks() are allowed, which never includes the boot stick.
"""
import json
import os
import time

from .. import jobs
from ..util import read_int, run
from .storage import list_disks

CHUNK = 4 * 1024 * 1024
SECTOR = 4096
SLOW_S = 1.0          # a 4 MB read slower than this is a "slow spot"
MAX_ERRORS = 64       # stop after this many bad sectors; the drive is clearly failing


def _allowed(dev: str) -> bool:
    return dev in {d["name"] for d in list_disks()}


def _dev_path(dev: str) -> str:
    return f"/dev/{dev}"


def _size_bytes(dev: str) -> int:
    return (read_int(f"/sys/class/block/{dev}/size", 0) or 0) * 512


# ---------------- SMART self-test ----------------

def parse_selftest(j: dict) -> dict:
    """Status of the drive's self-test from `smartctl -j -c -l selftest` (ATA or NVMe)."""
    nv = j.get("nvme_self_test_log")
    if nv is not None:
        op = (nv.get("current_self_test_operation") or {}).get("value", 0)
        table = nv.get("table") or []
        last = None
        if table:
            res = table[0].get("self_test_result") or {}
            last = {"passed": res.get("value") == 0, "text": res.get("string", ""),
                    "hours": table[0].get("power_on_hours")}
        return {"running": op != 0, "progress": nv.get("current_self_test_completion_percent"), "last": last}

    st = (j.get("ata_smart_data") or {}).get("self_test") or {}
    status = st.get("status") or {}
    val = status.get("value", 0) or 0
    running = (val >> 4) == 0xF
    rem = status.get("remaining_percent")
    table = ((j.get("ata_smart_self_test_log") or {}).get("standard") or {}).get("table") or []
    last = None
    if table:
        s = table[0].get("status") or {}
        last = {"passed": s.get("passed"), "text": s.get("string", ""),
                "hours": table[0].get("lifetime_hours")}
    elif not running and "passed" in status:
        last = {"passed": status["passed"], "text": status.get("string", ""), "hours": None}
    return {"running": running, "progress": (100 - rem) if (running and rem is not None) else None,
            "last": last, "minutes": ((st.get("polling_minutes") or {}).get("short"))}


def _smart(dev):
    rc, out, err = run(["smartctl", "-j", "-c", "-l", "selftest", f"/dev/{dev}"], timeout=30)
    try:
        return json.loads(out)
    except (json.JSONDecodeError, TypeError):
        raise RuntimeError(err or "smartctl gave no answer")


@jobs.register("selftest")
def selftest(job: jobs.Job, target: str, kind: str = "short"):
    if not _allowed(target):
        raise RuntimeError(f"{target} is not an internal drive")
    if kind not in ("short", "long"):
        kind = "short"
    rc, out, err = run(["smartctl", "-t", kind, f"/dev/{target}"], timeout=30)
    if rc is None or rc & 0x07:  # bits 0-2: command line / open / command failed
        return {"verdict": "unknown", "error": (err or out or "could not start the self-test").strip()[-300:]}
    job.update(message="Drive is testing itself…")
    deadline = time.time() + (6 * 3600 if kind == "long" else 20 * 60)
    seen_running = False
    st = {}
    while time.time() < deadline:
        if job.cancelled():
            run(["smartctl", "-X", f"/dev/{target}"])
            return {"verdict": "unknown", "note": "self-test stopped"}
        time.sleep(5)
        st = parse_selftest(_smart(target))
        if st["running"]:
            seen_running = True
            if st["progress"] is not None:
                job.update(progress=min(99, st["progress"]), message=f"Drive self-test {st['progress']}% done")
            continue
        if seen_running or time.time() - job.state["started"] > 20:
            break
    else:
        return {"verdict": "unknown", "error": "self-test did not finish in time"}
    last = st.get("last") or {}
    verdict = "good" if last.get("passed") else "bad" if last.get("passed") is False else "unknown"
    job.update(message=f"Self-test: {last.get('text') or 'no result'}")
    return {"verdict": verdict, "kind": kind, "text": last.get("text", ""), "passed": last.get("passed")}


# ---------------- surface read scan ----------------

def scan_plan(size: int, mode: str, spots: int = 512):
    """Byte offsets to read. full = every chunk; quick = `spots` chunks spread evenly."""
    n = max(1, (size + CHUNK - 1) // CHUNK)
    if mode == "full" or n <= spots:
        return [i * CHUNK for i in range(n)]
    step = (n - 1) / (spots - 1)
    return sorted({round(i * step) * CHUNK for i in range(spots)})


def read_chunk(fd, offset, length, errors: list):
    """Read one chunk; on error, re-read it sector by sector to find the bad ones."""
    try:
        os.pread(fd, length, offset)
        return
    except OSError:
        pass
    for off in range(offset, offset + length, SECTOR):
        try:
            os.pread(fd, SECTOR, off)
        except OSError:
            errors.append(off // 512)  # LBA in 512-byte units, as SMART tools show it
            if len(errors) >= MAX_ERRORS:
                return


@jobs.register("scan")
def scan(job: jobs.Job, target: str, mode: str = "quick"):
    if not _allowed(target):
        raise RuntimeError(f"{target} is not an internal drive")
    size = _size_bytes(target)
    if not size:
        raise RuntimeError("drive size unknown")
    plan = scan_plan(size, mode)
    errors, slow, times = [], [], []
    fd = os.open(_dev_path(target), os.O_RDONLY)  # read-only: the drive is never written
    t0 = time.time()
    try:
        for i, off in enumerate(plan):
            if job.cancelled() or len(errors) >= MAX_ERRORS:
                break
            length = min(CHUNK, size - off)
            t = time.time()
            read_chunk(fd, off, length, errors)
            dt = time.time() - t
            times.append(dt)
            if dt > SLOW_S:
                slow.append({"gb": round(off / 1e9, 1), "seconds": round(dt, 1)})
            if hasattr(os, "posix_fadvise"):  # don't fill RAM with cached drive data
                os.posix_fadvise(fd, off, length, os.POSIX_FADV_DONTNEED)
            if i % 8 == 0:
                done = (i + 1) * CHUNK
                speed = done / max(time.time() - t0, 0.001) / 1e6
                job.update(progress=min(99, round(100 * (i + 1) / len(plan))),
                           message=f"{round(off / 1e9, 1)} of {round(size / 1e9)} GB · {speed:.0f} MB/s · "
                                   f"{len(errors)} bad · {len(slow)} slow")
    finally:
        os.close(fd)
    read_bytes = len(times) * CHUNK
    elapsed = max(time.time() - t0, 0.001)
    times.sort()
    r = {"mode": mode, "size_gb": round(size / 1e9), "read_gb": round(read_bytes / 1e9, 1),
         "speed_mb_s": round(read_bytes / elapsed / 1e6), "bad_sectors": errors[:MAX_ERRORS],
         "bad_count": len(errors), "slow_spots": slow[:50], "slow_count": len(slow),
         "median_ms": round(times[len(times) // 2] * 1000) if times else None,
         "complete": len(times) == len(plan)}
    if errors:
        r["verdict"] = "bad"
    elif not r["complete"]:
        r["verdict"] = "unknown"
    elif len(slow) >= 10:
        r["verdict"] = "warn"
    else:
        r["verdict"] = "good"
    job.update(message=f"{r['read_gb']} GB read at {r['speed_mb_s']} MB/s · {len(errors)} bad · {len(slow)} slow")
    return r
