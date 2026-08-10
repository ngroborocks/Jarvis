"""
Council reasoning roles. Each has ONE job and takes an injectable model_fn so
tests run offline with mocks. None of these execute anything on screen — they
only reason over text.

  Decomposer  : task -> ordered subgoal list (cap MAX_SUBGOALS).
  Plan Analyst: critiques the subgoal list (gaps, ordering, missing) -> notes +
                a (possibly) revised list.
  Goal Keeper : holds the final goal; given a step, says whether it still serves
                the goal (+ reason).
  Strategist  : proposes a plan modification given progress so far.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import config, parsing
from .model import ModelFn, default_model_fn

MAX_SUBGOALS = config.MAX_SUBGOALS


# --- Decomposer --------------------------------------------------------------

@dataclass
class Decomposition:
    task: str
    subgoals: list[str] = field(default_factory=list)


def _decompose_prompt(task: str) -> str:
    return (
        "You are a desktop task DECOMPOSER. Break the task into a SHORT, ordered "
        "list of high-level SUBGOALS — milestones, NOT pixel-level mouse steps. "
        f"Use at most {MAX_SUBGOALS} subgoals, each a short imperative phrase.\n"
        "Reply with ONLY a JSON array of strings.\n\n"
        f"TASK: {task}"
    )


def decompose(task: str, *, model_fn: "ModelFn | None" = None) -> Decomposition:
    """task -> ordered subgoal list (capped). Empty list if the model fails."""
    fn = model_fn or default_model_fn
    subgoals = parsing.parse_json_array(fn(_decompose_prompt(task)))[:MAX_SUBGOALS]
    return Decomposition(task, subgoals)


# --- Plan Analyst ------------------------------------------------------------

@dataclass
class Critique:
    notes: str
    revised_subgoals: list[str] = field(default_factory=list)


def _analyst_prompt(task: str, subgoals: list[str]) -> str:
    return (
        "You are a PLAN ANALYST. Critique this subgoal list for the task: point "
        "out gaps, bad ordering, and missing steps. Then give a revised list.\n"
        f"TASK: {task}\n"
        f"SUBGOALS: {subgoals}\n\n"
        "Reply with ONLY a JSON object: "
        '{"notes": "<your critique>", "revised": ["subgoal", ...]}'
    )


def analyze(task: str, subgoals: list[str], *,
            model_fn: "ModelFn | None" = None) -> Critique:
    """Critique the plan and return notes + a revised list. Falls back to the
    original subgoals if the model gives no usable revision."""
    fn = model_fn or default_model_fn
    data = parsing.parse_json_obj(fn(_analyst_prompt(task, subgoals)))
    notes = str(data.get("notes", "")).strip()
    revised = parsing.coerce_str_list(data.get("revised"), cap=MAX_SUBGOALS)
    return Critique(notes, revised or list(subgoals))


# --- Goal Keeper -------------------------------------------------------------

@dataclass
class GoalVerdict:
    serves: bool
    reason: str


class GoalKeeper:
    """Holds the final goal; judges whether a given step still serves it."""

    def __init__(self, goal: str, *, model_fn: "ModelFn | None" = None):
        self.goal = goal
        self._fn = model_fn or default_model_fn

    def _prompt(self, step: str) -> str:
        return (
            "You are the GOAL KEEPER. The single fixed GOAL is below. For the "
            "given STEP, decide if it still serves that goal.\n"
            f"GOAL: {self.goal}\n"
            f"STEP: {step}\n\n"
            'Reply with ONLY a JSON object: {"serves": true|false, "reason": "..."}'
        )

    def serves_goal(self, step: str) -> GoalVerdict:
        """True only if the model affirmatively says the step serves the goal.
        On an unparseable/empty reply it returns serves=False (honest: when we
        can't tell, we do NOT claim alignment)."""
        data = parsing.parse_json_obj(self._fn(self._prompt(step)))
        if not data:
            return GoalVerdict(False, "could not determine (no usable model reply)")
        return GoalVerdict(bool(data.get("serves")),
                           str(data.get("reason", "")).strip())


# --- Strategist --------------------------------------------------------------

@dataclass
class Strategy:
    modification: str
    revised_subgoals: list[str] = field(default_factory=list)


def _strategist_prompt(task: str, subgoals: list[str], progress: str) -> str:
    return (
        "You are the STRATEGIST. Given progress so far, propose ONE plan "
        "modification (re-order, add, drop, or replace a subgoal) and give the "
        "resulting revised list.\n"
        f"TASK: {task}\n"
        f"CURRENT PLAN: {subgoals}\n"
        f"PROGRESS SO FAR: {progress or 'none yet'}\n\n"
        "Reply with ONLY a JSON object: "
        '{"modification": "<what to change and why>", "revised": ["subgoal", ...]}'
    )


def strategize(task: str, subgoals: list[str], progress: str = "", *,
               model_fn: "ModelFn | None" = None) -> Strategy:
    """Propose a plan modification given progress. Falls back to the current
    plan if the model gives no usable revision."""
    fn = model_fn or default_model_fn
    data = parsing.parse_json_obj(fn(_strategist_prompt(task, subgoals, progress)))
    mod = str(data.get("modification", "")).strip()
    revised = parsing.coerce_str_list(data.get("revised"), cap=MAX_SUBGOALS)
    return Strategy(mod, revised or list(subgoals))
