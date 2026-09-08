"""Run the local vision bake-off.

For each candidate VLM x case x sampled target element:
  - ground the query through tools.screen_locate.ground (the SAME runtime path),
  - score click-point-in-true-box (PRIMARY) + IoU (SECONDARY),
  - record latency and peak VRAM.
Models load sequentially and are unloaded between candidates.

    python -m training.vision_bakeoff.run_vision_bakeoff            # real (operator)
    python -m training.vision_bakeoff.run_vision_bakeoff --mock     # zero model calls

`--mock` feeds a fake VLM answer (the true box, at image grid) through the full
parse -> scale -> score path, so the harness is proven green without any model,
pull, or GPU. The operator runs the real bake-off and sets JARVIS_VISION_MODEL to
the winner (never edited here).
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent
_JARVIS = _HERE.parents[1] / "Jarvis"
if str(_JARVIS) not in sys.path:
    sys.path.insert(0, str(_JARVIS))

from training.vision_bakeoff import scoring
from tools import screen_locate

# Candidates. `local` reflects what `ollama list` showed at build time; anything
# else the operator must `ollama pull` first (sizes approximate — confirm on
# pull). We do NOT pull here. Trim/extend to 3-4 before a real run.
CANDIDATES = [
    {"model": "qwen2.5vl:7b",       "local": True,  "size": "~6 GB",
     "note": "incumbent (JARVIS_VISION_MODEL default)"},
    {"model": "llama3.2-vision:11b", "local": False, "size": "~7.8 GB",
     "note": "ollama pull llama3.2-vision:11b"},
    {"model": "minicpm-v",          "local": False, "size": "~5.5 GB",
     "note": "ollama pull minicpm-v (v2.6, strong at UI text)"},
    {"model": "qwen3-vl",           "local": False, "size": "check",
     "note": "ollama pull qwen3-vl — verify tag exists before relying on it"},
]

_MAX_TARGETS_PER_CASE = 12


def load_cases(cases_dir: Path) -> list[dict]:
    """Load cases/*.json (each paired with its screenshot)."""
    out = []
    for jf in sorted(Path(cases_dir).glob("*.json")):
        truth = json.loads(jf.read_text(encoding="utf-8"))
        img = jf.with_suffix(".png")
        if not img.exists() and truth.get("screenshot"):
            img = jf.parent / truth["screenshot"]
        truth["_image"] = str(img)
        out.append(truth)
    return out


def _sample_targets(truth: dict, k: int) -> list[dict]:
    els = [e for e in truth.get("elements", []) if e.get("bbox")]
    if len(els) <= k:
        return els
    step = len(els) / k
    return [els[int(i * step)] for i in range(k)]


def _best_prediction(elements: list[dict]):
    if not elements:
        return None
    return max(elements, key=lambda e: e.get("conf", 0.0))


def _vram_used_mb() -> int:
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=10)
        return max(int(x) for x in out.stdout.split() if x.strip().isdigit())
    except Exception:
        return 0


def _unload(model: str) -> None:
    try:
        subprocess.run(["ollama", "stop", model], capture_output=True, timeout=30)
    except Exception:
        pass


def _mock_chat_fn(true_box, resolution):
    """Fake VLM: return the entire-image anchor + the true box at image grid so
    the full parse->scale->score path runs and lands the click (proves harness)."""
    w, h = int(resolution[0]), int(resolution[1])
    reply = json.dumps([
        {"label": "image", "bbox": [0, 0, w, h]},
        {"label": "target", "bbox": [int(v) for v in true_box], "conf": 0.99},
    ])
    return lambda model, image, prompt: reply


def run(cases: list[dict], candidates: list[dict], *, mock: bool = False,
        sample: int = _MAX_TARGETS_PER_CASE) -> dict:
    results = {}
    for cand in candidates:
        model = cand["model"]
        hits = total = 0
        ious: list[float] = []
        latencies: list[float] = []
        peak_vram = 0
        for truth in cases:
            res = truth["resolution"]
            image = truth.get("_image", "")
            for tgt in _sample_targets(truth, sample):
                true_box = tgt["bbox"]
                chat_fn = _mock_chat_fn(true_box, res) if mock else None
                t0 = time.perf_counter()
                try:
                    els = screen_locate.ground(image, tgt["label"], resolution=res,
                                               model=model, chat_fn=chat_fn)
                except Exception:
                    els = []
                latencies.append((time.perf_counter() - t0) * 1000.0)
                total += 1
                pred = _best_prediction(els)
                if pred:
                    hits += int(scoring.click_hits(pred["bbox"], true_box))
                    ious.append(scoring.iou(pred["bbox"], true_box))
                else:
                    ious.append(0.0)
                if not mock:
                    peak_vram = max(peak_vram, _vram_used_mb())
        if not mock:
            _unload(model)
        results[model] = {
            "n": total,
            "hit_rate": round(hits / total, 4) if total else 0.0,
            "mean_iou": round(sum(ious) / len(ious), 4) if ious else 0.0,
            "mean_latency_ms": round(sum(latencies) / len(latencies), 1) if latencies else 0.0,
            "peak_vram_mb": peak_vram,
        }
    return results


def _print_matrix(results: dict) -> None:
    print(f"\n{'model':24} {'hit@box':>8} {'mean_IoU':>9} {'lat_ms':>8} {'VRAM_MB':>8}")
    print("-" * 62)
    for model, r in sorted(results.items(), key=lambda kv: -kv[1]["hit_rate"]):
        print(f"{model:24} {r['hit_rate']:>8.3f} {r['mean_iou']:>9.3f} "
              f"{r['mean_latency_ms']:>8.1f} {r['peak_vram_mb']:>8}")
    if results:
        winner = max(results.items(), key=lambda kv: (kv[1]["hit_rate"], kv[1]["mean_iou"]))
        print(f"\nwinner (by hit-rate, IoU tiebreak): {winner[0]}")


def main(argv: list[str]) -> int:
    mock = "--mock" in argv
    cases_dir = _HERE / "cases"
    for a in argv:
        if a.startswith("--cases="):
            cases_dir = Path(a.split("=", 1)[1])

    if mock:
        # Synthetic cases so --mock needs no captured screenshots.
        cases = [{
            "case": "synthetic", "window": "Mock", "resolution": [1920, 1080],
            "_image": "", "elements": [
                {"id": "el_1", "label": "Play", "bbox": [100, 400, 160, 440]},
                {"id": "el_2", "label": "Next", "bbox": [200, 400, 260, 440]},
                {"id": "el_3", "label": "Search", "bbox": [900, 40, 1100, 80]},
            ]}]
        results = run(cases, CANDIDATES, mock=True)
        _print_matrix(results)
        ok = all(r["hit_rate"] == 1.0 and r["mean_iou"] > 0.99
                 for r in results.values())
        print(f"\n--mock pipeline: {'GREEN' if ok else 'RED'}")
        return 0 if ok else 1

    cases = load_cases(cases_dir)
    if not cases:
        print(f"no cases in {cases_dir} — capture some first:\n"
              f"  python -m training.vision_bakeoff.capture <case_name>")
        return 2
    print(f"{len(cases)} case(s), {len(CANDIDATES)} candidate(s). "
          "Sequential model loads; this is slow.")
    results = run(cases, CANDIDATES)
    _print_matrix(results)
    out = _HERE / "results" / "last_run.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nresults -> {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
