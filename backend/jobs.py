"""Long-running tests (RAM, CPU stress, drive self-test, surface scan) run as background jobs.

A job runs in its own thread so the dashboard stays responsive. The UI starts one with
POST /api/jobs/<kind>, then polls GET /api/jobs/<id> about once a second for progress,
and can stop it with POST /api/jobs/<id>/cancel.

Each job function gets a Job object and updates job.state as it goes:
    job.state["progress"]  0-100
    job.state["message"]   one line for the tech ("Pass 1: Walking Ones")
    job.state["result"]    filled in at the end: {"verdict": "good" | "warn" | "bad", ...}
and checks job.cancelled() often, stopping early when it is True.
"""
import inspect
import threading
import time
import uuid


class Job:
    def __init__(self, kind: str, target: str, params: dict):
        self.id = uuid.uuid4().hex[:12]
        self._cancel = threading.Event()
        self.proc = None  # a running subprocess (anything with poll/terminate), stopped on cancel
        self.state = {
            "id": self.id, "kind": kind, "target": target, "params": params,
            "status": "running",  # running | done | cancelled | error
            "progress": 0, "message": "Starting…", "result": None,
            "started": time.time(), "finished": None,
        }

    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def cancel(self):
        self._cancel.set()
        p = self.proc
        if p is not None and p.poll() is None:
            p.terminate()

    def update(self, **kw):
        self.state.update(kw)

    def snapshot(self) -> dict:
        s = dict(self.state)
        end = s["finished"] or time.time()
        s["elapsed_s"] = round(end - s["started"])
        return s


_jobs: dict = {}
_lock = threading.Lock()
RUNNERS: dict = {}  # kind -> function(job, target, **params); filled in by register()


def register(kind: str):
    def deco(fn):
        RUNNERS[kind] = fn
        return fn
    return deco


def running(kind: str = None, target: str = None):
    with _lock:
        return [j for j in _jobs.values() if j.state["status"] == "running"
                and (kind is None or j.state["kind"] == kind)
                and (target is None or j.state["target"] == target)]


def start(kind: str, target: str = "", **params) -> Job:
    """Start a job. Raises KeyError for an unknown kind, TypeError for a bad setting,
    RuntimeError if the same test already runs on that target."""
    fn = RUNNERS[kind]
    inspect.signature(fn).bind(None, target, **params)  # TypeError for an unknown setting
    if running(kind, target):
        raise RuntimeError(f"{kind} is already running on {target or 'this unit'}")
    job = Job(kind, target, params)
    with _lock:
        _jobs[job.id] = job

    def body():
        try:
            result = fn(job, target, **params)
            job.update(result=result, progress=100 if not job.cancelled() else job.state["progress"],
                       status="cancelled" if job.cancelled() else "done")
        except Exception as e:  # report the problem in the UI instead of losing it
            job.update(status="error", message=f"Error: {e}",
                       result={"verdict": "unknown", "error": str(e)})
        finally:
            job.update(finished=time.time())
            job.proc = None

    threading.Thread(target=body, name=f"job-{kind}", daemon=True).start()
    return job


def get(job_id: str):
    with _lock:
        return _jobs.get(job_id)


def all_jobs():
    with _lock:
        return [j.snapshot() for j in _jobs.values()]


def cancel_all():
    with _lock:
        jobs = list(_jobs.values())
    for j in jobs:
        j.cancel()


def wait(job: Job, timeout: float = 30) -> dict:
    """Block until a job ends (used by tests)."""
    end = time.time() + timeout
    while job.state["status"] == "running" and time.time() < end:
        time.sleep(0.02)
    return job.snapshot()
