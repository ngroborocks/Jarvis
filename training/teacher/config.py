"""Shared config for the teacher-batch harness (self-contained under training/teacher/).

Prices, model ids, safety policy, and paths live here. Nothing in this package
imports Jarvis runtime internals except the read-only tool registry + honesty module.
"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

# --- Paths -------------------------------------------------------------------
TEACHER_DIR = Path(__file__).resolve().parent          # training/teacher/
REPO_ROOT = TEACHER_DIR.parent.parent                  # repo root
JARVIS_DIR = REPO_ROOT / "Jarvis"
# Sandbox MUST live OUTSIDE the Jarvis project folder: the file tools enforce
# CLAUDE.md rule #8 (refuse any path inside the project), so an in-project sandbox
# makes file_read/folder_list refuse. Use a dedicated dir in the OS temp area.
# TEACHER_SANDBOX_DIR overrides for parallel workers: each worker process gets
# its own isolated sandbox (and vault redirect) so concurrent legs can't
# contaminate each other's real tool state.
SANDBOX_DIR = Path(os.getenv("TEACHER_SANDBOX_DIR")
                   or (Path(tempfile.gettempdir()) / "jarvis_teacher_sandbox"))
SANDBOX_VAULT_DIR = SANDBOX_DIR / "vault"
TRACES_DIR = JARVIS_DIR / "vault" / "traces"
SEED_JSONL = TEACHER_DIR / "seed_tasks.jsonl"
SEED_MD = TEACHER_DIR / "seed_tasks.md"
SEED_JSONL_B2 = TEACHER_DIR / "seed_tasks_batch2.jsonl"
RAW_CACHE_DIR = TEACHER_DIR / "raw_cache"              # FIREWALL: gitignored raw pulls
SOURCES_DIR = TEACHER_DIR / "sources"
PROGRESS_DIR = TEACHER_DIR / "progress"                # per-leg completed-id state
PAUSE_SENTINEL = TEACHER_DIR / "PAUSE"

# Trace-file prefix (bumped per batch). Batch #2:
TRACE_PREFIX = "teacher_batch2_"

# --- Providers / models (ALL via OpenRouter; no first-party endpoints) --------
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
MODELS = {
    "claude": "anthropic/claude-sonnet-4.6",   # matches smart-lane JARVIS_SMART_CLAUDE_MODEL
    "glm": "z-ai/glm-5.2",
    # v4 bake-off teachers (2026-07-15). NOTE: the requested deepseek/deepseek-v4
    # slug does not exist on OpenRouter — it ships as -pro/-flash tiers; -flash is
    # the "cheapest tier" the bake-off spec intends, so it substitutes (logged).
    "minimax": "minimax/minimax-m3",
    "deepseek": "deepseek/deepseek-v4-flash",
    "opus": "anthropic/claude-opus-4.8",
    # v5 teacher-bakeoff extra candidates (added 2026-07-25, re-fetched from
    # OpenRouter /models). "cheap-but-capable" picks: kimi-k2.7-code over the
    # pricier kimi-k3 ($3/$15 per M — too expensive for a bulk candidate);
    # qwen3.7-plus over qwen3.7-max ($1.475/$4.425 per M — same reasoning).
    "kimi": "moonshotai/kimi-k2.7-code",
    "qwen": "qwen/qwen3.7-plus",
}

# Per-token USD prices. SOURCE: OpenRouter /models, re-fetched 2026-07-15
# (kimi/qwen rows re-fetched 2026-07-25 for the teacher bake-off).
# Cross-checked at runtime against OpenRouter's reported usage.cost per call.
PRICES = {
    "anthropic/claude-sonnet-4.6": {"in": 3.0e-6, "out": 15.0e-6},
    "z-ai/glm-5.2": {"in": 0.84e-6, "out": 2.65e-6},
    "minimax/minimax-m3": {"in": 0.30e-6, "out": 1.20e-6},
    "deepseek/deepseek-v4-flash": {"in": 0.098e-6, "out": 0.196e-6},
    "moonshotai/kimi-k2.7-code": {"in": 0.78e-6, "out": 3.5e-6},
    "qwen/qwen3.7-plus": {"in": 0.32e-6, "out": 1.28e-6},
    "anthropic/claude-opus-4.8": {"in": 5.0e-6, "out": 25.0e-6},
}

# --- Worker exit codes --------------------------------------------------------
# A shard worker that dies for lack of OpenRouter credit must be distinguishable
# from one that finished its shard. Returning 0 for both is what let a run
# covering 23% of the seed pool be banked and stamped phase=done on 2026-07-25
# (see training/V5_CONTAMINATION_DIAGNOSIS.md §7). 3 stays clear of 1 (crash)
# and 2 (missing API key).
EXIT_CREDIT_HALT = 3

# --- Guards ------------------------------------------------------------------
MAX_TURNS = 25                                   # hard cap on tool-call turns per task
PER_TASK_TIMEOUT_S = int(os.getenv("TEACHER_TASK_TIMEOUT_S", "600"))  # wall-clock/task
API_RETRY_CONSECUTIVE = 3                         # 3 consecutive API failures ->
API_RETRY_WAIT_S = 60                             #   wait 60s, retry, then fail task
LOOP_REPEAT_LIMIT = 3                             # identical call >3x in a row = loop
# Dollar brake for the whole batch (env override). Halts cleanly if exceeded.
BUDGET_USD = float(os.getenv("TEACHER_BUDGET_USD", "20.0"))

# --- Sandbox tool-execution policy -------------------------------------------
# REAL_SAFE: executed for real via honesty.run_tool_honestly, side effects confined
# to the sandbox (vault redirected, no network, no OS side effects).
REAL_SAFE = {
    # vault productivity (writes go to SANDBOX_VAULT_DIR)
    "note_add", "note_read", "task_add", "task_list", "task_done",
    "journal_add", "journal_read", "reminder_add", "reminder_list",
    "flashcard_add", "flashcard_quiz", "contact_add", "contact_lookup",
    "vault_search", "vault_read", "vault_recall",
    # offline utils
    "calculate", "regex_test",
    # read-only local telemetry (no traffic)
    "system_stats", "gpu_status", "network_info", "process_list", "clipboard_read",
    # read-only meta / introspection
    "skill_list", "dispatch_status", "usage_report", "self_check", "vault_review",
}
# PATHGUARDED: real, but the path arg must resolve inside the sandbox or it's refused.
PATHGUARDED = {"file_read", "folder_list"}
# Everything else callable is SIMULATED: never executed, a labelled plausible result
# is returned so the agent loop continues but nothing happens on the machine. This
# covers app/window/screen/browser/OBS/input tools, file_open (os.startfile),
# file_search (scans real dirs), daily_brief, and network/gated tools.

# Plausible simulated results per tool so a teacher's chain flows naturally.
SIM_RESULTS = {
    "app_open": "[SANDBOX-SIM] launched {arg} (not really executed).",
    "launch_app": "[SANDBOX-SIM] launched {arg} (not really executed).",
    "browser_tab": "[SANDBOX-SIM] opened a browser tab for '{arg}' (not really executed).",
    "open_url": "[SANDBOX-SIM] opened '{arg}' (not really executed).",
    "open_twitch_chat": "[SANDBOX-SIM] opened Twitch chat popout (not really executed).",
    "window_list": "[SANDBOX-SIM] open windows: Notepad, Chrome, Explorer.",
    "window_focus": "[SANDBOX-SIM] focused window '{arg}' (not really executed).",
    "window_minimize": "[SANDBOX-SIM] minimized '{arg}'.",
    "window_maximize": "[SANDBOX-SIM] maximized '{arg}'.",
    "window_restore": "[SANDBOX-SIM] restored '{arg}'.",
    "window_close": "[SANDBOX-SIM] closed '{arg}'.",
    "tab_close": "[SANDBOX-SIM] closed the active browser tab.",
    "screen_capture": "[SANDBOX-SIM] captured the screen (image not stored).",
    "screen_describe": "[SANDBOX-SIM] the screen shows a desktop with a few windows.",
    "screen_click": "[SANDBOX-SIM] clicked '{arg}' (not really executed).",
    "screen_type": "[SANDBOX-SIM] typed '{arg}' (not really executed).",
    "screen_press": "[SANDBOX-SIM] pressed '{arg}'.",
    "screen_scroll": "[SANDBOX-SIM] scrolled.",
    "inject_keys": "[SANDBOX-SIM] sent keys '{arg}'.",
    "inject_type": "[SANDBOX-SIM] typed '{arg}'.",
    "obs_scene": "[SANDBOX-SIM] switched OBS scene to '{arg}'.",
    "obs_start_stream": "[SANDBOX-SIM] OBS stream started.",
    "obs_stop_stream": "[SANDBOX-SIM] OBS stream stopped.",
    "start_stream": "[SANDBOX-SIM] streaming started.",
    "file_open": "[SANDBOX-SIM] opened '{arg}' in its default app.",
    "clipboard_set": "[SANDBOX-SIM] set the clipboard.",
    "daily_brief": "[SANDBOX-SIM] daily brief: 2 tasks, 1 reminder; weather withheld.",
    "weather": "[SANDBOX-SIM] weather: 14C, light rain likely tomorrow.",
    "news": "[SANDBOX-SIM] top headline: (simulated).",
    "web_search": "[SANDBOX-SIM] web search disabled in sandbox.",
    "ai_search": "[SANDBOX-SIM] AI search disabled in sandbox.",
    "summarize_url": "[SANDBOX-SIM] URL summary unavailable in sandbox.",
    "translate": "[SANDBOX-SIM] translation unavailable in sandbox.",
    "transcribe_file": "[SANDBOX-SIM] transcription unavailable in sandbox.",
    "code_dispatch": "[SANDBOX-SIM] coding job NOT dispatched (sandbox).",
    "launch_valorant": "[SANDBOX-SIM] refused: game launch not allowed in sandbox.",
}


def price_for(model: str, tin: int, tout: int) -> float:
    p = PRICES.get(model, {"in": 0.0, "out": 0.0})
    return tin * p["in"] + tout * p["out"]
