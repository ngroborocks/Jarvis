"""
Background file index (Phase 4B).

Builds a lightweight name→path index of common locations so file_search can
return instant results for named files without a full filesystem walk every time.
The index is rebuilt every 24 hours (background thread) or on demand when Neil
says "Jarvis, refresh your file index". It is NOT a content index — use ripgrep
for content search; this is just for fast filename lookup.

Registered tools:
  index_refresh()      rebuild the index now (also auto-runs every 24h)
  index_lookup(name)   return paths whose filename contains `name`
"""

import json
import os
import threading
import time
from pathlib import Path

from state import _CODE_DIR
from security.paths import is_protected_path
from tools import registry

INDEX_FILE = os.path.join(_CODE_DIR, "file_index.json")
_REFRESH_INTERVAL = 24 * 3600      # seconds
_INDEX_ROOTS = [
    Path.home() / "Desktop",
    Path.home() / "Documents",
    Path.home() / "Downloads",
    Path.home() / "source",
    Path.home() / "projects",
]

_lock = threading.Lock()
_index: dict[str, list[str]] = {}   # lowercase name -> [path, ...]

# Directories we never index: huge, churny, and full of very long nested paths
# that exceed Windows MAX_PATH and vanish mid-walk (the crash this guards against).
_SKIP_DIRS = {
    "node_modules", ".git", "__pycache__", ".venv", "venv", "env",
    ".gradle", "build", "dist", ".next", "target", ".cache", ".transforms",
    "site-packages", ".idea", ".vs", "obj", "bin",
}


def _build() -> dict[str, list[str]]:
    """Walk roots and build name->paths map. Skips the protected Jarvis folder,
    prunes noisy build dirs, and ignores per-path errors so a single unreadable or
    too-long path can never crash the indexer thread."""
    idx: dict[str, list[str]] = {}
    for root in _INDEX_ROOTS:
        if not root.exists():
            continue
        # os.walk with onerror swallowed; prune _SKIP_DIRS and protected dirs in
        # place so we never descend into them.
        for dirpath, dirnames, filenames in os.walk(str(root), onerror=lambda e: None):
            dirnames[:] = [d for d in dirnames
                           if d.lower() not in _SKIP_DIRS
                           and not is_protected_path(os.path.join(dirpath, d))]
            for name in filenames:
                full = os.path.join(dirpath, name)
                if is_protected_path(full):
                    continue
                idx.setdefault(name.lower(), []).append(full)
    return idx


def _save(idx: dict) -> None:
    try:
        with open(INDEX_FILE, "w", encoding="utf-8") as f:
            json.dump(idx, f)
    except OSError:
        pass


def _load() -> dict:
    try:
        with open(INDEX_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return {}


def _refresh_loop() -> None:
    """Background thread: rebuild every 24h, also load on startup."""
    global _index
    loaded = _load()
    if loaded:
        with _lock:
            _index = loaded
    while True:
        try:
            idx = _build()
            _save(idx)
            with _lock:
                _index = idx
        except Exception as e:                  # never let the indexer thread die
            print(f"[file-index] rebuild skipped (non-fatal): {e}")
        time.sleep(_REFRESH_INTERVAL)


def start_background_refresh() -> None:
    """Start the background indexer (called once from the Supervisor)."""
    t = threading.Thread(target=_refresh_loop, daemon=True, name="file-indexer")
    t.start()


def _index_refresh() -> str:
    global _index
    idx = _build()
    _save(idx)
    with _lock:
        _index = idx
    return f"File index refreshed, sir. {len(idx)} entries."


def _index_lookup(name: str) -> list[str]:
    with _lock:
        return list(_index.get(name.lower(), []))


registry.register("index_refresh", _index_refresh,
                  description="Rebuild the background file index now.")
registry.register("index_lookup", _index_lookup,
                  description="Fast name lookup from the background file index.")
