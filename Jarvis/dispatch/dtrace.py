"""
Decision trace v1 — one JSONL row per turn, with a `because` and a latency on
EVERY pipeline stage.  ->  vault/traces/decisions.jsonl (gitignored).

WHY THIS EXISTS. The existing per-turn trace (dispatch/trace.py ->
smartlane.jsonl) records WHAT happened: heard, lane, tool calls, spoken reply.
It cannot record WHY. Before this module, nine of the eleven pipeline stages
logged no reason at all, none logged latency, and the field literally named
`route_reason` was being populated with the lane LABEL (voice/loop.py passed
`route_reason=lane`). So "why did that turn do that, and where did the nine
seconds go" was unanswerable. Every v6 phase after this one is a
"which candidate won, and why" problem — this is the instrument for all of
them. See training/TRACE_COVERAGE.md for the stage-by-stage gap analysis.

ADDITIVE BY CONSTRUCTION. smartlane.jsonl, planner.jsonl and
vault/dispatch_log/ keep their existing shape and behaviour. They gain exactly
one new field, `turn_id`, so all four sinks can be joined on a single key
instead of by timestamp proximity (which never worked: dispatch_log
deliberately hands out strictly-increasing SYNTHETIC timestamps that do not
match the trace's wall clock).

NOTHING HERE CHANGES CONTROL FLOW. Every entry point is fail-soft: it swallows
its own errors and returns None. A broken trace can never break a turn. This is
the same contract dispatch/trace.py already honours.

TURN SCOPE. State lives in a contextvar, exactly like tools.registry._trace, so
a background thread (default None) can never pollute the turn's row, and a
process that never calls begin() makes every record() a cheap no-op — which is
what keeps the checks and the tests free of side effects.

USAGE
    dtrace.begin()                                  # top of the turn
    sw = dtrace.stopwatch()
    dtrace.record("stt", raw=text, ms=sw(), because="wake score 0.78 > 0.35")
    ...
    dtrace.finish(outcome="success")                # end of the turn
"""

from __future__ import annotations

import contextvars
import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path

from memory import vault

# Stage order in the written row. A stage that did not run is written as null,
# which is the difference between "did not happen" and "happened, unlogged".
STAGES = ("stt", "normalize", "route", "skillcache", "skillresearch",
          "prompt", "model", "reply", "tts")

_MAX_STEPS = 64            # a confused turn cannot grow the row without bound
_MAX_STR = 2000            # generic string cap inside a stage
_MAX_BECAUSE = 500

# Tools whose result is STRUCTURED and whose full payload is worth keeping on
# disk. The 200/600-char caps in tools.registry._trace_args stay exactly as they
# are (they are what keeps the trace queue cheap); these get a sidecar file
# instead. This is what makes training/teacher/grade_v5.py's central check —
# "screen_click.element_id must exist in the immediately preceding
# screen_locate result" — runnable against PRODUCTION turns, not just synthetic
# ones. Truncating screen_locate at 600 chars loses it after ~4 elements.
PAYLOAD_TOOLS = frozenset({
    "screen_locate", "screen_describe", "window_list", "folder_list",
    "file_search", "index_lookup", "process_list",
})

_turn: contextvars.ContextVar = contextvars.ContextVar("dtrace_turn", default=None)

# One session id per process, so turns can be grouped by boot.
SESSION_ID = "boot-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
_turn_counter = 0


# --------------------------------------------------------------------------- #
# paths                                                                        #
# --------------------------------------------------------------------------- #

def trace_file() -> Path:
    """The gitignored decision-trace file inside the vault (resolved live)."""
    return vault.VAULT_DIR / "traces" / "decisions.jsonl"


def payload_dir(tid: str) -> Path:
    return vault.VAULT_DIR / "traces" / "payloads" / tid


# --------------------------------------------------------------------------- #
# config fingerprint                                                           #
# --------------------------------------------------------------------------- #

def _flag(name: str, default: str = "") -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "on", "true", "yes")


def _env_duplicate_keys(env_path: "Path | None" = None) -> list[str]:
    """KEY NAMES (never values — rule #3) declared more than once in .env.

    python-dotenv builds its mapping in file order, so a duplicated key means
    the earlier line is dead config that still READS as authoritative. Surfacing
    it here makes the hazard visible in every trace row until the file is fixed,
    without editing .env. Computed once at import; .env is not re-read per turn.

    `env_path` is injectable so the detector itself can be tested against a
    synthetic file — the real .env has no duplicates today (the OLLAMA_MODEL one
    has since been fixed), so without this the test would prove nothing.
    """
    try:
        env = env_path or (Path(__file__).resolve().parent.parent / ".env")
        if not env.is_file():
            return []
        seen: dict[str, int] = {}
        for line in env.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key = line.split("=", 1)[0].strip()
            if key and key.replace("_", "").isalnum():
                seen[key] = seen.get(key, 0) + 1
        return sorted(k for k, n in seen.items() if n > 1)
    except Exception:
        return []


_ENV_DUPES = _env_duplicate_keys()


def config_warnings() -> list[str]:
    """Config hazards worth stamping on every turn (from SCOPE_AUDIT.md §6.2).

    These are OBSERVATIONS, not fixes — .env is not edited and no default is
    changed. They exist so a trace row proves which hazard was live when it was
    recorded.
    """
    warn = []
    if _ENV_DUPES:
        warn.append("env-duplicate-keys:" + ",".join(_ENV_DUPES))
    if not os.getenv("OLLAMA_MODEL", "").strip():
        # brain/llm.py defaults to llama3.1:8b, dispatch/model_config.py to
        # qwen3:14b. Both read OLLAMA_MODEL, so with it UNSET the chat brain and
        # the dispatcher brain are silently different models.
        warn.append("OLLAMA_MODEL-unset:chat-and-dispatch-defaults-differ")
    if not os.getenv("JARVIS_EMBED_MODEL", "").strip():
        # dispatch/model_config.py defaults to nomic-embed-text,
        # learning/store.py to llama3.1:8b — the topic store and the declared
        # config disagree about which embedder is in use.
        warn.append("JARVIS_EMBED_MODEL-unset:model_config-and-learning-differ")
    return warn


def config_fingerprint() -> dict:
    """Flat snapshot of the resolved runtime config for this turn.

    Reuses dispatch.model_config.summary() rather than re-deriving the model
    placement; falls back to env-only values if that import fails.
    """
    brain_model, thinking, num_ctx = None, None, None
    try:
        from dispatch.model_config import MAIN_BRAIN
        brain_model = MAIN_BRAIN.model
        thinking = bool(MAIN_BRAIN.default_thinking)
        num_ctx = int(MAIN_BRAIN.context_tokens)
    except Exception:
        brain_model = os.getenv("OLLAMA_MODEL") or None
    return {
        "brain_model": brain_model,
        "thinking": thinking,
        "num_ctx": num_ctx,
        "stt_model_requested": os.getenv("JARVIS_STT_MODEL", "large-v3-turbo"),
        "stt_model": None,            # filled by the loop if the real one is known
        "vision_model": os.getenv("JARVIS_VISION_MODEL", "qwen2.5vl:7b") or None,
        "tts_backend": os.getenv("JARVIS_TTS_BACKEND", "edge"),
        "persona": os.getenv("JARVIS_PERSONALITY", "free"),
        "smart_lane": os.getenv("JARVIS_SMART_LANE", "grok"),
        "flags": {
            "JARVIS_AGENT_TOOLS": _flag("JARVIS_AGENT_TOOLS", "on"),
            "JARVIS_PLANNER": _flag("JARVIS_PLANNER", "0"),
            "JARVIS_COUNCIL": _flag("JARVIS_COUNCIL", "0"),
            "JARVIS_CLICK_VERIFY": _flag("JARVIS_CLICK_VERIFY", "on"),
            "JARVIS_LAUNCH_VERIFY": _flag("JARVIS_LAUNCH_VERIFY", "on"),
            "JARVIS_BARGE_IN": _flag("JARVIS_BARGE_IN", "on"),
            # Not present in this tree at all (branches feat/skill-cache and
            # feat/skill-research). Logged as false so a trace from before the
            # harvest is distinguishable from one with the flag off.
            "JARVIS_SKILLCACHE": _flag("JARVIS_SKILLCACHE", "0"),
            "JARVIS_SKILLRESEARCH": _flag("JARVIS_SKILLRESEARCH", "0"),
        },
        "warnings": config_warnings(),
    }


# --------------------------------------------------------------------------- #
# json coercion                                                                #
# --------------------------------------------------------------------------- #

def _safe(value, _depth: int = 0):
    """JSON-safe, length-capped coercion. Never raises."""
    if _depth > 6:
        return "<deep>"
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value if len(value) <= _MAX_STR else value[:_MAX_STR] + "…"
    if isinstance(value, dict):
        out = {}
        for k, v in list(value.items())[:64]:
            out[str(k)[:80]] = _safe(v, _depth + 1)
        return out
    if isinstance(value, (list, tuple, set)):
        return [_safe(v, _depth + 1) for v in list(value)[:64]]
    try:
        return _safe(str(value), _depth + 1)
    except Exception:
        return "<unrepr>"


# --------------------------------------------------------------------------- #
# turn lifecycle                                                               #
# --------------------------------------------------------------------------- #

def _new_turn_id() -> str:
    """Sortable, filesystem-SAFE turn id.

    Deviates deliberately from the ISO form sketched in TRACE_COVERAGE.md: an
    ISO timestamp contains ':' , which cannot be a Windows path component, and
    the id is used as the payload sidecar DIRECTORY name.
    """
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")[:-3]
    return f"{stamp}Z-{os.urandom(2).hex()}"


def begin(*, followup_of: str | None = None) -> str | None:
    """Open a turn and return its turn_id. Any later call is a no-op until
    finish(). Never raises."""
    global _turn_counter
    try:
        _turn_counter += 1
        tid = _new_turn_id()
        _turn.set({
            "turn_id": tid,
            "session_id": SESSION_ID,
            "turn_index": _turn_counter,
            "followup_of": followup_of,
            "ts": datetime.now(timezone.utc).isoformat(),
            "t0": time.perf_counter(),
            "config": config_fingerprint(),
            "stages": {},
            "steps": [],
        })
        return tid
    except Exception as e:
        print(f"[dtrace] WARNING: begin failed: {type(e).__name__}: {e}")
        return None


def active() -> bool:
    return _turn.get() is not None


def turn_id() -> str | None:
    """The current turn's id, or None outside a turn. This is the join key the
    other three sinks stamp onto their own records."""
    t = _turn.get()
    return t["turn_id"] if t else None


def stopwatch():
    """Return a callable that yields elapsed ms since this call."""
    t0 = time.perf_counter()

    def elapsed() -> int:
        return int((time.perf_counter() - t0) * 1000)
    return elapsed


def set_config(**fields) -> None:
    """Refine this turn's config fingerprint (e.g. the STT model actually
    loaded, which only the voice layer knows)."""
    t = _turn.get()
    if not t:
        return
    try:
        for k, v in fields.items():
            t["config"][k] = _safe(v)
    except Exception:
        pass


def record(stage: str, *, because: str = "", ms: int | None = None, **fields) -> None:
    """Record (or merge into) one pipeline stage.

    `because` is the whole point: one short sentence saying why THIS branch and
    not the others. Reading the `because` lines down a row IS the explanation of
    the turn.
    """
    t = _turn.get()
    if not t:
        return
    try:
        cur = t["stages"].setdefault(stage, {})
        for k, v in fields.items():
            cur[k] = _safe(v)
        if ms is not None:
            cur["ms"] = int(ms)
        if because:
            prev = cur.get("because")
            merged = f"{prev} · {because}" if prev else because
            cur["because"] = merged[:_MAX_BECAUSE]
    except Exception:
        pass


def add_step(**fields) -> int | None:
    """Append one executed tool step. Returns its index, or None."""
    t = _turn.get()
    if not t:
        return None
    try:
        steps = t["steps"]
        if len(steps) >= _MAX_STEPS:
            return None
        step = {"i": len(steps)}
        for k, v in fields.items():
            step[k] = _safe(v)
        steps.append(step)
        return step["i"]
    except Exception:
        return None


def annotate_step(index: int | None = None, **fields) -> None:
    """Merge fields into a recorded step (default: the most recent one).

    Used by layers that run AFTER the tool call has already been recorded — the
    honesty gate wraps registry.run, so its verdict necessarily arrives after
    the step exists.
    """
    t = _turn.get()
    if not t or not t["steps"]:
        return
    try:
        step = t["steps"][index] if index is not None else t["steps"][-1]
        for k, v in fields.items():
            step[k] = _safe(v)
    except Exception:
        pass


def payload(kind: str, obj) -> str | None:
    """Write a full, UNtruncated payload to the sidecar; return its sha256.

    Only called for PAYLOAD_TOOLS, so the common path stays cheap.
    """
    t = _turn.get()
    if not t:
        return None
    try:
        blob = json.dumps(_full(obj), ensure_ascii=False, default=str)
        digest = hashlib.sha256(blob.encode("utf-8")).hexdigest()
        d = payload_dir(t["turn_id"])
        d.mkdir(parents=True, exist_ok=True)
        n = len(list(d.glob("*.json")))
        (d / f"{n:02d}-{kind}.json").write_text(blob, encoding="utf-8")
        return digest
    except Exception as e:
        print(f"[dtrace] WARNING: payload write failed: {type(e).__name__}: {e}")
        return None


def _full(obj):
    """Like _safe but WITHOUT the length caps — sidecar payloads are the whole
    point, so truncating them here would defeat the feature."""
    if obj is None or isinstance(obj, (bool, int, float, str)):
        return obj
    if isinstance(obj, dict):
        return {str(k): _full(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple, set)):
        return [_full(v) for v in obj]
    return str(obj)


def abandon() -> None:
    """Drop the current turn without writing anything."""
    _turn.set(None)


def finish(**top) -> dict | None:
    """Assemble and enqueue the row; close the turn. Returns the row (for
    tests) or None. Never raises."""
    t = _turn.get()
    if not t:
        return None
    try:
        row = {
            "turn_id": t["turn_id"],
            "session_id": t["session_id"],
            "turn_index": t["turn_index"],
            "followup_of": t["followup_of"],
            "ts": t["ts"],
            "total_ms": int((time.perf_counter() - t["t0"]) * 1000),
            "config": t["config"],
        }
        for k, v in top.items():
            row[k] = _safe(v)
        for stage in STAGES:
            row[stage] = t["stages"].get(stage)      # null = stage did not run
        # Any stage recorded under a name not in STAGES still gets written, so a
        # future phase can add one without editing this module first.
        for name, val in t["stages"].items():
            if name not in STAGES:
                row[name] = val
        row["steps"] = t["steps"]

        from dispatch import trace as _trace
        _trace.enqueue(trace_file(), row)
        return row
    except Exception as e:
        print(f"[dtrace] WARNING: finish failed: {type(e).__name__}: {e}")
        return None
    finally:
        _turn.set(None)
