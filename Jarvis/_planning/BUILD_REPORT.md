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
