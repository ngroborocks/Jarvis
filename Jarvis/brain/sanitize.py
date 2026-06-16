"""
Spoken-output sanitizer — the last line of defence before TTS.

The 8B model sometimes leaks meta-talk into replies that then get SPOKEN.
All three of these are real incidents from the 2026-06-11 hardware session
(memory/thoughts/2026-06-11.md):

  - self-corrections:  "That was incorrect. I've opened YouTube for you, sir."
  - tool-call debris:  "This was an invalid tool call, and as such..."
  - raw JSON spoken:   '... a suitable response could be:
                        {"name": "obs_stop_stream", "parameters": {}}'
  - reflex refusals:   "As an AI, I don't have a phone number..."

clean_for_speech() is wired into voice/loop.py _say() — the single choke
point every spoken reply passes through (the rule #5 mute wrapper) — so every
lane is covered. It is deliberately conservative: it strips JSON blobs and
code fences, drops whole sentences that are clearly meta, and never rewrites
anything else. It cannot judge TRUTH (a false "I've opened X" survives —
that's the honesty rule's job upstream). If nothing survives the filter, it
returns a short in-persona apology so Jarvis never goes silent mid-turn.
"""

import re

# A sentence containing any of these is model meta-talk, never speech meant
# for Neil. Matched per-sentence (not whole-reply) so the normal sentences
# around a leak survive. Jarvis's persona never legitimately says "tool call"
# or "function call" (the system prompt forbids mentioning tools), so those
# are safe sentence-killers.
_META_SENTENCE = re.compile(
    r"(invalid tool[- ]?call|tool[- ]?call|function call|\bjson\b|"
    r"valid (response|answer) would be|suitable response|"
    r"that was incorrect|there is no function|matches the prompt|"
    r"as an ai\b|i am (just )?an ai\b|as a language model|"
    r"i'?m (just )?an (ai|artificial intelligence)|my (training data|programming)|"
    # bare tool-call syntax spoken aloud — never legitimate speech:
    # file_open(path="...") · (key=...) · "(file_read 'notes.txt')"
    r"\b[a-z_]+_[a-z_]+\s*\(|\([a-z_]+\s*=|\(\s*[a-z]+_[a-z_]+\b)",
    re.I)

# Innermost {...} blobs; applied repeatedly so nested tool-call JSON like
# {"name": "x", "parameters": {}} dissolves outward in a couple of passes.
_JSON_BLOB = re.compile(r"\{[^{}]*\}")
_CODE_FENCE = re.compile(r"```.*?(```|$)", re.S)

_SENT_SPLIT = re.compile(r"(?<=[.!?:])\s+|\n+")

_FALLBACK = "Sorry sir, that one came out garbled. Give it to me again?"

# Bare tool names spoken aloud ("screen_describe" was literally said on
# 2026-06-12). Snake_case tokens are checked against the live registry, so
# real filenames like budget_q3.xlsx survive but tool names never do.
_SNAKE = re.compile(r"\b[a-z][a-z]*_[a-z][a-z_]*\b")


def _names_in_registry(sentence: str) -> bool:
    try:
        from tools import registry
        names = set(registry.names())
    except Exception:
        return False
    return any(tok in names for tok in _SNAKE.findall(sentence.lower()))


def looks_meta(text: str) -> bool:
    """True if the reply contains meta-talk / tool-call debris.

    Used by brain/agent.py BEFORE the reply is accepted: meta-talk on a
    no-tool turn usually means the model NARRATED a tool call instead of
    making one, so the agent retries with a nudge to actually call it.
    (clean_for_speech remains the last net at the TTS boundary.) Silent,
    no side effects."""
    if not text or not text.strip():
        return False
    return bool(_META_SENTENCE.search(text) or _JSON_BLOB.search(text)
                or _CODE_FENCE.search(text) or _names_in_registry(text))


def clean_for_speech(text: str) -> str:
    """Return text safe to speak: JSON/code stripped, meta sentences dropped.

    Empty in -> empty out (caller decides whether to speak at all).
    Everything-was-meta in -> short in-persona fallback, never silence.
    """
    if not text or not text.strip():
        return text

    cleaned = _CODE_FENCE.sub(" ", text)
    for _ in range(5):                      # peel nested JSON inside-out
        peeled = _JSON_BLOB.sub(" ", cleaned)
        if peeled == cleaned:
            break
        cleaned = peeled

    kept = [s.strip() for s in _SENT_SPLIT.split(cleaned)
            if s.strip() and not _META_SENTENCE.search(s)
            and not _names_in_registry(s)]
    out = re.sub(r"\s{2,}", " ", " ".join(kept)).strip(" :")

    if not out:
        print("[sanitize] reply was all meta-talk — speaking fallback")
        return _FALLBACK
    if out != text.strip():
        print("[sanitize] stripped meta-talk/JSON from spoken reply")
    return out
