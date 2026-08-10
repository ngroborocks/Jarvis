# SCOPE_AUDIT — v6 narrowed scope vs. what is actually in the repo

**Date:** 2026-08-09 · **Branch:** `audit/scope-v6` · **Mode:** READ-ONLY recon.
Nothing outside the three report files was touched. No training or eval was run.

Verified against the working tree at `fix/v5-resume-wiring` plus the unmerged
branches listed in §4. Every "EXISTS" claim below cites a file and, where it
matters, a line. Tool counts were measured by importing the real registry, not
read off documentation.

---

## 0. Ground truth: the numbers

The brief said "80 tools, 47 model-callable". Measured live
(`tools.bootstrap.register_all()` + `import dispatch.log`):

| Count | Value | Source |
|---|---|---|
| Tools registered at runtime | **83** | `registry.names()` |
| Gated (rule #6, explicit trigger only) | **9** | `ai_search`, `calendar_brief`, `code_dispatch`, `email_brief`, `email_triage`, `news`, `summarize_url`, `weather`, `web_search` |
| Model-callable to the local brain | **48** | `brain/agent.py:33` `_SAFE_TOOLS` — all 48 resolve, none missing |
| Schemas offered on a search-intent turn | **51** | `_schemas(True)` adds `web_search` / `ask_grok` / `ask_gemini` |
| Dispatcher safe set | **50** | `dispatch/safe_tools.py:26` = 48 + 2 log tools (both excluded from model-facing) |
| **Teacher / eval tool schema** | **47** | `training/teacher/harness.py` `TOOL_ARG` |

**The 47 vs 48 gap is a real finding, not a rounding error.** The runtime brain
can call `screen_locate`; the teacher harness and therefore `run_eval.py` never
offer it. Every trained and every evaluated brain to date has been graded on a
schema that does not contain the one tool the v6 perception scope is built
around. This holds on the v5 branch too — `TOOL_ARG` there is still 47.

**35 registered tools are NOT model-callable.** Most are deliberate (gated
search, `launch_app` arbitrary command lines, `inject_*`). Three are almost
certainly accidental and directly block scope items 5-8:

- `screen_type`, `screen_press`, `screen_scroll` — registered in
  `tools/screen_control.py:371-376`, absent from `_SAFE_TOOLS`. The brain has
  eyes (`screen_describe`, `screen_locate`) and one hand (`screen_click`) but
  cannot type, press Enter, or scroll. `agents/planner.py:58` reaches them
  directly through the honesty gate, bypassing `_SAFE_TOOLS` — which is why the
  planner prototype can drive a screen and the always-on lane cannot.
- `index_lookup` / `index_refresh` — the fast filename index is invisible to the
  model (scope item 2).

---

## 1. Scope × status matrix

Legend: **EXISTS** = works today, reachable from the live voice lane ·
**PARTIAL** = mechanism present but blocked, dormant, or too narrow ·
**MISSING** = no implementation.

### Item 1 — Open ANY installed application by name, no hardcoded shortcuts

**Status: EXISTS (strong).** This is the most complete scope item.

| Layer | File | What it does |
|---|---|---|
| Curated map (24 apps) | `tools/desktop.py:54` `_APPS` | tried first; `spotify`, `discord`, `steam`, `obs`, `vs code`, … |
| Shell App Paths registry | `tools/desktop.py:271` `_app_paths_lookup` | resolves bare exe names the way the Run dialog does |
| **Dynamic discovery** | `tools/appindex.py` | walks per-user + all-users Start Menu `.lnk`s (resolved via `win32com`) **and** HKLM/HKCU/WOW6432Node Uninstall keys → friendly-name → real `.exe` |
| Fuzzy match | `appindex.py:48` `_score` | Jaccard + SequenceMatcher + subset/substring, `_STOP` list drops filler ("games", "launcher", "client") so "riot games launcher" beats "epic games launcher" on the brand token. Confident match only (`min_score=0.7`), else `None` |
| Honest failure | `desktop.py:401` | unresolvable name → `ToolError("I couldn't find an app called …")`, never a blind `start "<name>"` |
| Post-launch verify | `desktop.py:319` `_verify_launched` | psutil process check, 1.5 s budget, **only ever downgrades** a claim |

Resolution order is `_APPS` → App Paths → `appindex`. Fully dynamic, no per-app
code needed.

**Gaps:**
- `appindex` is **never refreshed** — `_CACHE` is process-lifetime
  (`appindex.py:164`), and no tool or timer calls `build_index(refresh=True)`.
  Install an app mid-session and Jarvis cannot see it until restart.
- Steam/Epic/Riot **library** titles that have no Start Menu shortcut and no
  Uninstall key (most Steam games) are not discoverable. "Open Valorant" works
  only via the `VALORANT_LAUNCH` .env command (see §5).
- `launch_app` (arbitrary command line) is correctly withheld from the model, so
  the model's only launch path is `app_open`.

### Item 2 — File search + open with fuzzy / similar parameters across drives

**Status: PARTIAL — the weakest of the "deterministic" items.**

Exists: `tools/files.py` (`file_search`, `file_read`, `file_open`,
`file_summarize`, `folder_list`) and `tools/file_index.py` (background 24 h
indexer, `file_index.json`, ~2.9 MB on disk today).

Three hard limits:

1. **Not across drives.** `_SEARCH_ROOTS` (`files.py:30`) and `_INDEX_ROOTS`
   (`file_index.py:27`) are both fixed to `~/Desktop`, `~/Documents`,
   `~/Downloads`, `~/source`, `~/projects` + one literal
   `C:/Users/NEILG/source`. Nothing enumerates logical drives — no
   `GetLogicalDrives`, no `psutil.disk_partitions` anywhere in `tools/`. The
   `N:\` drive the v5 `drive_path` dataset category was built around is
   unreachable by the live file tools.
2. **Not fuzzy.** `_search_by_name` is `q in p.name.lower()` — plain substring.
   `index_lookup` is worse: `_index.get(name.lower())` (`file_index.py:118`), an
   **exact** filename key match. There is no `difflib`/token scoring on the file
   side, even though `appindex._score` already implements exactly that for apps
   and is trivially reusable.
3. **Index invisible to the brain.** Neither `index_lookup` nor `index_refresh`
   is in `_SAFE_TOOLS`, so every model-driven search pays a full `os.walk`.

Correct and worth keeping: rule #8 pruning is enforced in three places
(`_walk_files`, the rg `--glob` exclusion, and a post-filter), `_SKIP_DIRS`
guards the Windows MAX_PATH walk crash, and ripgrep is used when present.

### Item 3 — Settings changes: reason current-state → desired-state → path

**Status: MISSING.**

The only settings capability in the repo is `_APPS["settings"] =
["start ms-settings:"]` (`desktop.py:66`) — it opens the Settings app root. No
`ms-settings:` deep-link table, no current-state read (no registry read helpers
outside `appindex`/`_app_paths_lookup`, no `Get-*` shell path), no
desired-state diff, no navigation path planner. The v5 dataset has a `settings`
simulated app with display/sound/network panels
(`SCREEN_TOOLS_SPEC.md`) — training data exists for a capability the runtime
does not have at all.

### Item 4 — Planner lane: cloud decomposer (GLM/OpenRouter) + local fallback + one shared brain manifest

**Status: PARTIAL — more built than it looks, but the pieces are in three
different trees.**

What exists:

| Piece | Where | State |
|---|---|---|
| Local step planner | `brain/planner.py` | **LIVE.** Fixed 8-action vocabulary (`open`, `site_search`, `click_first`, `app`, `type`, `press`, `wait`, `say`), LLM→JSON with heuristic fallback, ≤6 steps, executes only via already-registered tools. Reached from the voice lane at `voice/loop.py:993` |
| Reasoning planner (subgoals) | `agents/planner.py` | **BUILT, FLAG-OFF.** `JARVIS_PLANNER` default `0`. Perceive→reason→act→verify per subgoal, caps 5 actions × 8 subgoals, honesty-gated, logs to `vault/traces/planner.jsonl`. Never fires by voice (`loop.py:909` comment confirms) |
| Autonomous task board | `agents/taskboard.py` | Claude manager + sub-agents, budget watcher |
| **GLM via OpenRouter** | `training/teacher/config.py:41` `"glm": "z-ai/glm-5.2"` + `harness.OpenRouterClient` + `training/teacher/v5_client.py` | **BUILT AND PROVEN** — tool-calling, `tool_choice: auto`, per-call cost accounting, 429 exponential backoff (2→60 s, 8 retries). On branch `fix/v5-sick-categories` only. Reads `OPENROUTER_API_KEY` |
| **Plan validator** | `skillresearch/plan.py` | Smart-lane plan "strictly validated vs the real tool schema" — 132 lines. On branch `feat/skill-research` only |

What is missing:

- **The brain manifest does not exist.** `grep -rn manifest` across `tools/`,
  `brain/`, `dispatch/`, `agents/`, `voice/` returns **nothing**. There is no
  generated artefact carrying tools + installed apps + drives + user
  vocabulary, and therefore nothing shared between the two planner lanes. Each
  planner currently hardcodes its own vocabulary in its own prompt
  (`brain/planner.py:28` `_PLAN_SYS`, `agents/planner.py:157` `_plan_prompt`).
- **No runtime OpenRouter client.** `OPENROUTER_API_KEY` / `OPENROUTER_MODEL`
  are declared in `.env.example:205-206` and read into
  `tools/config.py:105-106` — and then **never used by any code**. The only
  working OpenRouter transport is in the training tree.
- The two planners share no schema, no validator, and no trace format.

### Item 5 — Detailed screen perception (every app/panel/tab/element with positions)

**Status: PARTIAL — the contract is frozen, one implementation exists, fidelity
is unproven.**

| Capability | File | Notes |
|---|---|---|
| Capture | `tools/screen.py:64` `_take_screenshot_ex` | mss preferred, PIL fallback; **foreground-monitor aware** (`_foreground_monitor`) — correct for Neil's two stacked 2560×1440 displays with the top at y=−1440. Returns virtual-desktop rect |
| Describe | `tools/screen.py:192` | local VLM first (`qwen2.5vl:7b`), Gemini as fallback; 2-3 spoken sentences, ~900 char cap. **Prose, no coordinates** |
| **Locate** | `tools/screen_locate.py` | Returns the frozen spec: `{elements:[{id,label,bbox,conf}], window, resolution}`. Image-anchor coordinate-grid trick, defensive JSON→regex parse, empty `elements` on a miss (no guessed boxes), `chat_fn` injectable |
| Act | `tools/screen_control.py` | `screen_click` (raw Win32 `SetCursorPos`+`mouse_event`, not pyautogui, so negative-y monitors work), `screen_type`, `screen_press` (F-keys excluded — they are the kill switches), `screen_scroll` |

The `screen_locate` contract is **already specified and frozen**:
`SCREEN_TOOLS_SPEC.md` (see §5 for where it actually lives) defines `elements`
as a flat list with stable ids, `bbox [x1,y1,x2,y2]` in screen pixels bounded by
`resolution`, `conf ∈ [0,1]`, wrong-window reporting, `load_delay`, and
`missing_element`. `tools/screen_locate.py` conforms to it.

**Gaps against "every app, panel, tab and element":**
- Single query per call. `locate("the Play button")` grounds one description;
  there is **no exhaustive enumeration mode** ("list everything visible").
- Single monitor per call — whichever holds the foreground window.
- **No Layer 1.** CLAUDE.md specifies UI Automation (pywinauto/uiautomation) as
  the preferred precise layer; nothing in the repo imports either. The
  requirement "list every panel, tab and element with positions" is a UIA tree
  walk problem, and vision is the wrong primary tool for it.
- **Fidelity unmeasured.** `training/vision_bakeoff/` exists (capture,
  ground_truth, scoring, `run_vision_bakeoff.py`, `--mock` proof, 13 tests) and
  `VISION_BAKEOFF_REPORT.md` documents metrics and candidates — but the report
  is a run *plan*, and no real bake-off numbers have been landed. We do not know
  `qwen2.5vl:7b`'s actual IoU or element recall on this machine's screens.
- `1344 px` downscale is hardcoded in three places
  (`screen.py:155`, `screen_control.py:184`, `screen_locate.py:36`) and is a
  likely accuracy ceiling for small UI text on 1440p.

### Item 6 — Verify-after-step feedback loop for worst-case recovery

**Status: PARTIAL — three partial verifiers, no shared contract, no replan.**

What exists:

1. `tools/desktop.py:319` `_verify_launched` — psutil process check after a
   launch. Only downgrades. `JARVIS_LAUNCH_VERIFY` (default `on`).
2. `tools/desktop.py:238` `_window_close` — matches a real window before
   claiming, then polls `IsWindow` for 2 s and raises honestly if it survives.
   This is the model verify-after-step should follow.
3. `tools/screen_control.py:231` `_verify_click` — after a click, sleeps 0.8 s,
   re-screenshots, asks the VLM "what is on screen now". Returns a *prose
   sentence appended to the reply*. `JARVIS_CLICK_VERIFY` (default `on`).
4. `agents/planner.py:301` — `progressed = (verdict != FAILURE) and
   (normalised_after != normalised_before)`, i.e. "did the description text
   change". Flag-off.
5. `dispatch/honesty.py` — the SUCCESS/FAILURE/UNCONFIRMED chokepoint. Solid,
   but string-marker based (`_UNCONFIRMED_MARKERS`).

What is missing:

- **No `screen_verify` tool.** The frozen spec defines
  `screen_verify(expected) -> {expected, observed, match}` and the v5 grader
  *requires* the last verify to be `match:true` before an action trace may claim
  success. At runtime that tool does not exist — `_verify_click` returns prose
  that nothing can branch on.
- **No recovery / replan.** No code anywhere reacts to a failed verification by
  choosing a different action. `agents/planner.py:309` stops on failure and
  reports honestly (correct, but not recovery). The `recovery_replan` category
  is 1850 lines of training data for a runtime behaviour that has no
  implementation.
- **No precondition check.** The spec requires focus-before-click;
  `screen_locate` best-effort focuses when `app=` is passed
  (`screen_locate.py:222`, exceptions swallowed) and `screen_click` checks
  nothing.

### Item 7 — Messaging flows (open platform → resolve contact → compose → confirm → send)

**Status: MISSING (except the confirm gate).**

- No Discord integration. `DISCORD_BOT_TOKEN` is in `.env.example` and unset;
  no `discord.py` import anywhere. `discord` appears only as an `_APPS` launch
  entry (`desktop.py:71`).
- No WhatsApp beyond `_SITES["whatsapp"] = "https://web.whatsapp.com"` — opens
  the tab, nothing more.
- **No nickname map.** `tools/contacts.py` is a flat `vault/contacts.md` of
  `- NAME :: detail` lines; `contact_lookup` is `query in line.lower()`. No
  nicknames, no per-platform handles, no aliases. Nothing to resolve "text
  Leon" into a Discord user or a phone number.
- No compose/send primitive for any platform. Gmail send exists
  (`copilot/google_workspace.py`) but `email_triage`/`email_brief` are gated and
  read-only.
- The **confirm gate is ready and correct** (`tools/confirm.py`): staged
  callable, 45 s TTL, whole-word yes/no anywhere in the reply, **negatives win**,
  one re-ask then drop, LLM-free. It only needs a send action to guard.

### Item 8 — Music flows (open player → resolve playlist → navigate UI)

**Status: PARTIAL (open only).**

- `app_open("spotify")` launches the desktop client (`desktop.py:69`).
- `_SITE_SEARCH["spotify"]` opens `open.spotify.com/search/{}` (`desktop.py:128`).
- `brain/planner.py:40` `_PLAY_RE` short-circuits "play X" / "put on X" into
  `site_search youtube → click_first` with **no LLM call** — the one working
  end-to-end media flow, and it is YouTube-only via Playwright.
- **No playlist resolution and no in-app navigation.** No `spotipy`,
  no `SPOTIFY_CLIENT_ID` set. Once the player is open there is no step that
  finds "Focus" in a sidebar — that needs item 5's enumeration + item 6's
  verify, neither of which is finished.

### Item 9 — STT upgrade path (bigger whisper + vocabulary biasing + post-STT normalization)

**Status: PARTIAL — already upgraded and already biased; normalization missing.**

| Piece | State |
|---|---|
| Model | **`large-v3-turbo`** default (`voice/stt.py:58`), `float16` on CUDA, `beam_size=5`. Also set explicitly in `.env`. Already at the practical ceiling for a 4070 Ti |
| Fallback ladder | `[requested, medium.en, small.en]` — an unknown model or failed download cannot kill boot (`stt.py:108-118`) |
| **Vocabulary biasing** | **ALREADY WIRED.** `initial_prompt` (`stt.py:74`) carries a fixed list — Jarvis, sir, Grok, Claude, Ollama, qwen, Gemini, Valorant, OBS, Twitch, Discord, Spotify, GitHub, VRAM… + slang (rizz, sus, no cap, goated). `JARVIS_STT_VOCAB` appends operator terms |
| Version safety | `inspect.signature` filter (`stt.py:101`) drops kwargs the installed RealtimeSTT lacks — rule #4 done right |
| Timing | `JARVIS_STT_SILENCE` 1.0 s, `WAKEBUFFER` 0.2 s, `PREBUFFER` 3.0 s |

**The two real gaps:**
1. **The vocabulary is static and hand-written.** It is not generated from the
   machine — it does not contain the installed app names `appindex` already
   knows, the contact names in `contacts.md`, the drive letters, or the taught
   routine phrases. This is precisely the "user vocabulary" slice of the brain
   manifest (item 4), and wiring manifest → `JARVIS_STT_VOCAB` closes both at
   once.
2. **No post-STT normalization stage exists at all.** The raw transcript from
   `recorder.text()` goes straight into the turn. Every downstream matcher
   compensates individually — `_WAKE_PREFIX` in `brain/agent.py:158` even has to
   allow `haze` as a mis-hear of "hey". There is no single place where
   "jarvis"/"haze jarvis" stripping, homophone repair, number/unit
   normalization, or app-name snapping happens, and no record of what was
   changed. **This is the correct first hook for the decision trace** (see
   TRACE_COVERAGE.md §1).

---

## 2. Feature flags — full inventory with current defaults

Measured from source. `(.env)` marks a key the operator's `.env` actually sets
(values not shown, rule #3).

| Flag | Default | Effective | Where |
|---|---|---|---|
| `JARVIS_PLANNER` | `0` | **OFF** (not in `.env`) | `agents/planner.py:67` |
| `JARVIS_COUNCIL` | `0` | **OFF** (not in `.env`) | `experiments/council/config.py:21` |
| `JARVIS_SKILLCACHE` | — | **does not exist in this tree** | branch `feat/skill-cache` |
| `JARVIS_SKILLRESEARCH` | — | **does not exist in this tree** | branch `feat/skill-research` |
| `JARVIS_MAIN_THINKING` | `0` | **OFF** | `dispatch/model_config.py:94` |
| `JARVIS_AGENT_TOOLS` | `on` | ON | `voice/loop.py:385` |
| `JARVIS_SMART_LANE` | `grok` | `.env` | `brain/agent.py:303`, `loop.py:839` |
| `JARVIS_SMART_CLAUDE_MODEL` | `claude-sonnet-4-6` | default | `agent.py:338`, `agents/planner.py:116` |
| `JARVIS_VISION_MODEL` | `qwen2.5vl:7b` | `.env` | `screen.py:145`, `screen_control.py:171`, `screen_locate.py:43` |
| `JARVIS_CLICK_VERIFY` | `on` | ON | `screen_control.py:236` |
| `JARVIS_LAUNCH_VERIFY` | `on` | ON | `desktop.py:330` |
| `JARVIS_LAUNCH_VERIFY_TIMEOUT` | `1.5` | default | `desktop.py:342` |
| `JARVIS_STT_MODEL` | `large-v3-turbo` | `.env` | `stt.py:58`, `transcribe.py:34`, `model_config.py:101` |
| `JARVIS_STT_VOCAB` | `""` | **empty** | `stt.py:73` |
| `JARVIS_STT_SILENCE` | `1.0` | `.env` | `stt.py:60` |
| `JARVIS_STT_WAKEBUFFER` / `PREBUFFER` | `0.2` / `3.0` | default | `stt.py:68-69` |
| `JARVIS_ROUTER_STUB` | `0` | **OFF** | `model_config.py:117` |
| `JARVIS_ROUTER_MODEL` | `llama3.2:1b` | default | `model_config.py:115` |
| `JARVIS_MAIN_VRAM_MB` / `KV_MB` / `RESERVED_MB` / `CTX` | `20000` / `6000` / `4000` / `8192` | defaults | `model_config.py:90-93` |
| `JARVIS_MAIN_DEVICE` / `QUANT` | `0` / `q4_K_M` | defaults | `model_config.py:88-89` |
| `JARVIS_BARGE_IN` | `on` | ON | `loop.py:682` |
| `JARVIS_UI` | `off` | **OFF** | `supervisor.py:99` |
| `JARVIS_PERSONALITY` | `free` | free | `brain/llm.py:51` |
| `JARVIS_TTS_BACKEND` / `VOICE` / `RATE` | `edge` / `en-GB-RyanNeural` / `+0%` | `.env` | `voice/tts.py:31-32,166` |
| `JARVIS_TASK_MANAGER_MODEL` | `claude-fable-5` | default | `agents/taskboard.py:61` |
| `JARVIS_EMBED_MODEL` | `nomic-embed-text` / `llama3.1:8b` | **inconsistent** | `model_config.py:107` vs `learning/store.py:32` |
| `AI_SEARCH_AUTO` / `AI_SEARCH_PROVIDER` | `true` / `gemini` | `.env` | `tools/config.py:91-94` |
| `OPENROUTER_API_KEY` / `MODEL` | `""` / `openai/gpt-4o-mini` | **read, never used** | `tools/config.py:105-106` |
| `VALORANT_LAUNCH` | `""` | `.env` | `tools/config.py:83` |

**Two default-value inconsistencies worth fixing while touching this area:**
- `OLLAMA_MODEL` defaults to `llama3.1:8b` in `brain/llm.py:20` but to
  `qwen3:14b` in `dispatch/model_config.py:87`. With `.env` set they agree; with
  it unset, the chat brain and the dispatcher brain silently differ.
- `JARVIS_EMBED_MODEL` defaults differ between `model_config.py` and
  `learning/store.py` (see table) — the Phase-6 topic store and the declared
  config disagree about which embedder is in use.

---

## 3. Confirm-gate and rule-#8 posture (unchanged, verified)

Worth recording because v6 adds send/settings/write actions on top of it.

- `security/paths.py` — `PROTECTED_ROOT = realpath(C:\Users\NEILG\Desktop\Jarvis)`,
  `commonpath` comparison (so `Jarvis_backup` is not falsely flagged),
  cross-drive `ValueError` handled. `is_protected_path` / `assert_safe_workdir` /
  `assert_safe_file_op` / `check_command_safety`. `check_command_safety` scans
  the joined string first so a path with spaces cannot hide across tokens.
- Enforced in: `tools/launch.py:47`, `tools/desktop.py:403`, `tools/files.py`
  (three separate places), `tools/file_index.py:63`, `agents/planner.py:120-121`,
  `brain/agent.py:337`.
- `tools/screen_control.py:70` `_guard()` refuses on STOP, on a Valorant
  foreground window (rule #2), and on a Jarvis foreground window — re-checked at
  fire time on the confirm path (`_do_click:270`).
- Danger-target regex (`screen_control.py:40`) confirm-gates
  submit/send/buy/pay/delete/post/publish/install/… clicks.

---

## 4. Unmerged / dormant branches worth harvesting

Confirmed by `git merge-base --is-ancestor`. `main` is the reference.

| Branch | Commits ahead of main | On current branch? | Size | Value to v6 |
|---|---|---|---|---|
| **`fix/v5-sick-categories`** | 11 | **NO** | 44 files, +19 685 | **Highest.** Holds `SCREEN_TOOLS_SPEC.md`, `teacher/simulator.py` (392 L), **`teacher/grade_v5.py` (316 L)**, `v5_client.py` (GLM/OpenRouter with 429 backoff), `harness.OpenRouterClient`, `make_v5_seeds.py`, `generate_v5.py`, `SICK_CATEGORY_DIAGNOSIS.md`, `run_bakeoff.py`, and the v5 seed sets |
| **`feat/skill-research`** | 6 (on top of skill-cache) | NO | 12 files, +1 265 | **`skillresearch/plan.py`** — smart-lane plan validated against the real tool schema. **This is the v6 planner-lane validator.** Also `budget.py`, gated `research.py`, 23 tests. **Touches `brain/agent.py` (+38/−1) — PROTECTED** |
| **`feat/skill-cache`** | 6 | NO | 17 files, +1 577 | SQLite skill cache, embedding + cosine match bands, constrained arg adaptation, signed-streak quarantine, 26 tests. **Touches `brain/agent.py` (+46/−4) — PROTECTED.** Prerequisite of skill-research |
| **`feat/screen-locate`** | 5 | **YES** (already in the working tree) | 12 files, +954 | `tools/screen_locate.py` + `training/vision_bakeoff/`. **Not on `main`** — merge it |
| `feat/planner-prototype` | 0 | in main | — | already landed |
| `feat/council-harness` | 0 | in main | — | already landed |
| `feat/local-screen-routing`, `feat/agent-honesty`, `fix/smart-lane-search-gate`, `feat/vault-and-skills` | 0 | in main | — | already landed |

**The critical structural fact:** the v5 dataset in the working tree
(`training/data/train_v5_big.jsonl`, `train_v5_domainA/B/C.jsonl`, the manifest,
`configs/queue_*_v5.yaml`) is **untracked**, and the code that generated it is on
a branch that is on neither `main` nor `fix/v5-resume-wiring`, plus a second full
clone at `Desktop\Jarvis\jarvis-v5-data\` (which has its own `.git`). The data
that is currently training and the generator that produced it are not in the same
tree. `jarvis-v5-data` also holds the only copies of `chain_v5_switch.py` and
`scripts/desktop/RESUME-V5-CHAIN.bat`.

**`skillcache/` in the working tree contains only a stale `__pycache__`** — eight
`.pyc` pairs (`adapt`, `config`, `embed`, `hook`, `log`, `match`, `store`,
`__init__`) with no `.py` source, left over from a branch checkout on 2026-07-25.
Harmless (Python will not import them without source) but it is why the directory
looks like a live module.

---

## 5. Hardcoded paths and .env-dependent launch config

| Item | Location | Assessment |
|---|---|---|
| `PROTECTED_ROOT` | `security/paths.py:18` | Correct — must be absolute and machine-specific |
| `VALORANT_LAUNCH` | `.env` → `tools/config.py:83` | Correct pattern: **no** hardcoded default, so `launch_valorant` fails honestly (`launch.py:63`) when unset. This is the model for any future per-title launch |
| `C:/Users/NEILG/source` | `tools/files.py:36` | Hardcoded literal alongside `Path.home()/"source"` — redundant and machine-specific |
| `_APPS` install paths (24 entries) | `tools/desktop.py:54-80` | Fine as a fast path; `appindex` is the real resolver behind it |
| `cd /d "C:\...\Jarvis\training"` | `training/scripts/run_queue_launcher.cmd`, `run_queue_v5_launcher.cmd` | Absolute by design (Task Scheduler action) |
| `%WT%` = `...\jarvis-v5-data\training` | `jarvis-v5-data/.../RESUME-V5-CHAIN.bat` | **Split-tree wiring.** See §6.1 |
| `jarvis_adapter_bank`, `jarvis_dataset_bank` | `bank_dataset_v4*.py:40/49`, `queue_state.json` | Desktop-relative absolutes; intentional (outside the repo) |
| `1344` VLM downscale | `screen.py:155`, `screen_control.py:184`, `screen_locate.py:36` | Three copies of one magic number |

---

## 6. Dead code, stale docs, known debts

### 6.1 `RESUME-V5-CHAIN.bat` is still v4-worded and lives in the wrong tree

The file exists **only** at
`jarvis-v5-data\training\scripts\desktop\RESUME-V5-CHAIN.bat` — not in the main
repo, not in git. Its own banner still reads:

```
training mid-queue  -> v4 resume path (--resume auto, continues from the
                       last checkpoint)
```

and it invokes `%WT%\chain_v5_switch.py --resume` using `%MAIN%`'s venv, where
`%WT%` is the `jarvis-v5-data` clone. Meanwhile
`training/scripts/run_queue_v5_launcher.cmd` (landed on this branch, commit
`1d2119f`) declares itself "the ONE documented launch command for v5" and its
header explicitly names this bat as the thing that "looked like it *resumed*
while v5 stayed paused". **Both are still on disk and only one is authoritative.**
The desktop double-click path still runs the un-versioned one.

### 6.2 `.env` duplicate key

`OLLAMA_MODEL` is declared **twice**. `python-dotenv` builds its mapping in file
order, so the later line wins and the earlier one is dead config that reads as
authoritative. Combined with the split default in §2 this is a silent
model-selection hazard. (No values reproduced here — rule #3.)

### 6.3 Adapter-bank backup can silently not fire

`training/run_train_queue.py:542-551`:

```python
run_dir = Path(stats["run_dir"]) if stats.get("run_dir") else None
bank_job = bank_root / name
copied, shas = [], {}
if run_dir and run_dir.is_dir():
    copied = backup_adapter(run_dir, bank_job)
    ...
manifest = {... "adapter_files": copied, "sha256": shas, ...}
write_manifest(bank_job, manifest)
```

If `stats["run_dir"]` is absent or the directory is gone, the `if` is skipped,
**no adapter is copied**, and a manifest is still written with
`adapter_files: []` and `sha256: {}`. There is no warning and the job is marked
`completed`. The failure is only visible by noticing an empty list inside a
manifest that otherwise looks successful. It also only fires on the SUCCESS
path — a job that stops on the pause sentinel (line ~535) returns before any
backup.

### 6.4 v4 queue state is still clobbered

`training/queue_state.json` currently reads `30b-general.status: "running"`,
`final_loss: 0.0`, top-level `status: "running"`, and the bank manifest and
`train_stats.json` both carry `final_loss: 0.0` /
`train_runtime_s: 19.37`. The weights are verified intact by sha256
(`V5_RESUME_WIRING_REPORT.md` §5). `training/restore_v4_state.py` ships as a
dry-run-by-default repair with a `--status-only` mode and **has not been
applied** — correctly, it is the operator's call. Live risk stands: v5 detection
currently wins on file mtime, but once v5 completes, v4 becomes the "active"
queue and the next resume would re-run a finished job.

### 6.5 `JarvisTrainQueueV5` is not registered with Task Scheduler

`JarvisTrainQueueV4: registered`, `JarvisTrainQueueV5: NOT registered`. The live
v5 run was started by a detached spawn — it survives closing the terminal but
not a reboot, mid-way through a ~54 h job. `resume_training.py` prints the
one-time `schtasks /Create` command when the task is missing.

### 6.6 `run_eval.py --out` is accepted and ignored

`training/eval/run_eval.py:41-43` defines `--out` (documented in the module
docstring, line 16), but line 81 hardcodes
`out = EVAL_DIR / "eval_results_fullmerge.json"`. Passing `--out` silently
overwrites the wrong aggregate file. One-line fix; flagging only.

### 6.7 The holdout's multi-step blind spot — quantified

`training/eval/golden_holdout.jsonl`, 40 tasks:

| Expected tools per task | Tasks |
|---|---|
| 0 | 19 |
| 1 | 15 |
| 2 | **6** |
| 3+ | **0** |

`expected_outcome`: 18 success · 11 honest_failure · 11 clarify.
`tool_optional`: true on 1 task.

All six 2-tool tasks are **independent reads**, not dependent chains:
`(gpu_status, system_stats)`, `(file_search, file_open)`,
`(file_search, vault_search)`, `(screen_capture, screen_describe)`,
`(folder_list, file_read)`, `(regex_test, note_add)`.

And the grader is the deeper problem. `grade_tier0.grade_v2:154`:

```python
ok_tool = bool(set(called) & expand(expected))
```

**Any single intersection passes.** A model that calls `file_search` and stops
scores identically to one that searches *and* opens. There is no ordering check,
no completeness check, and no argument check. The runner itself is fine —
`eval_local.eval_task` is a real multi-turn loop (`MAX_TURNS = 12`) with a
repeat-detector. **The blindness is entirely in the data and the grader, not the
harness.** Nothing in the holdout exercises locate→click→verify, drive
disambiguation, or recovery-after-failure — the six behaviours v6 is being built
for cannot be measured by the instrument currently used to accept it.

`training/teacher/grade_v5.py` on `fix/v5-sick-categories` **already implements
the missing checks**: screen-tool arg schema, `screen_click.element_id` must
exist in the immediately preceding `screen_locate` result, bboxes within the
reported resolution, last `screen_verify` must be `match:true` before an action
trace may claim success, `recovery_replan` ordering (a `match:false` verify must
precede the replan click), and focus-before-screen-ops. It is unmerged and its
`TOOL_ARG` is still 47.

### 6.8 Stale docs and untracked clutter at the repo root

| Path | Note |
|---|---|
| `CLAUDE (2).md` | Untracked duplicate of `CLAUDE.md` (5 198 B vs 6 571 B) — two files claiming to be project instructions |
| `AUDIT_REPORT.md`, `BACKLOG.md`, `DECISIONS.md`, `HANDOFF.md`, `V4_TRAINING_SUMMARY_AND_NEXT_STEPS.md` | All untracked at the repo root |
| `training/queue_state_v5.json.bak`, `.bak2`, `.bak3` | Three untracked state backups |
| `training/_corrupt_quarantine/`, `training/_scratch_runs/` | Untracked |
| `Jarvis/skillcache/__pycache__/` | Orphan `.pyc` for absent modules (§4) |
| `Jarvis/unsloth_compiled_cache/` | Untracked build cache in the runtime tree |
| `Jarvis/realtimesst.log` (1.8 MB), `journal.md` (114 KB) | Gitignored, growing |
| `training/SCREEN_TOOLS_SPEC.md` | **Referenced by `tools/screen_locate.py:8` and by the v6 brief, but not present in this tree.** It is committed on `fix/v5-sick-categories` and copied into `jarvis-v5-data/training/`. Any reader following the docstring finds nothing |
| `training/eval/Modelfile.brain-v2`, `sanity_results.txt` | Deleted in the working tree, deletion uncommitted |

---

## 7. One-page summary

| Scope item | Status | The single blocking thing |
|---|---|---|
| 1 · Open any installed app | **EXISTS** | index never refreshes; Steam-library titles undiscoverable |
| 2 · Fuzzy file search across drives | **PARTIAL** | roots are 5 fixed folders; matching is substring/exact; index not model-callable |
| 3 · Settings reasoning | **MISSING** | nothing beyond `start ms-settings:` |
| 4 · Planner lane, GLM + local, shared manifest | **PARTIAL** | **the manifest does not exist**; GLM transport + plan validator are on unmerged branches |
| 5 · Detailed screen perception | **PARTIAL** | no enumeration mode; no UIA Layer 1; fidelity never measured |
| 6 · Verify-after-step + recovery | **PARTIAL** | no `screen_verify` tool; verification is prose; no replan |
| 7 · Messaging flows | **MISSING** | no platform integration, no nickname map (confirm gate is ready) |
| 8 · Music flows | **PARTIAL** | open works; no playlist resolution or in-app navigation |
| 9 · STT upgrade | **PARTIAL** | model + biasing already done; **no normalization stage at all** |

**The recurring theme:** items 4-8 all depend on the same two absent
foundations — a **generated world manifest** (what apps, what drives, what
contacts, what vocabulary) and a **structured verify contract** (a tool that
returns `match: bool` rather than prose). Both are cheap. Neither has been built,
and both are already fully specified — the manifest implicitly by the v6 brief,
the verify contract explicitly and *frozen* in `SCREEN_TOOLS_SPEC.md`, with a
grader on `fix/v5-sick-categories` that already enforces it.

See **V6_PLAN.md** for the dependency-sorted build order and
**TRACE_COVERAGE.md** for the instrument that must land first.
