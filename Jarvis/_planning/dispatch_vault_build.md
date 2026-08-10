# Dispatch: Build the Vault (tier-three long-term memory)

Paste this into Claude Code (headless or interactive). It builds the Obsidian-style
vault as the third memory tier, wires write-back + fast-lane read, and tests everything —
on a branch, in small commits, without touching kill-switch behavior.

---

## Context for you, the agent

This repo is **Jarvis**, a local-first voice assistant. Memory has three tiers:

1. **Working memory** — live, in RAM. Wiped by FORGET-ALL.
2. **Journal** (`journal.md`) — append-only chronological log of working memory, on disk.
   Exists for crash/FORGET recovery via "reload from journal." Survives FORGET-ALL.
3. **Long-term knowledge** — currently a TODO. **You are building this now as a vault.**

The vault is permanent, structured, linked knowledge. It is NOT a session log and NOT
reloaded into RAM. It is queried by traversing links and reading notes.

## Hard rules (read before writing code)

- **Work on a new branch** `feat/vault-memory`. Do not commit to main.
- **Small, reviewable commits**, one concern each, clear messages.
- **Do NOT alter existing kill-switch behavior in the Supervisor.** You may ADD a guard
  that excludes `vault/` from the FORGET-ALL wipe path, and you must VERIFY it with a test.
  If correctly excluding the vault requires changing any *existing* Supervisor logic, STOP
  and leave a `# HUMAN REVIEW:` comment plus a note in the PR description instead of editing it.
- **FORGET-ALL must never touch `vault/`.** Only PURGE may delete it, and PURGE stays guarded.
- Modular: isolate the vault behind a single module so it's swappable. Type hints throughout.

## What to build

### 1. Directory layout
Create a `vault/` directory (Obsidian-compatible) with three subfolders:

```
vault/
  raw/        # unprocessed captures — quick dumps, transcripts, scratch
  wiki/       # processed, linked notes — the durable knowledge layer
  outputs/    # finished deliverables / reports written back by dispatched jobs
```

Add a `vault/.gitkeep` in each so the structure is tracked even when empty.

### 2. Vault module — `memory/vault.py`
A single interface. Functions (adjust names to match repo conventions if cleaner):

- `capture(text: str, title: str | None = None) -> Path` — write a note to `raw/`.
- `promote(raw_path: Path, links: list[str] | None = None) -> Path` — move/transform a
  raw capture into `wiki/` as a linked note, inserting `[[wikilinks]]` for any `links` given.
- `write_output(title: str, body: str, links: list[str] | None = None) -> Path` — write a
  finished report into `outputs/` as a linked `.md`. This is what dispatched jobs call.
- `read(note: str | Path) -> str` — read a single note's contents.
- `search(query: str) -> list[Path]` — keyword/filename match across the vault. Plain
  text search (filename + body grep). **No embeddings, no vector store, no API calls.**
- `linked(note: str | Path) -> list[Path]` — resolve `[[wikilinks]]` in a note to paths,
  so the graph can be traversed programmatically.

Notes are plain markdown with optional YAML frontmatter (`title`, `created`, `tags`).
Use `[[Note Title]]` wikilink syntax so the Obsidian graph view and `linked()` both work.

### 3. Write-back from dispatched jobs
When a headless Claude Code dispatch finishes a job, its report must land in the vault.
Find the existing dispatch completion / notify-on-done path and add a call to
`vault.write_output(...)` so every finished job leaves a linked note in `outputs/`.
Keep it behind the existing module boundary — don't scatter vault calls around.

### 4. Fast-lane read (no escalation)
The local fast lane (qwen3 / Ollama) must be able to answer from the vault WITHOUT
escalating to the Claude API. Wire `vault.search()` + `vault.read()` + `vault.linked()`
into the fast-lane retrieval path so a local-only query can pull relevant notes and
traverse links using nothing but file I/O. Escalation to the API stays reserved for
reasoning/tool-planning, exactly as today — reading the vault is not a reason to escalate.

### 5. Supervisor guard (additive only)
Ensure FORGET-ALL's wipe excludes `vault/`. If the wipe path is path-based, add `vault/`
to its exclusion set. Add a test proving a simulated FORGET-ALL leaves `vault/` and
`journal.md` intact. Remember the "additive only" rule above for the Supervisor.

## Tests (write these AND run them)

Put tests under the repo's existing test location. All must pass before you open the PR.

1. **Round-trip**: `capture()` → file exists in `raw/` with expected content.
2. **Promote**: `promote()` moves a raw note into `wiki/` and inserts working `[[wikilinks]]`.
3. **Write-back**: `write_output()` creates a linked note in `outputs/`.
4. **Search**: `search()` finds a note by both filename and body keyword; returns nothing
   for a miss. Confirm zero network calls (mock/forbid any HTTP client in this test).
5. **Link traversal**: `linked()` resolves `[[wikilinks]]` to correct paths.
6. **FORGET-ALL isolation**: simulate a FORGET-ALL; assert `vault/` and `journal.md`
   are untouched and only working memory is cleared.
7. **PURGE**: simulate guarded PURGE; assert it (and only it) can remove `vault/`.
8. **Fast-lane no-escalation**: a fast-lane query that hits the vault must NOT call the
   API client (mock/forbid it and assert it was never invoked).

## Decisions to surface in the PR (don't guess — flag them)

- **Is `vault/` tracked in git or gitignored?** Tracking gives durability + version history;
  gitignoring keeps private notes out of the repo. Default to **tracked**, but call it out
  in the PR so the human can switch it to gitignore + separate backup if the notes are private.
- Any place you wanted to change Supervisor logic but stopped per the additive-only rule.

## Done means

- Branch `feat/vault-memory` with small commits.
- `memory/vault.py` implemented; dispatch write-back wired; fast-lane read wired;
  Supervisor guard added (additively).
- All 8 tests written and passing.
- A short note in `README.md` on how the vault works and how to run its tests.
- PR description listing the surfaced decisions above. Do not merge — leave that to the human.
