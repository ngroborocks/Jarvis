# Safety Sweep — Commit / Verify / Adapter Backup (before any merge work)

Read-mostly sweep. **No merge, training, conversion, or system change was performed.**
Writes made: adapter backup zip + this report + one `git push` (feat/flesh-skills). No
code changed, nothing deleted, no force-push/rebase.

## Branch table (pushed? ahead/behind vs origin)
| Branch | On origin | ahead / behind | Note |
|--------|:---------:|:--------------:|------|
| **feat/auto-train-run** | ✅ | 0 / 0 | training branch — committed + pushed |
| feat/flesh-skills | ✅ | 0 / 0 | **was ahead 16 → pushed this sweep** (fast-forward) |
| feat/brain-dispatch, feat/council-harness, feat/milestone-watch, feat/planner-prototype, feat/routing-fixes, feat/screen-routing, feat/task-distillery, feat/teacher-batch, feat/teacher-prompt-v2, feat/tool-honesty, feat/training-pipeline, fix/smart-lane-search-gate, integration/converge, main | ✅ | 0 / 0 | already up to date |
| feat/agent-honesty | ⚠️ name not on origin | — | **tip reachable from origin/main** (commits backed up) |
| feat/confirm-and-routines | ⚠️ name not on origin | — | tip reachable from origin/main (backed up) |
| feat/local-screen-routing | ⚠️ name not on origin | — | tip reachable from origin/main (backed up) |
| feat/vault-and-skills | ⚠️ name not on origin | — | tip reachable from origin/main + others (backed up) |
| fix/sweep-cleanup | ⚠️ name not on origin | — | tip reachable from origin/main (backed up) |

**The 5 "local-only" branches have NO `origin/<name>` ref, but every one of their tips is
reachable from `origin/main` (and other pushed branches) — i.e. their commits are already
on origin. No work is at risk.** If you want the branch *names* on origin too, push them
explicitly (`git push -u origin <branch>`); I did not, to avoid publishing branches you may
have intentionally kept local (not "ahead of a remote", and no guessing).

Stashes: **none.** Remote: `origin` = github.com/ngroborocks/Jarvis.

## Phase 1 — uncommitted work (nothing committed, nothing stashed, nothing buried)
Working tree is NOT clean, but every change is accounted for and **left in place** — none
could be committed without guessing an owning branch (forbidden: "never move work between
branches"). Nothing here is a secret / .env / vault data.

| File | Δ | Classification | Disposition |
|------|---|----------------|-------------|
| **jarvis_phase0.py** | +6/-1 | **Intended** voice-STT tuning (`post_speech_silence_duration=0.8`, `silero_sensitivity=0.4` on the recorder). Audit-flagged 2026-06-30. Floated uncommitted across all branches; **no clear owning branch**. | **LEFT for operator** — commit to a voice/Phase-0 branch (or main). Not junk; do not discard. |
| Jarvis/.env.example | +7 | Intended — OpenRouter key **slot** in the template (no secret). Floating owning branch. | LEFT for operator |
| Jarvis/tools/config.py | +4 | Intended — `OPENROUTER_API_KEY`/`OPENROUTER_MODEL` runtime defs. Floating owning branch. | LEFT for operator |
| training/logs/export_stats.json | ~16 | Incidental — the 30B/rehearsal export overwrote this tracked batch-1 dry-run evidence file. | LEFT (original is in git history; `git checkout -- <file>` restores it). |

**Untracked (reported, not committed — ambiguous intent or should stay out of git):**
`.claude/`, `AUDIT_REPORT.md`, `BACKLOG.md`, `CLAUDE (2).md`, `DECISIONS.md`, `HANDOFF.md`
(old project docs — operator's call), `Jarvis/vault/…` (gitignored user data — never commit),
`training/unsloth_compiled_cache/` (build cache — gitignore candidate).

### jarvis_phase0.py — specific disposition
Left in place, uncommitted. It is a **real, intended** change (STT end-of-speech tuning),
not junk — so it was **not** stashed/discarded. It has no obvious owning feature branch and
committing it to the training branch would mis-file it, so it is flagged here for you to
commit to the right branch. Diff is 4 added lines / 1 changed line in the `AudioToTextRecorder(...)` call; no secrets.

## Phase 3 — trained 30B adapter backup
- **Source (intact, untouched):** `training/runs/20260713-131005/` — 27 GB total
  (final adapter 5.14 GB + 3 checkpoints @ ~7.8 GB each incl. optimizer states + derived files).
- **Backup:** `C:\Users\NEILG\Desktop\Jarvis_backups\adapter_20260713-131005.zip` (OUTSIDE the
  repo tree), **4.50 GB (4,829,498,590 bytes)**.
  - **sha256:** `9E058D0D4E196DE90F5844465D4C6BC05EDA33D3F2C1122DAE93430AE21BF4C1`
    (also written to `…zip.sha256`).
  - **Contents (verified, `tar -tf` exit 0):** the **full final adapter**
    `adapter_model.safetensors` (5.14 GB, attention + MoE experts) + `adapter_config.json`
    + tokenizer + `chat_template.jinja` + `train_stats.json` + `attn_only/` + `lora.gguf`.
  - **Excluded on purpose:** `checkpoint-30/60/82` and `optimizer.pt` (training-resume only,
    redundant with the final adapter, ~21 GB) — these remain intact in the original run dir.
- **Off-disk copy: NO.** Only `C:` exists (no second/external/cloud drive detected). This is a
  **same-disk backup only.** ⚠️ **Recommend the operator copy the zip to an external/cloud
  target** — until then, adapter + backup share one physical disk.

## GO / NO-GO
**GO — safe to proceed to the merge**, because:
- ✅ Working tree **accounted for** (4 floating changes classified + left + reported; none block the merge).
- ✅ **All work is on origin** (feat/auto-train-run pushed; flesh-skills pushed; local-only tips reachable from origin/main).
- ✅ **Adapter backed up + integrity-verified** (2 copies: original run dir + zip).

Two non-blocking caveats for the operator:
1. Backup is **same-disk only** — copy `adapter_20260713-131005.zip` off-disk for a true safety net.
2. 4 floating uncommitted changes (esp. `jarvis_phase0.py`) await your commit-to-correct-branch decision.
