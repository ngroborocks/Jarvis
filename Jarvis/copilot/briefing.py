"""
Briefing engine + scheduler (Phase 7).

briefing() builds a spoken status report from every CONNECTED source (missing
ones are skipped silently — Phase 7 hard rule), ends with a short prioritized
recommendation list (alerts first), and optionally lets the local LLM tighten
the wording (falls back to the plain assembly if Ollama is down).

The scheduler is a daemon thread that delivers a proactive morning briefing at
JARVIS_BRIEFING_TIME (.env, "HH:MM" 24h; empty = disabled). It speaks through
the same _say path as everything else, so rule #5 (mic muted while speaking)
holds. STOP semantics: the briefing is one speak() call — F8 cuts it.
"""

import os
import threading
import time

from copilot import sources


def _llm_polish(raw: str) -> str:
    try:
        import ollama
        from brain.llm import MODEL
        resp = ollama.chat(model=MODEL, messages=[{
            "role": "user",
            "content": ("Rewrite this status report as Jarvis would deliver it "
                        "aloud to 'sir' - concise, dry, max 6 sentences, no "
                        "markdown, keep every number:\n\n" + raw)}])
        out = resp["message"]["content"].strip()
        return out if 30 < len(out) < 1200 else raw
    except Exception:
        return raw


def briefing(polish: bool = True) -> str:
    """Assemble the cross-source spoken briefing."""
    data = sources.collect_all()
    lines, alerts = [], []
    for name, d in data.items():
        if not d.get("connected"):
            continue                              # missing key -> skipped, never breaks
        if d.get("summary"):
            lines.append(d["summary"])
        alerts.extend(d.get("alerts") or [])
    if not lines:
        return "Nothing to report, sir — all sources are quiet or disconnected."
    raw = " ".join(lines)
    if alerts:
        raw += " Recommendations: " + " ".join(
            f"{i + 1}. {a}" for i, a in enumerate(alerts[:3]))
    else:
        raw += " No action needed from you at the moment."
    return _llm_polish("Good day, sir. " + raw) if polish else raw


# --------------------------------------------------------------------------- #
# Proactive scheduler                                                          #
# --------------------------------------------------------------------------- #

def _parse_hhmm(s: str) -> tuple[int, int] | None:
    try:
        hh, mm = s.strip().split(":")
        hh, mm = int(hh), int(mm)
        if 0 <= hh < 24 and 0 <= mm < 60:
            return hh, mm
    except (ValueError, AttributeError):
        pass
    return None


def start_scheduler(say) -> bool:
    """Start the daily-briefing thread. `say(text)` is the loop's _say-wrapped
    speaker. Returns True if a schedule is active."""
    when = _parse_hhmm(os.getenv("JARVIS_BRIEFING_TIME", ""))
    if when is None:
        return False
    hh, mm = when

    def _runner():
        last_day = None
        while True:
            now = time.localtime()
            today = (now.tm_year, now.tm_yday)
            if (now.tm_hour, now.tm_min) >= (hh, mm) and today != last_day:
                last_day = today
                try:
                    say(briefing())
                except Exception as e:
                    print(f"[copilot] scheduled briefing failed: {e}")
            time.sleep(20)

    threading.Thread(target=_runner, daemon=True, name="briefing-sched").start()
    print(f"[copilot] daily briefing scheduled for {hh:02d}:{mm:02d}")
    return True
