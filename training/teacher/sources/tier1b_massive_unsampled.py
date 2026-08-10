"""TIER 1b — MASSIVE en-US, a DIFFERENT sample (unsampled by batches 1-2) as human anchor."""
from __future__ import annotations
from sources import tier1_massive
LICENSE = tier1_massive.LICENSE


def fetch_items(cap: int = 300) -> list[dict]:
    items = tier1_massive.fetch_items(cap=cap, seed=99)   # different shuffle -> new items
    for it in items:
        it["source_tier"] = "T1b-MASSIVE"
    return items
