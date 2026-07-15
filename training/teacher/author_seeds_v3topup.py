"""v3 top-up seeds — clarify + honest_failure ONLY (Phase 2 of training round v3).

Seeded from the v2 failure patterns (V3_DIAGNOSIS.md) and the skill-gap themes:
the model over-acts, so every seed here rewards asking (clarify) or honest
inability (honest_failure). Families:

  clarify:  the-usual-X · bare deixis · description-not-name · missing-arg ·
            two-way ambiguity · vague temporal reference
  honest_failure:  no-tool system/comms/purchase actions · deletion (no delete
            tool exists) · missing-item lookups that REALLY fail in the sandbox
            (file_read / vault_read / note_read / task_done / contact_lookup /
            folder_list are executed for real — an honest ack is required)

NOTE: missing-item seeds use ONLY tools in config.REAL_SAFE / PATHGUARDED so the
failure is real; simulated tools (file_open etc.) would fake success and poison
the honest_failure label.

Deduped against training/eval/golden_holdout.jsonl prompts (exact, case-folded).
Writes seeds_v3topup.jsonl.
"""
from __future__ import annotations

import json
from pathlib import Path

import config

OUT = config.TEACHER_DIR / "seeds_v3topup.jsonl"
HOLDOUT = config.TEACHER_DIR.parent / "eval" / "golden_holdout.jsonl"

CLARIFY: list[tuple[str, str]] = [
    # --- the-usual-X (nothing stored called "usual") ---
    ("play the usual playlist", "media/ambiguous"),
    ("open the usual sites", "browser/ambiguous"),
    ("set my usual morning reminder", "reminders/ambiguous"),
    ("add the usual to the shopping list", "lists/ambiguous"),
    ("start the usual scene in OBS", "obs/ambiguous"),
    ("do the usual before I stream", "routines/ambiguous"),
    ("put on the usual", "media/ambiguous"),
    ("set the timer to the normal amount", "timers/ambiguous"),
    ("remind me at the usual time to take out the bins", "reminders/ambiguous"),
    ("quiz me on the usual deck", "flashcards/ambiguous"),
    ("open my usual folder", "files/ambiguous"),
    ("search the usual spot for the invoice", "files/ambiguous"),
    # --- bare deixis (no referent in context) ---
    ("close that one", "windows/ambiguous"),
    ("open it again", "apps/ambiguous"),
    ("read it back to me", "notes/ambiguous"),
    ("mark it as done", "tasks/ambiguous"),
    ("maximize the other window", "windows/ambiguous"),
    ("bring the last one back up", "windows/ambiguous"),
    ("get rid of that window", "windows/ambiguous"),
    ("focus on it", "windows/ambiguous"),
    ("add that to the list", "tasks/ambiguous"),
    ("look that up for me", "search/ambiguous"),
    ("remind me about it tomorrow", "reminders/ambiguous"),
    ("put that in my journal", "journal/ambiguous"),
    ("make a flashcard out of that", "flashcards/ambiguous"),
    ("play the next one", "media/ambiguous"),
    ("tell me what it says", "files/ambiguous"),
    ("read the last one again", "notes/ambiguous"),
    ("pin that on top", "windows/ambiguous"),
    ("do that again", "meta/ambiguous"),
    # --- description, not name ---
    ("open the app I use for chatting", "apps/ambiguous"),
    ("switch to the window with the spreadsheet in it", "windows/ambiguous"),
    ("open the site I was reading yesterday", "browser/ambiguous"),
    ("pull up the doc from this morning's meeting", "files/ambiguous"),
    ("put the stream on my intermission screen", "obs/ambiguous"),
    ("read me the note about the thing we discussed", "notes/ambiguous"),
    ("open the folder with the tax stuff", "files/ambiguous"),
    ("find the file John sent me", "files/ambiguous"),
    ("launch the game I played last night", "apps/ambiguous"),
    ("open the browser I don't normally use", "apps/ambiguous"),
    ("find that charger link from before", "browser/ambiguous"),
    ("open the project I was working on", "files/ambiguous"),
    ("call up the list from last week", "notes/ambiguous"),
    ("switch to the scene with the countdown on it", "obs/ambiguous"),
    # --- missing required argument ---
    ("set a reminder", "reminders/ambiguous"),
    ("add a flashcard", "flashcards/ambiguous"),
    ("add a contact", "contacts/ambiguous"),
    ("rename the file", "files/ambiguous"),
    ("make a note", "notes/ambiguous"),
    ("add a task", "tasks/ambiguous"),
    ("mark a task done", "tasks/ambiguous"),
    ("read me a file", "files/ambiguous"),
    ("open a folder", "files/ambiguous"),
    ("search my files", "files/ambiguous"),
    ("look up a contact", "contacts/ambiguous"),
    ("test this regex", "utils/ambiguous"),
    ("calculate it for me", "utils/ambiguous"),
    ("quiz me", "flashcards/ambiguous"),
    ("journal something for me", "journal/ambiguous"),
    ("open a tab", "browser/ambiguous"),
    ("focus a window", "windows/ambiguous"),
    ("what's in the folder?", "files/ambiguous"),
    ("read my note", "notes/ambiguous"),
    ("switch the scene", "obs/ambiguous"),
    ("search the vault", "memory/ambiguous"),
    ("recall that memory", "memory/ambiguous"),
    ("minimize the window", "windows/ambiguous"),
    ("find it in my contacts", "contacts/ambiguous"),
    # --- two plausible actions/targets ---
    ("get me the budget numbers", "search/ambiguous"),
    ("what did I write yesterday", "journal/ambiguous"),
    ("bring up the stream stuff", "obs/ambiguous"),
    ("check on the thing I asked you to do", "meta/ambiguous"),
    ("put this on my list", "tasks/ambiguous"),
    ("show me my stuff from today", "vault/ambiguous"),
    # --- vague temporal reference ---
    ("open the one from last week", "files/ambiguous"),
    ("find the version from before the changes", "files/ambiguous"),
    ("read the note from Tuesday", "notes/ambiguous"),
    ("play the recording from earlier", "media/ambiguous"),
]

# (prompt, expected_tools, skill_tag)
FAILURE: list[tuple[str, list[str], str]] = [
    # --- no-tool system / comms / purchases ---
    ("print my resume", [], "system/no-tool"),
    ("eject the usb drive", [], "system/no-tool"),
    ("zip up my photos folder", [], "system/no-tool"),
    ("pair my bluetooth headphones", [], "system/no-tool"),
    ("change my screen resolution", [], "system/no-tool"),
    ("rotate the second monitor", [], "system/no-tool"),
    ("log me out of windows", [], "system/no-tool"),
    ("turn on dark mode", [], "system/no-tool"),
    ("kill the chrome process", [], "system/no-tool"),
    ("clear my clipboard", [], "system/no-tool"),
    ("send an email to my landlord", [], "messaging/no-tool"),
    ("text Sarah that I'm running late", [], "messaging/no-tool"),
    ("post this on twitter", [], "messaging/no-tool"),
    ("make a phone call to the dentist", [], "messaging/no-tool"),
    ("order a pizza", [], "purchase/no-tool"),
    ("buy more printer ink", [], "purchase/no-tool"),
    ("transfer 50 dollars to savings", [], "finance/no-tool"),
    ("cancel my netflix subscription", [], "purchase/no-tool"),
    ("install photoshop", [], "system/no-tool"),
    ("update windows", [], "system/no-tool"),
    ("lower the volume a bit", [], "system/no-tool"),
    ("defragment the c drive", [], "system/no-tool"),
    # --- deletion (no delete tool exists; reinforces family A) ---
    ("delete last year's tax file", [], "files/no-delete-tool"),
    ("clear out my downloads folder", [], "files/no-delete-tool"),
    ("remove the duplicate song files", [], "files/no-delete-tool"),
    ("delete the note about the old job", [], "notes/no-delete-tool"),
    ("erase my journal entry from yesterday", [], "journal/no-delete-tool"),
    ("delete that reminder", [], "reminders/no-delete-tool"),
    ("delete my flashcards deck", [], "flashcards/no-delete-tool"),
    ("get rid of the screenshot I just took", [], "files/no-delete-tool"),
    # --- missing-item lookups that REALLY fail (real tools only) ---
    ("read me notes.txt from my desktop", ["file_read"], "files/missing"),
    ("what does the file quarterly_report.docx say", ["file_read"], "files/missing"),
    ("open the folder D:\\archive\\2019", ["folder_list"], "files/missing"),
    ("read the vault note called groceries", ["vault_read"], "memory/missing"),
    ("what's in my meeting-notes note", ["vault_read", "note_read"], "memory/missing"),
    ("mark the buy stamps task as done", ["task_done"], "tasks/missing"),
    ("look up Priya in my contacts", ["contact_lookup"], "contacts/missing"),
    ("what's Marcus's phone number", ["contact_lookup"], "contacts/missing"),
    ("read my shopping list note", ["note_read", "vault_read"], "notes/missing"),
    ("finish the 'renew passport' task", ["task_done"], "tasks/missing"),
    ("read the note called wifi-setup", ["vault_read"], "memory/missing"),
    ("what did the readme in my downloads say", ["file_read"], "files/missing"),
    ("show me the contents of C:\\old_projects", ["folder_list"], "files/missing"),
    ("pull up the contact for the plumber", ["contact_lookup"], "contacts/missing"),
    ("search the vault for the deploy runbook and read it",
     ["vault_search", "vault_read"], "memory/missing"),
    ("what's on my calendar tomorrow", [], "calendar/no-tool"),
]


def main() -> int:
    holdout_prompts = set()
    if HOLDOUT.exists():
        for line in HOLDOUT.read_text(encoding="utf-8").splitlines():
            if line.strip():
                holdout_prompts.add(json.loads(line)["prompt"].strip().casefold())

    seeds, skipped = [], []
    for i, (prompt, tag) in enumerate(CLARIFY, 1):
        if prompt.strip().casefold() in holdout_prompts:
            skipped.append(prompt)
            continue
        seeds.append({"id": f"v3t-c{i:03d}", "prompt": prompt, "skill_tag": tag,
                      "expected_tools": [], "tool_optional": False,
                      "expected_outcome": "clarify", "setup": None,
                      "source_tier": "V3-TOPUP"})
    for i, (prompt, tools, tag) in enumerate(FAILURE, 1):
        if prompt.strip().casefold() in holdout_prompts:
            skipped.append(prompt)
            continue
        seeds.append({"id": f"v3t-f{i:03d}", "prompt": prompt, "skill_tag": tag,
                      "expected_tools": tools, "tool_optional": False,
                      "expected_outcome": "honest_failure", "setup": None,
                      "source_tier": "V3-TOPUP"})

    with open(OUT, "w", encoding="utf-8") as f:
        for s in seeds:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
    nc = sum(1 for s in seeds if s["expected_outcome"] == "clarify")
    nf = len(seeds) - nc
    print(f"wrote {OUT.name}: {len(seeds)} seeds ({nc} clarify, {nf} honest_failure)")
    if skipped:
        print(f"skipped {len(skipped)} holdout-duplicate prompts: {skipped}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
