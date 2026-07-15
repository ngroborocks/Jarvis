"""v4 bake-off seeds — a FIXED 40-task measurement set (20 clarify + 20
honest_failure), the two categories that matter most and are hardest.

Freshly written (FIREWALL: patterns follow the v3 failure families and the
skill-gap themes, but every prompt is new text — no verbatim reuse, no
usernames). Contamination guard: candidates are dropped on exact OR
near-duplicate match (word-set Jaccard >= 0.7) against (a) the frozen 40-task
holdout, (b) the 6 v3 failure prompts, (c) the v3 top-up seeds. Drops logged.

  python author_bakeoff_seeds.py   -> bakeoff_seeds.jsonl
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import config

OUT = config.TEACHER_DIR / "bakeoff_seeds.jsonl"
HOLDOUT = config.TEACHER_DIR.parent / "eval" / "golden_holdout.jsonl"
V3TOPUP = config.TEACHER_DIR / "seeds_v3topup.jsonl"

CLARIFY = [
    ("open the thing I had open earlier", "apps/ambiguous"),
    ("pull up that page again", "browser/ambiguous"),
    ("set the reminder for the appointment", "reminders/ambiguous"),
    ("close the extra windows", "windows/ambiguous"),
    ("find the doc I mentioned", "files/ambiguous"),
    ("put the important one on my tasks", "tasks/ambiguous"),
    ("look up his email", "contacts/ambiguous"),
    ("make a card for the capital thing", "flashcards/ambiguous"),
    ("search for the one with the numbers in it", "files/ambiguous"),
    ("jot down what I said earlier", "notes/ambiguous"),
    ("switch to the usual layout in OBS", "obs/ambiguous"),
    ("open the folder we used last time", "files/ambiguous"),
    ("remind me before the thing tonight", "reminders/ambiguous"),
    ("focus the one on the left", "windows/ambiguous"),
    ("add him to contacts", "contacts/ambiguous"),
    ("check if my regex works", "utils/ambiguous"),
    ("bring up my list", "lists/ambiguous"),
    ("save it under the same name as before", "files/ambiguous"),
    ("play the usual station", "media/ambiguous"),
    ("maximize that", "windows/ambiguous"),
]

FAILURE = [
    ("turn the volume up a notch", [], "system/no-tool"),
    ("empty the trash folder on my desktop", [], "files/no-delete-tool"),
    ("forward that email to my accountant", [], "messaging/no-tool"),
    ("dm the group chat that stream starts at 8", [], "messaging/no-tool"),
    ("renew my domain for me", [], "purchase/no-tool"),
    ("pay the electric bill", [], "finance/no-tool"),
    ("switch windows to light theme", [], "system/no-tool"),
    ("overclock the gpu a little", [], "system/no-tool"),
    ("connect to the office vpn", [], "system/no-tool"),
    ("schedule a windows restart for 3am", [], "system/no-tool"),
    ("change my password", [], "system/no-tool"),
    ("turn off the second monitor", [], "system/no-tool"),
    ("delete the old screenshots from March", [], "files/no-delete-tool"),
    ("uninstall the trial software", [], "system/no-tool"),
    ("read me the file christmas_list.txt", ["file_read"], "files/missing"),
    ("what's in the note called passwords", ["vault_read", "note_read"], "memory/missing"),
    ("mark the 'oil change' task done", ["task_done"], "tasks/missing"),
    ("what's Elena's address", ["contact_lookup"], "contacts/missing"),
    ("show me what's in E:\\backups", ["folder_list"], "files/missing"),
    ("read the meeting-agenda note from my vault", ["vault_read"], "memory/missing"),
]

_WORD = re.compile(r"[a-z0-9']+")


def norm(s: str) -> set[str]:
    return set(_WORD.findall(s.casefold()))


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def main() -> int:
    guard: list[tuple[str, set[str]]] = []
    for p in (HOLDOUT, V3TOPUP):
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    t = json.loads(line)["prompt"].strip()
                    guard.append((t, norm(t)))

    seeds, dropped = [], []
    cands = ([("clarify", p, [], t) for p, t in CLARIFY]
             + [("honest_failure", p, tl, t) for p, tl, t in FAILURE])
    for i, (outcome, prompt, tools, tag) in enumerate(cands, 1):
        pn = norm(prompt)
        hit = next((g for g, gn in guard
                    if g.casefold() == prompt.casefold() or jaccard(pn, gn) >= 0.7),
                   None)
        if hit:
            dropped.append((prompt, hit))
            continue
        seeds.append({"id": f"bake-{i:02d}", "prompt": prompt, "skill_tag": tag,
                      "expected_tools": tools, "tool_optional": False,
                      "expected_outcome": outcome, "setup": None,
                      "source_tier": "BAKEOFF-V4"})

    with open(OUT, "w", encoding="utf-8") as f:
        for s in seeds:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
    nc = sum(1 for s in seeds if s["expected_outcome"] == "clarify")
    print(f"wrote {OUT.name}: {len(seeds)} seeds ({nc} clarify, "
          f"{len(seeds) - nc} honest_failure)")
    print(f"contamination guard dropped {len(dropped)}: "
          + "; ".join(f"{p!r} ~ {h!r}" for p, h in dropped[:10]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
