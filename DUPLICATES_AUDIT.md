# Duplicate File Audit — 2026-09-05

Read-only inventory of the whole repo for exact and near-duplicate files.
Method: every file hashed with sha256 (files over 64 MB were hashed only when
another file had the exact same byte size, since a unique size cannot be an exact
duplicate); name-pattern scan for ` (N)`, ` - Copy`, `_old`, `_backup`, `_bak`,
`.bak*`, `copy of `, and numeric suffixes; git tracking status checked per file.

Excluded from the walk: `.git/`, `node_modules/`, `__pycache__/`, `.venv/`, `venv/`,
`.pytest_cache/`. Nothing under `.env` was opened or hashed for content comparison
beyond the worktree note below.

## Headline numbers

| Metric | Count |
|---|---|
| Files scanned (total) | 5,621 |
| Files scanned, excluding the `jarvis-v5-data/` git worktree | 4,793 |
| Git-tracked files in scan | 458 |
| Exact-hash groups (size > 0) | 378 |
| ...of which are worktree mirror pairs (`X` vs `jarvis-v5-data/X`) | 296 |
| ...of which are training-run artifact groups (checkpoints/adapters) | 77 |
| ...of which are inside vendored `training/vendor/llama.cpp` | 11 |
| ...of which are inside `unsloth_compiled_cache/` folders | 18 |
| ...actionable code/doc groups outside those classes | 5 |
| Near-duplicate name-pattern candidates (outside worktree) | 8 |
| Groups auto-resolved in Phase 2 | 1 |
| Groups flagged for manual review | 8 (+ artifact classes, report-only) |

## Finding 0 — `jarvis-v5-data/` is a git worktree, not a stray copy

`jarvis-v5-data/.git` is a gitdir pointer to `.git/worktrees/jarvis-v5-data`, and
`git worktree list` shows it checked out on branch `fix/v5-contaminated-run`
(HEAD f8a8507, tracking `origin/fix/v5-contaminated-run`). Of its 828 files, 321
are byte-identical to the main checkout, 138 differ (the branch has diverged, and
most size deltas are consistent with CRLF vs LF line endings), and 369 exist only
on that branch (v5 chain scripts, teacher shard logs, bakeoff traces).

Every "duplicate" involving a `jarvis-v5-data/...` path is therefore expected and
is **excluded from resolution**. The diverging files include `Jarvis/killswitch.py`,
`Jarvis/supervisor.py`, `Jarvis/brain/*`, and `Jarvis/brain/llm.py` — all on the
PROTECTED list — plus `Jarvis/.env` (7,366 vs 7,183 bytes; not opened). None of
these were touched. Whether to keep, merge, or remove the worktree is a branch
decision for Neil (`git worktree remove`), not a file-cleanup action.

## Actionable groups (outside the worktree)

| # | Files | Kind | Size | Canonical & why | Unique content in non-canonical | Disposition |
|---|---|---|---|---|---|---|
| 1 | `CLAUDE.md` (tracked, 2 commits) vs `CLAUDE (2).md` (untracked, mtime 2026-07-12 01:03) | Near-duplicate, name pattern ` (2)` | 6,571 / 5,198 B | `CLAUDE.md` — git-tracked with history | **Entire file is unique.** It is a different document: "standing context for coding agents" (project overview, stack incl. Ollama digests, architecture invariants, boss/coder routing rules with the PROTECTED PATHS rule, IP/rename constraint, commands section flagged VERIFY-IN-REPO). No line of it appears in `CLAUDE.md` or in any other `.md` in the repo. Its mtime matches `HANDOFF.md`/`BACKLOG.md`/`DECISIONS.md` (also 2026-07-12 01:03), and BACKLOG P01 says those four planning docs were meant to be committed together on `chore/planning-docs`; this copy appears to be a browser-download rename. | **Phase 2: recover whole file into `CLAUDE.md` under a review heading, quarantine the source.** |
| 2 | `jarvis-build-spec.md` (root, tracked 1b8e782) vs `Jarvis/jarvis-build-spec.md` (tracked 94621e5) | Exact | 15,366 B | Ambiguous — both tracked, both from 2026-06-06 | none (identical) | Manual review |
| 3 | `BUILD_RUNBOOK.md` (root, tracked 1b8e782) vs `Jarvis/BUILD_RUNBOOK.md` (tracked 94621e5) | Exact | 6,285 B | Ambiguous — both tracked | none (identical) | Manual review |
| 4 | `LICENSE` (root, tracked 10c423a) vs `Jarvis/LICENSE` (tracked 94621e5) | Exact | 1,089 B | Ambiguous — both tracked | none (identical) | Manual review |
| 5 | `jarvis_phase0.py` (root, tracked, last touched a3cb86b 2026-07-13) vs `Jarvis/jarvis_phase0.py` (tracked, 305 B) | Same basename, different content | 7,281 / 305 B | Both tracked; the `Jarvis/` one is an explicit shim importing `supervisor.main`, the root one is the original Phase-0 talk loop that is still being tuned | n/a — intentionally different files | Not a duplicate; listed for completeness. No action. |
| 6 | `Jarvis/tests/test_skills_productivity.py` vs `Jarvis/tests/test_skills_productivity2.py` | Name pattern (numeric suffix), both tracked | 3,444 / 6,915 B | Both tracked, separate commits (b26105f, 28e5d2e), different docstrings ("notes + tasks" vs "journaling + reminders") | n/a — distinct test batches | Not a duplicate. No action. |
| 7 | `training/queue_state.json` (untracked, 2026-08-30) vs `training/queue_state.json.bak-20260810-002134` (untracked) | Near-duplicate, `.bak-<stamp>` | 2,435 / 1,912 B | The live file. The `.bak-<stamp>` is written deliberately by `training/restore_v4_state.py:110` | Older state snapshot (different hash); runtime JSON | Manual review — a tooling-made state backup. Merging JSON state into the live ledger is not possible without corrupting it, so the "recover unique content" rule does not apply. Left in place. |
| 8 | `training/queue_state_v5.json` (untracked, 2026-08-09) vs `.bak`, `.bak2`, `.bak3`, `.bak5` (untracked, 2026-07-28..30) | Near-duplicate, `.bak*` | 1,174 / 662, 623, 1,174, 623 B | The live file | All four differ from live and from each other (e.g. `.bak3` records job `status: running` vs live `pending`, older `updated` stamp). Runtime state, not prose. | Manual review — same reasoning as #7. Left in place. |
| 9 | `training/runs_queue/30b-general-v5/daemon_state.json` vs `daemon_state.json.bak` (both untracked) | Near-duplicate, `.bak` | 292 / 241 B | The live file | Different hash; training-run state | Manual review — lives inside a training-run folder (artifact policy). Left in place. |

Groups 2–4 are the "both tracked, don't guess" case from the dispatch. Root-level
copies came in via the "Add files via upload" commit; `Jarvis/` copies via the
Phase-0 commit the same day. Which location is canonical depends on where Neil
wants top-level docs to live.

## Byte-identical model artifacts — REPORT ONLY (not quarantined)

Eleven groups where a run's top-level `adapter_model.safetensors` is byte-identical
to its final checkpoint's copy (the trainer saves the final adapter twice). All
untracked. Total redundant bytes: about 22.4 GB. Left untouched per the dispatch;
disk-space vs provenance is Neil's call.

| Run folder | Identical pair | Size each |
|---|---|---|
| `training/runs/20260713-131005/` | `adapter_model.safetensors` = `checkpoint-82/adapter_model.safetensors` | 5.14 GB |
| `training/runs_queue/30b-general/20260716-113545/` | top-level = `checkpoint-1082/` | 5.14 GB |
| `training/runs_queue/30b-general-v5/20260727-011655/` | top-level = `checkpoint-3294/` | 5.14 GB |
| `training/_scratch_runs/20260728-002115/` | top-level = `checkpoint-41/` | 5.14 GB |
| `training/runs_queue/8b-domainA/20260717-212621/` | top-level = `checkpoint-378/` | 0.35 GB |
| `training/runs_queue/8b-domainA-v5/20260728-000357/` | top-level = `checkpoint-1262/` | 0.35 GB |
| `training/runs_queue/8b-domainB/20260717-222838/` | top-level = `checkpoint-434/` | 0.35 GB |
| `training/runs_queue/8b-domainC/20260717-233136/` | top-level = `checkpoint-272/` | 0.35 GB |
| `training/runs/20260712-050345/` | top-level = `checkpoint-8/` | 0.13 GB |
| `training/runs/20260712-055702/` | top-level = `checkpoint-64/` | 0.13 GB |
| `training/runs/20260713-115513/` | top-level = `checkpoint-82/` | 0.13 GB |

Verified NOT identical despite equal size (so left alone, as intended versioned
outputs): the two 8.05 GB `model.f16.gguf` files and the two 2.50 GB `Q4_K_M.gguf`
files under `runs/20260712-050345` vs `runs/20260712-055702`; their `merged/`
safetensors shards; all intermediate `checkpoint-N/adapter_model.safetensors` and
`optimizer.pt` files; the 5.14 GB `_corrupt_quarantine/ckpt2275_partial/.tmp2z1Ub0`.
126 large files shared a size with another file and proved unique on full hash.

Small per-checkpoint metadata that is identical across checkpoints of the same run
(66 groups: `training_args.bin` x11, `adapter_config.json` x8, `tokenizer.json`,
`tokenizer_config.json`, `rng_state.pth`, `README.md`, `chat_template.jinja`,
`config.json`, `generation_config.json`, `model.safetensors.index.json`) is normal
HF Trainer output and is not listed row by row. No action.

Byte-identical dataset files: none outside the worktree. The `training/data/train_v5_*.jsonl`
files match their worktree counterparts only (same branch lineage), which is
Finding 0, not a dataset duplicate.

## Generated / vendored duplicate classes — REPORT ONLY

- **`training/vendor/llama.cpp/`** (untracked upstream checkout): 11 exact groups
  internal to the vendor tree. Upstream's business; no action.
- **`unsloth_compiled_cache/`** (five copies: `Jarvis/`, `training/`, `training/merge/`,
  `training/teacher/`, and the worktree): 18 exact groups of auto-generated
  `Unsloth*Trainer.py` files. Regenerated on import; safe to delete at any time but
  not a duplicate-file decision. Consider adding `unsloth_compiled_cache/` to `.gitignore`.
- **`training/teacher/progress/*_done.txt`** (untracked): two groups of identical
  files (`bakeoff_{deepseek,glm,minimax,opus}_done.txt`; `claude_done.txt` =
  `glm_done.txt`). These are per-teacher progress markers whose content is the
  list of completed seed ids; identical content means the teachers finished the
  same set. Each file's *name* is the datum. Not clutter; no action.
- **Zero-byte files** (17): five tracked `__init__.py`/`.gitkeep` placeholders
  (plus their worktree mirrors), `training/logs/queue_v5_orchestrator.log`,
  `training/teacher/seeds_t3.jsonl`, four inside the vendor tree, and one oddity:
  `training/runs_queue/30b-general-v5/20260727-011655/99.124.231.135` (an empty
  file named like an IP address, mtime in the run window; probably a stray
  redirect from a shell command). Report only.

## PROTECTED — needs manual review (found, left untouched)

All PROTECTED-path hits are between the main checkout and the `jarvis-v5-data`
worktree (Finding 0). Content differs on the branch; nothing was diffed line by
line, moved, or edited:

- `Jarvis/killswitch.py` (4,910 B main vs 5,052 B worktree)
- `Jarvis/supervisor.py` (7,292 vs 7,482 B)
- `Jarvis/brain/llm.py` (6,581 vs 6,728 B)
- `Jarvis/brain/agent.py`, `planner.py`, `sanitize.py`, `thoughts.py`,
  `memory_budget.py` (identical), `_agent_check.py`, `_sanitize_check.py`,
  `_scenario_check.py`, `__init__.py`
- `Jarvis/.env` differs between the two checkouts (sizes only observed; contents
  never opened or hashed for comparison).

No PROTECTED file participates in any duplicate group *within* the main checkout.

## Phase 2 plan (what this dispatch will do)

1. Group 1 only: append the full text of `CLAUDE (2).md` to the bottom of
   `CLAUDE.md` under `## Recovered from CLAUDE (2).md (2026-09-05) — needs human review`,
   then `git mv` the source to `_quarantine/duplicates/CLAUDE (2).md`.
2. Everything else stays exactly as found.

Nothing is permanently deleted in this dispatch. `_quarantine/duplicates/` is the
review location; permanent removal is a separate manual step.
