"""TIER 4 — YouTube (STUB ONLY, no fetching tonight).

Defines the same source interface as the other tiers (fetch_items -> list of raw
demand items) but performs NO network calls. Wire it up in a future batch via the
YouTube Data API v3 (search.list for automation/"things I wish my assistant could do"
style videos, then videos.list for titles+descriptions), respecting quota and ToS.
Titles/descriptions would be treated as IDEAS only and rewritten by the distillery,
exactly like the other tiers.
"""
from __future__ import annotations

LICENSE = "n/a (stub)"


def fetch_items(cap: int = 0) -> list[dict]:
    raise NotImplementedError(
        "YouTube source is a stub for this batch. Intended approach: YouTube Data API "
        "v3 — search.list to find automation-demand videos, videos.list for "
        "title+description, then feed those strings through the distillery as raw "
        "IDEAS (full rewrite, firewall applies). No fetching is implemented tonight."
    )
