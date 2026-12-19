"""RAM test with memtester.

memtester locks a block of free RAM and runs 18 patterns over it (stuck address, random
values, walking ones/zeroes, ...). Any FAILURE line means a memory cell gave back a
different value than was written: the RAM (or its slot) is faulty.

Linux itself and the dashboard need some memory, so this tests most of the *free* RAM,
not every byte. "quick" tests up to 1 GB, "full" tests as much as is safe.
"""
import os
import re
import shutil
import subprocess
import threading
import time

from .. import jobs
from ..util import read

TESTS_PER_PASS = 18  # memtester 4.x on 64-bit
KEEP_FREE_MB = 512   # left for Linux, Chromium and the backend


def available_mb() -> int:
    txt = read("/proc/meminfo", "") or ""
    m = re.search(r"^MemAvailable:\s+(\d+)\s+kB", txt, re.M)
    return int(m.group(1)) // 1024 if m else 0


def plan_size_mb(mode: str, avail_mb: int) -> int:
    """How much RAM to test. Never leaves less than KEEP_FREE_MB free."""
    safe = max(0, min(avail_mb - KEEP_FREE_MB, int(avail_mb * 0.9)))
    if mode == "quick":
        return min(1024, safe)
    return safe


def clean(line: str) -> str:
    """memtester draws a spinner with backspaces; keep only what ends up on screen."""
    out = []
    for ch in line:
        if ch == "\x08":
            if out:
                out.pop()
        else:
            out.append(ch)
    return "".join(out).rstrip()


def parse_line(line: str):
    """Returns ('pass', n) | ('test', name, ok) | ('fail', text) | None."""
    line = clean(line)
    m = re.match(r"\s*Loop (\d+)", line)
    if m:
        return ("pass", int(m.group(1)))
    if "FAILURE" in line:
        return ("fail", line.strip())
    m = re.match(r"\s*([A-Za-z0-9 -]+?)\s*:\s*(.*)$", line)
    if m and m.group(1) not in ("want", "got") and not line.lower().startswith("memtester"):
        rest = m.group(2).strip()
        if rest.endswith("ok"):
            return ("test", m.group(1), True)
    return None


def workers_for(size_mb: int, cpus: int) -> int:
    """One memtester per CPU core (about 5x faster on 4 cores), each with at least 64 MB."""
    return max(1, min(cpus, 16, size_mb // 64))


def _reader(proc, wid, counts, failures, current, lock):
    """Reads one memtester's output and keeps the shared counters up to date."""
    buf = b""
    while True:
        chunk = os.read(proc.stdout.fileno(), 4096)
        if not chunk:
            return
        buf += chunk
        *lines, buf = buf.split(b"\n")
        with lock:
            for raw in lines:
                ev = parse_line(raw.decode(errors="replace"))
                if ev and ev[0] == "test":
                    counts[wid] += 1
                elif ev and ev[0] == "fail":
                    failures.append(ev[1])
            # current test name while it runs (the line has no newline yet)
            name = clean(buf.decode(errors="replace")).split(":")[0].strip()
            if name and not name.lower().startswith(("memtester", "want", "got", "loop", "pagesize")):
                current[wid] = name


class _Group:
    """Several memtester processes that the job can stop together."""

    def __init__(self, procs):
        self.procs = procs

    def poll(self):
        return None if any(p.poll() is None for p in self.procs) else 0

    def terminate(self):
        for p in self.procs:
            if p.poll() is None:
                p.terminate()


@jobs.register("memory")
def run(job: jobs.Job, target: str = "", mode: str = "quick", passes: int = 1, size_mb: int = 0):
    if shutil.which("memtester") is None:
        return {"verdict": "unknown", "error": "memtester is not installed"}
    avail = available_mb()
    size = int(size_mb) or plan_size_mb(mode, avail)
    if size < 16:
        return {"verdict": "unknown", "error": f"not enough free RAM to test ({avail} MB free)"}
    passes = max(1, int(passes))
    n = workers_for(size, os.cpu_count() or 1)
    each = size // n
    size = each * n
    job.update(message=f"Testing {size} MB of {avail} MB free RAM on {n} cores", tested_mb=size)

    procs = [subprocess.Popen(["memtester", f"{each}M", str(passes)],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT) for _ in range(n)]
    job.proc = _Group(procs)
    counts, current, failures, lock = [0] * n, [""] * n, [], threading.Lock()
    readers = [threading.Thread(target=_reader, args=(p, i, counts, failures, current, lock), daemon=True)
               for i, p in enumerate(procs)]
    for t in readers:
        t.start()
    total = TESTS_PER_PASS * passes * n
    while any(t.is_alive() for t in readers):
        time.sleep(0.5)
        with lock:
            done = sum(counts)
            slowest = min(range(n), key=lambda i: counts[i])
            p = min(passes, counts[slowest] // TESTS_PER_PASS + 1)
            msg = f"Pass {p}/{passes}: {current[slowest] or 'starting'}…"
            if failures:
                msg += f" ({len(failures)} ERRORS found)"
        job.update(progress=min(99, round(100 * done / total)), message=msg)
    rcs = [p.wait() for p in procs]
    done = sum(counts)

    if job.cancelled():
        return {"verdict": "unknown", "tested_mb": size, "tests_done": done,
                "failures": failures[:20], "note": "stopped before the end"}
    # memtester exit code: bit 0 = could not allocate/lock, bits 1-2 = a test failed
    if failures or any(rc & 0x06 for rc in rcs):
        verdict = "bad"
    elif any(rcs):
        return {"verdict": "unknown", "tested_mb": size, "error": f"memtester exit codes {rcs}"}
    else:
        verdict = "good"
    job.update(message=f"{size} MB tested, {'errors found' if verdict == 'bad' else 'no errors'}")
    return {"verdict": verdict, "tested_mb": size, "free_mb": avail, "passes": passes, "workers": n,
            "tests_done": done, "failures": failures[:20], "failure_count": len(failures)}
