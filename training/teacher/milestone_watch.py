"""Milestone Watcher — standalone, read-only ntfy alerter for Jarvis batch/training runs.

Purely additive: it imports nothing from the batch harness and never writes any file
except its own state (training/teacher/watch_state.json) and log
(training/teacher/milestone_watch.log). Run it in its own terminal alongside a batch.

Usage:
  python milestone_watch.py            # poll loop, every 60s
  python milestone_watch.py --once     # single check, then exit
  python milestone_watch.py --reset    # clear fired-alert state, then exit

Alerts (each fires once, idempotent across restarts):
  - graded-trace milestones: first crossing of 100/150/200/250, and the 300 gate (high).
  - OpenRouter credit low: below $5 / $3 / $1 (checked every ~15 min).
  - progress stall: a progress file idle >30 min while its leg is incomplete (high).
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

TEACHER_DIR = Path(__file__).resolve().parent
REPO_ROOT = TEACHER_DIR.parent.parent
JARVIS_ENV = REPO_ROOT / "Jarvis" / ".env"
STATE_FILE = TEACHER_DIR / "watch_state.json"
LOG_FILE = TEACHER_DIR / "milestone_watch.log"
PROGRESS_DIR = TEACHER_DIR / "progress"

POLL_S = 60
CREDIT_INTERVAL_S = 15 * 60
STALL_S = 30 * 60
MILESTONES = [100, 150, 200, 250]
GATE = 300
CREDIT_THRESHOLDS = [5, 3, 1]
TEST_PREFIX = ""   # set to "[TEST] " by the self-test


# --- .env / ntfy (self-contained) --------------------------------------------
def _dotenv(key: str) -> str:
    if JARVIS_ENV.is_file():
        for line in JARVIS_ENV.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return os.environ.get(key, "")


def log(msg: str) -> None:
    line = f"{datetime.now(timezone.utc).isoformat()}  {msg}"
    try:
        print(line)                        # Windows console is cp1252 -> emoji crash
    except Exception:
        print(line.encode("ascii", "replace").decode())
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")           # full UTF-8 (incl. emoji) to the log file
    except Exception:
        pass


def push(title: str, message: str, priority: str = "default") -> None:
    """ntfy push. Emojis go in the UTF-8 body; the Title header stays ASCII."""
    message = TEST_PREFIX + message
    topic = _dotenv("NTFY_TOPIC")
    if not topic:
        log(f"[ntfy disabled] {title}: {message}")
        return
    server = (_dotenv("NTFY_SERVER") or "https://ntfy.sh").rstrip("/")
    headers = {"Title": title.encode("ascii", "replace").decode(), "Priority": priority}
    try:
        req = urllib.request.Request(f"{server}/{topic}", data=message.encode("utf-8"),
                                     headers=headers, method="POST")
        urllib.request.urlopen(req, timeout=10)
        log(f"[ntfy {priority}] {title}: {message}")
    except Exception as e:  # noqa: BLE001
        log(f"[ntfy failed, ignored] {e}")


# --- state -------------------------------------------------------------------
def load_state() -> dict:
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"fired_milestones": [], "fired_credit": [], "gate_fired": False,
            "stall": {}, "last_credit_check": 0.0}


def save_state(st: dict) -> None:
    STATE_FILE.write_text(json.dumps(st, indent=2), encoding="utf-8")


# --- graded-trace counting (v2-preference) -----------------------------------
def count_graded(base_dir: Path | None = None) -> int:
    d = base_dir or TEACHER_DIR
    files = glob.glob(str(d / "graded_batch*.jsonl"))
    chosen: dict[str, str] = {}
    for f in files:
        m = re.match(r"graded_batch(\d+)(_v2)?\.jsonl$", os.path.basename(f))
        if not m:
            continue
        bn, is_v2 = m.group(1), bool(m.group(2))
        # prefer the _v2 file for a batch when both exist
        if bn not in chosen or (is_v2 and "_v2" not in os.path.basename(chosen[bn])):
            chosen[bn] = f
    total = 0
    for f in chosen.values():
        for line in Path(f).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and json.loads(line).get("result") == "PASS":
                total += 1
    return total


def active_seed_count() -> int:
    """Line count of the most recently modified seed_tasks*.jsonl (the active batch)."""
    seeds = glob.glob(str(TEACHER_DIR / "seed_tasks*.jsonl"))
    if not seeds:
        return 0
    newest = max(seeds, key=lambda p: os.path.getmtime(p))
    return sum(1 for ln in Path(newest).read_text(encoding="utf-8").splitlines() if ln.strip())


def remaining_credit() -> float | None:
    key = _dotenv("OPENROUTER_API_KEY")
    if not key:
        return None
    try:
        req = urllib.request.Request("https://openrouter.ai/api/v1/credits",
                                     headers={"Authorization": f"Bearer {key}"})
        with urllib.request.urlopen(req, timeout=15) as r:
            d = json.loads(r.read().decode("utf-8"))["data"]
        return float(d.get("total_credits", 0)) - float(d.get("total_usage", 0))
    except Exception as e:  # noqa: BLE001
        log(f"[credit check failed] {e}")
        return None


# --- checks ------------------------------------------------------------------
def check_milestones(st: dict) -> None:
    total = count_graded()
    for m in MILESTONES:
        if total >= m and m not in st["fired_milestones"]:
            st["fired_milestones"].append(m)
            push("Milestone", f"\U0001F3AF {total}/{GATE} graded traces — crossed {m}.")
    if total >= GATE and not st["gate_fired"]:
        st["gate_fired"] = True
        push("Training gate", f"\U0001F680 TRAINING GATE REACHED: {total}/{GATE} — "
             "the 30B run is unlocked.", priority="high")


def check_credit(st: dict, force: bool = False) -> None:
    now = time.time()
    if not force and now - st.get("last_credit_check", 0) < CREDIT_INTERVAL_S:
        return
    st["last_credit_check"] = now
    rem = remaining_credit()
    if rem is None:
        return
    for thr in CREDIT_THRESHOLDS:
        if rem < thr and thr not in st["fired_credit"]:
            st["fired_credit"].append(thr)
            push("Credit low", f"⚠️ OpenRouter credit ${rem:.2f} left — "
                 f"below ${thr}. Top up to avoid a mid-run 402 stall.",
                 priority="high" if thr <= 1 else "default")


def check_stall(st: dict) -> None:
    seed_count = active_seed_count()
    if seed_count <= 0 or not PROGRESS_DIR.is_dir():
        return
    now = time.time()
    for pf in sorted(PROGRESS_DIR.glob("*_done.txt")):
        leg = pf.stem.replace("_done", "")
        done = sum(1 for ln in pf.read_text(encoding="utf-8").split() if ln.strip())
        mtime = pf.stat().st_mtime
        s = st["stall"].setdefault(leg, {"fired": False, "last_mtime": mtime})
        if mtime > s["last_mtime"] + 0.5:          # progress advanced -> re-arm
            s["fired"] = False
            s["last_mtime"] = mtime
        incomplete = done < seed_count
        if incomplete and not s["fired"] and (now - mtime) > STALL_S:
            s["fired"] = True
            mins = int((now - mtime) / 60)
            push("Stall", f"⚠️ possible stall: {leg} leg idle {mins}+ min "
                 f"at {done}/{seed_count}.", priority="high")


def run_once(st: dict, force_credit: bool = False) -> None:
    check_milestones(st)
    check_credit(st, force=force_credit)
    check_stall(st)
    save_state(st)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--reset", action="store_true")
    args = ap.parse_args()

    if args.reset:
        if STATE_FILE.exists():
            STATE_FILE.unlink()
        log("[reset] cleared watch_state.json")
        return 0

    st = load_state()
    total = count_graded()
    push("Watcher online", f"\U0001F441 watcher online — current total: {total}/{GATE}.")

    if args.once:
        run_once(st, force_credit=True)
        return 0

    log(f"[watch] polling every {POLL_S}s (Ctrl+C to stop)")
    while True:
        try:
            run_once(st)
        except Exception as e:  # noqa: BLE001
            log(f"[watch loop error, continuing] {e}")
        time.sleep(POLL_S)


if __name__ == "__main__":
    raise SystemExit(main())
