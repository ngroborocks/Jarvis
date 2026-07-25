"""v5 auto-chain watcher: wait for generation to COMPLETE, run a QUALITY GATE,
and only on a full pass stage the dataset and launch the v5 training queue
unattended.

  python chain_v5_train.py --arm      # poll every 60s, gate, then launch. Sleep.
  python chain_v5_train.py --check    # run the gate once, print the verdict, launch NOTHING
  python chain_v5_train.py --force    # skip the gate and launch anyway (hand-use; logged loudly)
  python chain_v5_train.py --arm --dry  # full path EXCEPT the real launch (used by the tests)

WORKTREE SPLIT (see CHAIN_V5_RECON.md): generation banks into the worktree
(jarvis-v5-data\\training\\data\\) but the venv, queue runner and job configs
live in the MAIN repo (Jarvis\\training\\). Staging is therefore mandatory,
and sha256 is re-verified AFTER the copy, not just before.

This script never merges, never quantizes, never repoints the live brain, and
never imports supervisor.py / killswitch.py / brain / llm.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent            # <worktree>/training
sys.path.insert(0, str(HERE))

WATCHER_PAUSE_NAME = "chain_v5_train.PAUSE"
TASK_NAME = "JarvisTrainQueueV5"
POLL_SECONDS = 60

# Volume floor: each category must reach this fraction of its pass target.
VOLUME_FLOOR = 0.60
# Anti-surrender floor: within each screen-grounded-ish category, this fraction
# of the passes must be ACTION behavior.
ACTION_SHARE_FLOOR = 0.25
ANTI_SURRENDER_CATEGORIES = ["screen_grounded", "drive_path", "recovery_replan"]
PASS_TARGETS = {"multi_step_plans": 2400, "screen_grounded": 3000,
                "drive_path": 1000, "recovery_replan": 1200,
                "app_resolution": 600, "multi_step_honesty": 800}
SLICES = ["train_v5_big.jsonl", "train_v5_domainA.jsonl",
          "train_v5_domainB.jsonl", "train_v5_domainC.jsonl"]
MIN_DISK_FREE_GB = 60
# Fraction of the seed pool that must actually have been attempted for a run to
# count as complete. The 2026-07-25 run died on credit at 23% and still reported
# phase=done — see V5_CONTAMINATION_DIAGNOSIS.md §7.
MIN_COVERAGE = 0.95


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def log(msg: str) -> None:
    print(f"[chain {datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


@dataclass
class Paths:
    """Every filesystem dependency in one place so the tests can fixture it."""
    worktree_training: Path
    main_training: Path

    @property
    def data(self) -> Path:
        return self.worktree_training / "data"

    @property
    def teacher(self) -> Path:
        return self.worktree_training / "teacher"

    @property
    def gen_checkpoint(self) -> Path:
        return self.teacher / "generate_v5_checkpoint.json"

    @property
    def manifest(self) -> Path:
        return self.data / "train_v5_big.manifest.json"

    @property
    def new_only(self) -> Path:
        return self.data / "train_v5_new_only.jsonl"

    @property
    def report(self) -> Path:
        return self.worktree_training / "DATASET_V5_REPORT.md"

    @property
    def watcher_pause(self) -> Path:
        return self.worktree_training / WATCHER_PAUSE_NAME

    @property
    def gate_failed(self) -> Path:
        return self.worktree_training / "GATE_FAILED.md"

    @property
    def main_data(self) -> Path:
        return self.main_training / "data"

    @property
    def main_configs(self) -> Path:
        return self.main_training / "configs"

    @property
    def venv_python(self) -> Path:
        return self.main_training / ".venv" / "Scripts" / "python.exe"

    @property
    def launcher(self) -> Path:
        return self.worktree_training / "scripts" / "run_queue_v5_launcher.cmd"


def default_paths() -> Paths:
    return Paths(worktree_training=HERE,
                 main_training=Path(r"C:\Users\NEILG\Desktop\Jarvis\training"))


# ------------------------------------------------------------------ ntfy ---
def notify(title: str, message: str, tags: str = "") -> None:
    """Best-effort push. Stubbed out by the tests via CHAIN_V5_NTFY=0."""
    if os.environ.get("CHAIN_V5_NTFY") == "0":
        log(f"[ntfy suppressed] {title}: {message}")
        return
    try:
        sys.path.insert(0, str(HERE))
        import notify as notify_mod
        notify_mod.send(title, message, tags=tags or None)
    except Exception as e:  # noqa: BLE001
        log(f"[ntfy failed, ignored] {e}")


# ------------------------------------------------------------- gate parts ---
@dataclass
class GateResult:
    ok: bool = True
    checks: list = field(default_factory=list)   # (name, ok, detail)

    def add(self, name: str, ok: bool, detail: str = "") -> None:
        self.checks.append((name, bool(ok), detail))
        if not ok:
            self.ok = False

    def failures(self) -> list:
        return [(n, d) for n, ok, d in self.checks if not ok]


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_jsonl(p: Path) -> list[dict]:
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines()
            if l.strip()]


def gate_1_completion(P: Paths, g: GateResult) -> None:
    if not P.gen_checkpoint.is_file():
        g.add("1 completion", False,
              f"no generation checkpoint at {P.gen_checkpoint}")
        return
    try:
        st = json.loads(P.gen_checkpoint.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        g.add("1 completion", False, f"checkpoint unreadable: {e}")
        return
    phase = st.get("phase")
    if phase != "done":
        detail = (f"generation phase is {phase!r}, not 'done' (paused/halted/"
                  "killed runs must NOT trigger training)")
        if st.get("reason"):
            detail += f" — {st['reason']}"
        if st.get("coverage") is not None:
            detail += (f" [attempted {st.get('attempted')}/"
                       f"{st.get('total_seeds')} = {100 * st['coverage']:.0f}%]")
        g.add("1 completion", False, detail)
        return
    cov = st.get("coverage")
    if cov is None:
        # Checkpoints written before the credit-halt fix carry no coverage
        # figure, so "done" from them is unverifiable — and the run that
        # produced exactly such a checkpoint had covered 23% of the pool.
        g.add("1 completion", False,
              "checkpoint says phase=done but records no coverage: it predates "
              "the credit-halt fix and cannot be trusted. Re-run generation "
              "(the refill writes coverage) before training.")
        return
    if cov < MIN_COVERAGE:
        g.add("1 completion", False,
              f"phase=done but only {100 * cov:.0f}% of seeds were attempted "
              f"(need >={100 * MIN_COVERAGE:.0f}%)")
        return
    g.add("1 completion", True,
          f"phase=done, n_pass={st.get('n_pass')}, spend=${st.get('spend')}, "
          f"coverage {100 * cov:.0f}%")


def gate_2_integrity(P: Paths, g: GateResult) -> None:
    if not P.manifest.is_file():
        g.add("2 integrity", False, f"manifest missing: {P.manifest}")
        return
    if not P.report.is_file():
        g.add("2 integrity", False, f"DATASET_V5_REPORT.md missing: {P.report}")
        return
    manifest = json.loads(P.manifest.read_text(encoding="utf-8"))
    shas = manifest.get("sha256") or {}

    missing = [s for s in SLICES if not (P.data / s).is_file()]
    if missing:
        g.add("2 integrity", False, f"missing dataset file(s): {missing}")
        return

    bad_sha, unparsed = [], []
    for s in SLICES:
        p = P.data / s
        want = shas.get(s)
        if want is None:
            bad_sha.append(f"{s} (no sha in manifest)")
            continue
        got = sha256_file(p)
        if got != want:
            bad_sha.append(f"{s} (manifest {want[:12]}... != actual {got[:12]}...)")
    if bad_sha:
        g.add("2 integrity", False, f"sha256 mismatch: {bad_sha}")
        return

    for s in SLICES:
        p = P.data / s
        for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except Exception as e:  # noqa: BLE001
                unparsed.append(f"{s}:{i} {e}")
                break
            if "text" not in rec:
                unparsed.append(f"{s}:{i} row has no 'text' field")
                break
    if unparsed:
        g.add("2 integrity", False, f"unparseable rows: {unparsed}")
        return

    ok_tok, tok_detail = _tokenize_spotcheck(P)
    g.add("2 integrity", ok_tok,
          tok_detail if not ok_tok
          else f"all {len(SLICES)} files present, sha256 match, rows parse; "
               + tok_detail)


def _tokenize_spotcheck(P: Paths) -> tuple[bool, str]:
    """One row per category through tokenize -> decode round-trip, mirroring
    the banking sanity check. Soft-skips if transformers isn't importable in
    the CURRENT interpreter (the chain may run outside the training venv) —
    a missing dev dependency must not be reported as corrupt data."""
    try:
        from transformers import AutoTokenizer
    except Exception as e:  # noqa: BLE001
        return True, f"tokenize spot-check SKIPPED (transformers unavailable: {e})"
    try:
        tok = AutoTokenizer.from_pretrained("unsloth/Qwen3-30B-A3B-bnb-4bit",
                                            trust_remote_code=True)
    except Exception as e:  # noqa: BLE001
        return True, f"tokenize spot-check SKIPPED (tokenizer unavailable: {e})"
    picks: dict[str, dict] = {}
    for rec in read_jsonl(P.new_only):
        picks.setdefault(rec.get("category") or "?", rec)
    bad = []
    for cat, rec in picks.items():
        ids = tok(rec["text"], return_tensors=None)["input_ids"]
        if tok.decode(ids) != rec["text"]:
            bad.append(cat)
    if bad:
        return False, f"tokenize round-trip NOT exact for: {bad}"
    return True, f"tokenize round-trip exact for {len(picks)} categories"


def _v5_rows(P: Paths) -> list[dict]:
    """v5-only rows. IMPORTANT: train_v5_big.jsonl also contains v4-folded rows
    whose `category` field holds a BEHAVIOR (action/clarify/honest_failure),
    not a v5 scenario category — mixing them would corrupt both the volume and
    the anti-surrender counts. train_v5_new_only.jsonl is the v5 rows alone,
    each carrying `category` (scenario) AND `behavior` separately."""
    if not P.new_only.is_file():
        return []
    return read_jsonl(P.new_only)


def gate_3_volume(P: Paths, g: GateResult) -> None:
    rows = _v5_rows(P)
    if not rows:
        g.add("3 volume", False, f"no v5 rows found at {P.new_only}")
        return
    counts: dict[str, int] = {}
    for r in rows:
        c = r.get("category")
        if c in PASS_TARGETS:
            counts[c] = counts.get(c, 0) + 1
    short, actuals = [], []
    for cat, target in PASS_TARGETS.items():
        got = counts.get(cat, 0)
        floor = int(target * VOLUME_FLOOR)
        actuals.append(f"{cat} {got}/{target} ({100 * got / target:.0f}%)")
        if got < floor:
            short.append(f"{cat}: {got} < {floor} (60% of {target})")
    detail = "; ".join(actuals)
    g.add("3 volume", not short,
          (f"UNDER FLOOR -> {short}. Actuals: {detail}") if short else detail)


def gate_4_anti_surrender(P: Paths, g: GateResult) -> None:
    """A category whose passes are all clarify/honest_failure teaches the model
    to GIVE UP — that is the exact failure this dataset exists to avoid, so it
    is a hard fail, not a warning. Actual action-share is reported either way."""
    rows = _v5_rows(P)
    if not rows:
        g.add("4 anti-surrender", False, f"no v5 rows found at {P.new_only}")
        return
    per_cat: dict[str, dict[str, int]] = {}
    for r in rows:
        c = r.get("category")
        if c not in PASS_TARGETS:
            continue
        d = per_cat.setdefault(c, {"total": 0, "action": 0})
        d["total"] += 1
        if r.get("behavior") == "action":
            d["action"] += 1

    bad, actuals = [], []
    for cat in PASS_TARGETS:
        d = per_cat.get(cat, {"total": 0, "action": 0})
        share = (d["action"] / d["total"]) if d["total"] else 0.0
        actuals.append(f"{cat} action {d['action']}/{d['total']} "
                       f"({100 * share:.0f}%)")
        if cat in ANTI_SURRENDER_CATEGORIES:
            if d["total"] == 0:
                bad.append(f"{cat}: no passes at all")
            elif share < ACTION_SHARE_FLOOR:
                bad.append(f"{cat}: action share {100 * share:.0f}% < "
                           f"{int(100 * ACTION_SHARE_FLOOR)}% — this category "
                           "teaches giving up")
    detail = "; ".join(actuals)
    g.add("4 anti-surrender", not bad,
          (f"SURRENDER MIX -> {bad}. Actuals: {detail}") if bad else detail)


def gate_5_environment(P: Paths, g: GateResult) -> None:
    problems, notes = [], []

    try:
        r = subprocess.run(["nvidia-smi", "--query-gpu=name",
                            "--format=csv,noheader"],
                           capture_output=True, text=True, timeout=30)
        gpus = [x.strip() for x in (r.stdout or "").splitlines() if x.strip()]
        if not any("5090" in x for x in gpus):
            problems.append(f"no 5090 in {gpus or 'nvidia-smi returned nothing'}")
        else:
            notes.append(f"gpu OK ({', '.join(gpus)})")
    except Exception as e:  # noqa: BLE001
        problems.append(f"nvidia-smi failed: {e}")

    try:
        free_gb = shutil.disk_usage(str(P.main_training)).free / (1024 ** 3)
        if free_gb < MIN_DISK_FREE_GB:
            problems.append(f"disk free {free_gb:.1f}GB < {MIN_DISK_FREE_GB}GB")
        else:
            notes.append(f"disk {free_gb:.1f}GB free")
    except Exception as e:  # noqa: BLE001
        problems.append(f"disk check failed: {e}")

    if not P.venv_python.is_file():
        problems.append(f"training venv python missing: {P.venv_python}")
    else:
        code = ("import torch, unsloth; "
                "print('torch', torch.__version__, 'cuda', torch.version.cuda)")
        try:
            r = subprocess.run([str(P.venv_python), "-c", code],
                               capture_output=True, text=True, timeout=600)
            if r.returncode != 0:
                problems.append("venv import of unsloth/torch FAILED: "
                                + (r.stderr or "").strip()[-400:])
            else:
                out = (r.stdout or "").strip()
                notes.append(f"venv imports OK ({out})")
                if "cu12" not in out.replace(".", "") and "12" not in out.split("cuda")[-1]:
                    notes.append("NOTE: could not confirm a cu12x torch build")
        except Exception as e:  # noqa: BLE001
            problems.append(f"venv import check failed: {e}")

    g.add("5 environment", not problems,
          ("; ".join(problems)) if problems else "; ".join(notes))


def run_gate(P: Paths) -> GateResult:
    g = GateResult()
    gate_1_completion(P, g)
    # If generation didn't finish, the artifacts are expected to be absent or
    # partial; running the data checks would just produce confusing noise.
    if g.ok:
        gate_2_integrity(P, g)
        gate_3_volume(P, g)
        gate_4_anti_surrender(P, g)
    gate_5_environment(P, g)
    return g


def write_gate_failed(P: Paths, g: GateResult) -> None:
    lines = ["# GATE_FAILED.md", "",
             f"Generated {_now()}.", "",
             "**The v5 quality gate FAILED. Training was NOT started.**", "",
             "## Checks", ""]
    for name, ok, detail in g.checks:
        lines.append(f"- [{'PASS' if ok else 'FAIL'}] **{name}** — {detail}")
    lines += ["", "## What to do", "",
              "Fix the failures above, then re-run the gate alone:", "",
              "```", "python training\\chain_v5_train.py --check", "```", "",
              "When it reports PASS, re-arm with `--arm`. Do NOT use `--force` "
              "unless you have read every failure above and accept training on "
              "this data anyway.", ""]
    P.gate_failed.write_text("\n".join(lines), encoding="utf-8")
    log(f"wrote {P.gate_failed}")


# ---------------------------------------------------------------- staging ---
def stage_dataset(P: Paths) -> tuple[bool, str]:
    """Copy the worktree bank + v5 configs into the MAIN repo the queue runs
    from, then RE-VERIFY sha256 on the copies (a truncated or half-written copy
    is exactly the failure that must not reach a 34-hour job)."""
    P.main_data.mkdir(parents=True, exist_ok=True)
    P.main_configs.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(P.manifest.read_text(encoding="utf-8"))
    shas = manifest.get("sha256") or {}

    for s in SLICES:
        shutil.copy2(P.data / s, P.main_data / s)
    shutil.copy2(P.manifest, P.main_data / P.manifest.name)

    for s in SLICES:
        got = sha256_file(P.main_data / s)
        want = shas.get(s)
        if want and got != want:
            return False, (f"POST-COPY sha256 mismatch for {s}: "
                           f"expected {want[:12]}..., got {got[:12]}...")

    cfg_src = P.worktree_training / "configs"
    for name in ["queue_v5.yaml", "queue_8b_domainA_v5.yaml",
                 "queue_8b_domainB_v5.yaml", "queue_8b_domainC_v5.yaml",
                 "queue_30b_general_v5.yaml"]:
        src = cfg_src / name
        if not src.is_file():
            return False, f"missing v5 config in the worktree: {src}"
        shutil.copy2(src, P.main_configs / name)

    return True, (f"staged {len(SLICES)} datasets + manifest + 5 configs into "
                  f"{P.main_training}, sha256 re-verified after copy")


def unload_ollama(P: Paths) -> str:
    """Free the 5090 before training. Uses the project's ollama_util if it is
    importable, else falls back to the CLI. Never fatal."""
    try:
        sys.path.insert(0, str(P.main_training))
        import ollama_util
        info = ollama_util.free_vram()
        return f"ollama_util.free_vram() -> {info}"
    except Exception as e:  # noqa: BLE001
        try:
            r = subprocess.run(["ollama", "ps"], capture_output=True,
                               text=True, timeout=30)
            names = [l.split()[0] for l in (r.stdout or "").splitlines()[1:]
                     if l.strip()]
            for n in names:
                subprocess.run(["ollama", "stop", n], capture_output=True,
                               text=True, timeout=60)
            return f"ollama CLI fallback, stopped {names or '(nothing resident)'}"
        except Exception as e2:  # noqa: BLE001
            return f"ollama unload skipped ({e}; fallback {e2})"


def launch_queue(P: Paths, dry: bool) -> tuple[bool, str]:
    """Launch DETACHED so it survives terminal close / logout / reboot.
    Prefers the Task Scheduler path (as v4 does); falls back to a detached
    spawn if the task can't be registered (registering needs elevation)."""
    if dry:
        return True, "[--dry] launch skipped (would run the v5 queue detached)"

    launcher = P.launcher
    if not launcher.is_file():
        return False, f"launcher missing: {launcher}"

    q = subprocess.run(["schtasks", "/Query", "/TN", TASK_NAME],
                       capture_output=True, text=True)
    if q.returncode != 0:
        log(f"Task Scheduler task {TASK_NAME} not found; creating it")
        c = subprocess.run(
            ["schtasks", "/Create", "/TN", TASK_NAME, "/TR", f'"{launcher}"',
             "/SC", "ONCE", "/ST", "00:00", "/F", "/RL", "HIGHEST"],
            capture_output=True, text=True)
        if c.returncode != 0:
            log("schtasks /Create failed (needs elevation?): "
                + (c.stderr or c.stdout or "").strip())

    r = subprocess.run(["schtasks", "/Run", "/TN", TASK_NAME],
                       capture_output=True, text=True)
    if r.returncode == 0:
        return True, f"launched detached via Task Scheduler task {TASK_NAME}"

    log(f"schtasks /Run failed ({(r.stderr or r.stdout or '').strip()}); "
        "falling back to a detached spawn")
    flags = 0
    if os.name == "nt":
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | 0x00000008  # DETACHED_PROCESS
    try:
        subprocess.Popen(["cmd", "/c", str(launcher)], cwd=str(P.main_training),
                         creationflags=flags, close_fds=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True, ("launched detached via CREATE_NEW_PROCESS_GROUP|"
                      "DETACHED_PROCESS fallback (NOT Task Scheduler — this "
                      "survives terminal close but NOT a reboot; re-arm after "
                      "a reboot or register the task with an elevated shell)")
    except Exception as e:  # noqa: BLE001
        return False, f"detached spawn failed: {e}"


def do_launch(P: Paths, dry: bool, forced: bool) -> int:
    ok, detail = stage_dataset(P)
    log(f"staging: {'OK' if ok else 'FAILED'} — {detail}")
    if not ok:
        notify("v5 chain CRITICAL", f"staging failed: {detail}", "rotating_light")
        return 1

    log(f"ollama: {unload_ollama(P)}")

    ok, detail = launch_queue(P, dry)
    log(f"launch: {'OK' if ok else 'FAILED'} — {detail}")
    if not ok:
        notify("v5 chain CRITICAL", f"launch failed: {detail}", "rotating_light")
        return 1

    prefix = "FORCED (gate skipped) — " if forced else "GATE PASS — "
    notify("v5 chain", f"{prefix}v5 training started (job 1/4: 8b-domainA-v5)",
           "white_check_mark")
    return 0


# ------------------------------------------------------------------ modes ---
def print_gate(g: GateResult) -> None:
    for name, ok, detail in g.checks:
        log(f"  [{'PASS' if ok else 'FAIL'}] {name}: {detail}")
    log(f"GATE {'PASS' if g.ok else 'FAIL'}")


def mode_check(P: Paths) -> int:
    g = run_gate(P)
    print_gate(g)
    if not g.ok:
        write_gate_failed(P, g)
    elif P.gate_failed.is_file():
        P.gate_failed.unlink()
    return 0 if g.ok else 1


def mode_force(P: Paths, dry: bool) -> int:
    log("=" * 70)
    log("!! --force: THE QUALITY GATE IS BEING SKIPPED ENTIRELY.")
    log("!! Nothing has verified dataset integrity, volume, or the")
    log("!! action-share anti-surrender check. Operator hand-use only.")
    log("=" * 70)
    notify("v5 chain", "FORCE: gate SKIPPED, launching v5 training anyway",
           "warning")
    return do_launch(P, dry, forced=True)


def mode_arm(P: Paths, dry: bool, poll: int, max_polls: int | None) -> int:
    log(f"armed: polling every {poll}s for generation completion")
    log(f"  watching : {P.gen_checkpoint}")
    log(f"  cancel   : create {P.watcher_pause}  (or Ctrl+C / "
        "Desktop\\PAUSE-V5-CHAIN.bat)")
    notify("v5 chain", "armed - watching for generation to finish", "eyes")

    polls = 0
    while True:
        if P.watcher_pause.is_file():
            log("watcher PAUSE sentinel present - exiting WITHOUT launching")
            notify("v5 chain", "chain paused by operator - training NOT started",
                   "double_vertical_bar")
            return 0

        ready = False
        if P.gen_checkpoint.is_file():
            try:
                st = json.loads(P.gen_checkpoint.read_text(encoding="utf-8"))
                phase = st.get("phase")
                ready = phase == "done"
                if not ready:
                    log(f"generation phase={phase!r}; waiting")
            except Exception as e:  # noqa: BLE001
                log(f"checkpoint unreadable ({e}); waiting")
        else:
            log("no generation checkpoint yet; waiting")

        if ready:
            log("generation reports COMPLETE - running the quality gate")
            g = run_gate(P)
            print_gate(g)
            if not g.ok:
                write_gate_failed(P, g)
                fails = "; ".join(f"{n}: {d}" for n, d in g.failures())
                notify("v5 chain CRITICAL",
                       f"GATE FAILED - training NOT started. {fails[:300]}",
                       "rotating_light")
                return 1
            if P.gate_failed.is_file():
                P.gate_failed.unlink()
            return do_launch(P, dry, forced=False)

        polls += 1
        if max_polls is not None and polls >= max_polls:
            log(f"max_polls={max_polls} reached without completion; exiting")
            return 2
        time.sleep(poll)


def main() -> int:
    ap = argparse.ArgumentParser()
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--arm", action="store_true",
                      help="poll for generation completion, gate, then launch")
    mode.add_argument("--check", action="store_true",
                      help="run the gate once and print the verdict; launch nothing")
    mode.add_argument("--force", action="store_true",
                      help="SKIP the gate and launch anyway (operator hand-use)")
    ap.add_argument("--dry", action="store_true",
                    help="do everything except the real queue launch")
    ap.add_argument("--poll-seconds", type=int, default=POLL_SECONDS)
    ap.add_argument("--max-polls", type=int, default=None,
                    help="give up after N polls (tests; default: forever)")
    ap.add_argument("--worktree-training", default=None,
                    help="override the worktree training/ dir (tests)")
    ap.add_argument("--main-training", default=None,
                    help="override the main repo training/ dir (tests)")
    args = ap.parse_args()

    P = default_paths()
    if args.worktree_training:
        P = Paths(worktree_training=Path(args.worktree_training).resolve(),
                  main_training=P.main_training)
    if args.main_training:
        P = Paths(worktree_training=P.worktree_training,
                  main_training=Path(args.main_training).resolve())
    log(f"worktree={P.worktree_training}")
    log(f"main    ={P.main_training}")

    if args.check:
        return mode_check(P)
    if args.force:
        return mode_force(P, args.dry)
    return mode_arm(P, args.dry, args.poll_seconds, args.max_polls)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        log("interrupted by operator - exiting WITHOUT launching")
        raise SystemExit(0)
