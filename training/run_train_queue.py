"""Phase 4+ — unattended, resumable TRAINING QUEUE runner.

Drives the sequential v4 queue (configs/queue_v4.yaml): 30B generalist first,
then the three domain-8B specialists. Each job is trained by running the proven
`train_daemon.py` as a SUBPROCESS (clean CUDA/Unsloth state between the 30B MoE
and the dense 8B jobs; a crash in one job cannot take down the queue runner).

Responsibilities layered on top of the daemon:
  * queue_state.json — per-job status (pending/running/completed/failed/skipped)
    so a reboot can detect the in-progress job and resume it from its last
    checkpoint (daemon `--resume auto`, which reads the job's own runs_dir).
  * Per-job preflight: 5090 present by name, disk >= min_disk_free_gb, Ollama
    evicted from the 5090. Power cap is applied by the daemon (--power-limit).
  * One `--resume auto` retry per job (retries_per_job), then auto-SKIP to the
    next independent job rather than wasting the whole run.
  * Thermal COOLDOWN break between jobs (cooldown_min_between_jobs).
  * Adapter backup to <adapter_bank>/<job>/ IMMEDIATELY after each job, plus a
    per-job manifest (base, data, steps, final loss, wall time, sha256s).
  * ntfy at: queue start, each job start (ETA), each job completion (loss + next
    ETA), full-queue completion, and hard-stop/error. (Per-checkpoint ntfy is
    emitted by the daemon itself.)
  * A single-instance lockfile so the at-startup boot trigger can't double-launch
    a queue that is already running.

This runner NEVER merges, quantizes, or repoints the live brain, and never
imports supervisor.py / killswitch.py / brain / llm.

CLI:
  python run_train_queue.py                 # run/resume the queue
  python run_train_queue.py --dry-run       # validate parse+preflight+plan, no train
  python run_train_queue.py --cooldown-min 0  # override cooldown (used by smoke test)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import yaml

import notify

HERE = Path(__file__).resolve().parent
PY = sys.executable  # the venv python running this file

# Windows consoles default to cp1252, which raises UnicodeEncodeError on any
# non-latin-1 char in a log line — a stray glyph must never kill a multi-day
# unattended run. Force UTF-8 (with replacement) for our own stdout/stderr.
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

# Same guarantee for every child (train_daemon.py) we spawn.
_CHILD_ENV = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}


# --- small utils -------------------------------------------------------------

def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _resolve(p: str | Path) -> Path:
    q = Path(p)
    return q if q.is_absolute() else HERE / q


def log(msg: str) -> None:
    print(f"[queue {datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _disk_free_gb(path: Path) -> float:
    return shutil.disk_usage(str(path)).free / (1024 ** 3)


def _pid_alive(pid: int) -> bool:
    """True if a process with this PID currently exists (Windows)."""
    if pid <= 0:
        return False
    try:
        import ctypes
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        h = ctypes.windll.kernel32.OpenProcess(
            PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            return False
        ctypes.windll.kernel32.CloseHandle(h)
        return True
    except Exception:  # noqa: BLE001
        return True  # fail safe: assume alive rather than double-launch


# --- preflight ---------------------------------------------------------------

def gpu_present(name_contains: str) -> tuple[bool, str]:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name", "--format=csv,noheader"],
            text=True, timeout=30)
    except Exception as e:  # noqa: BLE001
        return False, f"nvidia-smi failed: {e}"
    names = [n.strip() for n in out.strip().splitlines() if n.strip()]
    ok = any(name_contains in n for n in names)
    return ok, ", ".join(names) or "(none)"


def evict_ollama() -> str:
    """Unload any resident Ollama model from VRAM (never deletes anything)."""
    try:
        import ollama_util
        rep = ollama_util.free_vram()
        return f"unloaded={rep.get('stopped')}"
    except Exception as e:  # noqa: BLE001
        return f"(ollama evict skipped: {e})"


def disk_guard_alive() -> list[int]:
    """PIDs of any running disk_guard.py. Reuses disk_guard's own process
    lookup so there is one source of truth for 'is the floor guard up'."""
    try:
        import disk_guard
        return disk_guard.find_pids("disk_guard.py")
    except Exception:  # noqa: BLE001
        return []


def arm_disk_guard(floor_gb: float) -> str:
    """Start disk_guard.py detached if it is not already up. Idempotent and
    never fatal — a missing guard degrades to 'unguarded', it does not block
    training. Mirrors resume_training.py's arming so both paths behave alike.

    Nothing in the v5 launch path armed the guard before this: only the v4
    RESUME-TRAINING.bat did, so a 34 h unattended 30B could run with no floor.
    """
    alive = disk_guard_alive()
    if alive:
        return f"disk_guard already armed (pid {alive[0]}, floor {floor_gb}GB)"
    script = HERE / "disk_guard.py"
    if not script.is_file():
        return f"disk_guard NOT armed: {script} missing"
    try:
        flags = 0
        if os.name == "nt":
            flags = subprocess.CREATE_NEW_PROCESS_GROUP | 0x00000008  # DETACHED
        subprocess.Popen(
            [sys.executable, str(script), "--floor-gb", str(floor_gb)],
            cwd=str(HERE), creationflags=flags, close_fds=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return f"disk_guard armed detached (floor {floor_gb}GB)"
    except Exception as e:  # noqa: BLE001
        return f"disk_guard NOT armed ({e})"


def preflight(job_name: str, cfg: dict, job: dict | None = None,
              *, arm_guard: bool = True) -> tuple[bool, str]:
    """Hard-stop gate run immediately before each job.

    `job` is the queue entry, so one job can raise its own disk floor above the
    queue-wide one via `min_disk_free_gb`. The floor is only ever RAISED, never
    lowered — a per-job value below the queue floor is ignored, so a typo in one
    entry cannot weaken the gate.
    """
    pf = cfg.get("preflight", {})
    name_contains = pf.get("gpu_name_contains", "5090")
    min_disk = float(pf.get("min_disk_free_gb", 60))

    floor_src = "queue"
    if job and job.get("min_disk_free_gb") is not None:
        job_min = float(job["min_disk_free_gb"])
        if job_min > min_disk:
            min_disk, floor_src = job_min, f"job:{job.get('name', job_name)}"

    ok_gpu, gpus = gpu_present(name_contains)
    free = _disk_free_gb(HERE)
    ev = evict_ollama()

    guard = ""
    if pf.get("arm_disk_guard"):
        guard_floor = float(pf.get("disk_guard_floor_gb", 20))
        if arm_guard:
            guard = "; " + arm_disk_guard(guard_floor)
        else:
            alive = disk_guard_alive()
            guard = ("; disk_guard "
                     + (f"UP (pid {alive[0]})" if alive
                        else "DOWN — would be armed at run time")
                     + f", floor {guard_floor}GB")

    detail = (f"gpu[{name_contains}]={'OK' if ok_gpu else 'MISSING'} ({gpus}); "
              f"disk_free={free:.1f}GB (min {min_disk} from {floor_src}); {ev}"
              f"{guard}")

    if not ok_gpu:
        return False, f"HARD: GPU '{name_contains}' not present — {detail}"
    if free < min_disk:
        return False, f"HARD: disk below floor — {detail}"
    return True, detail


# --- ETA ---------------------------------------------------------------------

def estimate_steps(job_cfg_path: Path, dataset_path: Path) -> int:
    """steps = ceil(n_examples / (batch * grad_accum)) * epochs.

    The per-epoch ceiling matters: the Trainer floors the dataloader per epoch and
    multiplies, so ceil(n*epochs/(bs*ga)) is off by one on the v5 30B — it gives
    3293 where the live run reports max_steps=3294.
    """
    with open(job_cfg_path, encoding="utf-8") as f:
        jc = yaml.safe_load(f)
    t = jc.get("train", {})
    epochs = float(t.get("num_train_epochs", 1))
    bs = int(t.get("per_device_train_batch_size", 1))
    ga = int(t.get("gradient_accumulation_steps", 1))
    n = 0
    with open(dataset_path, encoding="utf-8") as f:
        for _ in f:
            n += 1
    if bs * ga == 0:
        return 0
    return int(math.ceil(n / (bs * ga)) * epochs)


def job_eta(job: dict, job_cfg_path: Path,
            dataset_path: Path) -> tuple[float, float, str]:
    """(total_min, remaining_min, note) for one job.

    Prefers a MEASURED seconds/step from a completed or paused run of this job
    over the queue's static est_min_per_step. On the v5 30B that is the whole
    story: est_min_per_step 0.62 (37.2 s/step, measured on v4) against an actual
    71.8 s/step, i.e. ~34 h advertised versus ~66 h real. It also subtracts the
    steps already banked in a checkpoint, so a resumed job reports what is left
    rather than starting the clock over.
    """
    total_steps = estimate_steps(job_cfg_path, dataset_path)
    static_rate = float(job.get("est_min_per_step", 1.0)) * 60.0   # -> s/step
    rate, src = static_rate, "static est_min_per_step"

    done = 0
    try:
        import queue_registry as qr
        jc = yaml.safe_load(job_cfg_path.read_text(encoding="utf-8")) or {}
        rd = jc.get("runs_dir")
        if rd:
            runs_dir = _resolve(rd)
            m = qr.measured_sec_per_step(runs_dir)
            if m:
                rate, src = m[0], f"measured {m[0]:.1f}s/step ({m[1]})"
            cks = qr.all_checkpoints(runs_dir)
            if cks:
                done = min(cks[-1][0], total_steps)
    except Exception:  # noqa: BLE001
        pass

    total_min = round(total_steps * rate / 60.0, 1)
    remaining_min = round(max(0, total_steps - done) * rate / 60.0, 1)
    note = src + (f"; {done}/{total_steps} steps already banked" if done else "")
    return total_min, remaining_min, note


def eta_min(job: dict, job_cfg_path: Path, dataset_path: Path) -> float:
    """Remaining minutes — what the operator is actually waiting for."""
    return job_eta(job, job_cfg_path, dataset_path)[1]


# --- state -------------------------------------------------------------------

def load_state(state_path: Path, jobs: list[dict]) -> dict:
    if state_path.is_file():
        try:
            return json.loads(state_path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            log(f"state file unreadable, starting fresh: {state_path}")
    return {
        "created": _now(),
        "jobs": {j["name"]: {"status": "pending"} for j in jobs},
        "order": [j["name"] for j in jobs],
    }


def save_state(state_path: Path, state: dict) -> None:
    state["updated"] = _now()
    state_path.parent.mkdir(parents=True, exist_ok=True)
    state_path.write_text(json.dumps(state, indent=2, default=str), encoding="utf-8")


# --- adapter backup + manifest ----------------------------------------------

def backup_adapter(run_dir: Path, bank_job_dir: Path) -> list[str]:
    """Copy the final adapter (run_dir root files + tokenizer) to the bank.

    Excludes checkpoint-*/ subdirs (intermediate optimizer state) — the merge
    only needs the final adapter_config.json + adapter_model.safetensors +
    tokenizer. Returns the list of copied filenames.
    """
    bank_job_dir.mkdir(parents=True, exist_ok=True)
    copied = []
    for item in run_dir.iterdir():
        if item.is_dir():
            continue  # skip checkpoint-*/ etc.
        shutil.copy2(item, bank_job_dir / item.name)
        copied.append(item.name)
    return copied


def write_manifest(bank_job_dir: Path, manifest: dict) -> Path:
    mp = bank_job_dir / "manifest.json"
    mp.write_text(json.dumps(manifest, indent=2, default=str), encoding="utf-8")
    return mp


# --- run one job -------------------------------------------------------------

def run_daemon(job_cfg: str, power_limit: int | None, resume: bool,
               log_path: Path) -> int:
    """Launch train_daemon.py as a subprocess; stream its output to log_path."""
    cmd = [PY, str(HERE / "train_daemon.py"), "--config", job_cfg]
    if power_limit:
        cmd += ["--power-limit", str(power_limit)]
    if resume:
        cmd += ["--resume", "auto"]
    log(f"exec: {' '.join(cmd)}  (log -> {log_path.name})")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a", encoding="utf-8") as lf:
        lf.write(f"\n===== daemon start {_now()} : {' '.join(cmd)} =====\n")
        lf.flush()
        proc = subprocess.Popen(cmd, cwd=str(HERE), stdout=lf,
                                stderr=subprocess.STDOUT, env=_CHILD_ENV)
        return proc.wait()


def read_job_stats(runs_dir: Path) -> dict:
    """Pull final stats from the daemon/trainer state left in the job's runs_dir."""
    out: dict = {}
    ds = runs_dir / "daemon_state.json"
    if ds.is_file():
        try:
            out["daemon_state"] = json.loads(ds.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass
    run_dir = None
    st = out.get("daemon_state", {})
    if st.get("run_dir"):
        run_dir = Path(st["run_dir"])
    if run_dir and (run_dir / "train_stats.json").is_file():
        try:
            out["train_stats"] = json.loads(
                (run_dir / "train_stats.json").read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            pass
    out["run_dir"] = str(run_dir) if run_dir else None
    return out


# --- main --------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--queue", default="configs/queue_v4.yaml")
    ap.add_argument("--dry-run", action="store_true",
                    help="validate parse + preflight + plan; do not train")
    ap.add_argument("--cooldown-min", type=float, default=None,
                    help="override cooldown between jobs (minutes)")
    args = ap.parse_args()

    qpath = _resolve(args.queue)
    with open(qpath, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    jobs = cfg["queue"]
    bank_root = Path(cfg["adapter_bank"])
    state_path = _resolve(cfg.get("state_file", "queue_state.json"))
    retries = int(cfg.get("retries_per_job", 1))
    power_limit = cfg.get("power_limit_watts", 400)
    cooldown = (args.cooldown_min if args.cooldown_min is not None
                else float(cfg.get("cooldown_min_between_jobs", 45)))
    logs_dir = _resolve("logs")

    # single-instance lock (so the at-startup boot trigger can't double-launch)
    lock = _resolve("runs_queue/queue.lock")
    lock.parent.mkdir(parents=True, exist_ok=True)
    if not args.dry_run:
        if lock.is_file():
            txt = lock.read_text(encoding="utf-8").strip()
            try:
                other_pid = int(txt.split()[0])
            except Exception:  # noqa: BLE001
                other_pid = -1
            if other_pid != os.getpid() and _pid_alive(other_pid):
                log(f"another queue instance is active (lock={txt}); exiting.")
                return 0
            log(f"stale lock found (pid {other_pid} not alive) — stealing it.")
        lock.write_text(f"{os.getpid()} @ {_now()}", encoding="utf-8")

    state = load_state(state_path, jobs)
    if not args.dry_run:
        # A dry run must leave no trace: don't create/rewrite the state file.
        save_state(state_path, state)

    log(f"queue: {[j['name'] for j in jobs]}  cooldown={cooldown}min "
        f"retries/job={retries}  bank={bank_root}")

    # ETA per job (for messages)
    etas = {}
    for j in jobs:
        try:
            etas[j["name"]] = eta_min(j, _resolve(j["config"]),
                                      _resolve(j["dataset"]))
        except Exception as e:  # noqa: BLE001
            etas[j["name"]] = -1
            log(f"eta calc failed for {j['name']}: {e}")

    total_eta = round(sum(v for v in etas.values() if v > 0) / 60, 1)

    if args.dry_run:
        log("DRY RUN — validating preflight + plan only")
        # arm_guard=False: a dry run must not start a background process.
        ok, detail = preflight("(dry)", cfg, arm_guard=False)
        log(f"preflight: {'OK' if ok else 'FAIL'} — {detail}")
        queue_floor = float(cfg.get("preflight", {}).get("min_disk_free_gb", 60))
        free_now = _disk_free_gb(HERE)
        for n, j in enumerate(jobs, 1):
            st = state["jobs"].get(j["name"], {}).get("status")
            floor = max(queue_floor, float(j.get("min_disk_free_gb") or 0))
            flag = "" if free_now >= floor else "  << WOULD HARD-STOP"
            log(f"  {n}. job {j['name']}: status={st} eta={etas[j['name']]}min "
                f"cfg={j['config']} data={j['dataset']} "
                f"disk_floor={floor:g}GB{flag}")
            try:
                tot, rem, note = job_eta(j, _resolve(j["config"]),
                                         _resolve(j["dataset"]))
                log(f"       ETA basis: {note}; total {tot/60:.1f}h, "
                    f"remaining {rem/60:.1f}h")
            except Exception as e:  # noqa: BLE001
                log(f"       ETA basis unavailable: {e}")
        # resume-detection demonstration
        inprog = [n for n, v in state["jobs"].items()
                  if v.get("status") == "running"]
        log(f"resume-on-boot would resume: {inprog or '(none; start first pending)'}")
        log(f"total queue ETA ≈ {total_eta}h (+cooldowns)")
        return 0

    try:
        notify.send("Jarvis train queue",
                    f"QUEUE START — {len(jobs)} jobs, total ETA ≈ {total_eta}h. "
                    f"Order: {', '.join(j['name'] for j in jobs)}.",
                    priority="high", tags="rocket")

        for i, job in enumerate(jobs):
            name = job["name"]
            jstate = state["jobs"].setdefault(name, {"status": "pending"})
            if jstate.get("status") in ("completed", "skipped"):
                log(f"job {name} already {jstate['status']}, skipping")
                continue

            # preflight (hard-stop on GPU/disk; `job` may raise the disk floor)
            ok, detail = preflight(name, cfg, job)
            log(f"[{name}] preflight: {detail}")
            if not ok:
                notify.send("Jarvis train queue",
                            f"HARD-STOP before {name}: {detail}",
                            priority="max", tags="rotating_light")
                jstate["status"] = "blocked"
                jstate["error"] = detail
                save_state(state_path, state)
                return 2

            next_eta = None
            for j2 in jobs[i + 1:]:
                next_eta = etas.get(j2["name"])
                break

            # was this job already in progress (interrupted)? -> resume
            resume = jstate.get("status") == "running"
            jstate["status"] = "running"
            jstate["started"] = jstate.get("started") or _now()
            jstate["resumed"] = resume
            save_state(state_path, state)

            notify.send("Jarvis train queue",
                        f"JOB {i+1}/{len(jobs)} {'RESUME' if resume else 'START'}: "
                        f"{name} — ETA ≈ {etas[name]}min "
                        f"({round(etas[name]/60,1)}h). {detail}",
                        tags="arrow_forward")

            job_log = logs_dir / f"{name}.log"
            runs_dir = _resolve(_job_runs_dir(_resolve(job["config"])))

            attempt = 0
            rc = run_daemon(job["config"], power_limit, resume, job_log)
            while rc != 0 and attempt < retries:
                attempt += 1
                log(f"[{name}] daemon rc={rc}; retry {attempt}/{retries} "
                    f"with --resume auto")
                notify.send("Jarvis train queue",
                            f"{name}: crash (rc={rc}); auto-retry "
                            f"{attempt}/{retries} from last checkpoint.",
                            priority="high", tags="warning")
                time.sleep(60)  # brief backoff
                rc = run_daemon(job["config"], power_limit, True, job_log)

            stats = read_job_stats(runs_dir)
            dstate = stats.get("daemon_state", {})
            tstats = stats.get("train_stats", {})

            if rc != 0 or dstate.get("status") == "failed":
                jstate["status"] = "skipped"
                jstate["error"] = f"rc={rc} status={dstate.get('status')}"
                save_state(state_path, state)
                notify.send("Jarvis train queue",
                            f"JOB {name} FAILED after {retries} retries "
                            f"(rc={rc}) — auto-skipping to next.",
                            priority="max", tags="x")
                continue

            if dstate.get("status") == "paused":
                jstate["status"] = "running"  # leave resumable
                save_state(state_path, state)
                notify.send("Jarvis train queue",
                            f"JOB {name} PAUSED (operator sentinel). Queue halting; "
                            "re-run to resume.", tags="double_vertical_bar")
                return 0

            # SUCCESS — back up adapter + manifest immediately
            run_dir = Path(stats["run_dir"]) if stats.get("run_dir") else None
            bank_job = bank_root / name
            copied, shas = [], {}
            if run_dir and run_dir.is_dir():
                copied = backup_adapter(run_dir, bank_job)
                for fn in copied:
                    fp = bank_job / fn
                    if fp.suffix in (".safetensors", ".json", ".model"):
                        try:
                            shas[fn] = _sha256(fp)
                        except Exception:  # noqa: BLE001
                            pass
            manifest = {
                "job": name,
                "base_model": _cfg_field(_resolve(job["config"]), "model"),
                "dataset": job["dataset"],
                "steps": tstats.get("train_steps") or dstate.get("global_step"),
                "final_loss": tstats.get("final_loss"),
                "wall_time_s": tstats.get("train_runtime_s"),
                "peak_vram_gib": tstats.get("peak_vram_gib"),
                "run_dir": stats.get("run_dir"),
                "adapter_bank": str(bank_job),
                "adapter_files": copied,
                "sha256": shas,
                "completed": _now(),
            }
            write_manifest(bank_job, manifest)

            jstate["status"] = "completed"
            jstate["manifest"] = str(bank_job / "manifest.json")
            jstate["steps"] = manifest["steps"]
            jstate["final_loss"] = manifest["final_loss"]
            save_state(state_path, state)

            nxt = (f"next ≈ {round((next_eta or 0)/60,1)}h"
                   if next_eta and next_eta > 0 else "no more jobs")
            notify.send("Jarvis train queue",
                        f"JOB {name} COMPLETE — {manifest['steps']} steps, "
                        f"loss={manifest['final_loss']}, "
                        f"{round((manifest['wall_time_s'] or 0)/3600,2)}h. "
                        f"Adapter banked. {nxt}.",
                        priority="high", tags="white_check_mark")

            # cooldown before the next job (skip after the last one)
            more = any(state["jobs"][j2["name"]]["status"] not in
                       ("completed", "skipped") for j2 in jobs[i + 1:])
            if more and cooldown > 0:
                log(f"cooldown {cooldown}min before next job")
                notify.send("Jarvis train queue",
                            f"Cooldown {cooldown}min for thermals before next job.",
                            tags="snowflake")
                time.sleep(cooldown * 60)

        # queue complete
        done = [n for n, v in state["jobs"].items() if v["status"] == "completed"]
        skipped = [n for n, v in state["jobs"].items() if v["status"] == "skipped"]
        state["status"] = "complete"
        save_state(state_path, state)
        notify.send("Jarvis train queue",
                    f"QUEUE COMPLETE — {len(done)}/{len(jobs)} trained "
                    f"({', '.join(done)}). Skipped: {skipped or 'none'}. "
                    "Adapters banked; merges wait for operator.",
                    priority="max", tags="checkered_flag")
        return 0
    finally:
        if not args.dry_run and lock.is_file():
            try:
                lock.unlink()
            except Exception:  # noqa: BLE001
                pass


def _job_runs_dir(job_cfg_path: Path) -> str:
    with open(job_cfg_path, encoding="utf-8") as f:
        jc = yaml.safe_load(f)
    return jc.get("runs_dir", "runs")


def _cfg_field(job_cfg_path: Path, field: str):
    with open(job_cfg_path, encoding="utf-8") as f:
        jc = yaml.safe_load(f)
    return jc.get(field)


if __name__ == "__main__":
    raise SystemExit(main())
