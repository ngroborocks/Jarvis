"""Proof for the v5 resume wiring (fix/v5-resume-wiring).

Everything runs against FIXTURES in a temp dir — no GPU, no training, no touching
the live queue state or any real checkpoint. The four things being proven are the
four ways the old wiring failed:

  1. Queue detection resolves to v5, not v4, when v5 is the queue in progress —
     including the exact live situation where BOTH state files say "running"
     because the broken resume flipped v4's completed job back to running.
  2. A stale status="running" left by a dead process RESUMES from its checkpoint
     rather than skipping the job or restarting it at step 0.
  3. The step-0 abort guard FIRES when checkpoints exist but `--resume auto`
     would not pick them up, and when the resume target is a weightless stub.
  4. The ETA estimator prefers measured s/step from a real run over the queue's
     static est_min_per_step.

  python test_queue_resume_wiring.py
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import queue_registry as qr  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(cond), detail))


# --- fixture builders ---------------------------------------------------------

def write_json(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2), encoding="utf-8")


def make_queue_yaml(root: Path, name: str, job: str, runs_dir: str) -> None:
    (root / "configs").mkdir(parents=True, exist_ok=True)
    (root / "configs" / f"{job}_cfg.yaml").write_text(
        f"model: fake/model\nruns_dir: {runs_dir}\n"
        "train:\n  num_train_epochs: 2\n  per_device_train_batch_size: 1\n"
        "  gradient_accumulation_steps: 8\n", encoding="utf-8")
    (root / "configs" / name).write_text(
        "queue:\n"
        f"  - name: {job}\n"
        f"    config: configs/{job}_cfg.yaml\n"
        f"    dataset: data/{job}.jsonl\n"
        "    est_min_per_step: 0.62\n", encoding="utf-8")


def make_checkpoint(run_dir: Path, step: int, *, stub: bool = False) -> Path:
    ck = run_dir / f"checkpoint-{step}"
    ck.mkdir(parents=True, exist_ok=True)
    # 2 MB counts as real weights (threshold is 1 MB); 10 bytes is a stub.
    (ck / "adapter_model.safetensors").write_bytes(b"\0" * (10 if stub else 2 << 20))
    write_json(ck / "trainer_state.json", {"global_step": step, "max_steps": 3294})
    return ck


# --- 1. queue detection -------------------------------------------------------

def test_detect_prefers_v5_when_both_say_running(root: Path) -> None:
    """The live failure: the broken resume flipped v4's COMPLETED 30b-general to
    'running', so both state files claim to be in progress. v5 must still win —
    it is the one that was actually updated last."""
    qr.HERE = root
    write_json(root / "queue_state.json", {
        "updated": "2026-07-27T21:39:49+00:00",
        "jobs": {"30b-general": {"status": "running"},
                 "8b-domainA": {"status": "completed"}},
        "order": ["30b-general", "8b-domainA"]})
    write_json(root / "queue_state_v5.json", {
        "updated": "2026-07-27T21:43:23+00:00",
        "jobs": {"30b-general-v5": {"status": "running"},
                 "8b-domainA-v5": {"status": "pending"}},
        "order": ["30b-general-v5", "8b-domainA-v5"]})

    active = qr.detect_active()
    check("detect: resolves to v5 (not v4) when both say running",
          active is not None and active.key == "v5",
          f"got {active.key if active else None}")
    check("detect: yields the v5 Task Scheduler task",
          active is not None and active.task_name == "JarvisTrainQueueV5",
          f"got {active.task_name if active else None}")
    check("detect: yields the v5 launcher, never the v4 one",
          active is not None and active.launcher.endswith("run_queue_v5_launcher.cmd"),
          f"got {active.launcher if active else None}")
    aj = qr.active_job(active) if active else None
    check("detect: names the v5 job, not '30b-general'",
          aj is not None and aj[0] == "30b-general-v5",
          f"got {aj}")


def test_detect_skips_finished_queue(root: Path) -> None:
    """With v4 correctly recorded as finished it must not be a candidate at all,
    so detection cannot regress to it even if v5's file is older."""
    qr.HERE = root
    write_json(root / "queue_state.json", {
        "updated": "2026-07-28T23:59:59+00:00",       # NEWER than v5
        "jobs": {"30b-general": {"status": "completed"},
                 "8b-domainA": {"status": "completed"}},
        "order": ["30b-general", "8b-domainA"]})
    write_json(root / "queue_state_v5.json", {
        "updated": "2026-07-27T21:43:23+00:00",
        "jobs": {"30b-general-v5": {"status": "running"}},
        "order": ["30b-general-v5"]})
    active = qr.detect_active()
    check("detect: a fully completed v4 is never selected, even when newer",
          active is not None and active.key == "v5",
          f"got {active.key if active else None}")


def test_detect_none_when_all_done(root: Path) -> None:
    qr.HERE = root
    write_json(root / "queue_state.json", {
        "updated": "2026-07-20T00:00:00+00:00",
        "jobs": {"30b-general": {"status": "completed"}}, "order": ["30b-general"]})
    write_json(root / "queue_state_v5.json", {
        "updated": "2026-07-27T00:00:00+00:00",
        "jobs": {"30b-general-v5": {"status": "completed"}},
        "order": ["30b-general-v5"]})
    check("detect: returns None when every queue is finished",
          qr.detect_active() is None, f"got {qr.detect_active()}")


def test_explicit_override(root: Path) -> None:
    qr.HERE = root
    check("detect: --queue v4 override is honoured",
          qr.by_key("v4").task_name == "JarvisTrainQueueV4")
    check("detect: bare '5' resolves to v5",
          qr.by_key("5").key == "v5")


# --- 2. stale running resumes from its checkpoint -----------------------------

def test_stale_running_resumes_from_checkpoint(root: Path) -> None:
    """Mirrors the live 30b-general-v5: status='running' written by a process
    that is now dead, with checkpoints one level deeper than `runs_queue/<job>/`."""
    qr.HERE = root
    make_queue_yaml(root, "queue_v5.yaml", "30b-general-v5",
                    "runs_queue/30b-general-v5")
    write_json(root / "queue_state_v5.json", {
        "updated": "2026-07-27T21:43:23+00:00",
        "jobs": {"30b-general-v5": {"status": "running"}},
        "order": ["30b-general-v5"]})
    run = root / "runs_queue" / "30b-general-v5" / "20260727-011655"
    make_checkpoint(run, 575)
    make_checkpoint(run, 587)

    spec = qr.by_key("v5")
    aj = qr.active_job(spec)
    check("stale running: status 'running' is treated as RESUME, not skip",
          aj == ("30b-general-v5", "running"), f"got {aj}")

    rc = qr.resume_preflight(spec, "30b-general-v5")
    check("stale running: preflight passes", rc.ok, rc.detail)
    check("stale running: resumes from step 587, not 0 and not 575",
          rc.step == 587, f"got step {rc.step} — {rc.detail}")
    check("stale running: points at the real checkpoint dir",
          rc.checkpoint is not None and rc.checkpoint.name == "checkpoint-587",
          f"got {rc.checkpoint}")


def test_checkpoints_are_one_level_deep(root: Path) -> None:
    """The operator's `ls runs_queue/<job>/checkpoint-*` came back empty. Prove
    that is a listing-depth artifact and the checkpoints are really there."""
    qr.HERE = root
    runs_dir = root / "runs_queue" / "30b-general-v5"
    make_checkpoint(runs_dir / "20260727-011655", 587)
    shallow = list(runs_dir.glob("checkpoint-*"))
    deep = qr.all_checkpoints(runs_dir)
    check("depth: nothing matches runs_queue/<job>/checkpoint-* (the empty listing)",
          shallow == [], f"got {shallow}")
    check("depth: all_checkpoints finds it one level deeper",
          [s for s, _ in deep] == [587], f"got {deep}")


# --- 3. the step-0 abort guard ------------------------------------------------

def test_abort_when_resume_would_restart_at_zero(root: Path) -> None:
    """Checkpoints exist, but not where `--resume auto` looks: they sit directly
    under runs_dir instead of inside a run subdir, so latest_run_with_checkpoint
    returns None and training would silently begin again at step 0."""
    qr.HERE = root
    make_queue_yaml(root, "queue_v5.yaml", "30b-general-v5",
                    "runs_queue/30b-general-v5")
    runs_dir = root / "runs_queue" / "30b-general-v5"
    make_checkpoint(runs_dir, 587)          # <- directly under runs_dir

    rc = qr.resume_preflight(qr.by_key("v5"), "30b-general-v5")
    check("abort guard: FIRES when resume would restart at 0 with checkpoints present",
          not rc.ok, f"expected abort, got ok={rc.ok} step={rc.step}")
    check("abort guard: says ABORT and names the risk",
          "ABORT" in rc.detail and "step 0" in rc.detail, rc.detail)
    check("abort guard: reports step 0", rc.step == 0, f"got {rc.step}")


def test_abort_on_weightless_stub(root: Path) -> None:
    """A disk-full serialize leaves a stub checkpoint. Resuming onto it fails or
    restarts; it must abort loudly instead."""
    qr.HERE = root
    make_queue_yaml(root, "queue_v5.yaml", "30b-general-v5",
                    "runs_queue/30b-general-v5")
    run = root / "runs_queue" / "30b-general-v5" / "20260727-011655"
    make_checkpoint(run, 587, stub=True)

    rc = qr.resume_preflight(qr.by_key("v5"), "30b-general-v5")
    check("abort guard: FIRES on a weightless stub resume target",
          not rc.ok, f"expected abort, got ok={rc.ok}")
    check("abort guard: explains the stub", "stub" in rc.detail.lower(), rc.detail)


def test_no_checkpoints_is_a_legitimate_fresh_start(root: Path) -> None:
    """The guard must not cry wolf: a genuinely fresh job has to be allowed."""
    qr.HERE = root
    make_queue_yaml(root, "queue_v5.yaml", "8b-domainA-v5",
                    "runs_queue/8b-domainA-v5")
    rc = qr.resume_preflight(qr.by_key("v5"), "8b-domainA-v5")
    check("abort guard: does NOT fire for a job with no checkpoints",
          rc.ok and rc.step == 0, f"ok={rc.ok} step={rc.step} — {rc.detail}")


# --- 4. measured-throughput ETA ----------------------------------------------

def test_measured_rate_beats_static_estimate(root: Path) -> None:
    """The v5 30B advertised 0.62 min/step (37.2 s) and actually ran at ~71.8 s."""
    qr.HERE = root
    runs_dir = root / "runs_queue" / "30b-general-v5"
    run = runs_dir / "20260727-011655"
    run.mkdir(parents=True, exist_ok=True)
    write_json(run / "train_stats.json",
               {"train_runtime_s": 42139.78, "train_steps": 587})

    got = qr.measured_sec_per_step(runs_dir)
    check("eta: measured rate is found", got is not None, f"got {got}")
    if got:
        rate, detail = got
        check("eta: rate is ~71.8 s/step (not the advertised 37.2)",
              71.0 < rate < 72.5, f"got {rate:.2f} s/step — {detail}")
        remaining = (3294 - 587) * rate / 3600
        check("eta: implies ~54h remaining, not ~28h",
              53.0 < remaining < 55.0, f"got {remaining:.1f}h")
        total = 3294 * rate / 3600
        check("eta: implies ~66h total, roughly 2x the static estimate",
              64.0 < total < 67.0, f"got {total:.1f}h")


def test_measured_rate_absent_when_no_run(root: Path) -> None:
    qr.HERE = root
    check("eta: falls back cleanly when no run exists",
          qr.measured_sec_per_step(root / "runs_queue" / "nope") is None)


def test_step_formula_matches_the_live_trainer(root: Path) -> None:
    """The live 30B reports max_steps=3294 for 13,171 examples at 2 epochs and
    bs*ga=8. The old ceil(n*epochs/(bs*ga)) gives 3293 — the Trainer ceilings
    PER EPOCH and then multiplies."""
    import run_train_queue as rtq

    data = root / "d.jsonl"
    data.write_text("{}\n" * 13171, encoding="utf-8")
    cfg = root / "c.yaml"
    cfg.write_text("train:\n  num_train_epochs: 2\n"
                   "  per_device_train_batch_size: 1\n"
                   "  gradient_accumulation_steps: 8\n", encoding="utf-8")

    got = rtq.estimate_steps(cfg, data)
    check("eta: step count matches the live trainer's max_steps (3294, not 3293)",
          got == 3294, f"got {got}")

    old = __import__("math").ceil(13171 * 2 / 8)
    check("eta: the old formula really did under-count by one",
          old == 3293, f"old formula gave {old}")


# --- runner -------------------------------------------------------------------

TESTS = [
    test_detect_prefers_v5_when_both_say_running,
    test_detect_skips_finished_queue,
    test_detect_none_when_all_done,
    test_explicit_override,
    test_stale_running_resumes_from_checkpoint,
    test_checkpoints_are_one_level_deep,
    test_abort_when_resume_would_restart_at_zero,
    test_abort_on_weightless_stub,
    test_no_checkpoints_is_a_legitimate_fresh_start,
    test_measured_rate_beats_static_estimate,
    test_measured_rate_absent_when_no_run,
    test_step_formula_matches_the_live_trainer,
]


def main() -> int:
    real_here = qr.HERE
    for t in TESTS:
        with tempfile.TemporaryDirectory() as td:
            try:
                t(Path(td))
            except Exception as e:  # noqa: BLE001
                check(f"{t.__name__} raised", False, f"{type(e).__name__}: {e}")
            finally:
                qr.HERE = real_here

    n_fail = sum(1 for _n, ok, _d in RESULTS if not ok)
    for name, ok, detail in RESULTS:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}"
              + (f"\n         {detail[:300]}" if detail and not ok else ""))
    print(f"\n{len(RESULTS) - n_fail}/{len(RESULTS)} checks passed")
    return 1 if n_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
