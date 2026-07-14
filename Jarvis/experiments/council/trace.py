"""
Candidate-trace writer for the human-grading pipeline. Each council step appends
one JSONL record to experiments/council/traces/*.jsonl. DATA ONLY — no training
here; the human grades these later via the `review` CLI.

Record schema (the spec's fields, plus an id/ts and human-verdict slots):
  task, subgoal, plan, action, real_result,
  mechanical_verified: true | false | null,   # from the Mechanical Verifier
  one_line_summary,                            # batch-review line
  id, ts,                                      # addressing + ordering
  verdict: null,  notes: ""                    # filled in by the HUMAN grader
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import config


def default_path() -> Path:
    return config.TRACES_DIR / "council.jsonl"


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def make_record(*, task, subgoal, plan, action, real_result,
                mechanical_verified, one_line_summary) -> dict:
    return {
        "id": uuid.uuid4().hex[:12],
        "ts": _now_iso(),
        "task": task,
        "subgoal": subgoal,
        "plan": list(plan or []),
        "action": action,
        "real_result": real_result,
        "mechanical_verified": mechanical_verified,   # True | False | None
        "one_line_summary": one_line_summary,
        "verdict": None,                              # human: "good"|"bad"|"skip"
        "notes": "",                                  # human notes
    }


def log_trace(*, path=None, **fields) -> dict:
    """Build + append one candidate record. Returns the record. Best-effort: any
    write error is reported but never raised into the run."""
    rec = make_record(**fields)
    try:
        p = Path(path) if path else default_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as e:
        print(f"[council.trace] WARNING: write failed: {type(e).__name__}: {e}")
    return rec
