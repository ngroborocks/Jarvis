"""
Claude Code headless dispatch (Phase 2).

CLAUDE.md HYBRID decision: the local model is the always-on brain; heavy coding
jobs are handed to Claude Code running headless. We shell out to the Claude Code
CLI in print mode (`claude -p ... --output-format json`) as a subprocess on a
BACKGROUND THREAD, so a long job never blocks the always-on voice loop. When the
job finishes we record its cost against the budget and fire the on_done callback
(speak + desktop/phone notify).

[FLAG — verify on hardware]
  - CLAUDE_BIN must point at the Claude Code CLI. It was NOT on PATH in the build
    shell; set CLAUDE_BIN in .env (full path to claude.cmd / claude.exe) if the
    bare `claude` doesn't resolve.
  - The `--output-format json` schema (fields: result, total_cost_usd, num_turns,
    is_error) is stable but confirm against your installed version.
  - Headless runs have no human approver; CLAUDE_PERMISSION_MODE controls what a
    job may do without prompting. Default acceptEdits; bypassPermissions only for
    jobs you fully trust (CLAUDE.md rule: confirm before money/destructive acts).
"""

import json
import os
import subprocess
import threading
from dataclasses import dataclass
from typing import Callable

from agents import budget, config
from security.paths import assert_safe_workdir, check_command_safety
from memory import vault


@dataclass
class JobResult:
    ok: bool
    summary: str          # short, speakable status
    detail: str           # full result text or error message
    cost_usd: float
    num_turns: int


# --- job tracker (multitasking visibility) -----------------------------------
# Every dispatch runs on its own thread, so several Claude jobs CAN run at
# once; this ledger makes that audible: "what are you working on, sir?"
import time as _time

_jobs_lock = threading.Lock()
_jobs: list[dict] = []                # {"prompt", "t0", "status", "summary"}


def _job_register(prompt: str) -> dict:
    entry = {"prompt": prompt[:60], "t0": _time.time(),
             "status": "running", "summary": ""}
    with _jobs_lock:
        _jobs.append(entry)
        del _jobs[:-12]               # keep the last dozen
    return entry


def status_text() -> str:
    """Speakable status of dispatched jobs (running + recently finished)."""
    with _jobs_lock:
        jobs = list(_jobs)
    running = [j for j in jobs if j["status"] == "running"]
    done = [j for j in jobs if j["status"] != "running"][-3:]
    parts = []
    if running:
        bits = [f"{j['prompt']!r} ({int((_time.time() - j['t0']) / 60)} min in)"
                for j in running]
        parts.append(f"{len(running)} job{'s' if len(running) != 1 else ''} "
                     f"running: " + "; ".join(bits))
    if done:
        parts.append("recently finished: " + "; ".join(
            f"{j['prompt']!r} ({j['status']})" for j in done))
    if not parts:
        return "No agent jobs running, sir."
    return " ".join(parts) + "."


def _build_cmd(prompt: str, model: str | None = None) -> list[str]:
    return [
        config.CLAUDE_BIN,
        "-p", prompt,
        "--output-format", "json",
        "--model", model or config.CLAUDE_MODEL,
        "--max-turns", str(config.CLAUDE_MAX_TURNS),
        "--permission-mode", config.CLAUDE_PERMISSION_MODE,
    ]


def _parse(proc: subprocess.CompletedProcess) -> JobResult:
    """Turn the CLI's JSON (or raw) output into a JobResult."""
    if proc.returncode != 0 and not proc.stdout.strip():
        return JobResult(False, "The job failed, sir.",
                         proc.stderr.strip() or "non-zero exit", 0.0, 0)
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        # Output wasn't JSON — treat stdout as the raw result text.
        return JobResult(True, "Done, sir.", proc.stdout.strip(), 0.0, 0)

    is_error = bool(data.get("is_error"))
    detail = (data.get("result") or "").strip()
    cost = float(data.get("total_cost_usd") or 0.0)
    turns = int(data.get("num_turns") or 0)
    summary = "Done, sir." if not is_error else "The job hit an error, sir."
    return JobResult(not is_error, summary, detail, cost, turns)


def _run(prompt: str, on_done: Callable[[JobResult], None],
         job: dict | None = None, model: str | None = None) -> None:
    try:
        env = os.environ.copy()
        if config.ANTHROPIC_API_KEY:
            env["ANTHROPIC_API_KEY"] = config.ANTHROPIC_API_KEY
        cmd = _build_cmd(prompt, model)
        # Rule #8, agent layer: the job must run OUTSIDE the Jarvis folder, and no
        # argument may reference it. Re-checked here (defence in depth) even though
        # dispatch() already validated the workdir before spawning this thread.
        assert_safe_workdir(config.CLAUDE_WORKDIR)
        check_command_safety(cmd)
        os.makedirs(config.CLAUDE_WORKDIR, exist_ok=True)
        proc = subprocess.run(
            cmd,
            cwd=config.CLAUDE_WORKDIR,
            env=env,
            capture_output=True,
            text=True,
            timeout=config.CLAUDE_TIMEOUT_S,
        )
        result = _parse(proc)
    except FileNotFoundError:
        result = JobResult(False, "I couldn't find the Claude command, sir.",
                           f"CLAUDE_BIN not found: {config.CLAUDE_BIN}", 0.0, 0)
    except subprocess.TimeoutExpired:
        result = JobResult(False, "The job timed out, sir.",
                           f"exceeded {config.CLAUDE_TIMEOUT_S}s", 0.0, 0)
    except PermissionError as e:
        result = JobResult(False, "I won't run a job inside my own project folder, sir.",
                           str(e), 0.0, 0)
    except Exception as e:
        result = JobResult(False, "The job failed, sir.", str(e), 0.0, 0)

    if result.cost_usd:
        budget.record(result.cost_usd)
    if job is not None:
        with _jobs_lock:
            job["status"] = "done" if result.ok else "failed"
            job["summary"] = result.summary
    _write_back_to_vault(prompt, result)
    on_done(result)


def _write_back_to_vault(prompt: str, result: JobResult) -> None:
    """Land every finished dispatch as a linked note in the vault's outputs/ tier
    (dispatch_vault_build.md §3). Best-effort and behind the vault module boundary:
    a vault failure must never break a job that just completed."""
    try:
        title = (prompt.strip().splitlines() or ["dispatched job"])[0][:80]
        status = "succeeded" if result.ok else "failed"
        body = (
            f"**Request:** {prompt.strip()}\n\n"
            f"**Status:** {status} ({result.num_turns} turns, "
            f"${result.cost_usd:.2f})\n\n"
            f"## Result\n{result.detail or result.summary}\n"
        )
        vault.write_output(title, body, links=["Dispatched Jobs"])
    except Exception as e:
        print(f"[dispatch] vault write-back failed (non-fatal): {e}")


def dispatch(prompt: str, on_done: Callable[[JobResult], None],
             model: str | None = None) -> str:
    """
    Fire a headless Claude job on a background thread (non-blocking).

    Budget is checked HERE, before any spend. Returns an immediate, speakable
    acknowledgement; the real result is delivered later via on_done.
    `model` overrides CLAUDE_MODEL for this job (taskboard manager tiering).
    """
    # Auth gate. In api_key mode we need a key; in subscription mode we rely on
    # the signed-in `claude` CLI session, so no key is required here.
    if config.CLAUDE_AUTH_MODE == "api_key" and not config.ANTHROPIC_API_KEY:
        return "I don't have an API key configured, sir. Add it to the env file."
    if not prompt.strip():
        return "What would you like me to dispatch, sir?"
    # Rule #8: never let a job run inside the Jarvis project folder. Refuse up
    # front (before any thread/spend) so the spoken ack is immediate and honest.
    try:
        assert_safe_workdir(config.CLAUDE_WORKDIR)
    except PermissionError:
        return ("I won't run a job inside my own project folder, sir. "
                "Point CLAUDE_WORKDIR somewhere outside the Jarvis folder.")
    if not budget.can_dispatch():
        return (f"That would exceed today's budget, sir. I've spent "
                f"{budget.spent_today():.2f} of {config.BUDGET_USD:.2f} dollars.")

    job = _job_register(prompt)
    threading.Thread(
        target=_run,
        args=(prompt, on_done, job, model),
        daemon=True,
        name="claude-dispatch",
    ).start()
    return "On it, sir. I'll let you know when it's done."
