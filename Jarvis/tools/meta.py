"""
Meta / self-management tools (Meta batch).

Read-only introspection over Jarvis's own state, all REUSING existing modules —
no new state, no network, no spend. Safe for the local model (`_SAFE_TOOLS`):

- `dispatch_status()` — Claude job + task-board state + budget (agents/*).
- `skill_list(query)` — the skill catalogue (skills/registry.py).
- `usage_report()`  — today's activity (memory/thoughts) + catalogue size.
- `self_check()`    — system/GPU health (tools/sysinfo) + tools loaded + model up.
- `vault_review()`  — vault note counts + recent raw captures (memory/vault).

Heavy collaborators are imported lazily and every failure returns an explicit
spoken line — never a silent empty, never an uncaught traceback.
"""

from tools import registry


# --- dispatch-manager --------------------------------------------------------
def dispatch_status(_: str | None = None) -> str:
    """Spoken Claude-job + task-board + budget status."""
    parts = []
    try:
        from agents import dispatch
        parts.append(dispatch.status_text())
    except Exception:
        pass
    try:
        from agents import taskboard
        parts.append(taskboard.board_text())
    except Exception:
        pass
    try:
        from agents import budget
        parts.append(f"Budget: {budget.spent_today():.2f} spent, "
                     f"{budget.remaining():.2f} of the daily cap remaining, sir.")
    except Exception:
        pass
    if not parts:
        return "I can't read the dispatch state right now, sir."
    return " ".join(p for p in parts if p)


# --- skill-manager -----------------------------------------------------------
def skill_list(query: str | None = None) -> str:
    """List skills (optionally filtered) from the catalogue."""
    try:
        from skills import registry as sk
        disc = sk.discover()
    except Exception as e:
        raise registry.ToolError(f"I couldn't read the skill catalogue, sir: {e}") from e
    if not disc:
        return "I have no skills registered, sir."
    q = (query or "").strip().lower()
    if q:
        hits = [s for s in disc.values()
                if q in s.name.lower() or q in s.description.lower()
                or q in s.branch.lower()]
        if not hits:
            return f"I don't have a skill matching {query!r}, sir."
        hits = hits[:8]
        body = "; ".join(f"{s.name} ({s.branch})" for s in hits)
        return f"{len(hits)} matching skill(s), sir: {body}."
    try:
        branches = sk.branches()
    except Exception:
        branches = {}
    summary = ", ".join(f"{b}: {len(v)}" for b, v in sorted(branches.items()))
    return (f"I have {len(disc)} skills across {len(branches)} branches, sir: "
            f"{summary}.")


# --- usage-report ------------------------------------------------------------
def usage_report(_: str | None = None) -> str:
    """Today's activity plus catalogue size."""
    bits = []
    try:
        from brain import thoughts
        bits.append(thoughts.summarize_today())
    except Exception:
        pass
    try:
        from skills import registry as sk
        bits.append(f"{len(sk.discover())} skills are registered.")
    except Exception:
        pass
    bits.append(f"{len(registry.names())} tools are loaded, sir.")
    return " ".join(b for b in bits if b) or "Nothing to report yet, sir."


# --- self-diagnostics --------------------------------------------------------
def _ollama_reachable() -> bool:
    try:
        import ollama
        ollama.list()
        return True
    except Exception:
        return False


def self_check(_: str | None = None) -> str:
    """Health roll-up: system, GPU, tool count, local model reachability."""
    parts = []
    try:
        from tools import sysinfo
        parts.append(sysinfo.system_stats())
        parts.append(sysinfo.gpu_status())
    except Exception:
        pass
    parts.append(f"{len(registry.names())} tools loaded.")
    parts.append("Local model is up, sir." if _ollama_reachable()
                 else "Heads up, sir — I can't reach the local model.")
    return " ".join(p for p in parts if p)


# --- memory-curator (read-only review; promote is a deferred write) ----------
def vault_review(_: str | None = None) -> str:
    """Summarise the vault: note counts + recent raw captures (read-only)."""
    try:
        from memory import vault
        raw = sorted(vault.raw_dir().glob("*.md"))
        wiki = list(vault.wiki_dir().glob("*.md"))
        outs = list(vault.outputs_dir().glob("*.md"))
    except Exception as e:
        raise registry.ToolError(f"I couldn't read the vault, sir: {e}") from e
    if not (raw or wiki or outs):
        return "The vault is empty, sir — nothing captured yet."
    recent = "; ".join(p.stem for p in raw[-5:]) if raw else "none"
    return (f"Vault, sir: {len(raw)} raw, {len(wiki)} wiki, {len(outs)} outputs. "
            f"Recent raw notes: {recent}. "
            f"(Promoting raw notes into the wiki is a curation step I can do on "
            f"your say-so.)")


for _name, _fn, _desc in (
    ("dispatch_status", dispatch_status, "Status of background dispatched Claude "
     "coding jobs + the task board + the JOB dollar-budget/spend cap. Use this for "
     "'how much have I spent' and 'any jobs running'. NOT for app-usage counts."),
    ("skill_list", skill_list, "List/search the skill catalogue (read-only)."),
    ("usage_report", usage_report, "Count of TODAY'S assistant activity (turns/notes "
     "logged) + skill-catalogue size. NOT dollar spend and NOT job status — for "
     "budget/jobs use dispatch_status."),
    ("self_check", self_check, "System/GPU/tools/model health roll-up (read-only)."),
    ("vault_review", vault_review, "Summarise the vault's notes (read-only)."),
):
    registry.register(_name, _fn, description=_desc)
