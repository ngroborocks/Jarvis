# Shared Teacher System Prompt v2 — notes

Adopted the v2 shared system prompt in `run_batch.py` (`SYS_PROMPT`). It is used
**identically by both teachers** (GLM-5.2 and Claude Sonnet 4.6) so the drift/agreement
score stays valid. Five priority-ordered rules (clarify-before-acting, never-fabricate,
don't-over-tool, right-tool-valid-args, finish-cleanly) with few-shot examples.

## One example flipped from the spec (on purpose)
The spec's example said "how much have I spent" → `usage_report`, NOT `dispatch_status`.
That is **backwards** for the real Jarvis tools (and is exactly the name-guessing rule 4
warns against):
- `dispatch_status` actually returns `"Budget: X spent, Y of the daily cap remaining"`
  (`tools/meta.py`) — it is the tool that reports spend.
- `usage_report` returns today's activity counts + skill/tool inventory — **no dollars**.

So the example is flipped to "how much have I spent → `dispatch_status`, NOT
`usage_report`", consistent with the tools' behavior and the Phase 8 (batch #2)
description fix. (The spec invited editing examples freely.)

## Ambiguity retry-nudge (per the harness note)
For a `clarify` seed where the teacher **acts instead of asking**, `run_task` re-runs the
task ONCE with `CLARIFY_NUDGE` appended to the system prompt ("…ask ONE clarifying
question instead of acting."), keeps the retry as the logged trace, and records:
```
meta.clarify_retry = {triggered, first_asked, corrected}
```
That gives the "is the prompt alone enough?" delta: `first_asked` = correct on the v2
prompt alone; `triggered`+`corrected` = needed the nudge and it worked.

## Validation (GLM, the 8 batch-2 clarify seeds)
| metric | batch #2 (old prompt) | v2 prompt |
|---|:---:|:---:|
| clarify PASS | **3/8** | **8/8 (100%)** |
| asked on first try (prompt alone) | — | **8/8** |
| needed the nudge retry | — | **0/8** |

The v2 prompt **alone** eliminated the clarify weakness — every ambiguous request got
exactly one clarifying question with no tool-acting, so the retry-nudge never fired. The
retry path remains wired for models/prompts where the prompt alone isn't enough, with the
delta logged in `clarify_retry`.

Also added: `run_batch.py --prefix <p>` to run an isolated set (used for this validation:
prefix `promptv2clarify_`) without colliding with a batch's traces/progress.

## To use v2 for the next full batch
No extra flags — `SYS_PROMPT` is now v2 for every run. The retry-nudge is automatic on
`expected_outcome == "clarify"` seeds.
