"""
Translation (Content-creative batch).

Local-only: REUSES the same one-shot Ollama pattern as `learning/researcher._llm`
(model = `brain.llm.MODEL`), so it adds no new model and never touches the
network or the Claude budget. It does NOT touch conversation memory.

Kept OUT of `brain/agent._SAFE_TOOLS` on purpose: the local model shouldn't call
a local-model tool recursively. It runs via the explicit "translate …" trigger.

The one-shot call is injectable (`_oneshot`) so tests run fully offline.
"""

import re

from tools import registry

_LANG_RE = re.compile(r"\s+(?:in)?to\s+([A-Za-z][A-Za-z \-]+)\s*$", re.IGNORECASE)


def _oneshot(prompt: str) -> str:
    """One-shot local-LLM call (no conversation memory). Reused pattern."""
    import ollama
    from brain.llm import MODEL
    resp = ollama.chat(model=MODEL,
                       messages=[{"role": "user", "content": prompt}])
    return resp["message"]["content"].strip()


def _parse(spec: str) -> tuple[str, str]:
    """Split 'some text to French' -> ('some text', 'French')."""
    m = _LANG_RE.search(spec)
    if not m:
        return spec.strip(), ""
    lang = m.group(1).strip()
    text = spec[:m.start()].strip()
    # Drop a leading "translate" verb if present.
    text = re.sub(r"^translate\s+", "", text, flags=re.IGNORECASE).strip()
    return text, lang


def translate(spec: str) -> str:
    """Translate text. Spec: 'TEXT to LANGUAGE' (e.g. 'good morning to Italian')."""
    if not (spec or "").strip():
        return "What would you like me to translate, sir, and into which language?"
    text, lang = _parse(spec)
    if not lang:
        return ("Into which language, sir? Say it like 'translate good morning "
                "to Italian'.")
    if not text:
        return "And what should I translate, sir?"
    prompt = (f"Translate the following text into {lang}. Reply with ONLY the "
              f"translation, no quotes and no preamble.\n\n{text}")
    try:
        out = _oneshot(prompt)
    except Exception as e:                       # ollama down / model missing
        raise registry.ToolError(
            f"I couldn't reach the local model to translate, sir: {e}") from e
    out = (out or "").strip()
    if not out:
        return f"The model gave me nothing back for that translation, sir."
    return f"In {lang}, sir: {out}"


# LOCAL (Ollama) — explicit trigger only; not in _SAFE_TOOLS (no self-recursion).
registry.register("translate", translate,
                  description="Translate text into a target language via the "
                              "local model (offline; explicit trigger).")
