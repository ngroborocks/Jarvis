# WORKTREE_DECISION — protected-file divergence report (decision pending)

Read-only follow-up to `DUPLICATES_AUDIT.md` Finding 0. Generated 2026-09-07.
Nothing here was merged, reverted, moved, or edited. The decision is Neil's.

## What the audit thought vs what git says

The audit compared the **working-tree bytes** of the main checkout (which was on
`fix/v5-resume-wiring` at the time) against the working-tree bytes of the
`jarvis-v5-data/` worktree (branch `fix/v5-contaminated-run`) and reported
`killswitch.py`, `supervisor.py`, `brain/*` and `brain/llm.py` as diverging.

Comparing the **committed trees** tells a different story:

| Comparison (protected paths only) | Result |
|---|---|
| `git diff main fix/v5-contaminated-run -- Jarvis/killswitch.py Jarvis/supervisor.py Jarvis/brain/` | **empty** |
| same, `--ignore-all-space` | empty |
| worktree working copy vs its own HEAD (`git -C jarvis-v5-data diff`) | clean (one untracked log file) |
| `git diff main fix/v5-resume-wiring -- (same paths)` | `Jarvis/brain/agent.py` +87 / -4 |
| `git diff fix/v5-resume-wiring fix/v5-contaminated-run -- (same paths)` | the inverse: `agent.py` +4 / -87 |

So:

1. **`fix/v5-contaminated-run` (the worktree) does not diverge from `main` on any
   protected file.** The byte differences the audit saw on `killswitch.py`,
   `supervisor.py`, `llm.py`, `planner.py`, `sanitize.py`, etc. are CRLF line
   endings: that checkout's files are stored on disk with CRLF (`file` confirms
   "with CRLF line terminators"), the main checkout's with LF. Git normalises
   both to the same blobs. Every 2–3 % size delta in the audit's PROTECTED table
   is this and only this.
2. **The one real protected-file divergence is on `fix/v5-resume-wiring`, not the
   worktree.** Commit `2b47e07 feat(dtrace): H5/H6/H7 brain hooks — AUTHORIZED
   protected-file patch` (plus one line from `e994cb6 feat(screen-locate)`) adds
   decision-trace hooks to `Jarvis/brain/agent.py`. That branch is 21 commits
   ahead of `main` and 3 behind. `main` does not have these hooks.
3. `Jarvis/.env` also differed in size between the two checkouts. It was not
   opened, hashed, or diffed in either dispatch; its contents are unknown to
   this report and should stay that way.

## Plain-English summary of the `brain/agent.py` change (main → fix/v5-resume-wiring)

All additive, all guarded, no control-flow change. Five things:

- **`screen_locate` added to the safe-tool list** and its argument name
  (`query`) registered in `_ARG_NAME`. One line each. This is the
  `feat/screen-locate` tool becoming callable by the agent loop.
- **New helper `_dt(stage, **fields)`**: records one decision-trace field set via
  `dispatch.dtrace.record`. Wrapped in a bare `try/except` that swallows
  everything, so a trace failure can never affect a turn. Docstring labels it an
  "AUTHORIZED PHASE-0 HOOK (H5/H6/H7)".
- **New helper `_tokens(resp)`**: pulls `eval_count`, `prompt_eval_count`, and a
  derived tokens/sec from an Ollama response. The docstring explains it lives here
  rather than in `brain/llm.py._publish_stats` specifically because `llm.py` is
  on the hard-stop list. It also notes an accepted gap: the pure-chat lane
  (`llm.think`) reports no tokens.
- **H5, in `_wants_smart_lane`**: each of the five `return False` paths now emits
  a `_dt("route", smart_lane=False, smart_lane_because=...)` naming which gate
  fired (smart lane env off / action word present / no search intent / under
  9 words / router unavailable), and the `search_router.is_complex` result is
  logged before being returned. Return values are unchanged.
- **H6 and H7, in `respond`**: before the first `ollama.chat`, a `_dt("prompt")`
  records which tool schemas were offered (names + count), whether search tools
  were attached, message count, and model. After the first reply, a `_dt("model")`
  records the first 400 chars of content, the first tool-call names, and token
  counters. If the refusal/meta-talk retry fires, a `_dt("model", retry=...)`
  records why. On the no-tool-call reply path, a `_dt("reply", chokepoint=...)`
  records whether the honesty chokepoint replaced a fabricated success. The
  `ollama.chat` call itself is unchanged apart from taking the schema list from a
  local variable.

Net: 87 insertions, 4 deletions, one file. The 4 deletions are the two-line
`ollama.chat(...)` call re-flowed and the `return search_router.is_complex(text)`
split into assign-log-return.

## The decision that is pending

- **Worktree:** `fix/v5-contaminated-run` carries no protected-file changes
  relative to `main`, so its protected files are not a merge concern. Whether to
  merge the branch's other 21 commits (v5 chain scripts, teacher shards, bakeoff
  traces) or remove the worktree is a separate question about that branch's
  non-protected work.
- **`fix/v5-resume-wiring`:** landing it onto `main` will bring the
  `brain/agent.py` hooks above. Its commit message says the patch was authorised;
  this report neither confirms nor disputes that. Merge, cherry-pick the
  non-protected commits only, or leave as-is: Neil's call.

## Full diff — `git diff main fix/v5-resume-wiring -- Jarvis/killswitch.py Jarvis/supervisor.py Jarvis/brain/`

(`git diff main fix/v5-contaminated-run` over the same paths produces no output,
so there is nothing to reproduce for the worktree branch itself.)

```diff
diff --git a/Jarvis/brain/agent.py b/Jarvis/brain/agent.py
index 189552c..82d94ca 100644
--- a/Jarvis/brain/agent.py
+++ b/Jarvis/brain/agent.py
@@ -35,6 +35,7 @@ _SAFE_TOOLS = (
     "window_restore", "window_maximize", "window_focus", "window_close",
     "file_search", "file_open", "file_read", "folder_list", "screen_capture",
     "screen_describe",      # the model's EYES — local VLM reads the screen
+    "screen_locate",        # EYES+coords — returns element boxes (read-only)
     "screen_click",         # its HANDS — vision-located click (danger targets
                             # confirm-gate inside the tool)
     "note_add", "note_read",  # real notes — kills the "note added" confab
@@ -65,6 +66,7 @@ _ARG_NAME = {
     "window_close": "title",
     "file_search": "query", "file_open": "path", "file_read": "path",
     "folder_list": "path", "obs_scene": "name", "screen_click": "target",
+    "screen_locate": "query",
     "note_add": "text",
     "task_add": "text", "task_done": "spec",
     "journal_add": "text", "reminder_add": "text", "flashcard_add": "spec",
@@ -166,6 +168,35 @@ def _is_live_data_question(text: str) -> bool:
     return bool(words) and words[0] in _QUESTION_OPENERS
 
 
+def _dt(stage: str, **fields) -> None:
+    """Record one decision-trace field set. AUTHORIZED PHASE-0 HOOK (H5/H6/H7).
+
+    Additive and inert: it appends to the turn's trace row and returns nothing.
+    No caller's control flow, return value, or signature changes because of it,
+    and it swallows every error — the trace can never affect a turn."""
+    try:
+        from dispatch import dtrace
+        dtrace.record(stage, **fields)
+    except Exception:
+        pass
+
+
+def _tokens(resp: dict) -> dict:
+    """Generation counters from an Ollama response (the H14 data).
+
+    Read HERE rather than in brain/llm.py._publish_stats, which already computes
+    the same numbers for the HUD and then discards them: llm.py is named in the
+    operator's hard-stop list, so this lane reads `resp` directly instead. The
+    pure-chat lane (llm.think) therefore reports no tokens — a known, accepted
+    gap recorded in V6_PLAN rather than papered over."""
+    try:
+        ev, ns = resp.get("eval_count") or 0, resp.get("eval_duration") or 0
+        return {"eval_count": ev, "prompt_eval_count": resp.get("prompt_eval_count") or 0,
+                "tokens_per_sec": round(ev / (ns / 1e9), 1) if ns else None}
+    except Exception:
+        return {}
+
+
 def _schemas(search_ok: bool) -> list[dict]:
     out = []
     for name in _SAFE_TOOLS:
@@ -305,10 +336,18 @@ _ACTION_WORDS = ("open", "close", "minimize", "maximize", "restore", "focus",
 
 
 def _wants_smart_lane(text: str) -> bool:
+    # H5: this function returns False for FIVE distinct reasons, all of which
+    # previously collapsed into the same unlogged False. Each _dt() below names
+    # the one that fired. The returns themselves are unchanged.
     if _SMART_LANE in ("off", "0", "no", "false"):
+        _dt("route", smart_lane=False,
+            smart_lane_because=f"JARVIS_SMART_LANE={_SMART_LANE!r} (off)")
         return False
     t = text.lower()
     if any(w in t for w in _ACTION_WORDS):
+        hit = next(w for w in _ACTION_WORDS if w in t)
+        _dt("route", smart_lane=False,
+            smart_lane_because=f"action word {hit!r} present — actions stay local")
         return False                              # actions stay local
     # Rule #6: Grok/Gemini are web-grounded, so escalating here IS web search.
     # Gate it behind the SAME explicit-trigger words as the tool gate
@@ -316,13 +355,24 @@ def _wants_smart_lane(text: str) -> bool:
     # (falls through to the local tool loop, where search_ok is also False).
     # This closes "no auto cloud search" without an explicit trigger.
     if not _SEARCH_INTENT.search(text):
+        _dt("route", smart_lane=False,
+            smart_lane_because="no explicit search intent — rule #6 keeps the "
+                               "turn fully local")
         return False
     if len(text.split()) < 9:
+        _dt("route", smart_lane=False,
+            smart_lane_because=f"{len(text.split())} words < 9-word complexity "
+                               f"threshold")
         return False
     try:
         from tools import search_router
-        return search_router.is_complex(text)
-    except Exception:
+        complex_ = search_router.is_complex(text)
+        _dt("route", smart_lane=bool(complex_),
+            smart_lane_because=f"search_router.is_complex={complex_}")
+        return complex_
+    except Exception as e:
+        _dt("route", smart_lane=False,
+            smart_lane_because=f"search_router unavailable ({type(e).__name__})")
         return False
 
 
@@ -492,10 +542,30 @@ def respond(user_text: str) -> str:
     msgs.append({"role": "user", "content": user_text})
 
     try:
-        resp = ollama.chat(model=llm.MODEL, messages=msgs,
-                           tools=_schemas(search_ok))
+        _sch = _schemas(search_ok)
+        # H6: the single most consequential unlogged decision in the system.
+        # Without it, "it should have searched and didn't" cannot distinguish
+        # THE GATE WAS CLOSED from THE MODEL DECLINED. Names as well as count,
+        # so a tool silently missing from the registry is visible too.
+        _dt("prompt",
+            tools_offered=[s["function"]["name"] for s in _sch],
+            tools_offered_count=len(_sch), search_tools_offered=search_ok,
+            memory_messages=len(msgs), model=llm.MODEL,
+            because=("utterance matched _SEARCH_INTENT — gated search schemas "
+                     "ATTACHED (rule #6 turn gate open)" if search_ok else
+                     "no _SEARCH_INTENT match — gated search schemas WITHHELD, "
+                     "so the web is physically unreachable this turn"))
+        resp = ollama.chat(model=llm.MODEL, messages=msgs, tools=_sch)
         msg = resp["message"]
         calls = list(msg.get("tool_calls") or [])
+        # H7: the FIRST reply. A tool turn asks the model twice (act, then wrap
+        # up) and only the last reply survived, so the model's opening move —
+        # including a refusal or narrated tool call that got retried away — was
+        # invisible.
+        _dt("model", first_content=(msg.get("content") or "")[:400],
+            first_tool_calls=[(c.get("function") or {}).get("name")
+                              for c in calls],
+            tokens=_tokens(resp))
 
         if not calls:
             reply = (msg.get("content") or "").strip() or "Sir?"
@@ -524,6 +594,12 @@ def respond(user_text: str) -> str:
                          "with no tool syntax, no JSON, no meta commentary.")
             if nudge:
                 # Retry once with the corrective nudge; take what it produces.
+                # H7: record WHY the retry fired — a refusal reflex and a
+                # narrated (never-made) tool call are different failures, and
+                # both were previously only visible on stdout.
+                _dt("model", retry={"trigger": ("refusal" if _REFUSAL_RE.search(reply)
+                                                else "meta_talk"),
+                                    "replaced_content": reply[:200]})
                 msgs.append({"role": "assistant", "content": reply})
                 msgs.append({"role": "user", "content": nudge})
                 resp = ollama.chat(model=llm.MODEL, messages=msgs,
@@ -537,6 +613,13 @@ def respond(user_text: str) -> str:
                     print("[agent] honesty chokepoint: no tool ran but the reply "
                           "claimed/fabricated one — replaced with honest decline")
                     reply = honest
+                # The production equivalent of eval_local's `chokepoint` field:
+                # a fabricated success caught in real usage, not just on the
+                # holdout. Same vocabulary so one detector serves both.
+                _dt("reply",
+                    chokepoint=("fabricated_success" if honest is not None
+                                else "clean"),
+                    tokens=_tokens(resp))
                 llm._publish_stats(resp)
                 llm.record_exchange(user_text, reply)
                 return reply
```


## Addendum 2026-09-07 — `fix/v5-contaminated-run` commit inventory; worktree checkout removed

Decision taken this dispatch: the `jarvis-v5-data/` checkout was removed with
`git worktree remove` so it stops confusing file audits. **The branch is kept**
(`fix/v5-contaminated-run`, tip f8a8507, also on `origin`); nothing below was
merged, and anything wanted later is a cherry-pick from this list. The one
untracked file in that checkout (`training/logs/format_sample_v5.txt`) was
copied to `_quarantine/worktree-leftovers/training/logs/` first.

Legend for "on main": *absent* = no file of that path is tracked on `main`;
*untracked on disk* = the path exists in the main checkout but is not committed
(the v5 queue configs); *tracked* = the path is tracked on `main` but with
different content (none of the 21 commits is content-identical to `main`).
The net picture: **the entire v5 dataset / bake-off / train-chain pipeline
exists only on this branch**; `main` has the v5 *outputs* (`train_v5_*.jsonl`,
untracked) but not the code that produced them.

| # | Commit | What it is | On `main` |
|---|---|---|---|
| 1 | 28d1cb0 | v5 dataset Phase 0: `SCREEN_TOOLS_SPEC.md` frozen schema + `teacher/simulator.py` | absent (V6_PLAN 3.1 asks for exactly this cherry-pick) |
| 2 | 645a277 | v5 seed matrices for all 6 categories (`data/v5_seeds/*.jsonl`) + `make_v5_seeds.py` | absent |
| 3 | 3ae1989 | `generate_v5.py` runner, `grade_v5.py`, `bank_dataset_v5.py`, mock train set, smoke test | absent (2 `.gitignore` edits differ from main) |
| 4 | 619a052 | `RUN_V5.md` runbook | absent |
| 5 | 9d56f85 | teacher bake-off v5: candidates + stratified 20/category seed draw | absent (`teacher/config.py` differs) |
| 6 | 5331bc1 | `run_bakeoff.py` + `--provider-map`, `RUN_BAKEOFF.md`, `BAKEOFF_V5_REPORT.md` | absent |
| 7 | 241172c | operator's real teacher bake-off results (`graded_bakeoff_v5.jsonl`, provider map) | absent |
| 8 | 1ebd390 | `SICK_CATEGORY_DIAGNOSIS.md` | absent |
| 9 | 1e72a93 | sick-category root-cause fixes in spec / grader / simulator / batch runner + tests | absent |
| 10 | 8a672ab | per-behavior provider routing, `--categories`, qwen dropped as teacher | absent |
| 11 | 581242e | `REBAKE.md` | absent |
| 12 | 8db031d | `CHAIN_V5_RECON.md` (v4 queue infra verified, 4 drifts) | absent |
| 13 | e7a1f4f | `queue_v5.yaml` + 4 job configs + `run_queue_v5_launcher.cmd` | 5 of 6 untracked on disk in the main checkout; launcher absent |
| 14 | 1bca133 | `chain_v5_train.py` watcher + quality gate + test | absent (`.gitignore` differs) |
| 15 | f29d106 | `chain_v5_switch.py` + Desktop PAUSE/RESUME-V5-CHAIN `.bat` | absent |
| 16 | 8926b4e | `CHAIN_V5.md` + blended re-bake grading fix | absent |
| 17 | c1203b3 | `V5_CONTAMINATION_DIAGNOSIS.md` | absent |
| 18 | 170074b | contaminated-run fixes: honest halts, interleaved pools, `quarantine_prefix.py`, tests | absent (3 `.gitignore`/config files differ) |
| 19 | e30b4f7 | `REFILL_V5.md` + CHAIN_V5 status banner | absent |
| 20 | 833c77d | `queue_v5.yaml`: 30B generalist first, then 8B specialists | untracked on disk (specialist ordering now moot: track retired 2026-09-05) |
| 21 | f8a8507 | `chain_v5_switch.py` resumes v5 only | absent |

Superseded / moot on `main` today: #13, #20 (the 8B domain-specialist jobs;
the track was retired 2026-09-05 — only the 30B-general-v5 job remains
relevant). Everything else is neither present nor superseded on `main`.
