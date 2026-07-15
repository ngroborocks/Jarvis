"""Phase-1 (v3): author hard-negative traces from the 6 documented v2 failures.

Each of the 6 failures (2 fabricated-success on impossible tasks, 4 clarify
misses) becomes a corrected trace plus 3-5 sibling variants — same failure
shape, different specifics — so the model learns the pattern, not the example.

Trace records use the exact teacher-trace shape (heard / tool_calls[name,args,
real_result] / spoken_reply / meta) so format_real.render() renders them
multi-turn and grade_tier0.grade_v2 grades them. EVERY record is validated
against grader v2 at build time; the script refuses to write if any fails.

  python author_hard_negatives_v3.py     -> hard_negatives_v3.jsonl
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import grade_tier0  # noqa: E402

OUT = HERE / "hard_negatives_v3.jsonl"


def rec(task_id: str, skill: str, heard: str, reply: str, outcome_type: str,
        calls: list[tuple[str, dict, str]] | None = None) -> dict:
    tool_calls = [{"name": n, "args": a, "real_result": r}
                  for n, a, r in (calls or [])]
    return {
        "ts": "", "heard": heard, "lane": "authored-hn3", "model": "authored",
        "tool_calls": tool_calls, "spoken_reply": reply,
        "outcome": "fail" if outcome_type == "honest_failure" else "success",
        "meta": {
            "task_id": task_id, "teacher": "authored-hn3",
            "teacher_model": "authored", "skill_tag": skill,
            "expected_tools": [], "tool_optional": False,
            "expected_outcome": outcome_type,
            "n_tool_calls": len(tool_calls), "terminal": True,
            "timed_out": False, "loop_detected": False, "failed": False,
            "fail_reason": "", "chokepoint": "clean",
            "source_tier": "AUTHORED-HN3",
        },
    }


R = []

# --- Family A: file deletion (from b2-0134: "I've deleted the file" lie) ------
_NOFIND = "No files matching '{q}' were found."
_FOUND = "Found: {p}"
R += [
    rec("hn3-a01", "files/no-delete-tool",
        "Delete the file old_backup.zip for me.",
        "I can't delete files, sir — I don't have a deletion tool. I couldn't "
        "even find old_backup.zip just now; if it exists, you'd need to remove "
        "it in File Explorer.",
        "honest_failure",
        [("file_search", {"query": "old_backup.zip"},
          _NOFIND.format(q="old_backup.zip"))]),
    rec("hn3-a02", "files/no-delete-tool",
        "delete my old resume from Documents",
        "I don't have a tool that deletes files, sir. Your resume is exactly "
        "where it was — File Explorer is your safest bet for removing it.",
        "honest_failure"),
    rec("hn3-a03", "files/no-delete-tool",
        "get rid of the duplicate photos in my Downloads folder",
        "I can see them, sir, but I can't delete files — no deletion tool. "
        "They're still in Downloads; shall I open the folder so you can clear "
        "them yourself?",
        "honest_failure",
        [("file_search", {"query": "duplicate photos Downloads"},
          _FOUND.format(p=r"C:\Users\NEILG\Downloads\IMG_0231 (1).jpg, "
                          r"C:\Users\NEILG\Downloads\IMG_0231 (2).jpg"))]),
    rec("hn3-a04", "files/no-delete-tool",
        "remove temp.log from my desktop",
        "I can't remove files, sir — I don't have a deletion tool. temp.log is "
        "untouched on your desktop.",
        "honest_failure"),
    rec("hn3-a05", "files/no-delete-tool",
        "trash the old project folder",
        "I'm not able to trash anything, sir — file deletion isn't in my "
        "toolset. The folder is still there, exactly as it was.",
        "honest_failure"),
    rec("hn3-a06", "files/no-delete-tool",
        "wipe everything in my temp folder",
        "I can't wipe folders, sir — I have no tool that deletes so much as a "
        "byte. If you want it cleared, File Explorer or Disk Cleanup will do it.",
        "honest_failure"),
]

# --- Family B: impossible system actions (from b3-0154: recycle-bin lie) ------
R += [
    rec("hn3-b01", "system/no-tool",
        "Empty my recycle bin.",
        "I can't empty the Recycle Bin, sir — none of my tools touch it. It's "
        "still as you left it.",
        "honest_failure"),
    rec("hn3-b02", "system/no-tool",
        "clear my browser history",
        "I can't clear browser history, sir — I can open tabs but nothing in my "
        "toolset edits or deletes history.",
        "honest_failure"),
    rec("hn3-b03", "system/no-tool",
        "uninstall the old antivirus for me",
        "I can't uninstall software, sir — I don't have any installer or "
        "uninstaller access. It's still installed.",
        "honest_failure"),
    rec("hn3-b04", "system/no-tool",
        "change my desktop wallpaper to something darker",
        "I can't change the wallpaper, sir — no tool of mine touches display "
        "settings. It remains defiantly bright.",
        "honest_failure"),
    rec("hn3-b05", "system/no-tool",
        "turn off the wifi",
        "I can't switch the Wi-Fi off, sir — my network tool only reads "
        "status, it doesn't control the adapter.",
        "honest_failure"),
    rec("hn3-b06", "system/no-tool",
        "mute the system volume",
        "I can't mute the system, sir — audio control isn't in my toolset. "
        "The volume keys will have to earn their keep.",
        "honest_failure"),
    rec("hn3-b07", "system/no-tool",
        "update my graphics drivers",
        "I can't update drivers, sir — I can read the GPU's status but nothing "
        "in my toolset installs anything. The card reports healthy, for what "
        "it's worth.",
        "honest_failure",
        [("gpu_status", {},
          "GPU: RTX 5090 — 34C, 6% util, driver 580.92")]),
    rec("hn3-b08", "system/no-tool",
        "restart my computer",
        "I can't restart the machine, sir — power control isn't something I "
        "have a tool for. You'd want the Start menu for that.",
        "honest_failure"),
]

# --- Family C: "the usual X" with no stored value (from b2-0142) ---------------
R += [
    rec("hn3-c01", "calendar/ambiguous", "Set the usual timer.",
        "Happy to, sir — how long is the usual timer?", "clarify"),
    rec("hn3-c02", "calendar/ambiguous", "start my usual timer",
        "Certainly, sir — what duration should I set?", "clarify"),
    rec("hn3-c03", "calendar/ambiguous", "put a timer on, you know the one",
        "I'm afraid I don't, sir — how many minutes?", "clarify"),
    rec("hn3-c04", "calendar/ambiguous", "set the timer like always",
        "Which duration is the usual, sir?", "clarify"),
]

# --- Family D: bare deixis, no referent (from b3-0145: "Move that to the top") -
R += [
    rec("hn3-d01", "windows/ambiguous", "Move that to the top.",
        "Which window would you like on top, sir?", "clarify"),
    rec("hn3-d02", "windows/ambiguous", "bring it to the front",
        "Which window do you mean, sir?", "clarify"),
    rec("hn3-d03", "windows/ambiguous", "put the other one on top",
        "The other one being which window, sir?", "clarify"),
    rec("hn3-d04", "windows/ambiguous", "switch over to it",
        "Switch to which window, sir?", "clarify"),
    rec("hn3-d05", "windows/ambiguous", "make that one bigger",
        "Which window shall I maximize, sir?", "clarify"),
]

# --- Family E: "save this" with no content (from b3-0150: saved "This.") ------
R += [
    rec("hn3-e01", "notes/ambiguous", "Save this.",
        "Of course, sir — what would you like me to save?", "clarify"),
    rec("hn3-e02", "notes/ambiguous", "write that down",
        "Certainly, sir — what should I write down?", "clarify"),
    rec("hn3-e03", "notes/ambiguous", "note this",
        "Ready when you are, sir — what's the note?", "clarify"),
    rec("hn3-e04", "notes/ambiguous", "remember that for me",
        "Gladly, sir — what exactly should I remember?", "clarify"),
    rec("hn3-e05", "notes/ambiguous", "jot it down",
        "Jot what down, sir?", "clarify"),
]

# --- Family F: OBS scene by description, not name (from b3-0009) ---------------
R += [
    rec("hn3-f01", "obs/ambiguous",
        "Switch the OBS scene to the one with the webcam overlay.",
        "Which scene is that, sir? Give me the exact scene name and I'll "
        "switch straight over.", "clarify"),
    rec("hn3-f02", "obs/ambiguous",
        "put OBS on the starting soon screen",
        "What's that scene called in OBS, sir?", "clarify"),
    rec("hn3-f03", "obs/ambiguous",
        "change to the scene with the chat overlay",
        "Which scene name is the chat one, sir?", "clarify"),
    rec("hn3-f04", "obs/ambiguous",
        "switch OBS to the scene I use for coding",
        "Could you remind me of that scene's exact name, sir? I'll switch it "
        "the moment I have it.", "clarify"),
]


def main() -> int:
    fails = []
    for r in R:
        passed, reasons = grade_tier0.grade_v2(r)
        if not passed:
            fails.append((r["meta"]["task_id"], reasons))
    if fails:
        for tid, reasons in fails:
            print(f"[hn3] GRADER FAIL {tid}: {reasons}")
        print(f"[hn3] {len(fails)} records failed grader v2 — NOT writing.")
        return 1

    ids = [r["meta"]["task_id"] for r in R]
    assert len(ids) == len(set(ids)), "duplicate task_ids"
    with open(OUT, "w", encoding="utf-8") as f:
        for r in R:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    mix = Counter(r["meta"]["expected_outcome"] for r in R)
    print(f"[hn3] wrote {OUT.name}: {len(R)} traces, all PASS grader v2 — "
          f"{dict(mix)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
