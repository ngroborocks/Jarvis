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

---

# Flesh-out Report — Skills (`feat/flesh-skills`, off main)

Turning the stub skills into working skills, one branch per batch. Stops between
batches for review. No edits to `supervisor.py` / `killswitch.py` / `brain/llm.py`.

## Batch 1 — Productivity: `notes`, `tasks` (vault-backed)  — COMPLETE

### What was built
- **`notes` repointed to the vault.** `tools/notes.py` now captures into
  `vault/raw/` (tagged `note`) via `vault.capture(...)` instead of
  `~/Documents/jarvis_notes.md`. Tool names (`note_add`/`note_read`) and voice
  triggers unchanged.
  - **Migration (no data orphaned):** on first use, an existing
    `~/Documents/jarvis_notes.md` is imported into the vault as one `note`-tagged
    capture, then renamed to `jarvis_notes.md.bak`. Idempotent; clean no-op if absent.
- **`tasks` — new `tools/tasks.py`.** A single Obsidian checklist note,
  `vault/tasks.md`, with `task_add` (priority via `!`/`!!`), `task_list`
  (priority-ordered; its numbering is the index for done), and `task_done`:
  - case-insensitive **substring** match (priority markers stripped) — one match closes it;
  - **index** form ("mark task 2 done" / bare number);
  - **ambiguous** substring → reads the candidates and asks which (marks nothing).
- **`vault.capture` extended** with an optional `tags` param (additive; default
  `['raw']` unchanged) so notes can be `note`-tagged.
- **Wiring:** registered both modules in `tools/bootstrap.py`; added
  `task_add/task_list/task_done` to `brain/agent.py` `_SAFE_TOOLS`/`_ARG_NAME`;
  added a tasks voice fast-path in `voice/loop.py` mirroring notes.
- **`skills/registry.py`** extended (additive) to parse an optional `tools:`
  frontmatter field; `notes`/`tasks` SKILL.md bodies fleshed out (intent, tools,
  triggers, FORGET-ALL behavior) with `tools:` linking to their registry tools.

### Files
- Added: `tools/tasks.py`, `tests/test_skills_productivity.py`
- Changed: `tools/notes.py` (repoint+migrate), `memory/vault.py` (tags param),
  `tools/bootstrap.py`, `brain/agent.py`, `voice/loop.py`, `skills/registry.py`,
  `skills/productivity/notes/SKILL.md`, `skills/productivity/tasks/SKILL.md`

### Tests
- `tests.test_skills_productivity` — **9/9 PASS**: notes migration→vault (+.bak,
  idempotent), no-op-when-absent, note add/read round-trip, task priority order,
  task_done single-substring, multiple-match ambiguity, index form, bare-number
  + no-match, and skill↔tool wiring.
- Regressions all green: `test_skills` 5/5, `test_vault` 8/8,
  `test_working_memory` 3/3, `test_phase3a` (provider keys cleared).

### FORGET-ALL decision (condition #3) — **needs your sign-off**
**Notes and tasks SURVIVE a FORGET-ALL; working memory does not.** Both live in
the vault (`vault/raw/` and `vault/tasks.md`), which is FORGET-protected
(`memory/forget_guard.py`). FORGET-ALL only wipes the in-RAM conversation, never
the vault — so it clears what Jarvis was *talking about* but keeps captured notes
and the to-do list. Only a guarded PURGE removes the vault. Achieved purely via
storage location (no kill-switch logic was touched). Documented in both SKILL.md
files. **If you'd rather notes be wiped by FORGET-ALL, say so and I'll move note
captures out of the protected vault.**

## Batch 2 — Information: `news`, `weather`, `daily-brief`  — COMPLETE

### What was built
- **`weather` — new `tools/weather.py`.** Current conditions + today's high/low +
  rain chance via **Open-Meteo (free, keyless, stdlib urllib)**: geocode → fetch →
  WMO-code description. **Gated** (network); reached only via the explicit voice
  fast-path (`allow_gated=True`). Location = spoken place, else `WEATHER_LOCATION`.
- **`news` — new `tools/news.py`.** Short brief by topic, **reusing** the existing
  DuckDuckGo fetcher in `tools/websearch.py` (no new dependency, no key).
  **Gated**; topic = spoken, else `NEWS_TOPICS`, else general headlines.
- **`daily-brief` — reuses the Phase-7 briefing**, not a reimplementation.
  `tools/daily_brief.py` exposes `daily_brief()` → `copilot.briefing.briefing()`.
  Added **`tasks`/`weather`/`news` source collectors** to `copilot/sources.py`:
  tasks is local/always-on (reads `vault/tasks.md`); weather/news are **opt-in**
  (only fetch when `WEATHER_LOCATION`/`NEWS_TOPICS` are set) so the always-on /
  scheduled briefing makes **no surprise network calls**.

### Gating (rule #6) — how external calls are fenced
- `weather` and `news` are registered `gated=True` and are **NOT** in the agent's
  free tool list. They run only via explicit voice triggers that set
  `allow_gated=True` (same mechanism as `web_search`).
- The briefing's network sources are opt-in via env, i.e. user-consented.
- `daily_brief` itself is ungated (read-only assembly) — consistent with the
  existing voice-triggered briefing.

### Files
- Added: `tools/weather.py`, `tools/news.py`, `tools/daily_brief.py`,
  `tests/test_skills_information.py`
- Changed: `copilot/sources.py` (3 collectors), `tools/bootstrap.py`,
  `brain/agent.py` (`daily_brief` in `_SAFE_TOOLS`), `voice/loop.py`
  (weather/news fast-paths + handlers), `.env.example`
  (`WEATHER_LOCATION`/`NEWS_TOPICS`), and the three SKILL.md files.

### Tests
- `tests.test_skills_information` — **8/8 PASS** (all offline; fetchers
  monkeypatched): weather formatting, weather gated + opt-in run, weather
  location resolution, news gated + topic resolution, tasks source reads the
  vault, weather/news sources are opt-in, daily_brief composes the briefing, and
  skill↔tool wiring.
- Regressions green: `test_skills_productivity` 9/9, `test_skills` 5/5,
  `test_vault` 8/8, `test_working_memory` 3/3, `test_phase3a` (keys cleared).

### Notes / flags
- No edits to `supervisor.py` / `killswitch.py` / `brain/llm.py`.
- `news`'s DuckDuckGo instant-answers are thin for true headlines — flagged in the
  SKILL.md TODO (could swap in the `ddgs` package later). No `## Boundaries` here
  (none of these are the info-only medical/legal/finance/health/security set).
- `Jarvis/handoff.md` still carries the pre-existing, non-mine working-tree edit —
  left untouched again (not staged/committed/reverted).

## Batch 3 — Communication: `email-triage`, `calendar` (Google, read-only)  — COMPLETE

### What was built
- Refactored `copilot/google_workspace.py` to expose structured
  `unread_messages()` + `upcoming_events()` (the single Google boundary);
  `email_summary`/`calendar_today` now build on them (behavior preserved).
- `tools/gmail.py` — gated `email_triage` (summarize + flag **priority** mail:
  VIP sender from `EMAIL_VIP`, or urgent subject keyword) + plain `email_brief`.
- `tools/gcal.py` — gated `calendar_brief` (today's upcoming events).
- Voice fast-paths' *connected* branches route through the gated registry tools
  (`allow_gated=True`); the not-connected branches still open a browser tab.
- Read-only by Phase 7 rule; sending/scheduling left as confirm-gated TODOs.

### Tests — `tests.test_skills_communication` 7/7 PASS (offline; gw mocked):
triage flags VIP+urgent, nothing-urgent list, empty inbox, gated, not-connected
degrade, calendar gated+delegates, skill↔tool wiring.

### Deferred (write scope): send email, create/reschedule events.

## Batch 4 — Development: 11 skills (dispatch lane + offline regex)  — COMPLETE

### What was built
- `tools/devjobs.py`:
  - `code_dispatch(prompt)` — **gated**, the HYBRID heavy lane; reuses
    `agents/dispatch.py` (budget cap + rule-#8 workdir guard + vault write-back
    already enforced there). Backs 8 skills: coding-general, debugging,
    code-review, testing, devops, api-integration, database, tech-docs. NOT in
    `_SAFE_TOOLS`; fires only via the explicit "Claude, …" trigger.
  - `regex_test(spec)` — **local/offline** stdlib-`re` sandbox (`PATTERN ||| TEXT`).
    Added to `_SAFE_TOOLS` + `_ARG_NAME`. Backs `regex`.
- `web-scraping` reuses existing `browser_tab` + gated `web_search` (no new tool).
- `shell` — **DEFERRED** (destructive scope): documented confirm-gated TODO,
  not built unattended. No backing tool.

### Tests — `tests.test_skills_development` 11/11 PASS (offline; dispatch mocked):
regex match/no-match/invalid/empty/compile-only/registered, code_dispatch
gated/empty/delegates/surfaces-refusal/pipeline-error, skill wiring, _SAFE_TOOLS.

### Deferred (destructive scope): `shell` command execution (needs confirm gate
+ sign-off).

## Batch 5 — System-control: 8 skills (read-only telemetry + clipboard)  — COMPLETE

### What was built
- `tools/sysinfo.py` (all read-only, in `_SAFE_TOOLS`): `system_stats` (psutil
  CPU/RAM/disk), `gpu_status` (nvidia-smi), `process_list` (psutil top-by-mem).
  Back system-monitor, gpu-manager, process-control.
- `tools/clipboard.py` (pyperclip): `clipboard_read` (in `_SAFE_TOOLS`) +
  `clipboard_set` (NOT in `_SAFE_TOOLS` — overwrites clipboard, explicit only).
- Reuse-only skills: file-ops (`file_search/read/open`, `folder_list`),
  screen-read (`screen_capture/describe`), input-automation
  (`screen_click/type/press/scroll`).
- **DEFERRED (destructive):** `backup` (file writes) and process **kill**
  (process-control reads only); `file-ops` delete/move also deferred. All flagged
  as confirm-gated TODOs, not built.

### Tests — `tests.test_skills_system` 10/10 PASS (offline; deps mocked):
sysinfo missing-dep / no-smi / query-error / happy, clipboard missing /
round-trip / empty / backend-error, _SAFE_TOOLS gating, skill wiring.

## Batch 6 — Content-creative: 8 skills (translate + transcribe + smart lane) — COMPLETE

### What was built
- `tools/translate.py` — `translate(spec)` ('TEXT to LANGUAGE'), local Ollama
  one-shot (reuses `researcher._llm` pattern; no memory, no network, no spend).
  Backs `translation`. NOT in `_SAFE_TOOLS` (no model self-recursion).
- `tools/transcribe.py` — `transcribe_file(path)`, faster-whisper (reuses
  `JARVIS_STT_MODEL`; CPU/int8 default), read-only, rule-#8 guarded. Backs
  `transcription`. NOT in `_SAFE_TOOLS` (explicit action).
- **Smart-lane skills (no backing tool, by design):** brainstorm, writing,
  editing, naming, image-prompt, video-prep — the capability is the brain/Claude
  lane; bodies fleshed, stub markers removed. (video-prep notes OBS reuse;
  image-prompt produces prompts only — no image backend wired.)

### Tests — `tests.test_skills_content` 9/9 PASS (offline; ollama + Whisper mocked):
translate parse/missing/model-down/empty, transcribe empty/protected/missing/
happy/empty-result/load-error, wiring + no-recursion.

## Batch 7 — Information (remaining 4): summarize-url + reuse + boundary  — COMPLETE

### What was built
- `tools/summarize_url.py` — `summarize_url(url)`, **gated**: reuses
  `researcher._fetch_url`/`_strip_html` + local one-shot model. Backs
  `summarize-url`. NOT in `_SAFE_TOOLS`.
- `web-search` reuses the existing gated `web_search`; `monitoring` reuses
  `web_search`+`summarize_url` for on-demand checks.
- `stocks-watch` kept **info-only**: tightened `## Boundaries` to finance
  (no buy/sell/hold, no sizing, no price prediction, no trades).

### Deferred: `monitoring` scheduled/proactive alerts (needs a Supervisor-owned
timer — not edited, hard rule). On-demand checks work now.

### Tests — `tests.test_skills_info2` 6/6 PASS (offline; fetch+model mocked):
summarize gated/happy/no-url/fetch-error/empty-page/model-down/empty-summary,
wiring + finance boundary.

## Batch 8 — Productivity (remaining 4): journaling + reminders + reuse  — COMPLETE

### What was built
- `tools/journaling.py` — `journal_add`/`journal_read`, dated journal in
  `vault/journal-entries.md` (reuses `vault.VAULT_DIR`). Append/read, in
  `_SAFE_TOOLS`. FORGET-protected (survives FORGET-ALL).
- `tools/reminders.py` — `reminder_add`/`reminder_list`, Obsidian checklist in
  `vault/reminders.md`. In `_SAFE_TOOLS`. Time phrase stored verbatim.
- `planning` reuses `task_add`/`task_list` + the step-planner (smart lane).
- `focus` smart-lane doc.

### Deferred (need a Supervisor-owned timer — supervisor.py not edited, hard rule):
reminder **timed alerts** (storage/list work now; `reminder_add` says so aloud)
and `focus` **pomodoro timer**.

### Tests — `tests.test_skills_productivity2` 4/4 PASS (offline; temp vault):
journaling empty/roundtrip/vault-durable, reminders empty/roundtrip/honest-defer,
wiring + _SAFE_TOOLS.

## Batch 9 — Learning: 5 skills (flashcards + reuse)  — COMPLETE

### What was built
- `tools/flashcards.py` — `flashcard_add`/`flashcard_quiz`, deck in
  `vault/flashcards.md` (reuses `vault.VAULT_DIR`). In `_SAFE_TOOLS`,
  FORGET-protected.
- Reuse-only skills: `language-learning` (`translate` + `flashcard_add`),
  `skill-tracker` (`journal_add` + `vault_recall`), `explainer`/`tutor`
  (`vault_recall` + research-lane RAG via `learning/researcher`).

### Tests — `tests.test_skills_learning` 4/4 PASS (offline; temp vault):
empty deck, add validation (empty/one-sided), two-spec-form add + quiz, wiring.

## Batch 10 — Meta: 6 skills (read-only self-introspection)  — COMPLETE

### What was built
- `tools/meta.py` (all read-only, in `_SAFE_TOOLS`): `dispatch_status`
  (reuses agents/dispatch+taskboard+budget), `skill_list` (skills/registry),
  `usage_report` (memory/thoughts + counts), `self_check` (sysinfo + tool count +
  ollama probe), `vault_review` (vault note counts).
- `routine-builder` reuses the existing `routines/engine.py` (no new tool).
- **Deferred (write):** `memory-curator` promote (raw→wiki moves a file) →
  confirm-gated TODO; review half works now.

### Tests — `tests.test_skills_meta` 6/6 PASS (offline; ollama probe stubbed):
skill_list summary/search/no-match, usage_report, self_check up/down,
dispatch_status, vault_review empty/populated, wiring + _SAFE_TOOLS.

## Batch 11 — Entertainment: 4 skills (reuse-only)  — COMPLETE

### What was built
No new tools — all reuse: `streaming-control` (`obs_start_stream/stop/scene`),
`gaming` + `music` (`app_open`), `recommendations` (gated `web_search` + smart
lane). Rule #2 (no input into Valorant) documented on streaming-control.

### Deferred (external account, need keys): Steam Web API library/playtime
(`STEAM_API_KEY`); Spotify playback (`SPOTIFY_CLIENT_ID/SECRET` + OAuth). Both
documented as gated TODOs; launching the apps works today.

### Tests — `tests.test_skills_entertainment` 3/3 PASS (offline):
wiring resolves, search gated + rule #2, Steam/Spotify add-ons not built.

## Batch 12 — Communication (remaining 3): contacts + reuse  — COMPLETE

### What was built
- `tools/contacts.py` — `contact_add`/`contact_lookup`, vault address book
  (`vault/contacts.md`). In `_SAFE_TOOLS`, FORGET-protected. Backs `contacts`.
- `meeting-notes` reuses `note_add`/`note_read` + `transcribe_file`.
- `messaging` reuses `app_open`; **sending DEFERRED** (external account write —
  needs per-platform keys + confirm gate).

### Tests — `tests.test_skills_comm2` 3/3 PASS (offline; temp vault):
contact validation/empty-lookup, roundtrip/no-match, wiring + deferred send.

## Batch 13 — Expert-knowledge: 9 skills (3 info-only + 6 knowledge + calc) — COMPLETE

### What was built
- `tools/calculate.py` — `calculate(expr)`, **safe AST arithmetic (no `eval`)**,
  offline, in `_SAFE_TOOLS`. Backs `math`.
- **Info-only Boundaries tightened to domain:** `finance-markets` (no buy/sell/
  hold, no sizing/prediction, no trades), `legal-reference` (no case-specific
  counsel, not solicitor-client), `medical-reference` (no diagnosis/dosing, points
  to emergency services).
- **Open knowledge (smart lane + research RAG + gated search):** economics,
  geopolitics, history, philosophy, `science-research` (reuses gated
  `summarize_url`+`web_search`).

### Tests — `tests.test_skills_expert` 5/5 PASS (offline):
calculator arithmetic + failure/no-eval safety + _SAFE_TOOLS, domain boundaries,
wiring.

## Batch 14 — Health-wellness: 5 skills (info-only, tightened)  — COMPLETE
fitness, nutrition, sleep, symptom-log, medication-tracker. All **information-
only**, no action tool; Boundaries tightened per domain (no clinical advice /
diagnosis / prescribing / dosing; severe symptoms → emergency services; defer to
clinicians). Logging is via the existing `journaling`/`notes` tools (Neil's own
data). Tests — `tests.test_skills_health` 1/1 PASS.

## Batch 15 — Security-privacy: 4 skills (defensive, info-only)  — COMPLETE
password-hygiene, privacy-audit, backup-verify, update-check. All **defensive,
information-only**: no offensive actions, no handling real secrets (rule #3), no
touching the Jarvis folder (rule #8). Actual WRITES (perform backup, auto-install
updates) are **deferred** to the confirm-gated system-control skills. Tests —
`tests.test_skills_security` 1/1 PASS.

## Batch 16 — Money-ops: 3 skills (info/organization only)  — COMPLETE
expense-report, invoicing, subscription-audit. All **information/organization
only**, not financial/tax advice; **no money movement** — sending invoices,
charging, and cancelling subscriptions are **deferred** external WRITE actions
(Neil's confirmed action). Tests — `tests.test_skills_money` 1/1 PASS.

## Batch 17 — Travel-local: 3 skills (reuse-only)  — COMPLETE
- `maps-local` (`browser_tab` + gated `web_search`), `booking-research` (gated
  `web_search` + `summarize_url`, **research only** — booking deferred),
  `trip-planning` (gated `web_search` + `task_add` itinerary). No new tools.
- Tests — `tests.test_skills_travel` 1/1 PASS.

## Batch 18 — Home-IoT: 2 skills  — COMPLETE
- `tools/netinfo.py` — `network_info()`, read-only hostname+local-IP (stdlib
  socket, no traffic/scanning), in `_SAFE_TOOLS`. Backs `network`.
- `smart-home` **DEFERRED**: device control is an external write needing a hub
  integration + confirm gate — not built.
- Tests — `tests.test_skills_home` 3/3 PASS (incl. no-IP failure path).

---

# Flesh-out COMPLETE — all 15 branches done

All 86 skills are now fleshed (no `Status: stub` markers remain). New per-batch
tests all green; existing suites stay green. **Deferred (write/destructive, need
sign-off):** shell exec; process kill; file delete/move; backup; reminder timed
alerts; focus pomodoro timer; monitoring scheduled alerts; memory-curator
vault-promote; messaging send; booking; smart-home control; invoicing send;
subscription cancel; plus optional keyed add-ons (Steam, Spotify, Google
Contacts sync, Discord). No edits to `supervisor.py` / `killswitch.py` /
`brain/llm.py` in any batch.
# Build Report — Tool Honesty (`feat/tool-honesty`, off `feat/brain-dispatch`)

Fixes two live-session root problems: tools reporting SUCCESS when they FAILED,
and app resolution failing to find real installed apps. Fix the tools + the
truthfulness, not the model. All work is additive in `tools/` + `dispatch/` +
`tests/`; no protected file touched.

## Commit log (this branch)

```
628411d fix(dispatch): unique dispatch_log timestamps so miss-flag marks the right record
c2b48a1 feat(honesty): truthful app_open + dispatch honesty wrapper (Task 1)
4e402a1 feat(appindex): real installed-apps resolution (Task 2)
682bab1 feat(verify): process-based launch verification feeding honest reporting (Task 3)
8f31069 feat(suggest): honest fallback + optional gated 'did you mean?' (Task 4)
```

## Task 1 — Truthful tool outcomes
- `app_open` no longer fakes success. The blind `start "<name>"` fallback (which
  "succeeded" even when nothing was installed) is **removed**. `app_open` only
  claims "Opening X" when `_resolve_app` returned a **real** target (a path that
  exists / an exe on PATH / an App Paths entry). An unresolved name now **fails
  honestly** ("I couldn't find an app called X installed on this machine, sir.");
  a site fallback says "the X **website**" rather than implying the app launched;
  a `start ...` shell launch (unverifiable) says "I tried … but **couldn't
  confirm** it opened."
- `dispatch/honesty.py` classifies a tool run as success / unconfirmed / failure
  and **never forwards `allow_gated`** (so it can't reach a gated tool). The
  bridge's launch path speaks the **real** outcome — a failure is reported plainly
  (and trips the loop's ask-and-learn), **never handed to the model** where false
  successes get fabricated.

## Task 2 — Real app resolution
- `tools/appindex.py` builds a friendly-name → real-exe index from **Start Menu
  `.lnk` shortcuts** (resolved via the shell) + **registry uninstall keys**
  (+ existing App Paths), cached and refreshable. Fuzzy match with app-name
  stopwords so the **brand token wins**.
- **Live verification (read-only scan):** 185 apps indexed; `riot` / `riot
  client` / `riot games launcher` → `RiotClientServices.exe`, `obs` → `obs64.exe`,
  `discord`, `chrome` all resolve; `frobnicator` → no match (honest fail). (Early
  bug found + fixed: "riot games launcher" first matched "epic games launcher" on
  the shared "games/launcher" tokens — stopwords fixed it.)
- `desktop._resolve_app` falls through to the index; the bridge routes
  "open/launch **Valorant**" → `launch_valorant` (existing tool), not generic
  `app_open`. Unresolved names fail honestly → the existing **ask-and-learn**
  remembers a user-confirmed mapping.

## Task 3 — Verification-loop diagnosis + minimal fix

**Diagnosis: the screen/vision VERIFY step is UNWIRED, not broken.**
`tools/screen._screen_describe` runs the **local qwen2.5vl via Ollama** first
(Gemini fallback) and already degrades honestly when vision is down — so the
vision model is *available* on the 5090; this is not a model-load problem. The
real cause is that `screen_describe` is **only ever called by the explicit "look
at my screen" voice trigger** (`voice/loop.py:877`). **Nothing captures a
before/after screenshot around an action and compares it** — the Computer-Control-
Loop perceive→reason→act→**VERIFY** step described in CLAUDE.md is simply not
implemented anywhere in the runtime. That is **deeper than a wiring tweak** (no
capture, no compare, no integration point exist), so per instruction it is
**documented and left, not hacked** into a half-version.

**Minimal in-scope fix:** app launches now verify via **process appearance**
(`desktop._verify_launched`, psutil, bounded ~1.5 s, `JARVIS_LAUNCH_VERIFY`
toggle) — the right verification for "did the app launch". The success claim
**depends on it where available** (process appears → "Opening"; none → "I started
X but couldn't confirm its window opened"); where unavailable it falls back to
Task-1 honest reporting. Verification only **downgrades** — a real launch is never
reported as a failure, and a failure is never upgraded.

## Task 4 — Honest "not sure" fallback (bounded)
- A failed launch reports a **fixed honest template** and **never fabricates** an
  app name. Tested explicitly (no invented "QSearch Online"-style names).
- `dispatch/app_suggest.py` (OPTIONAL, **OFF by default** via `JARVIS_APP_SUGGEST`):
  on a local-resolution failure it MAY consult the **gated** `web_search`
  (explicit `allow_gated` call, **logged** to the dispatch_log) to **suggest** the
  likely real app as a confirmation prompt. It returns **text only** — there is no
  launch path, so a web guess can **never be auto-run** without the user
  confirming. Default-off means no surprise network call.

## CHECK RESULTS
1. `git diff main..HEAD -- killswitch.py brain/ llm.py` → **EMPTY**. ✅
2. **No env/pip/torch changes.** ✅ Branch touches only `tools/`, `dispatch/`,
   `tests/` (+ `.env.example` doc on the parent branch). No `requirements.txt`,
   no torch, no pip; `.env` is gitignored and untouched by this branch.
3. **Failed `app_open` → failure; unverifiable → "couldn't confirm"; no false
   success.** ✅ `tests.test_tool_honesty` 7/7, `tests.test_verification` 5/5.
4. **Index resolves known apps; unknown fail; Valorant → launch_valorant.** ✅
   `tests.test_appindex` 5/5 (+ live 185-app scan).
5. **Verification diagnosis documented (above); minimal process-based fix applied;
   vision VERIFY flagged as unbuilt (deeper than wiring), not hacked.** ✅
6. **web_search fallback only suggests, never auto-launches; stays gated + out of
   every _SAFE_TOOLS set.** ✅ `tests.test_app_suggest` 5/5.
7. **DEFERRED tier unbuilt.** ✅ None of shell/process-kill/file-delete/backup/
   messaging/booking/smart-home/invoicing/subscription/timers/training present.

Full suite green: test_tool_honesty 7, test_appindex 5, test_verification 5,
test_app_suggest 5, test_dispatch_bridge 5, test_dispatch_router 10,
test_dispatch_missflag 6, test_dispatch_log 6, test_model_config 7, test_skills 5,
test_vault 8.

## Sample truthful outcomes
```
open OBS            -> "Opening OBS, sir."                         (resolved real exe + verified)
open notarealapp    -> "I couldn't find an app called 'notarealapp' installed on this machine, sir."
open settings       -> "I tried to open settings, sir, though I couldn't confirm it opened."  (start: unverifiable)
launch Valorant     -> routed to launch_valorant (Riot Client); honest fail if the path is misconfigured
open <unresolved>   -> honest failure (+ optional gated 'did you mean?' suggestion when JARVIS_APP_SUGGEST=1)
```

## Hard stops hit
**None.** No change touched `killswitch.py` / `brain/` / `llm.py` or kill-switch
routing; no env/pip/torch change; no deferred-tier work; no tool un-gated and
nothing gated added to `_SAFE_TOOLS` (the optional suggestion makes a deliberate,
opt-in, logged `allow_gated` call — web_search stays gated and excluded from the
safe sets); no file outside this branch's own work overwritten.

## New env knobs (all optional, safe defaults)
- `JARVIS_LAUNCH_VERIFY` (default **on**) + `JARVIS_LAUNCH_VERIFY_TIMEOUT`
  (default 1.5 s) — process-based launch verification.
- `JARVIS_APP_SUGGEST` (default **off**) — gated "did you mean?" suggestion.

---

# Build Report — Routing Fixes (`feat/routing-fixes`, off `feat/screen-routing`)

Four live-test issues, in priority order. All fixes additive in non-protected
files (`routines/`, `voice/loop.py`, `voice/tts.py`, `ui/`, `tests/`).

## Commit log (this branch)
```
cb2c46c fix(routines): routine lane never returns empty; honest results, fall-through
8d1a483 fix(routing): explicit-trigger-only search + honest account fallback
28346f3 fix(tts): edge neural voice no longer crashes on a running event loop
8e6cc9b fix(ui): robust state_bus.read() + clean overlay exit on interrupt
```

## lane=routine DIAGNOSIS (Task 1)
"Jarvis, launch Valorant" hit the seeded `valorant` routine (trigger
"launch valorant", action `launch_valorant`) and returned an EMPTY reply. Two
bugs in `routines/engine._run_actions`:
1. It only collected spoken text from `"say"` actions and **discarded every
   non-`say` tool's return value**, and it **swallowed `ToolError` to a console
   print**. So a routine whose only action is a side-effect tool (launch_valorant)
   always returned `""`; the loop treats `"" is not None` as "handled" and speaks
   nothing — tool fired (or failed) but the user got silence, no error.
2. Non-`say` tools were invoked as `registry.run(tool, **args)`, which **collides
   with `registry.run`'s own `name` parameter** (e.g. `obs_scene` whose arg is
   "name") → "multiple values for 'name'" → always raised (then swallowed).

Fix: `_run_actions` honours each tool's spoken return, reports failures HONESTLY
(never swallowed), confirms side-effect-only actions with "Done, sir.", invokes
tools POSITIONALLY (no `name` collision), and returns **None** when a routine has
no runnable actions so the command FALLS THROUGH to normal dispatch instead of
dying silently. It can never return `""`. `handle()` falls through on an
empty/no-op match.

## Task 2 — Explicit-trigger-only search
- Broadened explicit web-search triggers so bare "search X", "deep search X",
  "search for X", "look up X" reach the explicit search path (longest-prefix
  first; file-search phrasings excluded and kept in the file lane).
- "use account X" / "sign in with Y" / "log into Z" now get an HONEST capability
  reply ("I can't sign into accounts, sir") via a deterministic fast-path in the
  `is_special` guard, handled BEFORE the brain — so they never leak to the
  Gemini/cloud lane (the reported bug). web_search stays gated, out of `_SAFE_TOOLS`.
- **Flagged residual (protected, NOT touched):** the only remaining AUTO
  cloud-search escalation is `brain/agent._wants_smart_lane`, which sends long
  (≥9-word) complex non-action requests to the cloud without an explicit trigger.
  It does NOT fire for any Task-2 case (all short). Tightening it further requires
  editing the protected `brain/agent.py`, so it is surfaced for sign-off rather
  than edited or hacked around from outside the module.

## Task 3 — Edge TTS async crash
`voice/tts.py` called `asyncio.run(_edge_fetch(...))`, which raises "asyncio.run()
cannot be called from a running event loop" whenever a loop is already active —
forcing the Kokoro fallback every call. New `_run_edge_fetch` runs the coroutine
on a dedicated worker thread when a loop is already running, else takes the direct
path. Kokoro stays the offline fallback; STT and GPU assignment untouched.

## Task 4 — UI overlay state read crash
`ui/state_bus.read()` already caught `Exception` (missing/locked/partial → default)
but returned the empty idle default and the crash was a `KeyboardInterrupt`
(BaseException) landing in `open()`. Fix: read() caches the last good read and
returns LAST-KNOWN state on any file error (no flicker); a deliberate
KeyboardInterrupt is left to propagate, and the overlay run loop now guards the
per-frame read and breaks cleanly on it — Ctrl+C quits without a traceback.
Minimal, no UI redesign.

## CHECK RESULTS
1. `git diff main..HEAD -- killswitch.py brain/ llm.py` → **EMPTY**. ✅
2. **No env/pip/torch changes.** ✅ Branch touches only routines/voice/ui/tests;
   no requirements.txt, no torch, no pip; `.env` untouched.
3. **Routine lane never returns empty; "launch Valorant" triggers the launch (or
   fails honestly).** ✅ `tests.test_routine_lane` 7/7.
4. **Search fires ONLY on explicit triggers; non-search never escalates to cloud
   search.** ✅ `tests.test_search_explicit` 6/6 (use account / launch / click →
   never search; explicit search → search). Protected auto-escalator flagged above.
5. **Edge TTS no longer throws the asyncio running-loop error.** ✅
   `tests.test_tts_async` 3/3 (incl. inside-a-running-loop).
6. **UI overlay survives a missing/locked/partial state file without crashing.**
   ✅ `tests.test_state_bus_read` 5/5.
7. **DEFERRED tier unbuilt.** ✅ none present.

Full suite green: routine_lane 7, search_explicit 6, tts_async 3, state_bus_read 5,
plus all prior suites (screen_routing 6, tool_honesty 7, appindex 5, verification 5,
app_suggest 5, dispatch_bridge 5, dispatch_router 10, dispatch_log 6,
dispatch_missflag 6, model_config 7, skills 5, vault 8).

## Hard stop hit
One protected-file pressure SURFACED, not violated: fully guaranteeing "no auto
cloud-search" (Task 2) would require editing `brain/agent._wants_smart_lane`
(protected). I did NOT edit it; the Task-2 cases are covered in non-protected
code and the residual is flagged above for your sign-off. No env/pip/torch change,
no deferred-tier work, no un-gating, no protected edits.

---

# Build Report — Confirm gate + launch/stream (`feat/confirm-and-routines`)

Status: **COMPLETE** — 2 tasks, committed per task, all new tests green, nothing
merged/pushed. Branch off `feat/routing-fixes` (the integrated, live-tested tip;
nothing dispatcher-related is merged to `main` yet). Driven by live-test bugs.

## TASK 1 — Confirmation gate held + robust yes/no (SAFETY)
**Diagnosis.** The gate IS the safety mechanism, and it dropped real
confirmations. `tools/confirm.resolve` only accepted a yes/no at the START of the
utterance (`t == y or t.startswith(y + " ")`). So `"please proceed with closing"`,
`"okay proceed"` and a wake-prefixed `"Hey Jarvis, yes"` matched nothing, the held
action was discarded (`return None`), and the turn fell through to the brain —
which had no idea a close was pending and produced the garbled "Since I last
confirmed…" then lost the thread. Exactly the reported symptom.

**Fix (centralized in `confirm.py`, no `loop.py`/`brain/` change).**
- Yes/no matched as WHOLE WORDS ANYWHERE via compiled regex (`\bword\b`), so
  mid-phrase and wake-prefixed confirmations resolve.
- NEGATIVES WIN over affirmatives — a mixed/unclear reply never runs the
  destructive action (safe default).
- A genuinely ambiguous reply RE-ASKS exactly once (keeps the action pending),
  then drops it and is handled fresh — bounded, never an infinite re-ask loop.
  This works through the existing loop intercept: a non-None return is spoken and
  the next turn re-checks `pending()`; a None return drops the action and falls
  through.
- TTL expiry unchanged (45 s) so a stale yes can't fire later.
- Every staging site (window_close in the desktop lane + agent lane, browser
  close) benefits — the fix is in `resolve`, not the call sites.
- `tests.test_confirm_gate` (7): affirmatives incl. mid-phrase/wake-prefixed
  execute; `"please proceed with closing"` executes; negatives cancel; negative
  wins on mixed; ambiguous re-asks once then drops (no loop); yes-after-re-ask
  still runs; stale pending expires.

## TASK 2 — launch != stream; Twitch real channel
**Diagnosis.** The seeded `valorant` routine chained `open_twitch_chat` onto
`launch_valorant`, so "launch Valorant" also opened Twitch. And the chat URL
default was the literal placeholder `…/popout/CHANNEL/chat`. The live
`routines.json` (gitignored) still held the buggy routine, so changing the seed
alone wouldn't fix the running system.

**Fix.**
- `_DEFAULTS`: `valorant` = launch ONLY; new `stream-valorant` (trigger "stream
  valorant") = the `start_stream` chain (game + OBS + Twitch chat).
- `seed_defaults()` now REPAIRS only the EXACT known-bad signature
  (`[launch_valorant, open_twitch_chat]`) → launch-only, so a user-customized
  routine is never clobbered. Runs at supervisor startup; idempotent. The live
  `routines.json` was also repaired in place so it's correct without waiting.
- Twitch URL sourced from `JARVIS_TWITCH_CHANNEL` (never hardcoded) via
  `config.twitch_chat_url()`; a leftover `CHANNEL` override is treated as
  unconfigured. `open_twitch_chat` FAILS HONESTLY ("no Twitch channel configured,
  sir") instead of opening a dead placeholder. `.env.example` updated.
- `tests.test_launch_vs_stream` (6): launch-only; stream chain; launch≠stream
  match; buggy seed migrated but user edits preserved; honest failure when
  unconfigured; URL built from channel + placeholder ignored.

## CHECK RESULTS
1. This branch's two commits touch ONLY `tools/`, `routines/`, `tests/`,
   `.env.example` — **no `brain/`/`llm.py`/`killswitch.py` edits** (verified
   `git diff HEAD~2..HEAD`). ✅  (The full `main..HEAD` range still includes the
   inherited, unmerged routing-fixes dispatcher stack — not this branch's work.)
2. **No env/pip/torch changes.** ✅ No requirements/torch/pip; `.env` untouched
   (only `.env.example` doc).
3. **Confirm gate holds + resolves robustly; no infinite re-ask.** ✅
   `tests.test_confirm_gate` 7/7.
4. **launch != stream; Twitch uses real channel, fails honestly if unset; no
   "CHANNEL" placeholder.** ✅ `tests.test_launch_vs_stream` 6/6.
5. **Gated tools stay gated & out of `_SAFE_TOOLS`.** ✅ unchanged.
6. **DEFERRED tier unbuilt; no file delete/move added.** ✅
7. **No regression** in `test_routine_lane` (7/7). Pre-existing `test_phase3a`
   failure is ENV-ONLY (asserts no `GEMINI_API_KEY`, but `.env` has one) and is
   not touched by this branch.

## Not done / flagged
- The `start_stream` chain's per-step honesty (verify each step before the next)
  is **TASK 3 of `feat/clicking-and-chains`**, deliberately NOT done here (no new
  scope). `open_twitch_chat` now fails honestly, which the chain reports as a
  failed step.
- Live hardware test still pending (offline-tested only, like the rest of the
  stack).

## Hard stop hit
None. No protected-file edits, no env/pip/torch, no un-gating, no deferred-tier.
