"""Which training queue is live, and how to drive it. One source of truth.

The v5 resume was broken because every operator switch hardcoded v4 constants:
resume_training.py carried STATE=queue_state.json, TASK_NAME=JarvisTrainQueueV4,
JOB="30b-general"; pause_training.py the same; disk_guard.rehold() re-held the
literal string "30b-general". So RESUME-V5-CHAIN.bat cleared a hold on the
COMPLETED v4 30B and launched the v4 task, which exited in ~30s having done
nothing — and v5 never resumed.

This module replaces those constants with a lookup keyed on what is actually in
progress, read from the state files. Adding a v6 queue means adding one QueueSpec
here, not editing four scripts.

It also owns the two facts the switches kept getting wrong:

  * `--resume auto` semantics. train_qlora.latest_run_with_checkpoint() scans
    runs_dir's IMMEDIATE subdirs for one containing a checkpoint-*, newest by
    mtime. Checkpoints therefore live at
    runs_queue/<job>/<timestamp>/checkpoint-<step>, one level deeper than
    `ls runs_queue/<job>/checkpoint-*` looks — which is why that listing came
    back empty while two 7.3 GB checkpoints existed.
  * status="running" means RESUME, not skip. run_train_queue passes
    `--resume auto` iff the job's status is exactly "running"; "pending" starts a
    FRESH run at step 0 and "skipped" skips the job. A stale "running" left by a
    dead process is therefore the CORRECT state to resume from, not corruption.

Read-only: nothing here writes state, starts a process, or touches a checkpoint.
"""
from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent

# Statuses that mean "this job still has work left".
UNFINISHED = ("running", "pending", "blocked")
# The one status that makes run_train_queue.py pass `--resume auto`.
RESUME_STATUS = "running"


@dataclass(frozen=True)
class QueueSpec:
    key: str                  # "v4" / "v5"
    state_file: str
    queue_yaml: str
    task_name: str            # Task Scheduler task
    launcher: str             # .cmd invoked by the task (and the manual fallback)
    orchestrator_log: str

    @property
    def state_path(self) -> Path:
        return HERE / self.state_file

    @property
    def queue_path(self) -> Path:
        return HERE / self.queue_yaml

    @property
    def launcher_path(self) -> Path:
        return HERE / self.launcher

    @property
    def log_path(self) -> Path:
        return HERE / "logs" / self.orchestrator_log


QUEUES: tuple[QueueSpec, ...] = (
    QueueSpec("v5", "queue_state_v5.json", "configs/queue_v5.yaml",
              "JarvisTrainQueueV5", "scripts/run_queue_v5_launcher.cmd",
              "queue_v5_orchestrator.log"),
    QueueSpec("v4", "queue_state.json", "configs/queue_v4.yaml",
              "JarvisTrainQueueV4", "scripts/run_queue_launcher.cmd",
              "queue_v4_orchestrator.log"),
)


def by_key(key: str) -> QueueSpec:
    """Accepts 'v5' or '5' (and the same for v4)."""
    want = key.strip().lower()
    if not want.startswith("v"):
        want = "v" + want
    for q in QUEUES:
        if q.key == want:
            return q
    raise KeyError(f"unknown queue {key!r}; known: {[q.key for q in QUEUES]}")


# --- state -------------------------------------------------------------------

def read_state(spec: QueueSpec) -> dict:
    if not spec.state_path.is_file():
        return {}
    try:
        return json.loads(spec.state_path.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _updated(state: dict) -> str:
    return str(state.get("updated") or state.get("created") or "")


def job_statuses(spec: QueueSpec) -> dict[str, str]:
    return {n: (v or {}).get("status", "?")
            for n, v in (read_state(spec).get("jobs") or {}).items()}


def active_job(spec: QueueSpec) -> tuple[str, str] | None:
    """The job this queue would work on next: the in-progress one if any, else
    the first unfinished job in the queue's own declared order."""
    state = read_state(spec)
    jobs = state.get("jobs") or {}
    order = state.get("order") or list(jobs)
    for name in order:
        if (jobs.get(name) or {}).get("status") == RESUME_STATUS:
            return name, RESUME_STATUS
    for name in order:
        st = (jobs.get(name) or {}).get("status")
        if st in UNFINISHED:
            return name, st
    return None


def detect_active(prefer: str | None = None) -> QueueSpec | None:
    """Which queue is in progress. Preference order:

      1. an explicit --queue override
      2. a queue with a job status="running" (in progress, or stale-but-resumable)
      3. a queue with any unfinished job
    ties broken by the most recently updated state file, so a stale v4 record can
    never outrank a live v5 one. None = every known queue is finished.
    """
    if prefer:
        return by_key(prefer)

    running, unfinished = [], []
    for q in QUEUES:
        state = read_state(q)
        if not state:
            continue
        aj = active_job(q)
        if aj is None:
            continue
        (running if aj[1] == RESUME_STATUS else unfinished).append((q, _updated(state)))

    for bucket in (running, unfinished):
        if bucket:
            return max(bucket, key=lambda t: t[1])[0]
    return None


# --- run dirs + checkpoints ---------------------------------------------------

def job_entry(spec: QueueSpec, job_name: str) -> dict | None:
    if not spec.queue_path.is_file():
        return None
    cfg = yaml.safe_load(spec.queue_path.read_text(encoding="utf-8")) or {}
    for j in cfg.get("queue") or []:
        if j.get("name") == job_name:
            return j
    return None


def job_runs_dir(spec: QueueSpec, job_name: str) -> Path | None:
    """runs_dir declared by the job's own config YAML (not guessed from the name)."""
    entry = job_entry(spec, job_name)
    if not entry:
        return None
    jcfg = HERE / entry["config"]
    if not jcfg.is_file():
        return None
    jc = yaml.safe_load(jcfg.read_text(encoding="utf-8")) or {}
    rd = jc.get("runs_dir")
    return (HERE / rd) if rd else None


def resume_auto_target(runs_dir: Path) -> Path | None:
    """EXACTLY what train_qlora.latest_run_with_checkpoint() would pick, so a
    preflight answer here matches what the daemon actually does."""
    if not runs_dir.is_dir():
        return None
    candidates = [d for d in runs_dir.iterdir()
                  if d.is_dir()
                  and any(c.name.startswith("checkpoint-") for c in d.iterdir())]
    if not candidates:
        return None
    return max(candidates, key=lambda d: d.stat().st_mtime)


def checkpoints_in(run_dir: Path) -> list[tuple[int, Path]]:
    out = []
    if not run_dir.is_dir():
        return out
    for c in run_dir.iterdir():
        if c.is_dir() and c.name.startswith("checkpoint-"):
            try:
                out.append((int(c.name.split("-", 1)[1]), c))
            except ValueError:
                continue
    return sorted(out)


def all_checkpoints(runs_dir: Path) -> list[tuple[int, Path]]:
    """Every checkpoint anywhere under runs_dir, newest step last.

    Deliberately scans BOTH runs_dir/checkpoint-* and runs_dir/<run>/checkpoint-*,
    which is wider than resume_auto_target()'s single depth. That asymmetry is the
    point: to catch "checkpoints exist but resume cannot see them" the existence
    scan has to look where resume does NOT. Quarantine dirs (_-prefixed) are
    excluded — those are already-rejected stubs, not resumable work.
    """
    if not runs_dir.is_dir():
        return []
    out = list(checkpoints_in(runs_dir))          # directly under runs_dir
    for run in runs_dir.iterdir():
        if run.is_dir() and not run.name.startswith("_"):
            out.extend(checkpoints_in(run))       # inside a timestamped run dir
    return sorted(out)


def has_real_weights(ckpt: Path, min_bytes: int = 1 << 20) -> bool:
    """A checkpoint dir with a weightless stub adapter is not resumable — that
    stub is what a disk-full serialize left behind on the v4 run."""
    w = ckpt / "adapter_model.safetensors"
    return w.is_file() and w.stat().st_size > min_bytes


def checkpoint_step(ckpt: Path) -> int | None:
    ts = ckpt / "trainer_state.json"
    if not ts.is_file():
        return None
    try:
        return int(json.loads(ts.read_text(encoding="utf-8")).get("global_step"))
    except Exception:  # noqa: BLE001
        return None


# --- resume preflight ---------------------------------------------------------

@dataclass
class ResumeCheck:
    ok: bool
    step: int          # step training would continue from (0 = fresh)
    detail: str
    runs_dir: Path | None = None
    checkpoint: Path | None = None


def resume_preflight(spec: QueueSpec, job_name: str) -> ResumeCheck:
    """Would resuming this job continue from its checkpoint, or silently restart?

    The abort case this exists for: checkpoints exist on disk but `--resume auto`
    would NOT pick them up, so training would quietly begin again at step 0 and
    throw away days of compute. Callers must treat ok=False as fatal.
    """
    runs_dir = job_runs_dir(spec, job_name)
    if runs_dir is None:
        return ResumeCheck(True, 0, f"{job_name}: no runs_dir resolvable from the "
                                    "queue config; treating as a fresh job")

    existing = all_checkpoints(runs_dir)
    target = resume_auto_target(runs_dir)

    if not existing:
        return ResumeCheck(True, 0, f"{job_name}: no checkpoints under {runs_dir} — "
                                    "a fresh start at step 0 is correct",
                           runs_dir=runs_dir)

    top_step, top_ckpt = existing[-1]

    if target is None:
        return ResumeCheck(
            False, 0,
            f"ABORT: {len(existing)} checkpoint(s) exist under {runs_dir} "
            f"(newest {top_ckpt.name}) but `--resume auto` resolves to NOTHING, so "
            "training would restart at step 0 and discard them",
            runs_dir=runs_dir, checkpoint=top_ckpt)

    picked = checkpoints_in(target)
    if not picked:
        return ResumeCheck(
            False, 0,
            f"ABORT: `--resume auto` picked {target.name}, which holds no "
            f"checkpoint-*, while {top_ckpt} exists — training would restart at 0",
            runs_dir=runs_dir, checkpoint=top_ckpt)

    step, ckpt = picked[-1]
    if not has_real_weights(ckpt):
        return ResumeCheck(
            False, step,
            f"ABORT: resume target {ckpt} has no real adapter weights (stub). "
            "Quarantine it before resuming, or resume will fail/restart",
            runs_dir=runs_dir, checkpoint=ckpt)

    if step <= 0:
        return ResumeCheck(
            False, 0,
            f"ABORT: resume target {ckpt} reports step {step} while checkpoints up "
            f"to {top_step} exist — refusing to restart at 0",
            runs_dir=runs_dir, checkpoint=ckpt)

    recorded = checkpoint_step(ckpt)
    note = ""
    if recorded is not None and recorded != step:
        note = (f" (trainer_state says {recorded}; using the dir name {step})")
    return ResumeCheck(
        True, step,
        f"{job_name}: `--resume auto` -> {ckpt} — continues from step {step}"
        f"{note}",
        runs_dir=runs_dir, checkpoint=ckpt)


# --- throughput ---------------------------------------------------------------

def measured_sec_per_step(runs_dir: Path) -> tuple[float, str] | None:
    """Measured seconds/step from a real run of THIS job, newest first.

    train_stats.json is written by train_qlora at the end of every run including
    a paused one, so a partial run still yields a rate. Preferring this over the
    queue's static est_min_per_step is the difference between the v5 30B's
    advertised ~34 h and its actual ~66 h.
    """
    if not runs_dir.is_dir():
        return None
    best: tuple[float, float, str] | None = None   # (mtime, s/step, detail)
    for run in runs_dir.iterdir():
        stats = run / "train_stats.json"
        if not (run.is_dir() and stats.is_file()):
            continue
        try:
            d = json.loads(stats.read_text(encoding="utf-8"))
            runtime, steps = float(d["train_runtime_s"]), int(d["train_steps"])
        except Exception:  # noqa: BLE001
            continue
        if steps <= 0 or runtime <= 0:
            continue
        rate = runtime / steps
        cand = (stats.stat().st_mtime, rate,
                f"{runtime:,.0f}s / {steps:,} steps in {run.name}")
        if best is None or cand[0] > best[0]:
            best = cand
    return (best[1], best[2]) if best else None


# --- elevation ----------------------------------------------------------------

def is_elevated() -> bool:
    """schtasks /Create /RL HIGHEST needs an elevated shell. Without it the
    create fails, the code falls back to a detached spawn, and the run silently
    stops surviving reboots."""
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:  # noqa: BLE001
        return False


def task_registered(task_name: str) -> bool:
    try:
        r = subprocess.run(["schtasks", "/Query", "/TN", task_name],
                           capture_output=True, text=True, timeout=30)
        return r.returncode == 0
    except Exception:  # noqa: BLE001
        return False


def register_task_command(spec: QueueSpec) -> str:
    """The exact command an ELEVATED shell needs to register this queue's task."""
    return (f'schtasks /Create /TN {spec.task_name} '
            f'/TR "\\"{spec.launcher_path}\\"" /SC ONCE /ST 00:00 /F /RL HIGHEST')


def queue_running_pids() -> list[int]:
    try:
        import disk_guard
        return (disk_guard.find_pids("run_train_queue.py")
                or disk_guard.find_pids("train_daemon.py"))
    except Exception:  # noqa: BLE001
        return []


def describe() -> str:
    """Human-readable snapshot of every known queue. Used by the switches and
    by `python queue_registry.py`."""
    lines = []
    active = detect_active()
    for q in QUEUES:
        state = read_state(q)
        if not state:
            lines.append(f"  {q.key}: {q.state_file} — absent (never run)")
            continue
        aj = active_job(q)
        mark = "  <== ACTIVE" if active and active.key == q.key else ""
        lines.append(f"  {q.key}: {q.state_file} updated={_updated(state)[:19]}"
                     f"  next={aj[0] + ' (' + aj[1] + ')' if aj else 'nothing unfinished'}"
                     f"{mark}")
        for n, s in job_statuses(q).items():
            lines.append(f"       {n:<18} {s}")
    if active is None:
        lines.append("  -> no queue has unfinished work")
    else:
        lines.append(f"  -> active queue: {active.key}  task={active.task_name}  "
                     f"launcher={active.launcher}")
    return "\n".join(lines)


if __name__ == "__main__":
    print(describe())
    a = detect_active()
    if a:
        aj = active_job(a)
        if aj:
            rc = resume_preflight(a, aj[0])
            print(f"\n  resume preflight: {'OK' if rc.ok else 'ABORT'} — {rc.detail}")
    print(f"\n  elevated: {is_elevated()}")
    for q in QUEUES:
        print(f"  task {q.task_name}: "
              f"{'registered' if task_registered(q.task_name) else 'NOT registered'}")
