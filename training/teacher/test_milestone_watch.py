"""Tests for milestone_watch.py.

1. Unit-test count_graded() against the REAL graded_batch1*.jsonl (independent recount)
   and the v2-preference rule with synthetic files.
2. Simulate a milestone crossing and a stall using temp files OUTSIDE the repo; both
   fire (visible in the log + a [TEST]-prefixed ntfy push).
"""
import json
import os
import tempfile
import time
from pathlib import Path

import milestone_watch as mw


def _write_graded(path, n_pass, n_fail):
    with open(path, "w", encoding="utf-8") as f:
        for i in range(n_pass):
            f.write(json.dumps({"id": f"x:{i}", "result": "PASS"}) + "\n")
        for i in range(n_fail):
            f.write(json.dumps({"id": f"y:{i}", "result": "FAIL"}) + "\n")


def test_count_real():
    real = mw.TEACHER_DIR / "graded_batch1.jsonl"
    expected = sum(1 for l in real.read_text(encoding="utf-8").splitlines()
                   if l.strip() and json.loads(l)["result"] == "PASS")
    got = mw.count_graded()
    assert got == expected, f"real count {got} != {expected}"
    print(f"  [ok] real count_graded() == {got} PASS (independent recount matches)")


def test_v2_preference():
    tmp = Path(tempfile.mkdtemp(prefix="mw_v2_"))
    _write_graded(tmp / "graded_batch1.jsonl", 3, 2)       # v1: 3 PASS
    _write_graded(tmp / "graded_batch1_v2.jsonl", 5, 1)    # v2: 5 PASS (should win)
    _write_graded(tmp / "graded_batch2.jsonl", 4, 0)       # batch2: 4 PASS
    got = mw.count_graded(tmp)
    assert got == 9, f"expected 9 (v2's 5 + batch2's 4, v1 ignored), got {got}"
    print(f"  [ok] v2-preference: batch1 counts v2 (5), not v1 (3); total {got}")


def test_simulate_milestone_and_stall():
    tmp = Path(tempfile.mkdtemp(prefix="mw_sim_"))
    (tmp / "progress").mkdir()
    # milestone: 120 PASS -> crosses 100
    _write_graded(tmp / "graded_batch1.jsonl", 120, 5)
    # seed set of 150; leg done 87/150; progress file mtime 40 min old -> stall
    (tmp / "seed_tasks_batch2.jsonl").write_text("\n".join("{}" for _ in range(150)),
                                                 encoding="utf-8")
    prog = tmp / "progress" / "glm_done.txt"
    prog.write_text("\n".join(f"t{i}" for i in range(87)), encoding="utf-8")
    old = time.time() - 40 * 60
    os.utime(prog, (old, old))

    # point the module at the temp area and enable [TEST] pushes
    mw.TEST_PREFIX = "[TEST] "
    mw.TEACHER_DIR = tmp
    mw.PROGRESS_DIR = tmp / "progress"
    mw.STATE_FILE = tmp / "watch_state.json"
    mw.LOG_FILE = tmp / "milestone_watch.log"

    st = mw.load_state()
    mw.check_milestones(st)
    mw.check_stall(st)
    mw.save_state(st)

    assert 100 in st["fired_milestones"], "milestone 100 did not fire"
    assert st["stall"].get("glm", {}).get("fired"), "stall did not fire"
    print(f"  [ok] simulated milestone fired: {st['fired_milestones']}")
    print(f"  [ok] simulated stall fired: glm at 87/150")
    return tmp


if __name__ == "__main__":
    print("test_count_real:");            test_count_real()
    print("test_v2_preference:");         test_v2_preference()
    print("test_simulate_milestone_and_stall:")
    t = test_simulate_milestone_and_stall()
    print("\nALL TESTS PASSED")
    print(f"(temp log with [TEST] pushes: {t / 'milestone_watch.log'})")
