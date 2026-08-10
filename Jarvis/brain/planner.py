"""
Goal planner (Neil's design: listen -> think -> make a command list -> do it).

plan(goal) asks the local model to translate one spoken goal into an ordered
JSON list of steps from a FIXED action vocabulary; execute(steps) runs them
through the registry. "Open YouTube lofi beats" becomes:
    [{"action": "site_search", "site": "youtube", "query": "lofi beats"},
     {"action": "click_first"}]

Action vocabulary (anything else from the model is skipped, spoken honestly):
  open <site/url>        site_search <site> <query>     click_first
  app <name>             type <text>                    press <key>
  wait <seconds>         say <text>

Safety: the executor only maps to already-registered, already-gated tools —
the planner grants no new capabilities, it just SEQUENCES existing ones. A
known two-step shape (play X on youtube) skips the LLM entirely for speed.
STOP aborts between steps. Falls back from LLM JSON to a heuristic plan.
"""

import json
import re
import time

from state import STOP
from tools import registry

_PLAN_SYS = (
    "Translate the user's goal into a JSON array of steps. Allowed actions:\n"
    '  {"action":"open","target":"<site name or url>"}\n'
    '  {"action":"site_search","site":"youtube|google|amazon|reddit","query":"..."}\n'
    '  {"action":"click_first"}\n'
    '  {"action":"app","name":"<application>"}\n'
    '  {"action":"type","text":"..."}\n'
    '  {"action":"press","key":"Enter|Tab|..."}\n'
    '  {"action":"wait","seconds":1}\n'
    '  {"action":"say","text":"..."}\n'
    "Return ONLY the JSON array, max 6 steps, no commentary.")

_PLAY_RE = re.compile(
    r"^(?:play|put on|open youtube and play) (?P<q>.+?)"
    r"(?: on youtube| on the youtube)?$", re.I)


def plan(goal: str) -> list[dict]:
    """Goal -> ordered step list. Heuristics first, local LLM for the rest."""
    g = goal.strip().rstrip(".!?")
    m = _PLAY_RE.match(g.lower())
    if m:                                   # the canonical two-step, no LLM
        return [{"action": "site_search", "site": "youtube",
                 "query": m.group("q")},
                {"action": "click_first"}]
    try:
        import ollama
        from brain.llm import MODEL
        resp = ollama.chat(model=MODEL, messages=[
            {"role": "system", "content": _PLAN_SYS},
            {"role": "user", "content": g}])
        text = resp["message"]["content"]
        start, end = text.find("["), text.rfind("]")
        steps = json.loads(text[start:end + 1])
        if isinstance(steps, list) and steps:
            return steps[:6]
    except Exception as e:
        print(f"[planner] LLM plan failed ({e}) — heuristic fallback")
    # Heuristic fallback: treat the whole goal as one open.
    return [{"action": "open", "target": g}]


def execute(steps: list[dict]) -> str:
    """Run steps in order via the registry; return a spoken outcome."""
    done_bits: list[str] = []
    for step in steps:
        if STOP.is_set():
            done_bits.append("stopped early")
            break
        action = str(step.get("action", "")).strip().lower()
        try:
            if action == "open":
                done_bits.append(registry.run("app_open",
                                              str(step.get("target", ""))))
            elif action == "site_search":
                site = str(step.get("site", "google"))
                query = str(step.get("query", ""))
                try:
                    done_bits.append(registry.run("web_search_site",
                                                  site, query))
                except registry.ToolError as e:
                    # Playwright down? SOMETHING must still visibly happen:
                    # open the search in the default browser instead (the
                    # follow-up click_first can't work there — say so).
                    print(f"[planner] web driver failed ({e}) — falling back "
                          f"to a plain browser tab")
                    done_bits.append(registry.run("browser_tab",
                                                  f"{site} {query}"))
                    done_bits.append("(no scripted control in fallback — "
                                     "couldn't auto-click the result)")
                    break
            elif action == "click_first":
                done_bits.append(registry.run("web_click_first"))
            elif action == "app":
                done_bits.append(registry.run("app_open",
                                              str(step.get("name", ""))))
            elif action == "type":
                done_bits.append(registry.run("web_type",
                                              str(step.get("text", ""))))
            elif action == "press":
                done_bits.append(registry.run("web_press",
                                              str(step.get("key", "Enter"))))
            elif action == "wait":
                time.sleep(min(5.0, float(step.get("seconds", 1))))
            elif action == "say":
                done_bits.append(str(step.get("text", "")))
            else:
                done_bits.append(f"(skipped unknown step {action!r})")
        except registry.ToolError as e:
            done_bits.append(f"(step failed: {e})")
            break
        except Exception as e:
            done_bits.append(f"(step failed: {type(e).__name__})")
            break
    last = done_bits[-1] if done_bits else "nothing to do"
    n_ok = sum(1 for b in done_bits if not b.startswith("("))
    return (f"Done, sir — {n_ok} step{'s' if n_ok != 1 else ''}: {last}."
            if n_ok else f"That didn't work, sir. {last}")


def plan_and_execute(goal: str) -> str:
    steps = plan(goal)
    names = ", ".join(str(s.get("action")) for s in steps)
    print(f"[planner] {goal!r} -> [{names}]")
    try:
        from ui import state_bus
        state_bus.event(f"plan: {names[:34]}")
    except Exception:
        pass
    return execute(steps)
