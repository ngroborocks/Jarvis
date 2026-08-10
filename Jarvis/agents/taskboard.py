"""
Autonomous task board (Neil's "biggest deal").

Say "new task <anything>" and Jarvis just DOES it: each task becomes a
headless Claude Code job on its own thread (they run in parallel), shows on
the HUD AGENT TASKS panel with a live progress bar, and announces completion.

Sub-agents: the dispatched Claude job is explicitly allowed to decompose the
task and spawn its own parallel subagents (Claude Code's native Task tool),
capped at 3 — "agents hiring agents" without us reinventing orchestration.

Budget guard: a watcher thread checks the daily ledger; when remaining budget
drops under 20%, running tasks are flagged "wrapping" (their job prompt asks
Claude to honor a WRAP_UP file we drop in its workdir) and Jarvis notifies
once by voice + desktop notification. Rule #8 and the budget cap are enforced
by the existing dispatch layer — this module never bypasses it.

Progress honesty: Claude print-mode gives no live percentage, so the bar is an
ELAPSED-TIME indicator (climbs to 90% over the estimate, jumps to 100/failed
on the real result). Status flags are always real.
"""

import os
import threading
import time

from agents import budget, config, dispatch, notify

_lock = threading.Lock()
_tasks: list[dict] = []        # {"label","pct","status","t0","est_s","done"}
_watcher_started = False
_low_budget_announced = False


def _publish() -> None:
    try:
        from ui import state_bus
        with _lock:
            view = [{"label": t["label"], "pct": int(t["pct"]),
                     "status": t["status"]} for t in _tasks[-5:]]
        state_bus.publish(tasks=view)
    except Exception:
        pass


def _ticker(task: dict) -> None:
    """Advance the elapsed-time progress bar while the job runs."""
    while not task["done"]:
        with _lock:
            if task["status"] == "running":
                frac = (time.time() - task["t0"]) / task["est_s"]
                task["pct"] = min(90.0, frac * 90.0)
        _publish()
        time.sleep(2.0)


# Tiered crew (Neil's design): the best model MANAGES, cheaper models work.
# The manager job runs on JARVIS_TASK_MANAGER_MODEL (Fable); its prompt tells
# it to delegate substantial sub-work to Sonnet subagents and simple leaf
# lookups to Haiku — best brain plans, cheap brains grind, budget stretches.
MANAGER_MODEL = os.getenv("JARVIS_TASK_MANAGER_MODEL", "claude-fable-5")


def _task_prompt(text: str, wrapping_hint: bool) -> str:
    p = (f"Autonomous voice task from Neil: {text}\n\n"
         f"Work entirely inside the current directory (your sandbox). Be "
         f"decisive — do the work, don't ask questions. You are the MANAGER. "
         f"If the task naturally splits, delegate with your Task tool (at "
         f"most 3 subagents in parallel): use model 'sonnet' for substantial "
         f"sub-work (writing, research, code) and model 'haiku' for simple "
         f"leaf jobs (lookups, formatting, checklists). Keep the planning "
         f"and final synthesis to yourself. Produce concrete artifacts "
         f"(files, notes, plans) in the sandbox and finish with a 2-3 "
         f"sentence spoken-style summary of what you did.")
    if wrapping_hint:
        p += ("\n\nBudget notice: if a file named WRAP_UP.txt appears in your "
              "working directory, finish your current step, write your "
              "summary, and stop early.")
    return p


def submit(text: str, speak) -> str:
    """Create + start a task. Returns the immediate spoken acknowledgement."""
    text = text.strip().rstrip(".!?")
    if not text:
        return "What's the task, sir?"
    if not budget.can_dispatch():
        return (f"That would exceed today's agent budget, sir — "
                f"{budget.spent_today():.2f} of {config.BUDGET_USD:.2f} "
                f"dollars used.")
    # Clear any stale WRAP_UP signal from a previous low-budget episode —
    # otherwise every future task would obediently stop early forever.
    try:
        os.remove(os.path.join(config.CLAUDE_WORKDIR, "WRAP_UP.txt"))
    except OSError:
        pass
    task = {"label": text[:48], "pct": 2.0, "status": "running",
            "t0": time.time(), "est_s": 5 * 60.0, "done": False}
    with _lock:
        _tasks.append(task)
        del _tasks[:-12]
    _publish()
    _start_watcher(speak)

    def on_done(result: dispatch.JobResult) -> None:
        with _lock:
            task["status"] = "done" if result.ok else "failed"
            task["pct"] = 100.0 if result.ok else task["pct"]
            task["done"] = True
        _publish()
        notify.send("Jarvis — task " + task["status"],
                    (result.detail or result.summary)[:400])
        try:
            speak(f"Task {task['status']}, sir: {task['label']}. "
                  + (result.detail or "")[:200])
        except Exception:
            pass

    ack = dispatch.dispatch(_task_prompt(text, wrapping_hint=True), on_done,
                            model=MANAGER_MODEL)
    if not ack.startswith("On it"):
        with _lock:
            task["status"] = "failed"
            task["done"] = True
        _publish()
        return ack                              # budget/workdir refusal text
    threading.Thread(target=_ticker, args=(task,), daemon=True,
                     name="task-ticker").start()
    n = len(_tasks)
    return f"Task {n} underway, sir — it's on the board."


def _start_watcher(speak) -> None:
    """Budget watcher: flag tasks 'wrapping' + notify once when funds run low."""
    global _watcher_started
    if _watcher_started:
        return
    _watcher_started = True

    def _watch():
        global _low_budget_announced
        while True:
            try:
                low = budget.remaining() < config.BUDGET_USD * 0.2
                if low:
                    changed = False
                    with _lock:
                        for t in _tasks:
                            if t["status"] == "running":
                                t["status"] = "wrapping"
                                changed = True
                    if changed:
                        _publish()
                        try:                     # signal the jobs to land
                            wrap = os.path.join(config.CLAUDE_WORKDIR,
                                                "WRAP_UP.txt")
                            with open(wrap, "w", encoding="utf-8") as f:
                                f.write("Budget low — finish up.")
                        except OSError:
                            pass
                    if not _low_budget_announced:
                        _low_budget_announced = True
                        notify.send("Jarvis — agent budget low",
                                    f"Under 20% of {config.BUDGET_USD:.2f} "
                                    f"USD remains; tasks are wrapping up.")
                        try:
                            speak("Heads up, sir — the agent budget is "
                                  "nearly spent. I'm having the agents "
                                  "wrap up.")
                        except Exception:
                            pass
                elif not low:
                    _low_budget_announced = False
            except Exception:
                pass
            time.sleep(30)

    threading.Thread(target=_watch, daemon=True, name="budget-watch").start()


def board_text() -> str:
    """Speakable board summary."""
    with _lock:
        if not _tasks:
            return "The task board is empty, sir."
        bits = [f"{t['label']} ({t['status']}, {int(t['pct'])} percent)"
                for t in _tasks[-5:]]
    return "On the board, sir: " + "; ".join(bits) + "."
