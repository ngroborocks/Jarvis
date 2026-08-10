"""
Summarize-URL (Information batch).

Fetch a web page and summarize it, REUSING the researcher's fetch/strip helpers
(`learning/researcher._fetch_url` + `_strip_html`) plus the local one-shot Ollama
pattern — no new HTTP and no new model.

GATED (rule #6): it makes a network request, so it registers `gated=True`, is NOT
in `brain/agent._SAFE_TOOLS`, and runs only via the explicit "summarize this
link" trigger (`allow_gated=True`).

Both the fetch and the summarizer are injectable (`_fetch`, `_summarize`) so the
tests run fully offline. Every failure (no URL, bad scheme, network error, empty
page, model down) returns an explicit spoken line — never a silent empty.
"""

from tools import registry


def _fetch(url: str) -> str:
    from learning.researcher import _fetch_url
    return _fetch_url(url)


def _summarize(text: str) -> str:
    import ollama
    from brain.llm import MODEL
    prompt = ("Summarize the following web page in 3-4 spoken sentences for a "
              "voice assistant. No markdown, no lists.\n\n" + text[:8000])
    resp = ollama.chat(model=MODEL,
                       messages=[{"role": "user", "content": prompt}])
    return resp["message"]["content"].strip()


def summarize_url(url: str) -> str:
    """Fetch `url` and return a short spoken summary (gated network)."""
    url = (url or "").strip().strip('"')
    if not url:
        return "Which link should I summarize, sir?"
    if not url.lower().startswith(("http://", "https://")):
        url = "https://" + url
    try:
        page = _fetch(url)
    except Exception as e:                       # DNS / timeout / HTTP error
        raise registry.ToolError(f"I couldn't fetch that page, sir: {e}") from e
    if not page or len(page.strip()) < 40:
        return "There was nothing readable on that page, sir."
    try:
        summary = _summarize(page)
    except Exception as e:                       # ollama down / model missing
        raise registry.ToolError(
            f"I fetched it, sir, but couldn't reach the model to summarize: {e}"
        ) from e
    summary = (summary or "").strip()
    if not summary:
        return "I read the page, sir, but the summary came back empty."
    return f"Here's the gist, sir: {summary}"


# GATED — rule #6. Explicit "summarize this link" trigger only.
registry.register("summarize_url", summarize_url, gated=True,
                  description="GATED: fetch a web page and summarize it (reuses "
                              "the research fetcher + local model; explicit "
                              "trigger only).")
