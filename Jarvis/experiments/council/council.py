"""
Council orchestrator. A run: DECOMPOSE -> ANALYST critique -> for each subgoal,
GOAL KEEPER checks alignment, an action is PROPOSED, the SAFETY GUARD vets it,
a (dry-run by default) executor runs it, the MECHANICAL VERIFIER fact-checks any
declared post-condition, and the step is logged as a candidate trace.

Honesty / safety invariants:
  - Gated behind JARVIS_COUNCIL. Flag OFF -> run() is inert: no model call, no
    action, no trace written.
  - The Safety Guard runs BEFORE any action. A blocked action is logged + the run
    HALTS — never auto-confirmed.
  - Default executor is a DRY RUN: it does NOT touch the screen (real-screen
    control is out of scope). Inject `execute` to capture real results later.
  - mechanical_verified is True/False ONLY where a real check exists, else null —
    the verifier never guesses a pass.
  - run() produces CANDIDATE traces for a HUMAN to grade. It does NOT claim the
    task actually succeeded end-to-end.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import agents, config, safety, trace
from .model import ModelFn, default_model_fn
from .verifier import MechanicalVerifier, VerifyResult


@dataclass
class CouncilResult:
    task: str
    plan: list[str] = field(default_factory=list)
    critique_notes: str = ""
    steps: list[dict] = field(default_factory=list)     # the logged trace records
    status: str = "disabled"   # disabled|no_plan|halted_safety|completed_candidate
    summary: str = ""
    trace_path: "str | None" = None


def _propose_prompt(subgoal: str, plan: list[str]) -> str:
    return (
        "Propose the SINGLE next concrete action for this subgoal, and (only if a "
        "real mechanical post-condition exists) a check to verify it.\n"
        f"PLAN: {plan}\n"
        f"SUBGOAL: {subgoal}\n\n"
        'Reply with ONLY a JSON object: {"action": "<concrete action>", '
        '"check": {"type": "file_exists|process_running|window_title|tool", ...} '
        "or null}"
    )


def _default_propose(fn: "ModelFn"):
    from . import parsing

    def propose(subgoal: str, plan: list[str]) -> dict:
        data = parsing.parse_json_obj(fn(_propose_prompt(subgoal, plan)))
        action = str(data.get("action", "")).strip() or f"work toward: {subgoal}"
        check = data.get("check") if isinstance(data.get("check"), dict) else None
        return {"action": action, "check": check}

    return propose


def _default_execute(action: str) -> str:
    """Dry-run executor: never touches the screen. Real-screen control is out of
    scope for this harness; inject an executor to capture real_result."""
    return ("dry-run: action not executed (real-screen control is out of scope "
            "for this harness)")


def _summary_line(subgoal, action, real_result, mv, gk) -> str:
    mv_s = {True: "PASS", False: "FAIL", None: "unverifiable"}.get(mv, "unverifiable")
    serves = "serves-goal" if gk.serves else "OFF-GOAL"
    return (f"{subgoal} | act:{action[:48]} | mech:{mv_s} | {serves} | "
            f"-> {str(real_result)[:48]}")


def _result_summary(status: str, steps: list[dict], plan: list[str]) -> str:
    if status == "halted_safety":
        return ("Halted: a proposed action was blocked by the safety guard and "
                "logged for confirmation (never auto-confirmed). "
                f"{len(steps)} candidate step(s) recorded.")
    return (f"Produced {len(steps)} candidate step(s) over {len(plan)} subgoal(s) "
            "for HUMAN grading. NOT verified task execution — mechanical checks "
            "confirm only what a real check exists for; the rest needs a human grader.")


def run(task: str, *, goal: "str | None" = None,
        model_fn: "ModelFn | None" = None,
        propose=None, execute=None, verifier=None, safety_guard=None,
        trace_path=None, max_subgoals: int = config.MAX_SUBGOALS) -> CouncilResult:
    """Run one council pass and log candidate traces. Inert unless JARVIS_COUNCIL
    is on. All collaborators are injectable so tests run fully offline."""
    if not config.enabled():
        return CouncilResult(task, status="disabled",
                             summary="Council is off (JARVIS_COUNCIL).")

    fn = model_fn or default_model_fn
    propose_fn = propose or _default_propose(fn)
    execute_fn = execute or _default_execute
    verify = (verifier or MechanicalVerifier())
    guard = safety_guard or safety.assess
    tpath = trace_path or str(trace.default_path())

    decomp = agents.decompose(task, model_fn=fn)
    if not decomp.subgoals:
        return CouncilResult(task, status="no_plan",
                             summary="Council could not form a plan.",
                             trace_path=tpath)

    critique = agents.analyze(task, decomp.subgoals, model_fn=fn)
    plan = critique.revised_subgoals[:max_subgoals]
    keeper = agents.GoalKeeper(goal or task, model_fn=fn)

    steps: list[dict] = []
    status = "completed_candidate"
    for subgoal in plan:
        gk = keeper.serves_goal(subgoal)
        proposal = propose_fn(subgoal, plan)
        action = str(proposal.get("action", "")).strip() or f"(no action for {subgoal})"
        check = proposal.get("check")

        # SAFETY GUARD runs BEFORE any action.
        decision = guard(action)
        if not decision.allowed:
            rec = trace.log_trace(
                path=tpath, task=task, subgoal=subgoal, plan=plan, action=action,
                real_result=("BLOCKED by safety guard: " + decision.reason
                             + ". Halted; not auto-confirmed."),
                mechanical_verified=None,
                one_line_summary=f"[BLOCKED] {subgoal} | act:{action[:48]} "
                                 f"({', '.join(decision.matched)})")
            steps.append(rec)
            status = "halted_safety"
            break

        # EXECUTE (dry-run by default) then VERIFY mechanically where possible.
        real_result = execute_fn(action)
        vres = verify.verify(check) if check is not None else VerifyResult(
            False, None, "no mechanical check declared")
        mech = vres.passed if vres.verifiable else None

        rec = trace.log_trace(
            path=tpath, task=task, subgoal=subgoal, plan=plan, action=action,
            real_result=real_result, mechanical_verified=mech,
            one_line_summary=_summary_line(subgoal, action, real_result, mech, gk))
        steps.append(rec)

    return CouncilResult(task, plan, critique.notes, steps, status,
                         _result_summary(status, steps, plan), tpath)
