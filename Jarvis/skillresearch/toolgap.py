"""Tool-gap detection — LOG ONLY (v6 direction, 2026-09-07).

When a request misses the skill cache and no registered tool can plausibly
cover it (skill-research's schema-validated planner produced no valid plan),
one `tool_gap` record is appended to a fixed JSONL log. Nothing is generated,
nothing is auto-created, nothing is retried: a human reviews the log and
dispatches a Claude Code agent to author the tool as a flagged-off PR — the
same batch process that built the existing skills. The live brain never
writes or loads tool code.

Record shape (one JSON object per line):
  {"ts": iso-utc, "request": raw utterance, "normalized": cleaned form,
   "reason": why it is a gap, "nearest": [{"name", "distance"}...],
   "ctx": optional dict from the caller}

Log location (fixed, documented): `<vault>/traces/tool_gaps.jsonl`, where
<vault> is JARVIS_VAULT_DIR or the in-repo Jarvis/vault. Override the file
with JARVIS_TOOLGAP_LOG (tests use a temp path).

Nearest-skill distances use, in order of availability: the skill cache's
sentence-transformers embedding (skillcache.embed, 4070 Ti), the Ollama
`nomic-embed-text` embedding, or a difflib ratio as the last resort — the
`method` field on each record says which one produced the numbers.
Never raises: any failure degrades to a best-effort record or a silent skip.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

_HERE = Path(__file__).resolve().parent.parent          # Jarvis/
_WAKE_RE = re.compile(r"^\s*(?:hey|ok|okay)?[\s,]*jarvis[\s,]*", re.I)
_PUNCT_RE = re.compile(r"[^\w\s'\-]")


def log_path() -> Path:
    override = os.getenv("JARVIS_TOOLGAP_LOG", "").strip()
    if override:
        return Path(override)
    vault = os.getenv("JARVIS_VAULT_DIR", "").strip() or str(_HERE / "vault")
    return Path(vault) / "traces" / "tool_gaps.jsonl"


def normalize(text: str) -> str:
    """Lower-case, strip the wake prefix and punctuation, collapse whitespace."""
    t = _WAKE_RE.sub("", text or "")
    t = _PUNCT_RE.sub(" ", t.lower())
    return re.sub(r"\s+", " ", t).strip()


# ---- existing-skill corpus --------------------------------------------------

def skill_corpus() -> list[tuple[str, str]]:
    """(name, description) for every existing capability we can name:
    registered tools (name + docstring first line) and the skills tree
    (Jarvis/skills/<area>/<skill>/SKILL.md -> 'area/skill' + first heading)."""
    out: list[tuple[str, str]] = []
    try:
        from tools import registry as _reg              # type: ignore
        names = None
        for attr in ("names", "all_names", "list_names"):
            fn = getattr(_reg, attr, None)
            if callable(fn):
                names = list(fn())
                break
        if names is None and hasattr(_reg, "TOOLS"):
            names = list(_reg.TOOLS)
        for n in names or []:
            out.append((str(n), str(n).replace("_", " ")))
    except Exception:
        pass
    skills_dir = _HERE / "skills"
    if skills_dir.exists():
        for md in skills_dir.glob("*/*/SKILL.md"):
            name = f"{md.parent.parent.name}/{md.parent.name}"
            desc = name.replace("-", " ").replace("/", " ")
            try:
                for line in md.read_text(encoding="utf-8", errors="replace").splitlines():
                    if line.startswith("#"):
                        desc = line.lstrip("# ").strip() or desc
                        break
            except OSError:
                pass
            out.append((name, desc))
    return out


# ---- embeddings (best effort, three fallbacks) ------------------------------

def _embed_st(text: str):
    try:
        from skillcache import embed as _e               # type: ignore
        if _e.available():
            return _e.embed(text)
    except Exception:
        return None
    return None


def _embed_ollama(text: str):
    try:
        import urllib.request
        model = os.getenv("JARVIS_EMBED_MODEL", "nomic-embed-text")
        req = urllib.request.Request(
            os.getenv("OLLAMA_HOST_URL", "http://localhost:11434") + "/api/embeddings",
            data=json.dumps({"model": model, "prompt": text}).encode("utf-8"),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            vec = json.load(r).get("embedding") or None
        return vec
    except Exception:
        return None


def _cosine_distance(a, b) -> float:
    import math
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1e-9
    nb = math.sqrt(sum(y * y for y in b)) or 1e-9
    return round(1.0 - dot / (na * nb), 4)


def nearest_skills(text: str, k: int = 3, corpus=None) -> tuple[list[dict], str]:
    """Top-k nearest existing skills/tools by embedding distance (lower = closer).
    Returns (matches, method). method in {'st', 'ollama', 'difflib'}."""
    corpus = corpus if corpus is not None else skill_corpus()
    if not corpus:
        return [], "none"
    q = normalize(text)
    embed = None
    method = "difflib"
    if os.getenv("JARVIS_TOOLGAP_EMBED", "1").strip().lower() not in ("0", "off", "no", "false"):
        qv = _embed_st(q)
        if qv is not None:
            embed, method = _embed_st, "st"
        else:
            qv = _embed_ollama(q)
            if qv is not None:
                embed, method = _embed_ollama, "ollama"
    scored = []
    if embed is not None:
        for name, desc in corpus:
            v = embed(f"{name}: {desc}")
            if v is not None:
                scored.append({"name": name, "distance": _cosine_distance(list(qv), list(v))})
    if not scored:
        import difflib
        method = "difflib"
        for name, desc in corpus:
            r = difflib.SequenceMatcher(None, q, f"{name} {desc}".lower()).ratio()
            scored.append({"name": name, "distance": round(1.0 - r, 4)})
    scored.sort(key=lambda d: d["distance"])
    return scored[:k], method


# ---- the record -------------------------------------------------------------

def log_gap(utterance: str, *, reason: str, ctx: dict | None = None,
            nearest: list[dict] | None = None, k: int = 3) -> dict | None:
    """Append one tool_gap record. Returns the record, or None on any failure.
    LOG ONLY: no codegen, no tool creation, no retry."""
    try:
        method = "given"
        if nearest is None:
            nearest, method = nearest_skills(utterance, k=k)
        rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
               "kind": "tool_gap", "request": utterance,
               "normalized": normalize(utterance), "reason": reason,
               "nearest": nearest, "method": method, "ctx": ctx or None}
        path = log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        try:
            print(f"[toolgap] logged gap: {rec['normalized'][:60]!r} ({reason})")
        except Exception:
            pass
        return rec
    except Exception as e:  # noqa: BLE001 — logging can never break a turn
        try:
            print(f"[toolgap] log failed: {type(e).__name__}: {e}")
        except Exception:
            pass
        return None


def read_gaps(path: Path | None = None) -> list[dict]:
    """Read the log back (for review tooling / tests)."""
    p = path or log_path()
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out
