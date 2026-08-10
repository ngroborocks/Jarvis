"""
Reminders (Productivity batch).

A durable reminder list kept in the vault as an Obsidian checklist,
`vault/reminders.md` (REUSES `memory/vault.VAULT_DIR`, same root as tasks/notes).
Append, list, and tick-off — never silent-deletes — so add/list are safe in
`_SAFE_TOOLS`.

## Scope: storing now; proactive FIRING is deferred

This skill records and reads reminders today. **Firing a reminder at a time**
(a spoken/desktop alert when it's due) needs a Supervisor-owned timer; editing
`supervisor.py` is OUT OF SCOPE (hard rule), so the alarm half is a flagged TODO,
not built. The time phrase ("tomorrow 9am") is stored verbatim with the reminder
so nothing is lost when the timer is wired later. In the vault (FORGET-protected)
reminders survive FORGET-ALL.

Every failure (I/O error, empty text, nothing due) returns an explicit spoken
line — never a silent empty, never an uncaught traceback.
"""

from datetime import datetime

from memory import vault
from tools import registry


def _file():
    return vault.VAULT_DIR / "reminders.md"


def reminder_add(text: str) -> str:
    """Store a reminder (with any time phrase kept verbatim)."""
    text = (text or "").strip()
    if not text:
        return "What should I remind you about, sir?"
    stamp = datetime.now().strftime("%Y-%m-%d")
    try:
        vault.VAULT_DIR.mkdir(parents=True, exist_ok=True)
        with _file().open("a", encoding="utf-8") as f:
            f.write(f"- [ ] {text}  (added {stamp})\n")
    except OSError as e:
        raise registry.ToolError(
            f"I couldn't save that reminder, sir: {e}") from e
    return ("Saved, sir. Note I'll keep it on your list but I can't yet alert you "
            "at a set time — that part isn't wired.")


def reminder_list(_: str | None = None) -> str:
    """List open (un-ticked) reminders."""
    path = _file()
    if not path.exists():
        return "You have no reminders, sir."
    try:
        open_items = [ln.strip()[6:].strip()
                      for ln in path.read_text(encoding="utf-8").splitlines()
                      if ln.strip().startswith("- [ ]")]
    except OSError as e:
        raise registry.ToolError(
            f"I couldn't read your reminders, sir: {e}") from e
    if not open_items:
        return "You have no open reminders, sir."
    body = "; ".join(open_items)
    return f"You have {len(open_items)} reminder(s), sir: {body}"


registry.register("reminder_add", reminder_add,
                  description="Store a reminder in the vault (alerting at a time "
                              "is not yet wired).")
registry.register("reminder_list", reminder_list,
                  description="List Neil's open reminders from the vault.")
