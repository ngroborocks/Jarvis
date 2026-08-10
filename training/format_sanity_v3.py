"""Phase-3 (v3) format sanity: tokenize + decode one clarify and one
honest_failure sample from data/train_v3.jsonl and log both, so the no_think
multi-turn format (empty think block, response marker for assistant-only loss
masking) is visibly correct before training.

  python format_sanity_v3.py   (training/.venv — needs transformers)
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "train_v3.jsonl"
LOG = HERE / "logs" / "format_sample_v3.txt"
MODEL = "unsloth/Qwen3-30B-A3B-bnb-4bit"
RESPONSE_PART = "<|im_start|>assistant\n"
EMPTY_THINK = "<think>\n\n</think>"


def main() -> int:
    picks: dict[str, dict] = {}
    for line in DATA.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r["outcome"] in ("clarify", "honest_failure") and r["outcome"] not in picks:
            picks[r["outcome"]] = r
        if len(picks) == 2:
            break

    from transformers import AutoTokenizer
    tok = AutoTokenizer.from_pretrained(MODEL, trust_remote_code=True)

    LOG.parent.mkdir(exist_ok=True)
    out, ok = [], True
    for kind, r in picks.items():
        text = r["text"]
        ids = tok(text, return_tensors=None)["input_ids"]
        decoded = tok.decode(ids)
        checks = {
            "response_marker_present": RESPONSE_PART in text,
            "empty_think_present": EMPTY_THINK in text,
            "round_trip_exact": decoded == text,
            "token_count": len(ids),
        }
        ok = ok and checks["response_marker_present"] and checks["empty_think_present"]
        out += [f"{'=' * 70}", f"[{kind}] task_id={r['task_id']} source={r['source']}",
                f"checks: {checks}", "-" * 70, "[RAW]", text, "-" * 70,
                "[TOKENIZE->DECODE]", decoded, ""]
    LOG.write_text("\n".join(out), encoding="utf-8")
    print("\n".join(out))
    print(f"[sanity] wrote {LOG} — {'OK' if ok else 'FORMAT PROBLEM'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
