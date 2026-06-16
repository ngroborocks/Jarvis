# Build Report — Vault + Skills (`feat/vault-and-skills`)

Status: **COMPLETE** — both jobs finished, all new tests passing, nothing merged
or pushed. Ran unattended to the end; no hard-stop condition was hit.

Branch: `feat/vault-and-skills` (off `main`). Project lives under `Jarvis/`
(the git root is one level up at `Desktop/Jarvis`).

---

## 1. What got built

### Job 1 — The Vault (tier-three long-term memory)

- **`vault/` tree** — `raw/ wiki/ outputs/`, each with a tracked `.gitkeep`.
- **`memory/vault.py`** — one swappable module, pure local file I/O (no
  embeddings, no network, no API):
  - `capture(text, title=None)` → note in `raw/`
  - `promote(raw_path, links=None)` → moves a raw note into `wiki/`, inserting
    working `[[wikilinks]]`
  - `write_output(title, body, links=None)` → linked report in `outputs/`
  - `read`, `search` (filename + body), `linked` (resolve `[[wikilinks]]`)
  - `recall(query)` → fast-lane retrieval (search + read + traverse links)
  - `purge(*, confirm=False)` → the **only** path allowed to delete the vault
  - Markdown + simple YAML frontmatter; root overridable via `JARVIS_VAULT_DIR`.
- **`memory/forget_guard.py`** — additive, declarative registry of paths a
  FORGET-ALL must never wipe (`vault/`, `journal.md`, `skills/`) +
  `is_forget_protected()` / `assert_forget_safe()`. Not imported by any existing
  kill-switch code, so it changes no behavior — it just makes the guarantee
  explicit and testable.
- **Dispatch write-back** — `agents/dispatch.py::_run()` now lands every finished
  headless job as a linked note in `vault/outputs/` (best-effort, behind the
  vault module boundary; a vault failure can't break a completed job). One call
  site covers both dispatch callers (voice loop + taskboard).
- **Fast-lane read, no escalation** — `tools/vault_tools.py` registers
  `vault_search` / `vault_read` / `vault_recall` as **local, ungated, file-only**
  tools (added to `tools/bootstrap.py` and the local agent's `_SAFE_TOOLS`), so
  the local model answers from the vault without spending the Claude budget.

### Job 1 addition — Working-memory budget

- **`brain/memory_budget.py`** — caps the in-RAM conversation. On overflow it
  summarizes the oldest turns with the local model (qwen3/Ollama) into
  `vault/raw/` via `capture()`, then drops them; **falls back to plain
  truncation if the local model is unavailable** so a summary failure never
  blocks the trim. Touches only `messages[]` and `vault/raw/` — never
  `journal.md` or the rest of the vault.
- Wired additively: invoked once per turn from `voice/loop.py`; reuses
  `llm.messages` / `llm._mem_lock` **without editing `brain/llm.py`**.
- Collaborators (summarizer, capture fn, lock) are injectable for testing.

### Job 2 — Skill scaffolding

- **86 skill stubs** across **15 branches** under
  `skills/<branch>/<skill>/SKILL.md` — YAML frontmatter (`name`, catalog
  one-liner `description`) + body intent + `## TODO`. Stubs only; no skill logic.
- **16 info-only skills** (medical, legal, finance/money, health, security) carry
  the limit in their `description` **and** a `## Boundaries` section.
- **`skills/registry.py`** — minimal loader (no prior loader existed): walks the
  tree, parses frontmatter, lazy-loads bodies; `discover()/names()/branches()/get()`.

---

## 2. Test results

Run from `Jarvis/` with the venv interpreter (`.venv\Scripts\python.exe`):

| Suite | Result |
|---|---|
| `tests.test_vault` | **8/8 PASS** (round-trip, promote+wikilinks, write_output, search+zero-network, link traversal, FORGET-ALL isolation, guarded PURGE, fast-lane no-escalation) |
| `tests.test_working_memory` | **3/3 PASS** (under-cap no-op, summarize→`vault/raw/`, truncation fallback) |
| `tests.test_skills` | **5/5 PASS** (discovers all 86, exact per-branch counts, valid frontmatter, lazy-load, boundary guardrails) |
| `tests.test_phase3a` (existing) | **PASS with provider keys cleared.** With the real `.env` it fails ONLY at `test_ai_search_gated_and_no_key`, which asserts *no* `GEMINI_API_KEY` — but your real `.env` has one. **Pre-existing / environmental, not a regression** (my changes don't touch `ai_search`/config; the bootstrap test that now imports `vault_tools` passes). |

No pytest in the venv, so tests follow the repo's existing plain
`python -m tests.<name>` + assert style.

---

## 3. Vault: tracked vs gitignored — recommendation

**Recommendation: keep the vault TRACKED in git (the current default).** Gives
durability + version history for your knowledge base, and the structure is
already tracked via `.gitkeep`.

**Switch to gitignored if the notes will be private**, since runtime-created
notes under `vault/` would otherwise be committable. To do that: add `vault/` to
`.gitignore`, set `JARVIS_VAULT_DIR` to a folder outside the repo, and back that
folder up separately. **Flagged for your decision — left tracked for now.**

---

## 4. Per-branch skill count (86 total, 15 branches)

| Branch | Count | Branch | Count |
|---|---|---|---|
| expert-knowledge | 9 | entertainment | 4 |
| development | 11 | health-wellness | 5 |
| system-control | 8 | learning | 5 |
| communication | 5 | travel-local | 3 |
| information | 6 | security-privacy | 4 |
| content-creative | 8 | money-ops | 3 |
| productivity | 7 | meta | 6 |
| home-iot | 2 | **TOTAL** | **86** |

**Boundaries (16):** finance-markets, legal-reference, medical-reference
(expert-knowledge); stocks-watch (information); all 5 health-wellness; all 4
security-privacy; all 3 money-ops.

---

## 5. Working-memory cap default

**`JARVIS_WORKING_MEM_MAX_TURNS = 20`** turns (a turn = one user+assistant pair).
Tunable via env (documented in `.env.example`); `cap()` reads it at runtime.
Chosen as a generous-but-bounded default for a voice assistant — enough context
for a long conversation without overflowing the local model.

---

## 6. HUMAN REVIEW flags / things to know

- **No `# HUMAN REVIEW:` stops were needed.** The additive-only rule was honored
  with zero edits to `supervisor.py`, `killswitch.py`, or `brain/llm.py` (verified
  against the full branch diff).
- **Why no Supervisor edit was required:** the existing FORGET-ALL path is
  `killswitch.do_forget()` → `llm.forget()` → `del messages[1:]` — a pure in-RAM
  wipe that does **no filesystem I/O**, so the vault/journal were already safe by
  construction. The guard module + the FORGET-ALL isolation test make that
  explicit and regression-proof rather than editing the kill path.
- **PURGE did not exist in code** (only described in the docs). Implemented it as
  the additive, guarded `vault.purge(confirm=True)` — new code, no kill-switch
  changes. If you want PURGE wired to a hotkey/Supervisor switch later, that's a
  separate, deliberate change for human review.
- **Design choice — summary re-insertion:** on a summarize-trim, a single compact
  summary message is re-inserted at the front of working memory (after the
  persona) so the model keeps compressed context; the truncation fallback inserts
  nothing (the journal already holds every exchange). Noted here in case you'd
  prefer summarize-and-drop-entirely.
- **Decisions surfaced, not guessed:** vault tracked-vs-gitignored (§3) and the
  fact that the existing FORGET needed no Supervisor change (above).

## 7. Not done (by instruction)

- **No merge, no push.** Everything is on `feat/vault-and-skills` for your review.

---

## 8. Commits on the branch

```
skills: scaffold 86-skill tree + minimal registry + discovery test
vault+wm: tests (8 vault + 3 working-memory) + README note
memory: working-memory budget (summarize to vault/raw or truncate)
vault: wire dispatch write-back + fast-lane read tools
vault: tier-three memory module + dir tree + FORGET guard
```
