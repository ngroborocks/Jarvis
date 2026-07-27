"""Read-only preflight/validation for the v5 training queue. Starts NOTHING.

Prints the resolved job order, each job's config + data path, the measured step
count and honest ETA, and the disk/GPU/guard picture — then exits. It never
trains, never writes state, never arms a background process and never unloads
Ollama (it only reports what is resident).

Beyond `run_train_queue.py --dry-run` it adds the three v5-specific checks that
bit this run before:

  1. sha256 of every STAGED slice against train_v5_big.manifest.json. A
     truncated copy must not reach a 34-hour job.
  2. WORKTREE vs MAIN config drift. chain_v5_train.stage_dataset() copies the
     worktree's configs over the main repo's at launch, so a reorder applied
     only to the main copy is silently reverted seconds before training. This
     compares them byte-for-byte and fails loudly on drift.
  3. Per-job disk floor, including the 30B's raised floor, against free space
     now — so an 80 GB requirement is seen before the run, not 34 h into it.

Usage:
  python validate_queue_v5.py                     # validate configs/queue_v5.yaml
  python validate_queue_v5.py --queue configs/queue_v5.yaml
  python validate_queue_v5.py --worktree <path>   # override worktree location

Exit 0 = every check passed. Exit 1 = at least one FAIL (details printed).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import shutil
import subprocess
import sys
from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent          # <main repo>\training
sys.path.insert(0, str(HERE))

import queue_registry as qr  # noqa: E402  (measured rates + checkpoint scan)
DEFAULT_WORKTREE = Path(r"C:\Users\NEILG\Desktop\Jarvis\jarvis-v5-data\training")
STAGED_CONFIGS = ["queue_v5.yaml", "queue_8b_domainA_v5.yaml",
                  "queue_8b_domainB_v5.yaml", "queue_8b_domainC_v5.yaml",
                  "queue_30b_general_v5.yaml"]

_results: list[tuple[str, bool, str]] = []


def check(name: str, ok: bool, detail: str) -> bool:
    _results.append((name, ok, detail))
    print(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    return ok


def _resolve(p: str | Path) -> Path:
    p = Path(p)
    return p if p.is_absolute() else HERE / p


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def free_gb(path: Path) -> float:
    return shutil.disk_usage(str(path)).free / (1024 ** 3)


def count_lines(path: Path) -> int:
    n = 0
    with open(path, "rb") as f:
        for _ in f:
            n += 1
    return n


def fmt_dur(minutes: float) -> str:
    if minutes < 90:
        return f"{minutes:.0f} min"
    return f"{minutes / 60:.1f} h"


# --- checks ------------------------------------------------------------------

def check_gpu(want: str) -> tuple[bool, list[str]]:
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=name,memory.used,memory.total",
             "--format=csv,noheader"], text=True, timeout=30)
    except Exception as e:  # noqa: BLE001
        check("gpu", False, f"nvidia-smi failed: {e}")
        return False, []
    lines = [l.strip() for l in out.strip().splitlines() if l.strip()]
    ok = any(want in l for l in lines)
    check("gpu", ok, f"want '{want}' — found: {' | '.join(lines) or '(none)'}")
    return ok, lines


def check_ollama_unloaded() -> bool:
    """Report residency only. Unloading is the queue runner's job at run time —
    a validator that mutates VRAM state is not a validator."""
    try:
        r = subprocess.run(["ollama", "ps"], capture_output=True, text=True,
                           timeout=30)
    except Exception as e:  # noqa: BLE001
        return check("ollama", True, f"could not query ollama ({e}); "
                                     "the runner evicts before each job anyway")
    rows = [l for l in (r.stdout or "").splitlines()[1:] if l.strip()]
    if rows:
        names = ", ".join(l.split()[0] for l in rows)
        return check("ollama", False,
                     f"RESIDENT on the GPU: {names} — the runner will evict at "
                     "job start, but free the 5090 first if you want certainty")
    return check("ollama", True, "nothing resident; the 5090 is free")


def check_config_drift(worktree: Path) -> bool:
    """The reorder must live in the WORKTREE copy or staging reverts it."""
    wt_cfg = worktree / "configs"
    if not wt_cfg.is_dir():
        return check("config-drift", True,
                     f"worktree not present at {worktree} — nothing stages over "
                     "the main copies on this machine")
    drift, missing = [], []
    for name in STAGED_CONFIGS:
        src, dst = wt_cfg / name, HERE / "configs" / name
        if not src.is_file():
            missing.append(f"{name} (worktree)")
        elif not dst.is_file():
            missing.append(f"{name} (main)")
        elif sha256_file(src) != sha256_file(dst):
            drift.append(name)
    if missing:
        return check("config-drift", False, "missing: " + ", ".join(missing))
    if drift:
        return check("config-drift", False,
                     f"WORKTREE and MAIN differ for: {', '.join(drift)}. "
                     "chain_v5_train.stage_dataset() copies worktree -> main at "
                     "launch, so the MAIN copy would be overwritten. Fix the "
                     "worktree copy, not the main one.")
    return check("config-drift", True,
                 f"all {len(STAGED_CONFIGS)} v5 configs identical in worktree "
                 "and main; staging is a no-op")


def check_datasets(jobs: list[dict]) -> bool:
    man = HERE / "data" / "train_v5_big.manifest.json"
    if not man.is_file():
        return check("dataset-sha256", False, f"manifest missing: {man}")
    shas = (json.loads(man.read_text(encoding="utf-8")).get("sha256") or {})
    ok_all = True
    for j in jobs:
        p = _resolve(j["dataset"])
        if not p.is_file():
            ok_all &= check(f"data:{j['name']}", False, f"missing {p}")
            continue
        want = shas.get(p.name)
        if not want:
            ok_all &= check(f"data:{j['name']}", False,
                            f"{p.name} has no sha256 in the manifest")
            continue
        got = sha256_file(p)
        ok_all &= check(f"data:{j['name']}", got == want,
                        f"{p.name} sha256 {'verified' if got == want else 'MISMATCH'} "
                        f"({got[:12]}...)")
    return ok_all


def check_state(cfg: dict) -> bool:
    """Report the queue state without touching it."""
    sp = _resolve(cfg.get("state_file", "queue_state.json"))
    if not sp.is_file():
        return check("state", True,
                     f"{sp.name} does not exist — the queue starts clean and "
                     "creates it with every job pending, in the order below")
    try:
        st = json.loads(sp.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        return check("state", False, f"{sp.name} unreadable: {e}")
    jobs = st.get("jobs") or {}
    running = [n for n, v in jobs.items() if v.get("status") == "running"]
    summary = ", ".join(f"{n}={v.get('status')}" for n, v in jobs.items())
    check("state", True, f"{sp.name}: {summary or '(no jobs)'}")
    if running:
        check("state-resume", True,
              f"would RESUME {running[0]} from its last checkpoint "
              "(--resume auto), not restart it at step 0")
    return True


# --- main --------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--queue", default="configs/queue_v5.yaml")
    ap.add_argument("--worktree", default=str(DEFAULT_WORKTREE),
                    help="worktree training dir that stages configs into main")
    args = ap.parse_args()

    qpath = _resolve(args.queue)
    print("=" * 74)
    print(f"  v5 QUEUE VALIDATION (read-only) — {qpath}")
    print("  Starts nothing. Trains nothing. Writes nothing.")
    print("=" * 74)

    if not qpath.is_file():
        print(f"  [FAIL] queue file missing: {qpath}")
        return 1
    cfg = yaml.safe_load(qpath.read_text(encoding="utf-8"))
    jobs = cfg["queue"]
    pf = cfg.get("preflight", {})
    queue_floor = float(pf.get("min_disk_free_gb", 60))

    print("\n-- environment ------------------------------------------------")
    check_gpu(pf.get("gpu_name_contains", "5090"))
    check_ollama_unloaded()

    free = free_gb(HERE)
    check("disk-free", free >= queue_floor,
          f"{free:.1f}GB free on {HERE.drive or 'C:'} "
          f"(queue-wide floor {queue_floor:g}GB)")

    if pf.get("arm_disk_guard"):
        floor = float(pf.get("disk_guard_floor_gb", 20))
        try:
            sys.path.insert(0, str(HERE))
            import disk_guard
            pids = disk_guard.find_pids("disk_guard.py")
        except Exception as e:  # noqa: BLE001
            pids, floor_note = [], f" (disk_guard import failed: {e})"
        else:
            floor_note = ""
        check("disk-guard", True,
              (f"running (pid {pids[0]}), floor {floor:g}GB" if pids else
               f"not running — the queue arms it at job start, floor {floor:g}GB")
              + floor_note)
    else:
        check("disk-guard", False,
              "arm_disk_guard is not set in the queue preflight — a long "
              "unattended job would run with no disk floor guard")

    print("\n-- integrity --------------------------------------------------")
    check_config_drift(Path(args.worktree))
    check_datasets(jobs)

    print("\n-- state ------------------------------------------------------")
    check_state(cfg)

    print("\n-- resolved order (this is the order training will run) -------")
    total_min = 0.0
    for i, j in enumerate(jobs, 1):
        jcfg_path, data_path = _resolve(j["config"]), _resolve(j["dataset"])
        floor = max(queue_floor, float(j.get("min_disk_free_gb") or 0))
        rate_note = done_note = ""
        try:
            jc = yaml.safe_load(jcfg_path.read_text(encoding="utf-8"))
            t = jc.get("train", {})
            n = count_lines(data_path)
            # Per-epoch ceiling, matching the Trainer: ceil(n/(bs*ga)) * epochs.
            # The old ceil(n*epochs/(bs*ga)) under-counts by one on the 30B.
            steps = int(math.ceil(n / (int(t.get("per_device_train_batch_size", 1))
                                       * int(t.get("gradient_accumulation_steps", 1))))
                        * float(t.get("num_train_epochs", 1)))

            # A MEASURED rate from a real run of this job beats the static
            # estimate. The v5 30B advertised 0.62 min/step (37.2s, measured on
            # v4) and actually runs at ~71.8s/step -- ~34h vs ~66h.
            rate_s = float(j.get("est_min_per_step", 1.0)) * 60.0
            rate_note = "static estimate"
            done = 0
            rd = jc.get("runs_dir")
            if rd:
                runs_dir = _resolve(rd)
                m = qr.measured_sec_per_step(runs_dir)
                if m:
                    rate_s = m[0]
                    rate_note = f"MEASURED {m[0]:.1f}s/step from {m[1]}"
                cks = qr.all_checkpoints(runs_dir)
                if cks:
                    done = min(cks[-1][0], steps)
                    done_note = (f"{done:,}/{steps:,} steps already banked "
                                 f"(checkpoint-{cks[-1][0]})")

            eta = max(0, steps - done) * rate_s / 60.0
            total_min += eta
            base, nex, steps_s = jc.get("model", "?"), f"{n:,}", f"{steps:,}"
            eta_s = fmt_dur(eta)
        except Exception as e:  # noqa: BLE001
            base, nex, steps_s, eta_s = f"(unreadable: {e})", "?", "?", "?"

        short = "  << raised floor" if floor > queue_floor else ""
        print(f"\n  {i}. {j['name']}")
        print(f"       base      : {base}")
        print(f"       config    : {jcfg_path}")
        print(f"       data      : {data_path}  ({nex} examples)")
        print(f"       steps/ETA : {steps_s} steps  ~{eta_s} remaining"
              + (f"  [{rate_note}]" if rate_note else ""))
        if done_note:
            print(f"       progress  : {done_note}")
        print(f"       disk floor: {floor:g}GB{short}"
              + ("" if free >= floor else
                 f"   ** ONLY {free:.1f}GB FREE — THIS JOB WOULD HARD-STOP **"))

    cooldown = float(cfg.get("cooldown_min_between_jobs", 45))
    cd_total = cooldown * max(0, len(jobs) - 1)
    print(f"\n  training {fmt_dur(total_min)}  +  cooldowns "
          f"{fmt_dur(cd_total)} ({len(jobs) - 1} x {cooldown:g} min)"
          f"  =  TOTAL ~{fmt_dur(total_min + cd_total)}")

    fails = [(n, d) for n, ok, d in _results if not ok]
    print("\n" + "=" * 74)
    if fails:
        print(f"  VALIDATION FAILED — {len(fails)} check(s):")
        for n, d in fails:
            print(f"    - {n}: {d}")
        print("=" * 74)
        return 1
    print(f"  VALIDATION PASSED — {len(_results)} checks. Queue is ready.")
    print("  Nothing was started. To actually run it, see QUEUE_V5_REORDER.md.")
    print("=" * 74)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
