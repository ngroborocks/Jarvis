"""
Planner prototype — Layer-1 (reasoning-based) multi-step desktop tasks. OPT-IN.

Given a natural-language task, ask the EXISTING smart-lane model for a short,
ordered list of high-level SUBGOALS (milestones, not pixel steps), then attempt
each subgoal ONE AT A TIME using ONLY existing screen tools — screen_describe to
perceive, screen_click/type/press/scroll to act — re-reading the screen after
each action to check whether it actually progressed.

Honesty is the backstop:
  - Perception is whatever screen_describe ACTUALLY returns.
  - Every action runs through the existing honesty gate (dispatch.honesty), so a
    tool's REAL outcome (success / failure / unconfirmed) is what gets logged and
    spoken — never an assumed success.
  - A subgoal counts as reached ONLY when the model, reading the real post-action
    screen, confirms it. If it can't be reached within the action cap, the planner
    STOPS and reports honestly ("I'm stuck at <subgoal>, the screen shows <X>,
    sir") instead of fabricating completion.
  - Even when all subgoals report reached, the planner does NOT claim end-to-end
    success — that can't be verified without the (future) grounded executor — it
    says so plainly.

Strict boundaries (do not cross):
  - OFF by default (JARVIS_PLANNER). With the flag off, enabled() is False and
    run_task() refuses immediately, calling no model and no tool — today's Jarvis
    is untouched. This module is not imported by any always-on path.
  - Layer 1 ONLY: reasoning over EXISTING tools. No grounded executor, no model
    training/QLoRA, no data scraping — explicitly out of scope.
  - Hard caps (MAX_ACTIONS_PER_SUBGOAL, MAX_SUBGOALS) bound a confused run.
  - Actions go through the honesty gate, which runs UNGATED tools only — the
    planner can never reach a gated/network/account action.

Each executed step is logged to the existing trace store
(dispatch.trace.append_planner_step -> vault/traces/planner.jsonl) so the data
doubles as the seed for a future grounded-executor layer. It does NOT build that
executor.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from typing import Callable

from dispatch import honesty, trace

# Reasoning-based caps so a confused run can't rampage (CLAUDE.md: rate-limit/guard).
MAX_ACTIONS_PER_SUBGOAL = 5
MAX_SUBGOALS = 8

# Screen summaries kept short for logs / spoken reports.
_SCREEN_SUMMARY_CHARS = 280

# The only tools the planner may choose — all existing, all UNGATED action tools.
_ACTION_TOOLS = ("screen_click", "screen_type", "screen_press", "screen_scroll")

# Type of the model interface: prompt -> raw text (or None on failure). Injectable
# so tests mock it; the default talks to the existing smart lane (Claude CLI).
ModelFn = Callable[[str], "str | None"]


def enabled() -> bool:
    """True only when JARVIS_PLANNER is explicitly on. Default OFF."""
    return os.getenv("JARVIS_PLANNER", "0").strip().lower() in (
        "1", "on", "true", "yes")


# --- data shapes -------------------------------------------------------------

@dataclass
class StepResult:
    """One attempted step — exactly the record shape logged to the trace store."""
    subgoal: str
    screen_state_summary: str
    action: str
    real_result: str
    progressed: bool


@dataclass
class PlanResult:
    task: str
    subgoals: list[str]
    steps: list[StepResult] = field(default_factory=list)
    status: str = "disabled"      # disabled | no_plan | stuck | completed_unverified
    spoken: str = ""              # the honest line to speak
    stuck_at: "str | None" = None


@dataclass
class _Action:
    tool: "str | None"            # None means the model judged the subgoal done
    arg: str
    done: bool
    reason: str


# --- smart-lane model call (default) -----------------------------------------

def _default_model_fn(prompt: str) -> "str | None":
    """Send a prompt to the EXISTING smart-lane model (the signed-in Claude CLI)
    and return its raw text. Reuses agents.config (CLAUDE_BIN / CLAUDE_WORKDIR)
    and the JARVIS_SMART_CLAUDE_MODEL id — the same smart lane the rest of Jarvis
    uses — but with a planning prompt (no spoken-sentence constraint). Returns
    None on any failure, so the planner degrades to an honest stop rather than
    inventing a plan."""
    try:
        from agents import config as acfg
        from security.paths import assert_safe_workdir, check_command_safety
    except Exception as e:                                    # infra missing
        print(f"[planner] smart-lane unavailable: {type(e).__name__}: {e}")
        return None
    model = os.getenv("JARVIS_SMART_CLAUDE_MODEL", "claude-sonnet-4-6")
    cmd = [acfg.CLAUDE_BIN, "-p", prompt, "--output-format", "json",
           "--model", model, "--max-turns", "1"]
    try:
        assert_safe_workdir(acfg.CLAUDE_WORKDIR)               # never the Jarvis dir
        check_command_safety(cmd)
        os.makedirs(acfg.CLAUDE_WORKDIR, exist_ok=True)
        proc = subprocess.run(cmd, cwd=acfg.CLAUDE_WORKDIR,
                              capture_output=True, text=True, timeout=120)
        data = json.loads(proc.stdout)
        if data.get("is_error"):
            return None
        return (data.get("result") or "").strip() or None
    except Exception as e:
        print(f"[planner] smart-lane call failed: {type(e).__name__}: {e}")
        return None


# --- default perceive / act (existing tools, honesty-gated) ------------------

def _default_perceive() -> str:
    """Read the screen via the existing vision tool. Returns its text verbatim;
    on failure returns an honest '(could not read screen ...)' string — never
    raises, so the loop can decide to stop honestly."""
    try:
        from tools.screen import _screen_describe
        return str(_screen_describe())
    except Exception as e:
        return f"(could not read screen: {type(e).__name__}: {e})"


def _default_act(tool: str, arg: str) -> honesty.Outcome:
    """Run ONE action tool through the existing honesty gate. The returned Outcome
    reflects what the tool REALLY did (success/failure/unconfirmed)."""
    if arg == "":
        return honesty.run_tool_honestly(tool)
    return honesty.run_tool_honestly(tool, arg)


# --- planning ----------------------------------------------------------------

def _plan_prompt(task: str) -> str:
    return (
        "You are a desktop task planner. Break the user's task into a SHORT, "
        "ordered list of high-level SUBGOALS — milestones, NOT pixel-level mouse "
        f"steps. Use at most {MAX_SUBGOALS} subgoals. Each subgoal is a short "
        "imperative phrase, e.g.: \"open the browser\", \"reach flight search\", "
        "\"enter the criteria\", \"compare options\", \"report the top result\".\n"
        "Reply with ONLY a JSON array of strings and nothing else.\n\n"
        f"TASK: {task}"
    )


def _parse_subgoals(raw: "str | None") -> list[str]:
    """Pull an ordered list of subgoal strings out of the model's reply. Tolerant
    of surrounding prose / code fences; falls back to numbered/bulleted lines."""
    if not raw:
        return []
    text = raw.strip()
    start, end = text.find("["), text.rfind("]")
    if start != -1 and end > start:
        try:
            data = json.loads(text[start:end + 1])
        except (ValueError, TypeError):
            data = None
        if isinstance(data, list):
            out: list[str] = []
            for item in data:
                if isinstance(item, str):
                    s = item.strip()
                elif isinstance(item, dict):
                    s = str(item.get("subgoal") or item.get("text") or "").strip()
                else:
                    s = str(item).strip()
                if s:
                    out.append(s)
            if out:
                return out
    # fallback: strip "1. " / "- " / "* " prefixes off each non-empty line
    lines = [re.sub(r"^\s*(?:\d+[.)]|[-*])\s*", "", ln).strip()
             for ln in text.splitlines()]
    return [ln for ln in lines if ln]


def plan(task: str, *, model_fn: "ModelFn | None" = None) -> list[str]:
    """Ask the smart-lane model for an ordered list of <= MAX_SUBGOALS high-level
    subgoals for `task`. Returns [] if the model is unavailable or unparseable."""
    fn = model_fn or _default_model_fn
    return _parse_subgoals(fn(_plan_prompt(task)))[:MAX_SUBGOALS]


# --- per-subgoal attempt loop ------------------------------------------------

def _action_prompt(task: str, subgoal: str, screen: str, history: list[str]) -> str:
    tools_desc = (
        "  screen_click(target): click a UI element described in words\n"
        "  screen_type(text): type text into the focused field\n"
        "  screen_press(key): press ONE key — enter, tab, esc, space, arrows, "
        "page up/down, home, end, backspace, delete\n"
        "  screen_scroll(direction): scroll 'up' or 'down'"
    )
    return (
        "You are executing ONE subgoal of a desktop task by choosing the single "
        "next action to take right now, given what the screen shows.\n"
        f"OVERALL TASK: {task}\n"
        f"CURRENT SUBGOAL: {subgoal}\n"
        f"WHAT THE SCREEN SHOWS NOW: {screen}\n"
        f"ACTIONS ALREADY TRIED FOR THIS SUBGOAL: {history or 'none'}\n\n"
        "Available tools:\n" + tools_desc + "\n\n"
        "If the screen already shows this subgoal is achieved, reply EXACTLY:\n"
        '  {"done": true, "reason": "<why you can tell from the screen>"}\n'
        "Otherwise reply with the single next action as JSON:\n"
        '  {"tool": "screen_click", "arg": "the Foo button", "done": false, '
        '"reason": "<why>"}\n'
        "Reply with ONLY the JSON object."
    )


def _parse_action(raw: "str | None") -> "_Action | None":
    """Parse the model's next-action reply. Returns None when there is no usable
    action (so the caller stops honestly rather than guessing)."""
    if not raw:
        return None
    text = raw.strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        return None
    try:
        data = json.loads(text[start:end + 1])
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    reason = str(data.get("reason") or "").strip()
    if bool(data.get("done")):
        return _Action(None, "", True, reason)
    tool = data.get("tool")
    if tool not in _ACTION_TOOLS:
        return None
    arg = data.get("arg")
    return _Action(str(tool), "" if arg is None else str(arg), False, reason)


def _summarize(text: str) -> str:
    return " ".join((text or "").split())[:_SCREEN_SUMMARY_CHARS]


def _norm(text: str) -> str:
    return " ".join((text or "").split()).lower()


def _log_step(step: StepResult) -> None:
    """Mirror a step into the existing trace store (best-effort, never raises)."""
    trace.append_planner_step(
        subgoal=step.subgoal, screen_state_summary=step.screen_state_summary,
        action=step.action, real_result=step.real_result,
        progressed=step.progressed)


def _attempt_subgoal(task, subgoal, model_fn, perceive, act):
    """Try one subgoal, up to MAX_ACTIONS_PER_SUBGOAL actions. Returns
    (reached: bool, steps: list[StepResult], last_screen: str)."""
    steps: list[StepResult] = []
    history: list[str] = []
    screen = perceive()
    for _ in range(MAX_ACTIONS_PER_SUBGOAL):
        decision = _parse_action(model_fn(_action_prompt(task, subgoal, screen, history)))

        if decision is None:                          # no usable action -> stop
            step = StepResult(subgoal, _summarize(screen), "(no actionable decision)",
                              "model did not return a usable next action", False)
            steps.append(step); _log_step(step)
            return False, steps, screen

        if decision.done:                             # model confirms from the screen
            step = StepResult(subgoal, _summarize(screen), "(assess) subgoal reached",
                              "satisfied per screen: " + (decision.reason or "(no reason)"),
                              True)
            steps.append(step); _log_step(step)
            return True, steps, screen

        # ACT through the honesty gate, then VERIFY by re-reading the screen.
        label = f"{decision.tool}({decision.arg!r})"
        outcome = act(decision.tool, decision.arg)
        after = perceive()
        progressed = (outcome.verdict != honesty.FAILURE) and (_norm(after) != _norm(screen))

        step = StepResult(subgoal, _summarize(after), label, outcome.message, progressed)
        steps.append(step); _log_step(step)
        history.append(label)
        screen = after

        if outcome.verdict == honesty.FAILURE:        # the tool itself failed
            return False, steps, after

    return False, steps, screen                       # ran out of actions


# --- top-level entry ---------------------------------------------------------

def run_task(task: str, *, model_fn: "ModelFn | None" = None,
             perceive: "Callable[[], str] | None" = None,
             act: "Callable[[str, str], honesty.Outcome] | None" = None,
             speak: "Callable[[str], None] | None" = None) -> PlanResult:
    """Plan `task` into subgoals and attempt each in order, honestly.

    Returns a PlanResult. Statuses:
      disabled             - JARVIS_PLANNER is off; nothing ran.
      no_plan              - the model produced no usable plan.
      stuck                - a subgoal could not be reached; reported honestly.
      completed_unverified - all subgoals reported reached, but true end-to-end
                             success is NOT claimed (needs the grounded executor).

    perceive/act/model_fn/speak are injectable so this is testable offline; the
    defaults use the existing screen tools, honesty gate, and smart lane.
    """
    if not enabled():                                 # flag OFF -> today's Jarvis
        return PlanResult(task, [], status="disabled",
                          spoken="The planner is off, sir.")

    fn = model_fn or _default_model_fn
    _perceive = perceive or _default_perceive
    _act = act or _default_act

    subgoals = plan(task, model_fn=fn)
    if not subgoals:
        return PlanResult(task, [], status="no_plan",
                          spoken="I couldn't form a plan for that, sir.")

    steps: list[StepResult] = []
    for sg in subgoals:
        reached, sg_steps, last_screen = _attempt_subgoal(task, sg, fn, _perceive, _act)
        steps.extend(sg_steps)
        if not reached:
            spoken = f"I'm stuck at {sg}, the screen shows {_summarize(last_screen)}, sir."
            if speak:
                speak(spoken)
            return PlanResult(task, subgoals, steps, "stuck", spoken, stuck_at=sg)

    last = steps[-1].screen_state_summary if steps else "no change"
    spoken = (f"I worked through the {len(subgoals)} planned subgoals; the screen now "
              f"shows {last}. I can't independently confirm the whole task succeeded, sir.")
    if speak:
        speak(spoken)
    return PlanResult(task, subgoals, steps, "completed_unverified", spoken)
