"""TIER 1 — Amazon MASSIVE (en-US). Primary source.

Dataset: AmazonScience/massive, en-US split. LICENSE: CC-BY-4.0 (recorded in the
report). MASSIVE's HF repo is a loader script that pulls the data tar.gz from Amazon's
S3; we download that archive directly (stdlib only — no `datasets`/pyarrow), extract the
en-US jsonl into raw_cache/ (gitignored), and return utterances as raw demand IDEAS.
The distillery rewrites every accepted one; no MASSIVE text is ever copied into a seed.
"""
from __future__ import annotations

import io
import json
import random
import tarfile
import urllib.request
from collections import defaultdict

import config

DATA_URL = "https://amazon-massive-nlu-dataset.s3.amazonaws.com/amazon-massive-dataset-1.1.tar.gz"
LICENSE = "CC-BY-4.0"
ARCHIVE = config.RAW_CACHE_DIR / "massive-1.1.tar.gz"
EN_JSONL = config.RAW_CACHE_DIR / "massive_en-US.jsonl"

# MASSIVE scenarios that plausibly overlap the 47-tool registry.
RELEVANT_SCENARIOS = {
    "alarm", "datetime", "calendar", "lists", "iot", "audio", "music", "play",
    "weather", "qa", "general", "news", "recommendation", "email", "social",
    "transport",
}


def _download() -> None:
    config.RAW_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if EN_JSONL.exists():
        return
    if not ARCHIVE.exists():
        req = urllib.request.Request(DATA_URL, headers={"User-Agent": "jarvis-distillery/1.0"})
        with urllib.request.urlopen(req, timeout=120) as r, open(ARCHIVE, "wb") as f:
            f.write(r.read())
    # extract only the en-US jsonl
    with tarfile.open(ARCHIVE, "r:gz") as tar:
        member = next((m for m in tar.getmembers()
                       if m.name.endswith("en-US.jsonl")), None)
        if member is None:
            raise RuntimeError("en-US.jsonl not found in MASSIVE archive")
        data = tar.extractfile(member).read()
    EN_JSONL.write_bytes(data)


def fetch_items(cap: int = 400, seed: int = 7) -> list[dict]:
    """Return up to `cap` raw demand items, stratified across intents for variety."""
    _download()
    by_intent: dict[str, list[str]] = defaultdict(list)
    for line in EN_JSONL.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("scenario") in RELEVANT_SCENARIOS and r.get("utt"):
            by_intent[r.get("intent", "?")].append(r["utt"])

    rng = random.Random(seed)
    for v in by_intent.values():
        rng.shuffle(v)
    # round-robin across intents so we sample broadly, not just a few intents
    items: list[dict] = []
    intents = sorted(by_intent)
    i = 0
    while len(items) < cap and any(by_intent.values()):
        intent = intents[i % len(intents)]
        i += 1
        if by_intent[intent]:
            utt = by_intent[intent].pop()
            items.append({"text": utt, "source_tier": "T1-MASSIVE",
                          "source_ref": intent})
    return items


if __name__ == "__main__":
    it = fetch_items(20)
    print(f"MASSIVE en-US: {len(it)} sample items ({LICENSE})")
    from collections import Counter
    print("intents:", dict(Counter(x["source_ref"] for x in it)))
