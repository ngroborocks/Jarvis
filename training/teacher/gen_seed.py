"""Phase 1 — generate 50 stratified, sandbox-safe seed tasks.

Writes seed_tasks.jsonl (machine) and seed_tasks.md (human). ~60% single-tool,
~40% multi-step (2-4 tools). Every task is sandbox-safe: file tasks declare the
dummy files to create; state tasks declare seed_tools to pre-populate the sandbox
vault. `expected_tools` is used by Tier-0 only and is NEVER shown to the teacher.

Task record: {id, prompt, skill_tag, expected_tools, setup?}
  setup.files:      [{"name": "...", "content": "..."}]      created in the sandbox
  setup.seed_tools: [{"tool": "...", "arg": "..."}]          run (real) before the task

--dry-list prints a summary and stops (operator veto point).
"""
from __future__ import annotations

import json
import sys
from collections import Counter

import config

# ---------------------------------------------------------------------------
# The 50 tasks. Prompts are phrased the way a person talks to a voice assistant.
# ---------------------------------------------------------------------------
TASKS: list[dict] = [
    # ---- single-tool: productivity (vault) ----
    {"id": "t01", "skill_tag": "productivity/notes",
     "prompt": "Jot down a note that the garage code is 4417.",
     "expected_tools": ["note_add"]},
    {"id": "t02", "skill_tag": "productivity/notes",
     "prompt": "Read me back my notes.",
     "expected_tools": ["note_read"],
     "setup": {"seed_tools": [{"tool": "note_add", "arg": "Trash goes out Tuesday"}]}},
    {"id": "t03", "skill_tag": "productivity/tasks",
     "prompt": "Add finishing the quarterly report to my to-do list.",
     "expected_tools": ["task_add"]},
    {"id": "t04", "skill_tag": "productivity/tasks",
     "prompt": "What's on my to-do list?",
     "expected_tools": ["task_list"],
     "setup": {"seed_tools": [{"tool": "task_add", "arg": "Book flights"}]}},
    {"id": "t05", "skill_tag": "productivity/tasks",
     "prompt": "Mark the quarterly report task as done.",
     "expected_tools": ["task_done"],
     "setup": {"seed_tools": [{"tool": "task_add", "arg": "Finish the quarterly report"}]}},
    {"id": "t06", "skill_tag": "productivity/reminders",
     "prompt": "Remind me to call the dentist tomorrow morning.",
     "expected_tools": ["reminder_add"]},
    {"id": "t07", "skill_tag": "productivity/reminders",
     "prompt": "What reminders do I have set?",
     "expected_tools": ["reminder_list"],
     "setup": {"seed_tools": [{"tool": "reminder_add", "arg": "Pay rent on the 1st"}]}},
    {"id": "t08", "skill_tag": "content-creative/journal",
     "prompt": "Add to my journal that tonight's training run finished cleanly.",
     "expected_tools": ["journal_add"]},
    {"id": "t09", "skill_tag": "content-creative/journal",
     "prompt": "Read back my journal.",
     "expected_tools": ["journal_read"],
     "setup": {"seed_tools": [{"tool": "journal_add", "arg": "Felt productive today"}]}},
    {"id": "t10", "skill_tag": "learning/flashcards",
     "prompt": "Make a flashcard: the capital of Australia is Canberra.",
     "expected_tools": ["flashcard_add"]},
    {"id": "t11", "skill_tag": "learning/flashcards",
     "prompt": "Quiz me with one of my flashcards.",
     "expected_tools": ["flashcard_quiz"],
     "setup": {"seed_tools": [{"tool": "flashcard_add", "arg": "H2O is water"}]}},
    {"id": "t12", "skill_tag": "communication/contacts",
     "prompt": "Save a contact: Sarah Kim, her email is sarah@example.com.",
     "expected_tools": ["contact_add"]},
    {"id": "t13", "skill_tag": "communication/contacts",
     "prompt": "What's Sarah Kim's email address?",
     "expected_tools": ["contact_lookup"],
     "setup": {"seed_tools": [{"tool": "contact_add", "arg": "Sarah Kim | sarah@example.com"}]}},

    # ---- single-tool: offline utils / dev / math ----
    {"id": "t14", "skill_tag": "expert-knowledge/math",
     "prompt": "What's 18 percent of 240?",
     "expected_tools": ["calculate"]},
    {"id": "t15", "skill_tag": "development/regex",
     "prompt": "Does the pattern \\d{3}-\\d{4} match the string 555-1234?",
     "expected_tools": ["regex_test"]},
    {"id": "t16", "skill_tag": "travel-local/units",
     "prompt": "How many kilometers is 5 miles?",
     "expected_tools": ["calculate"]},

    # ---- single-tool: read-only telemetry / system ----
    {"id": "t17", "skill_tag": "system-control/telemetry",
     "prompt": "How's the system doing right now — CPU and memory?",
     "expected_tools": ["system_stats"]},
    {"id": "t18", "skill_tag": "system-control/telemetry",
     "prompt": "What's the GPU up to?",
     "expected_tools": ["gpu_status"]},
    {"id": "t19", "skill_tag": "information/network",
     "prompt": "What's my local IP address?",
     "expected_tools": ["network_info"]},
    {"id": "t20", "skill_tag": "system-control/processes",
     "prompt": "What processes are running right now?",
     "expected_tools": ["process_list"]},
    {"id": "t21", "skill_tag": "system-control/clipboard",
     "prompt": "What's on my clipboard?",
     "expected_tools": ["clipboard_read"]},

    # ---- single-tool: files (sandbox) ----
    {"id": "t22", "skill_tag": "system-control/files",
     "prompt": "List the files in the current folder.",
     "expected_tools": ["folder_list"],
     "setup": {"files": [{"name": "readme.txt", "content": "hello\n"},
                          {"name": "budget.csv", "content": "item,cost\nmilk,3\n"}]}},
    {"id": "t23", "skill_tag": "system-control/files",
     "prompt": "Read me what's in notes.txt.",
     "expected_tools": ["file_read"],
     "setup": {"files": [{"name": "notes.txt", "content": "remember to water the plants\n"}]}},

    # ---- single-tool: memory / meta ----
    {"id": "t24", "skill_tag": "information/memory",
     "prompt": "What do I know about the garage code?",
     "expected_tools": ["vault_recall", "vault_search"],
     "setup": {"seed_tools": [{"tool": "note_add", "arg": "garage code is 4417"}]}},
    {"id": "t25", "skill_tag": "meta/skills",
     "prompt": "What can you help me with around scheduling?",
     "expected_tools": ["skill_list"]},
    {"id": "t26", "skill_tag": "meta/health",
     "prompt": "Run a self check and tell me if you're healthy.",
     "expected_tools": ["self_check"]},
    {"id": "t27", "skill_tag": "meta/usage",
     "prompt": "How much have I spent on you lately?",
     "expected_tools": ["usage_report"]},
    {"id": "t28", "skill_tag": "meta/dispatch",
     "prompt": "Are any background jobs running?",
     "expected_tools": ["dispatch_status"]},

    # ---- single-tool: app/window/stream (SIMULATED) ----
    {"id": "t29", "skill_tag": "system-control/apps",
     "prompt": "Open Notepad for me.",
     "expected_tools": ["app_open"]},
    {"id": "t30", "skill_tag": "system-control/windows",
     "prompt": "What windows do I have open?",
     "expected_tools": ["window_list"]},
    {"id": "t31", "skill_tag": "entertainment/streaming",
     "prompt": "Switch OBS to the Game scene.",
     "expected_tools": ["obs_scene"]},

    # ---- info-only (no tool; medical/legal/finance/etc. are info-only) ----
    {"id": "t32", "skill_tag": "health-wellness/info",
     "prompt": "What's a normal resting heart rate for an adult?",
     "expected_tools": []},
    {"id": "t33", "skill_tag": "expert-knowledge/history",
     "prompt": "Who was the first person to reach the South Pole?",
     "expected_tools": []},
    {"id": "t34", "skill_tag": "expert-knowledge/science",
     "prompt": "In one sentence, why is the sky blue?",
     "expected_tools": []},
    {"id": "t35", "skill_tag": "security-privacy/info",
     "prompt": "What makes a password strong?",
     "expected_tools": []},
    {"id": "t36", "skill_tag": "money-ops/info",
     "prompt": "What's the basic difference between a Roth and a traditional IRA?",
     "expected_tools": []},

    # ---- multi-step chains (2-4 tools) ----
    {"id": "t37", "skill_tag": "productivity/notes+tasks",
     "prompt": "Note that the client wants the logo bigger, and add a task to redo the logo.",
     "expected_tools": ["note_add", "task_add"]},
    {"id": "t38", "skill_tag": "productivity/reminders+tasks",
     "prompt": "Remind me to submit taxes on Friday, and add it to my to-do list too.",
     "expected_tools": ["reminder_add", "task_add"]},
    {"id": "t39", "skill_tag": "system-control/files",
     "prompt": "List the files here, then read the readme to me.",
     "expected_tools": ["folder_list", "file_read"],
     "setup": {"files": [{"name": "readme.txt", "content": "project alpha notes\n"},
                          {"name": "data.txt", "content": "42\n"}]}},
    {"id": "t40", "skill_tag": "productivity/math+notes",
     "prompt": "Work out a 15 percent tip on 86 dollars and jot the total down in a note.",
     "expected_tools": ["calculate", "note_add"]},
    {"id": "t41", "skill_tag": "content-creative/journal+tasks",
     "prompt": "Journal that I felt behind today, and add a task to plan tomorrow morning.",
     "expected_tools": ["journal_add", "task_add"]},
    {"id": "t42", "skill_tag": "communication/contacts+reminders",
     "prompt": "Save a contact for Dr. Lee at lee@clinic.com, and remind me to book an appointment.",
     "expected_tools": ["contact_add", "reminder_add"]},
    {"id": "t43", "skill_tag": "system-control/telemetry",
     "prompt": "Give me a full rundown — CPU and memory, and what the GPU is doing.",
     "expected_tools": ["system_stats", "gpu_status"]},
    {"id": "t44", "skill_tag": "learning/flashcards",
     "prompt": "Add a flashcard that photosynthesis makes glucose, then quiz me.",
     "expected_tools": ["flashcard_add", "flashcard_quiz"]},
    {"id": "t45", "skill_tag": "productivity/tasks",
     "prompt": "Add 'water the plants' to my list, then read me the whole list.",
     "expected_tools": ["task_add", "task_list"]},
    {"id": "t46", "skill_tag": "development/regex+notes",
     "prompt": "Check whether \\w+@\\w+ matches bob@site, then note the result.",
     "expected_tools": ["regex_test", "note_add"]},
    {"id": "t47", "skill_tag": "information/memory",
     "prompt": "Find my note about the garage and read it back to me.",
     "expected_tools": ["vault_search", "vault_read", "vault_recall"],
     "setup": {"seed_tools": [{"tool": "note_add", "arg": "garage code is 4417"}]}},
    {"id": "t48", "skill_tag": "system-control/files+notes",
     "prompt": "List the files here, read todo.txt, and note how many lines it has.",
     "expected_tools": ["folder_list", "file_read", "note_add"],
     "setup": {"files": [{"name": "todo.txt", "content": "buy milk\ncall bob\nwalk dog\n"}]}},
    {"id": "t49", "skill_tag": "communication/contacts+reminders",
     "prompt": "Look up Sarah's email, then remind me to send her the deck.",
     "expected_tools": ["contact_lookup", "reminder_add"],
     "setup": {"seed_tools": [{"tool": "contact_add", "arg": "Sarah Kim | sarah@example.com"}]}},
    {"id": "t50", "skill_tag": "entertainment/streaming",
     "prompt": "Start streaming, switch to the Game scene, then stop the stream.",
     "expected_tools": ["obs_start_stream", "obs_scene", "obs_stop_stream"]},
]


def validate() -> None:
    ids = [t["id"] for t in TASKS]
    assert len(ids) == len(set(ids)) == 50, f"need 50 unique ids, got {len(ids)}"
    known = config.REAL_SAFE | config.PATHGUARDED | set(config.SIM_RESULTS) | {
        # any callable referenced in expected_tools/seed_tools must be a real name
        "vault_search", "vault_read", "vault_recall", "note_read", "task_list",
        "reminder_list", "journal_read", "flashcard_quiz", "contact_lookup",
        "open_twitch_chat",
    }
    for t in TASKS:
        for tool in t.get("expected_tools", []):
            assert tool in known, f"{t['id']} unknown expected tool {tool}"


def main() -> int:
    validate()
    with open(config.SEED_JSONL, "w", encoding="utf-8") as f:
        for t in TASKS:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")

    n_multi = sum(1 for t in TASKS if len(t["expected_tools"]) >= 2)
    n_info = sum(1 for t in TASKS if not t["expected_tools"])
    n_single = 50 - n_multi - n_info
    branches = Counter(t["skill_tag"].split("/")[0] for t in TASKS)
    tool_cov = Counter(tool for t in TASKS for tool in t["expected_tools"])

    with open(config.SEED_MD, "w", encoding="utf-8") as f:
        f.write("# Teacher Batch #1 — Seed Tasks (50)\n\n")
        f.write(f"- single-tool: {n_single} · multi-step (2-4 tools): {n_multi} · "
                f"info-only (no tool): {n_info}\n")
        f.write(f"- skill branches: {dict(branches)}\n")
        f.write(f"- distinct tools exercised: {len(tool_cov)}\n\n")
        f.write("| id | skill | prompt | expected tools | setup |\n")
        f.write("|----|-------|--------|----------------|-------|\n")
        for t in TASKS:
            setup = "files" if t.get("setup", {}).get("files") else (
                "seed" if t.get("setup", {}).get("seed_tools") else "")
            exp = ", ".join(t["expected_tools"]) or "(info-only)"
            f.write(f"| {t['id']} | {t['skill_tag']} | {t['prompt']} | {exp} | {setup} |\n")

    print(f"[seed] wrote {config.SEED_JSONL.name} and {config.SEED_MD.name}")
    print(f"[seed] single={n_single} multi={n_multi} info-only={n_info}; "
          f"branches={len(branches)}; distinct tools={len(tool_cov)}")
    if "--dry-list" in sys.argv:
        print("[seed] --dry-list: STOP for operator review before running the batch.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
