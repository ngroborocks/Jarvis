"""
Routine engine (Phase 3A).

Two jobs, both deterministic and LLM-free so behaviour is predictable:

  1. TEACHING — a small, exact grammar to define/extend/remove routines by voice:
       "when <trigger>, say <message>"      -> new routine (auto-named from trigger)
       "create routine <name> when <trigger>, say <message>"
       "add to <name>, say <message>"       -> append an action to <name>
       "forget routine <name>" / "delete routine <name>"
       "list routines" / "what routines do you have"
     Teaching is intentionally structured (not free-form NL) so a misheard phrase
     can't silently create junk. Richer NL teaching is a later enhancement.

  2. MATCHING — if an utterance contains a routine's trigger phrase, run that
     routine's actions in order via the tool registry and return a spoken summary.

The voice loop calls `handle(text, speak)` BEFORE the LLM. It returns a string to
speak if the utterance was a routine (taught or fired), or None to let the turn
fall through to the LLM.
"""

import re

from routines import store
from tools import registry

# --- teaching grammar (anchored, case-insensitive) ---------------------------
# Trigger is GREEDY so it binds to the LAST " say " — otherwise a trigger that
# itself contains "say" (e.g. "when I say good morning, say ...") matches the
# wrong one. _norm_trigger() then cleans the captured phrase.
_RE_CREATE_NAMED = re.compile(
    r"^create routine (?P<name>.+?) when (?P<trigger>.+)\s+say (?P<msg>.+)$", re.I)
_RE_WHEN_SAY = re.compile(
    r"^when (?P<trigger>.+)\s+say (?P<msg>.+)$", re.I)
_RE_ADD = re.compile(
    r"^add to (?P<name>.+?),?\s+say (?P<msg>.+)$", re.I)
_RE_DELETE = re.compile(
    r"^(?:forget|delete|remove) routine (?P<name>.+)$", re.I)
_RE_LIST = re.compile(
    r"^(?:list routines|what routines do you have)\b", re.I)
# Skill teaching with real ACTIONS (Phase 4D): the action phrase is parsed by
# the same desktop-intent grammar the live voice path uses, so anything Jarvis
# can do directly ("open chrome", "minimize spotify") can be taught into a
# routine. Tried only after the say-based rules fail.
_RE_WHEN_DO = re.compile(r"^when (?P<trigger>.+?),?\s+(?P<act>(?:open|launch|"
                         r"minimize|maximize|restore|unminimize|close|focus|"
                         r"switch to|pull up) .+)$", re.I)
_RE_ADD_DO = re.compile(r"^add to (?P<name>.+?),?\s+(?:do|also) (?P<act>.+)$",
                        re.I)


def _action_from_phrase(act: str) -> dict | None:
    """Translate an action phrase into a stored tool action via the live
    desktop-intent parser (lazy imports — both modules are already loaded at
    runtime, so no import cycle)."""
    from voice.loop import _desktop_intent
    intent = _desktop_intent(act)
    if intent is None:
        return None
    tool, arg = intent
    from brain.agent import _ARG_NAME
    arg_name = _ARG_NAME.get(tool)
    return {"tool": tool, "args": ({arg_name: arg} if arg_name and arg else {})}


def _norm_trigger(trigger: str) -> str:
    """
    Clean a captured trigger phrase: drop a trailing comma and a leading subject
    pronoun ("when I launch valorant" -> "launch valorant"), so it matches a
    spoken utterance (which won't include the "I") and is robust to STT having no
    punctuation.
    """
    t = trigger.strip().rstrip(",").strip().lower()
    for lead in ("i ", "you "):
        if t.startswith(lead):
            t = t[len(lead):].strip()
            break
    return t


def _slug(trigger: str) -> str:
    """Derive a routine name from a trigger phrase when none is given."""
    return re.sub(r"\s+", "-", trigger.strip().lower())[:40] or "routine"


def _teach(text: str) -> str | None:
    """Try to interpret `text` as a teaching command. Return a reply or None."""
    # Don't strip a global trailing period here — it belongs to the spoken message
    # in the say-based rules. Structural rules (delete) trim it locally.
    t = text.strip()

    if _RE_LIST.match(t):
        routines = store.load()
        if not routines:
            return "I don't have any routines yet, sir."
        return "I have these routines, sir: " + ", ".join(sorted(routines)) + "."

    m = _RE_DELETE.match(t)
    if m:
        name = m.group("name").strip().rstrip(".").strip()
        ok = store.remove(name)
        return (f"Removed the {name} routine, sir." if ok
                else f"I don't have a routine called {name}, sir.")

    m = _RE_CREATE_NAMED.match(t)
    if m:
        name = m.group("name").strip()
        trigger = _norm_trigger(m.group("trigger"))
        msg = m.group("msg").strip()
        store.upsert(name, trigger, [{"tool": "say", "args": {"text": msg}}])
        return f"Done, sir. The {name} routine will fire when you say {trigger}."

    m = _RE_ADD.match(t)
    if m:
        name, msg = m.group("name").strip(), m.group("msg").strip()
        ok = store.add_action(name, {"tool": "say", "args": {"text": msg}})
        return (f"Added that to the {name} routine, sir." if ok
                else f"I don't have a routine called {name}, sir.")

    m = _RE_WHEN_SAY.match(t)
    if m:
        trigger = _norm_trigger(m.group("trigger"))
        msg = m.group("msg").strip()
        name = _slug(trigger)
        store.upsert(name, trigger, [{"tool": "say", "args": {"text": msg}}])
        return f"Done, sir. I'll respond when you say {trigger}."

    # Action-teaching forms (after say-forms so "say" keeps its meaning).
    m = _RE_ADD_DO.match(t)
    if m:
        action = _action_from_phrase(m.group("act").strip().rstrip("."))
        if action is None:
            return ("I didn't understand that action, sir. Try something "
                    "like: add to game time, do open chrome.")
        name = m.group("name").strip()
        ok = store.add_action(name, action)
        return (f"Added that to the {name} routine, sir." if ok
                else f"I don't have a routine called {name}, sir.")

    m = _RE_WHEN_DO.match(t)
    if m:
        action = _action_from_phrase(m.group("act").strip().rstrip("."))
        if action is not None:
            trigger = _norm_trigger(m.group("trigger"))
            name = _slug(trigger)
            store.upsert(name, trigger, [action])
            return (f"Learned, sir. When you say {trigger}, I'll "
                    f"{m.group('act').strip().rstrip('.')}.")

    return None


def _match(text: str) -> tuple[str, dict] | None:
    """Return (name, routine) for the routine with the MOST SPECIFIC (longest)
    trigger that is a substring of `text`. Longest-first so a short trigger
    (e.g. "stream") can't shadow a more specific one ("stream valorant")."""
    t = text.lower()
    candidates = []
    for name, routine in store.load().items():
        trig = (routine.get("trigger") or "").strip()
        if trig and trig in t:
            candidates.append((len(trig), name, routine))
    if not candidates:
        return None
    _, name, routine = max(candidates, key=lambda c: c[0])
    return name, routine


def _run_actions(routine: dict) -> str | None:
    """
    Execute a routine's actions in order and return an HONEST spoken reply.

    Returns None when the routine has NO runnable actions, so the caller falls
    through to normal dispatch instead of dying silently. Otherwise it ALWAYS
    returns a non-empty string — never "" — so a routine turn can never produce a
    silent reply:
      - "say" actions contribute their text;
      - other tools (browser/obs/launch) contribute their own spoken return
        value (e.g. app_open's "Opening X" / launch's honest result) — previously
        these returns were discarded, which is why a launch_valorant-only routine
        spoke nothing;
      - a tool that errors is reported HONESTLY (tool-honesty rules), not
        swallowed to a console print;
      - actions that ran but produced no text get a plain "Done, sir."
    The loop still speaks the returned text via its mic-muting _say (rule #5).
    """
    actions = [a for a in routine.get("actions", []) if a.get("tool")]
    if not actions:
        return None                              # nothing runnable -> fall through

    spoken: list[str] = []
    ran = 0
    failures: list[str] = []
    for action in actions:
        tool = action["tool"]
        args = dict(action.get("args", {}))
        try:
            if tool == "say":
                spoken.append(str(registry.run("say", args.get("text", ""))))
            else:
                # Pass args POSITIONALLY (as the voice loop does everywhere):
                # registry.run's first param is `name`, so run(tool, **{"name":..})
                # — e.g. obs_scene — would collide ("multiple values for 'name'").
                result = registry.run(tool, *args.values())
                if result:
                    spoken.append(str(result))   # honour the tool's spoken result
            ran += 1
        except registry.ToolError as e:
            failures.append(str(e))
        except Exception as e:                   # a tool bug must not kill the turn
            failures.append(f"{type(e).__name__}: {e}")

    msg = " ".join(s for s in spoken if s).strip()
    if failures:                                 # report failure honestly, never silent
        prefix = (msg + " ") if msg else ""
        return (prefix + "I couldn't finish that, sir: "
                + "; ".join(failures)).strip()
    if msg:
        return msg
    if ran:
        return "Done, sir."                      # ran with no spoken output -> confirm
    return None


def handle(text: str) -> str | None:
    """
    Routine entry point for the voice loop. Called BEFORE the LLM.

    Contract:
      - returns None        -> not a routine; let the turn fall through to the LLM
      - returns a string    -> handled (teaching ack, or a fired routine's reply);
                               the loop speaks it (empty string = handled silently)
    """
    taught = _teach(text)
    if taught is not None:
        return taught

    matched = _match(text)
    if matched is not None:
        _name, routine = matched
        reply = _run_actions(routine)
        if reply:                           # non-empty honest reply -> handled
            return reply
        # Matched a routine with no runnable actions: do NOT swallow the command.
        # Fall through so plain commands like "launch Valorant" still reach the
        # normal dispatch / dedicated tool instead of dying silently.
        return None

    return None
