"""Train the router head from Phase-0 decision-trace rows.

    python -m router.train                       # vault/traces/decisions.jsonl
    python -m router.train --trace path.jsonl --out router/head.npz --dry-run

Label derivation — "which tier ultimately succeeded" (documented rules, in
order; the first that applies wins; rows with no successful outcome are
skipped and counted):

  trivial       the turn resolved without the standard brain doing real work:
                a skill-cache hit replayed it, OR the brain that answered is
                the micro tier model (dispatch.model_config.MICRO_TIER), OR it
                was a keyword fast-path lane (route.lane in desktop/keyword
                lanes) with at most one tool step.
  long-horizon  the turn needed a chain: >= 3 tool steps, or the planner lane,
                or a smart-lane escalation that was used.
  standard      everything else that succeeded (the 30B / fast-tier brain
                handled it in one or two steps).

The trace volume on this machine is tiny (single digits as of 2026-09-07), so
the default run REPORTS the label distribution and refuses to save a head
unless at least MIN_ROWS rows with >= 2 classes exist; --force overrides for
experiments. Never wired into live routing.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
JARVIS = HERE.parent
sys.path.insert(0, str(JARVIS))

MIN_ROWS = 30
_FAST_LANES = {"desktop", "keyword", "routine", "system", "window", "files"}


def _tool_steps(row: dict) -> int:
    steps = row.get("steps")
    if isinstance(steps, list):
        return len(steps)
    if isinstance(steps, dict):
        return int(steps.get("count") or len(steps.get("items") or []))
    model = row.get("model") or {}
    calls = 0
    for rep in (model.get("replies") or []):
        calls += len(rep.get("tool_calls") or [])
    return calls


def _micro_model() -> str:
    try:
        from dispatch import model_config as mc     # type: ignore
        return str(mc.MICRO_TIER.model).lower()
    except Exception:
        return "qwen3:1.7b"


def derive_label(row: dict, micro_model: str | None = None) -> str | None:
    """Return a BUCKET label or None (turn did not succeed / unusable)."""
    outcome = str(row.get("outcome") or "").lower()
    if outcome not in ("success", "ok", "pass"):
        return None
    micro = (micro_model or _micro_model()).lower()
    steps = _tool_steps(row)
    route = row.get("route") or {}
    lane = str(row.get("lane") or route.get("lane") or "").lower()
    sc = row.get("skillcache") or {}
    smart = route.get("smart_lane") or {}
    brain = str(((row.get("config") or {}).get("brain_model")) or "").lower()
    if (isinstance(sc, dict) and sc.get("hit")) or brain == micro \
            or (lane in _FAST_LANES and steps <= 1):
        return "trivial"
    if steps >= 3 or lane == "planner" or (isinstance(smart, dict) and smart.get("used")):
        return "long-horizon"
    return "standard"


def _text(row: dict) -> str:
    return ((row.get("normalize") or {}).get("text")
            or (row.get("stt") or {}).get("raw") or row.get("heard") or "")


def load_rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def build_dataset(rows: list[dict], embedder=None):
    """-> (X, y, stats). Rows without a label or an embedding are counted, not used."""
    from . import features
    X, y = [], []
    stats = Counter()
    for r in rows:
        lab = derive_label(r)
        if lab is None:
            stats["skipped_no_success"] += 1
            continue
        stats[f"label_{lab}"] += 1
        x = features.featurize(_text(r), embedder=embedder)
        if x is None:
            stats["skipped_no_embedding"] += 1
            continue
        X.append(x)
        y.append(lab)
    return X, y, dict(stats)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    default_trace = Path(os.getenv("JARVIS_VAULT_DIR", str(JARVIS / "vault"))) / "traces" / "decisions.jsonl"
    ap.add_argument("--trace", default=str(default_trace))
    ap.add_argument("--out", default=str(HERE / "head.npz"))
    ap.add_argument("--dry-run", action="store_true", help="report labels, do not embed/train")
    ap.add_argument("--force", action="store_true", help=f"train even with < {MIN_ROWS} rows")
    args = ap.parse_args(argv)

    rows = load_rows(Path(args.trace))
    labels = Counter(derive_label(r) or "skipped" for r in rows)
    print(f"[router.train] {len(rows)} trace rows from {args.trace}")
    print(f"[router.train] label distribution: {dict(labels)}")
    usable = sum(v for k, v in labels.items() if k != "skipped")
    classes = sum(1 for k in labels if k != "skipped")
    if args.dry_run:
        return 0
    if (usable < MIN_ROWS or classes < 2) and not args.force:
        print(f"[router.train] NOT training: {usable} usable rows / {classes} classes "
              f"(need >= {MIN_ROWS} rows and >= 2 classes; --force to override). "
              "Head stays untrained.")
        return 0
    from .head import Head
    import numpy as np
    X, y, stats = build_dataset(rows)
    print(f"[router.train] dataset stats: {stats}")
    if not X:
        print("[router.train] no embeddable rows; head stays untrained")
        return 0
    h = Head()
    meta = h.fit(np.stack(X), y)
    print(f"[router.train] fit: {meta}")
    if h.trained:
        p = h.save(Path(args.out))
        print(f"[router.train] saved {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
