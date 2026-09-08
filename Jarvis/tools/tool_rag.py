"""Tool-retrieval RAG — offer the model the top-k relevant tools, not all ~48.

Motivation (BAKEOFF_RESULTS.md, 2026-09-07): tool SELECTION is the dominant
failure across every candidate ("expected 'file_open' never called
(called=['file_search'])"), and correct-tool sits under the 90 % gate for all
seven models. Showing ~48 schemas at once is a plausible cause. This module
retrieves the relevant few by embedding similarity and always unions a small
core set, so a retrieval miss can never leave the model unable to ask a
question, admit an inability, or check itself.

Index: one document per registered, ungated tool — name + description +
argument schema + example invocations — embedded through the same path the
skill cache and router use (router.features.embed: sentence-transformers when
installed, else Ollama nomic-embed-text). Persisted next to the skill-cache DB
(vault/tool_index.npz) with a hash of the registry; a hash mismatch on load
rebuilds it automatically, so a new or re-described tool is indexed on the
next start without an operator step.

Retrieval: cosine similarity between the utterance and each tool document;
top-k (JARVIS_TOOL_RAG_K, default 12) ∪ CORE. filter_schemas() applies that
to a schema list and is the single call site in brain/agent.py. Fail-open:
with the flag off, with no embedding available, or on any error, the schema
list is returned unchanged — never shrunk to nothing.

Flag: JARVIS_TOOL_RAG, default OFF.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import numpy as np

from tools import registry

_TRUE = ("1", "on", "true", "yes")
# Measured on the 150-task holdout (83 tool-expecting tasks, nomic-embed-text,
# 2026-09-07): all-expected-tools recall k=8 84.3 % · k=12 89.2 % · k=16 91.6 %
# · k=20 94.0 % · k=24 95.2 %. The dispatch's k=12 default missed the ~95 % bar,
# so the default is the first k that clears it. Still ~half of the 47 offered.
DEFAULT_K = 24
# Tools the model must always be able to reach: to check what it can do, to
# self-diagnose, and to look up its own background jobs — the paths behind a
# clarifying question, an honest "I can't", and a self-check.
DEFAULT_CORE = ("skill_list", "self_check", "dispatch_status")

# Example invocations per tool. Generic phrasings; test_tool_rag proves none
# duplicates a golden-holdout prompt (training/eval/holdout_exclusion.json).
EXAMPLES: dict[str, tuple[str, ...]] = {
    "app_open": ("open the music app", "launch discord", "start obs studio"),
    "browser_tab": ("open a new tab for youtube", "go to github dot com", "pull up the weather site"),
    "window_list": ("what windows are open", "list my open windows"),
    "window_minimize": ("minimize chrome", "minimize the terminal window"),
    "window_restore": ("restore the discord window", "unminimize spotify"),
    "window_maximize": ("maximize the browser", "make the code window full size"),
    "window_focus": ("switch to discord", "bring the chrome window to the front", "focus obs"),
    "window_close": ("close the calculator window", "close spotify"),
    "file_search": ("find files named invoice", "search my documents for the tax pdf", "where is my resume"),
    "file_open": ("open the file budget dot xlsx", "open that pdf in its app"),
    "file_read": ("read me the readme file", "what does the notes text file say"),
    "folder_list": ("what is on my desktop", "list my downloads folder", "show the contents of documents"),
    "screen_capture": ("take a screenshot", "grab a screenshot and save it"),
    "screen_describe": ("what is on my screen right now", "describe what you see on screen",
                        "look at my screen and tell me what this dialog says"),
    "screen_locate": ("find the save button on screen", "where is the ok button"),
    "screen_click": ("click the submit button", "click on the cancel link"),
    "note_add": ("note that the garage code is one two three", "remember that my flight is at six",
                 "write down that the meeting moved to friday"),
    "note_read": ("read my notes back", "what notes have i saved"),
    "task_add": ("add a to-do to call the dentist", "put buy milk on my task list"),
    "task_list": ("what is on my to-do list", "read my open tasks"),
    "task_done": ("mark call the dentist as done", "check off task two"),
    "journal_add": ("journal that today went well", "add a journal entry about the demo"),
    "journal_read": ("read my recent journal entries", "what did i journal last"),
    "reminder_add": ("remind me to water the plants", "set a reminder to renew the domain"),
    "reminder_list": ("what reminders do i have", "list my reminders"),
    "flashcard_add": ("add a flashcard capital of france answer paris", "make a flashcard for the word ubiquitous"),
    "flashcard_quiz": ("quiz me", "draw a flashcard"),
    "contact_add": ("save a contact for jamie with this phone number", "add sam to my address book"),
    "contact_lookup": ("what is jamie's email", "look up sam's number", "do i have a contact for the plumber"),
    "daily_brief": ("run my morning rollup", "daily brief please"),
    "vault_search": ("search my vault for the router notes", "find anything about the trip in my notes"),
    "vault_read": ("read the note called project plan", "open my vault note on taxes"),
    "vault_recall": ("what do i know about the neighbour's dog", "recall what i saved about the car"),
    "regex_test": ("test this regex against that string", "does this pattern match the sample"),
    "calculate": ("what is fourteen times twenty three", "calculate two to the tenth"),
    "dispatch_status": ("how is the coding job going", "status of the background agent"),
    "skill_list": ("what can you do", "which skills do you have", "can you do anything with obs"),
    "usage_report": ("how much have we done today", "usage report"),
    "self_check": ("run a self check", "are all your systems healthy"),
    "vault_review": ("summarise my vault", "review what is in my notes"),
    "system_stats": ("how is the cpu doing", "how much memory is free", "system stats"),
    "gpu_status": ("how hot is the gpu", "what is the vram usage"),
    "process_list": ("what is using the most memory", "list the top processes"),
    "network_info": ("what is my local ip", "network info"),
    "clipboard_read": ("what is on my clipboard", "read the clipboard"),
    "obs_start_stream": ("start streaming", "go live on obs"),
    "obs_stop_stream": ("stop the stream", "end the broadcast"),
    "obs_scene": ("switch obs to the gaming scene", "change the scene to be right back"),
}


def enabled() -> bool:
    return os.getenv("JARVIS_TOOL_RAG", "0").strip().lower() in _TRUE


def k_default() -> int:
    try:
        return max(1, int(os.getenv("JARVIS_TOOL_RAG_K", str(DEFAULT_K))))
    except ValueError:
        return DEFAULT_K


def core() -> tuple[str, ...]:
    raw = os.getenv("JARVIS_TOOL_RAG_CORE", "").strip()
    return tuple(x.strip() for x in raw.split(",") if x.strip()) if raw else DEFAULT_CORE


def index_path() -> Path:
    override = os.getenv("JARVIS_TOOL_INDEX", "").strip()
    if override:
        return Path(override)
    try:
        from skillcache import store as _store                     # next to skillcache.db
        return Path(_store._DEFAULT_DB).with_name("tool_index.npz")
    except Exception:
        return Path(__file__).resolve().parent.parent / "vault" / "tool_index.npz"


# ---- catalogue ---------------------------------------------------------------
def _arg_names() -> dict:
    try:
        from brain import agent as _agent              # read-only, like dispatch.safe_tools
        return dict(_agent._ARG_NAME)
    except Exception:
        return {}


def catalog(names=None, arg_names: dict | None = None) -> list[dict]:
    """[{name, description, arg, gated, doc}] for every registered, ungated tool."""
    arg_names = _arg_names() if arg_names is None else arg_names
    out = []
    for name in (names if names is not None else registry.names()):
        t = registry.get(name)
        if t is None or t.gated:
            continue
        arg = arg_names.get(name)
        out.append({"name": name, "description": t.description or name,
                    "arg": arg, "gated": bool(t.gated), "doc": doc_for(name, t.description, arg)})
    return out


def doc_for(name: str, description: str, arg: str | None) -> str:
    sig = f"{name}({arg}: string)" if arg else f"{name}()"
    ex = "; ".join(EXAMPLES.get(name, ()))
    return (f"{name}: {description or name} Signature: {sig}."
            + (f" Example requests: {ex}." if ex else ""))


def registry_hash(cat: list[dict]) -> str:
    h = hashlib.sha256()
    for c in sorted(cat, key=lambda c: c["name"]):
        h.update(f"{c['name']}|{c['description']}|{c['arg']}|{c['gated']}|{c['doc']}\n".encode("utf-8"))
    return h.hexdigest()


# ---- index -------------------------------------------------------------------
class Index:
    def __init__(self, names: list[str], vecs: np.ndarray, digest: str, source: str = ""):
        self.names = list(names)
        self.vecs = np.asarray(vecs, dtype=np.float32)      # (n, d), unit rows
        self.digest = digest
        self.source = source
        self._pos = {n: i for i, n in enumerate(self.names)}

    @classmethod
    def build(cls, cat: list[dict], embedder) -> "Index | None":
        names, rows = [], []
        for c in cat:
            v = embedder(c["doc"])
            if v is None:
                return None                              # no embedding -> no index
            v = np.asarray(v, dtype=np.float32).reshape(-1)
            rows.append(v / (float(np.linalg.norm(v)) or 1.0))
            names.append(c["name"])
        if not rows:
            return None
        return cls(names, np.stack(rows), registry_hash(cat), _embed_source())

    def save(self, path: Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez(path, names=np.array(self.names), vecs=self.vecs,
                 digest=np.array(self.digest), source=np.array(self.source))
        return path

    @classmethod
    def load(cls, path: Path) -> "Index | None":
        path = Path(path)
        if not path.exists():
            return None
        try:
            with np.load(path, allow_pickle=False) as z:
                return cls([str(n) for n in z["names"]], z["vecs"], str(z["digest"]),
                           str(z["source"]) if "source" in z else "")
        except Exception:
            return None

    def scores(self, qvec: np.ndarray, restrict=None) -> list[tuple[str, float]]:
        q = np.asarray(qvec, dtype=np.float32).reshape(-1)
        q = q / (float(np.linalg.norm(q)) or 1.0)
        s = self.vecs @ q
        order = np.argsort(-s)
        allow = None if restrict is None else set(restrict)
        return [(self.names[i], float(s[i])) for i in order
                if allow is None or self.names[i] in allow]


def _embed_source() -> str:
    try:
        from router import features
        return ("skillcache" if features._embed_skillcache("x") is not None
                else f"ollama:{os.getenv('JARVIS_EMBED_MODEL', 'nomic-embed-text')}")
    except Exception:
        return "unknown"


def _default_embedder(text: str):
    from router import features
    return features.embed(text)


_INDEX: Index | None = None


def get_index(*, embedder=None, force: bool = False, path: Path | None = None,
              cat: list[dict] | None = None) -> Index | None:
    """Load the persisted index; rebuild when the registry hash changed (or on
    force / missing). Cached in-process. None when no embedding is available."""
    global _INDEX
    path = index_path() if path is None else Path(path)
    cat = catalog() if cat is None else cat
    want = registry_hash(cat)
    if _INDEX is not None and _INDEX.digest == want and not force:
        return _INDEX
    idx = None if force else Index.load(path)
    if idx is not None and idx.digest == want and set(idx.names) == {c["name"] for c in cat}:
        _INDEX = idx
        return idx
    idx = Index.build(cat, embedder or _default_embedder)
    if idx is not None:
        try:
            idx.save(path)
        except Exception:
            pass                                          # in-memory index still works
    _INDEX = idx
    return idx


# ---- retrieval ---------------------------------------------------------------
def retrieve(text: str, k: int | None = None, *, embedder=None, index: Index | None = None,
             restrict=None) -> list[tuple[str, float]]:
    """Top-k (name, cosine) for `text`, optionally restricted to `restrict` names.
    Empty list when no embedding / index is available."""
    idx = index if index is not None else get_index(embedder=embedder)
    if idx is None:
        return []
    q = (embedder or _default_embedder)(text)
    if q is None:
        return []
    return idx.scores(q, restrict=restrict)[: (k or k_default())]


def select(text: str, k: int | None = None, *, embedder=None, index: Index | None = None,
           restrict=None) -> dict:
    """{"retrieved": [names], "core": [names], "offered": set, "k", "available"}."""
    hits = retrieve(text, k, embedder=embedder, index=index, restrict=restrict)
    names = [n for n, _ in hits]
    offered = set(names) | set(core())
    return {"retrieved": names, "scores": dict(hits), "core": list(core()),
            "offered": offered, "k": k or k_default(), "available": bool(hits)}


def filter_schemas(text: str, schemas: list[dict], k: int | None = None, *,
                   embedder=None, index: Index | None = None, force: bool = False) -> list[dict]:
    """Keep only the schemas whose tool is retrieved for `text` or is core.
    Order is preserved. Unchanged when the flag is off (unless `force`), when
    no index/embedding is available, or on any error — never shrunk to nothing.
    A schema whose tool is not in the index (e.g. a gated search tool attached
    for this turn) is always kept."""
    if not (enabled() or force) or not schemas:
        return schemas
    try:
        names = [s["function"]["name"] for s in schemas]
        idx = index if index is not None else get_index(embedder=embedder)
        if idx is None:
            return schemas
        indexed = set(idx.names)
        sel = select(text, k, embedder=embedder, index=idx,
                     restrict=[n for n in names if n in indexed])
        if not sel["available"]:
            return schemas
        keep = sel["offered"]
        out = [s for s, n in zip(schemas, names) if n in keep or n not in indexed]
        return out or schemas
    except Exception:
        return schemas


def report(text: str, k: int | None = None, *, embedder=None) -> str:
    sel = select(text, k, embedder=embedder)
    lines = [f"tool_rag k={sel['k']} core={sel['core']} available={sel['available']}"]
    for n in sel["retrieved"]:
        lines.append(f"  {sel['scores'][n]:.3f}  {n}")
    return "\n".join(lines)


if __name__ == "__main__":                                # python -m tools.tool_rag "text"
    import sys
    from tools import bootstrap
    bootstrap.register_all()
    print(report(" ".join(sys.argv[1:]) or "open spotify"))
    print(json.dumps({"index": str(index_path()), "n": len(catalog())}))
