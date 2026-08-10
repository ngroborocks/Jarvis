"""
Background research agent (Phase 6 — "Jarvis, learn X").

A daemon thread per topic that:
  1. asks the local LLM for sub-queries on the topic (once, cached in meta),
  2. for each query: web-searches (Grok if a key is set — deep research per
     CLAUDE.md — else DuckDuckGo), fetches result text, has the local LLM
     summarize it, chunks + embeds it into the topic store,
  3. writes progress to meta.json AND the HUD state bus (objective bar),
  4. checkpoints after every query — STOP pauses; the next "learn X" or
     "resume learning" resumes from the queue exactly where it left off.

Web access here is allowed under rule #6 because learning mode only ever runs
from an explicit trigger phrase. FORGET-ALL does NOT touch the topic store.
"""

import html
import re
import threading
import time
import urllib.parse
import urllib.request

from state import STOP
from learning import store

_active: dict[str, threading.Thread] = {}
_pause = threading.Event()           # set -> all researchers pause


def _publish(topic: str, pct: int, label: str | None = None) -> None:
    try:
        from ui import state_bus
        state_bus.publish(objective={
            "label": label or f"LEARNING: {topic.upper()[:24]}", "pct": pct})
        state_bus.event(f"learn[{topic[:18]}] {pct}%")
    except Exception:
        pass


def _llm(prompt: str) -> str:
    """One-shot local-LLM call that does NOT touch conversation memory."""
    import ollama
    from brain.llm import MODEL
    resp = ollama.chat(model=MODEL, messages=[{"role": "user", "content": prompt}])
    return resp["message"]["content"].strip()


def _subqueries(topic: str, n: int = 8) -> list[str]:
    try:
        raw = _llm(
            f"List {n} distinct web search queries to deeply research the topic "
            f"'{topic}'. Cover fundamentals, key concepts, history, current "
            f"developments, and practical applications. One query per line, no "
            f"numbering, no commentary.")
        qs = [q.strip(" -*\t") for q in raw.splitlines() if len(q.strip()) > 5]
        return qs[:n] or [topic]
    except Exception:
        # offline LLM: still functional with templated queries
        return [topic, f"{topic} fundamentals", f"{topic} explained",
                f"{topic} history", f"{topic} latest developments"]


def _strip_html(raw: str) -> str:
    raw = re.sub(r"(?is)<(script|style|nav|header|footer)[^>]*>.*?</\1>", " ", raw)
    raw = re.sub(r"(?s)<[^>]+>", " ", raw)
    return re.sub(r"\s+", " ", html.unescape(raw)).strip()


def _fetch_url(url: str, limit: int = 12000) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 Jarvis"})
    with urllib.request.urlopen(req, timeout=12) as resp:
        return _strip_html(resp.read(200_000).decode("utf-8", "ignore"))[:limit]


def _research_query(topic: str, query: str) -> int:
    """Gather material for one sub-query into the store. Returns chunks added."""
    added = 0
    texts: list[tuple[str, str]] = []          # (text, source)

    # 1. AI search if a key is configured (Grok preferred for deep research).
    try:
        from tools import ai_search, config as tcfg
        provider = "grok" if tcfg.GROK_API_KEY else (
            "gemini" if tcfg.GEMINI_API_KEY else None)
        if provider:
            texts.append((ai_search._ai_search(query, provider=provider),
                          f"{provider}:{query}"))
    except Exception:
        pass

    # 2. DuckDuckGo instant answer + related topics (free, keyless).
    try:
        url = "https://api.duckduckgo.com/?" + urllib.parse.urlencode(
            {"q": query, "format": "json", "no_html": "1"})
        import json as _json
        req = urllib.request.Request(url, headers={"User-Agent": "Jarvis/1.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = _json.loads(resp.read().decode("utf-8", "ignore"))
        if data.get("AbstractText"):
            texts.append((data["AbstractText"], data.get("AbstractURL") or "ddg"))
        if data.get("AbstractURL"):
            try:
                texts.append((_fetch_url(data["AbstractURL"]),
                              data["AbstractURL"]))
            except Exception:
                pass
        for t in data.get("RelatedTopics", [])[:4]:
            if isinstance(t, dict) and t.get("Text"):
                texts.append((t["Text"], t.get("FirstURL") or "ddg"))
    except Exception:
        pass

    # 3. Summarize + store. Long page text is condensed by the local LLM first.
    for text, source in texts:
        if STOP.is_set() or _pause.is_set():
            break
        text = text.strip()
        if len(text) < 80:
            continue
        if len(text) > 2500:
            try:
                text = _llm(
                    f"Condense the following material about '{topic}' into the "
                    f"8-12 most important factual points, plain prose:\n\n{text[:8000]}")
            except Exception:
                text = text[:2500]
        for para in _chunk(text):
            store.add_chunk(topic, para, source)
            added += 1
    return added


def _chunk(text: str, size: int = 700) -> list[str]:
    out, cur = [], ""
    for sent in re.split(r"(?<=[.!?])\s+", text):
        if len(cur) + len(sent) > size and cur:
            out.append(cur.strip())
            cur = ""
        cur += " " + sent
    if cur.strip():
        out.append(cur.strip())
    return out


def _run(topic: str) -> None:
    meta = store.load_meta(topic) or store.new_meta(topic, _subqueries(topic))
    if not meta.get("queue"):
        meta["queue"] = _subqueries(topic)
    total = len(meta["queue"]) + len(meta.get("done_queries", []))
    print(f"[learn] '{topic}': {len(meta['queue'])} queries queued")

    while meta["queue"]:
        if STOP.is_set() or _pause.is_set():
            meta["status"] = "paused"
            store.save_meta(topic, meta)
            _publish(topic, meta["progress_pct"], f"PAUSED: {topic.upper()[:24]}")
            print(f"[learn] '{topic}' paused at {meta['progress_pct']}%")
            return
        query = meta["queue"][0]
        try:
            n = _research_query(topic, query)
            meta["n_chunks"] = meta.get("n_chunks", 0) + n
        except Exception as e:
            print(f"[learn] query failed (skipping): {query!r}: {e}")
        meta["queue"].pop(0)
        meta["done_queries"] = meta.get("done_queries", []) + [query]
        done = len(meta["done_queries"])
        meta["progress_pct"] = int(100 * done / max(1, total))
        store.save_meta(topic, meta)
        _publish(topic, meta["progress_pct"])
        time.sleep(1.0)                       # gentle pacing between queries

    meta["status"] = "complete"
    meta["progress_pct"] = 100
    store.save_meta(topic, meta)
    _publish(topic, 100, f"LEARNED: {topic.upper()[:24]}")
    print(f"[learn] '{topic}' complete — {meta.get('n_chunks', 0)} chunks")
    _active.pop(store.slugify(topic), None)


# --------------------------------------------------------------------------- #
# Public API (called from the voice loop)                                       #
# --------------------------------------------------------------------------- #

def start(topic: str) -> str:
    """Begin (or resume) learning a topic in the background. Speakable reply."""
    slug = store.slugify(topic)
    if slug in _active and _active[slug].is_alive():
        meta = store.load_meta(topic) or {}
        return (f"I'm already studying {topic}, sir — "
                f"{meta.get('progress_pct', 0)} percent in.")
    _pause.clear()
    t = threading.Thread(target=_run, args=(topic,), daemon=True,
                         name=f"learn-{slug}")
    _active[slug] = t
    t.start()
    meta = store.load_meta(topic)
    if meta and meta.get("done_queries"):
        return (f"Resuming my study of {topic}, sir — I was "
                f"{meta.get('progress_pct', 0)} percent through.")
    return (f"Very good, sir. I'll study {topic} in the background — "
            f"expect a useful grasp within the hour, and you can ask me about "
            f"it at any point.")


def pause_all() -> None:
    _pause.set()


def resume_any() -> str:
    """Resume the most recently paused topic, if any."""
    _pause.clear()
    for topic in store.list_topics():
        meta = store.load_meta(topic) or {}
        if meta.get("status") == "paused" or (
                meta.get("status") == "learning" and meta.get("queue")):
            return start(topic)
    return "Nothing is paused, sir."


def progress_report() -> str:
    topics = store.list_topics()
    if not topics:
        return "I haven't been asked to learn anything yet, sir."
    parts = []
    for t in topics:
        meta = store.load_meta(t) or {}
        st_ = meta.get("status", "?")
        parts.append(f"{t}: {meta.get('progress_pct', 0)} percent"
                     + (" (paused)" if st_ == "paused" else
                        " (complete)" if st_ == "complete" else ""))
    return "Current studies, sir: " + "; ".join(parts) + "."


def answer(topic: str, question: str) -> str:
    """RAG answer about a learned topic via the local LLM."""
    chunks = store.retrieve(topic, question, k=4)
    if not chunks:
        return (f"I haven't gathered enough on {topic} to answer that yet, sir.")
    context = "\n\n".join(f"[{i+1}] {c['text']}" for i, c in enumerate(chunks))
    try:
        return _llm(
            f"Using ONLY the notes below about '{topic}', answer the question "
            f"in two or three spoken sentences. No markdown.\n\nNOTES:\n"
            f"{context}\n\nQUESTION: {question}")
    except Exception:
        return ("My notes mention: " + chunks[0]["text"][:300] + "…")


def knows(topic_query: str) -> str:
    """'What do you know about X' — summary if learned, honest no if not."""
    topic = store.find_topic(topic_query) or topic_query
    meta = store.load_meta(topic)
    if not meta:
        return (f"I haven't studied {topic_query} yet, sir. Say 'learn about "
                f"{topic_query}' and I'll get started.")
    n = meta.get("n_chunks", 0)
    pct = meta.get("progress_pct", 0)
    head = (f"I've studied {topic}, sir — {n} knowledge entries, "
            f"{pct} percent through my reading list. ")
    try:
        return head + answer(topic, f"Give a brief overview of {topic}.")
    except Exception:
        return head
