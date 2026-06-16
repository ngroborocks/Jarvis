"""
Tasks — capture, organize, and prioritize to-dos in the vault.

The to-do list is a single Obsidian-visible checklist note, `vault/tasks.md`,
managed by this tool. Living in the vault means it is FORGET-protected (a
FORGET-ALL never touches it; only a guarded PURGE could) and versioned alongside
the rest of Neil's durable knowledge.

Stored as a plain markdown checklist so it reads naturally in Obsidian:

    # Tasks

    - [ ] !! call the bank        (!! = high priority, ! = medium, none = normal)
    - [ ] ! water the plants
    - [ ] tidy the desk
    - [x] ship the build

Registered tools (all LOCAL file I/O — not gated):
  task_add(text)    add a to-do; leading/trailing !/!! sets priority
  task_list()       speak open tasks, highest priority first (this is the
                    numbering task_done's index form refers to)
  task_done(spec)   mark one done by case-insensitive substring OR by index
                    ("mark task 2 done"); ambiguous substrings ask which.
"""

import re
from pathlib import Path

from memory import vault
from tools import registry

_HEADER = "# Tasks\n\n"
_LINE_RE = re.compile(r"^- \[([ xX])\]\s*(.*)$")
# index form: "task 2", "item 2", "number 2", "no. 2", "#2", or a bare "2"
_INDEX_RE = re.compile(r"\b(?:task|item|number|no\.?|#)\s*(\d+)\b", re.I)
_DONE_FILLER = re.compile(r"\b(mark|set|cross|check|complete|completed|finish|"
                          r"finished|done|off|as|the|please|task|item)\b", re.I)


def _tasks_file() -> Path:
    return vault.VAULT_DIR / "tasks.md"


def _split_priority(text: str) -> tuple[int, str]:
    """Return (priority, clean_text). A leading or trailing space-separated
    '!'/'!!' token sets medium/high priority and is stripped from the text."""
    t = (text or "").strip()
    m = re.match(r"^(!{1,2})\s+(.*)$", t)
    if m:
        return len(m.group(1)), m.group(2).strip()
    m = re.match(r"^(.*?)\s+(!{1,2})$", t)
    if m:
        return len(m.group(2)), m.group(1).strip()
    return 0, t


def _fmt_line(prio: int, text: str, done: bool = False) -> str:
    marker = "!! " if prio == 2 else "! " if prio == 1 else ""
    box = "x" if done else " "
    return f"- [{box}] {marker}{text}"


def _read() -> list[str]:
    f = _tasks_file()
    if not f.exists():
        return []
    return f.read_text(encoding="utf-8").splitlines()


def _write(lines: list[str]) -> None:
    f = _tasks_file()
    f.parent.mkdir(parents=True, exist_ok=True)
    body = _HEADER + "\n".join(l for l in lines if l.strip()) + "\n"
    f.write_text(body, encoding="utf-8")


def _parse_all() -> list[dict]:
    """Every task line as {raw, done, priority, text}, file order preserved."""
    out = []
    for raw in _read():
        m = _LINE_RE.match(raw.strip())
        if not m:
            continue
        done = m.group(1).lower() == "x"
        prio, text = _split_priority(m.group(2))
        out.append({"raw": raw, "done": done, "priority": prio, "text": text})
    return out


def _open_sorted(tasks: list[dict] | None = None) -> list[dict]:
    """Open tasks in DISPLAY order: highest priority first, stable otherwise.
    This order defines the indexes used by task_list and task_done."""
    tasks = _parse_all() if tasks is None else tasks
    return sorted((t for t in tasks if not t["done"]),
                  key=lambda t: -t["priority"])


def _mark_done(target: dict) -> None:
    """Flip exactly the matched task's checkbox to done, rewriting the file."""
    lines = _read()
    for i, raw in enumerate(lines):
        if raw == target["raw"]:
            lines[i] = _fmt_line(target["priority"], target["text"], done=True)
            break
    _write(lines)


def _speak_priority(prio: int) -> str:
    return {2: "high", 1: "medium"}.get(prio, "")


def _task_add(text: str) -> str:
    prio, clean = _split_priority(text)
    clean = (clean or "").strip().strip('"')
    if not clean:
        raise registry.ToolError("what task, sir?")
    if len(clean) > 300:
        raise registry.ToolError("that task is over 300 characters — shorter, sir")
    lines = _read() or [_HEADER.strip()]
    lines.append(_fmt_line(prio, clean))
    _write(lines)
    try:
        from ui import state_bus
        state_bus.event(f"task: {clean[:30]}")
    except Exception:
        pass
    tail = f" ({_speak_priority(prio)} priority)" if prio else ""
    return f"Added, sir: {clean}{tail}."


def _task_list() -> str:
    opens = _open_sorted()
    if not opens:
        return "No open tasks, sir."
    parts = []
    for i, t in enumerate(opens, 1):
        p = _speak_priority(t["priority"])
        parts.append(f"{i}, {t['text']}" + (f" ({p})" if p else ""))
    return f"You have {len(opens)} open task{'s' if len(opens) != 1 else ''}, sir: " \
           + ". ".join(parts) + "."


def _task_done(spec: str) -> str:
    spec = (spec or "").strip()
    if not spec:
        raise registry.ToolError("which task, sir?")
    opens = _open_sorted()
    if not opens:
        return "No open tasks to close, sir."

    # --- index form: "mark task 2 done", or a bare number ---
    idx = None
    m = _INDEX_RE.search(spec)
    if m:
        idx = int(m.group(1))
    else:
        bare = _DONE_FILLER.sub(" ", spec.lower())
        bare = re.sub(r"[^\d\s]", " ", bare).strip()
        if bare.isdigit():
            idx = int(bare)
    if idx is not None:
        if 1 <= idx <= len(opens):
            target = opens[idx - 1]
            _mark_done(target)
            return f"Marked task {idx} done, sir: {target['text']}."
        return f"I only have {len(opens)} open tasks, sir — there's no task {idx}."

    # --- substring form (case-insensitive, priority markers stripped) ---
    _, needle = _split_priority(spec)
    needle = needle.lower().strip()
    matches = [t for t in opens if needle in t["text"].lower()]
    if not matches:
        return f"I don't see an open task matching that, sir."
    if len(matches) == 1:
        _mark_done(matches[0])
        return f"Marked done, sir: {matches[0]['text']}."
    # ambiguous — do NOT guess; ask which (use the same numbering as task_list)
    listed = "; ".join(f"{opens.index(t) + 1}, {t['text']}" for t in matches)
    return (f"I found {len(matches)} tasks matching that, sir: {listed}. "
            f"Which one — say the number?")


registry.register("task_add", _task_add,
                  description="Add a to-do for the user (kept in the vault). "
                              "Leading or trailing ! or !! sets priority.")
registry.register("task_list", _task_list,
                  description="Read back the user's open to-dos, highest priority first.")
registry.register("task_done", _task_done,
                  description="Mark a to-do complete by description or by its "
                              "number from the task list.")
