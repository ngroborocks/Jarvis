# Jarvis Training Pipeline — Build Report

**Goal:** stand up the complete QLoRA → merge → GGUF → Ollama pipeline on the RTX 5090
and prove it end-to-end with a throwaway Qwen3-4B dry run, plus a pausable training
daemon. The real `qwen3:30b-a3b` brain training is **NOT** part of this run (gated on
graded trace data that does not exist yet).

- **Branch:** `feat/training-pipeline` (off `main`)
- **Host:** Windows 11, Python 3.12.10, native-Windows path (no WSL2 distro present)
- **GPUs:** GPU0 = RTX 5090 32 GB (training target) · GPU1 = RTX 4070 Ti 12 GB (voice/vision — never loaded)
- **All new code:** self-contained under `training/`. Protected files untouched
  (`killswitch.py`, `supervisor.py`, `brain/`, `llm.py` — read-only only).

---

## Per-phase results

| Phase | What | Result | Notes |
|------:|------|:------:|-------|
| 0 | Repo hygiene & CLAUDE.md reconciliation | **PASS** | 3 CLAUDE.md files reconciled; 8 duplicate pairs enumerated |
| 1 | Environment (5090 QLoRA stack) | **PASS** | native Windows; torch 2.10.0+cu128; verify_env PASS |
| 2 | Data formatter (Qwen3 no_think + masking) | **PASS** | 20 real + 60 synthetic; round-trip logged |
| 3 | 4B dry run end-to-end | **PASS** | valid tool call from `ollama run dryrun-4b` |
| 4 | Training daemon (pause/resume) | **PASS** | pause→resume→complete proven |
| 5 | Report & stop | **PASS** | this report + gated launch command |

---

## Phase 0 — Repo hygiene & CLAUDE.md reconciliation

Three `CLAUDE.md` files found:

| Path | Tracked | Lines | Role |
|------|:-------:|------:|------|
| `CLAUDE.md` (root) | yes | 89 | Canonical global rules (phased build, HARD RULES 1-7) |
| `Jarvis/CLAUDE.md` (nested) | yes | 481 (was) | Big design doc; duplicated root rules 1-7 |
| `CLAUDE (2).md` (root) | **no** | 81 | Stray "standing context / boss-coder" copy, modified today |

**Reconciliation (commit `chore: reconcile CLAUDE.md hierarchy`):** the nested
`Jarvis/CLAUDE.md` repeated the global HARD RULES 1-7 verbatim. Those were collapsed
to a pointer at the root file (single source of truth); the one Jarvis-runtime-specific
rule (rule 8, self-modification refusal — cross-referenced elsewhere as "rule #8") was
kept. No new rules invented. Net: −10 / +8 lines in the nested file.

`CLAUDE (2).md` is an untracked stray at the repo root (not a root-vs-nested filename
duplicate, since there is no `Jarvis/CLAUDE (2).md`). Left in place (nothing deleted).

### Duplicates found (root vs `Jarvis/` — nothing deleted)

| Filename | root | `Jarvis/` | Same? |
|----------|------|-----------|:-----:|
| `BUILD_RUNBOOK.md` | 6285 B | 6285 B | identical |
| `LICENSE` | 1089 B | 1089 B | identical |
| `jarvis-build-spec.md` | 15366 B | 15366 B | identical |
| `CLAUDE.md` | 4869 B | 29320 B | different |
| `README.md` | 18 B (stub) | 22424 B | different |
| `jarvis_phase0.py` | 7281 B | 305 B | different |
| `.gitignore` | 793 B | 319 B | different |
| `HANDOFF.md` ↔ `Jarvis/handoff.md` | 4121 B | 13753 B | different (name/case) |

**Blocker check:** `jarvis_phase0.py` exists at both levels (root = the real 7281 B
assistant entrypoint; `Jarvis/` = a 305 B stub). This is a potential Python import
shadow, but tonight's `training/` code imports none of it, so it is **not a blocker**
for this work. Flagged here for awareness. No other duplicate interferes with tonight.

---

## Phase 1 — Environment (PASS)

- **WSL2:** `wsl -l -v` → no installed distribution. Per the hard rule, WSL2 was **not**
  installed (would require a reboot). Built natively on Windows using Unsloth's
  `triton-windows` path.
- **venv:** `training/.venv` (Python 3.12.10).
- **llama.cpp:** repo cloned to `training/vendor/llama.cpp` (for `convert_hf_to_gguf.py`,
  pure Python). No C++ toolchain present (no cmake/cl/clang/g++), so the compiled
  `llama-quantize.exe` came from the official prebuilt Windows CPU release **b9969**
  (`training/vendor/llama-bin/`) instead of a from-source build — avoids a heavyweight
  MSVC install. Verified `llama-quantize --help` runs.
- **verify_env.py → `logs/env_check.txt`:** RTX 5090, `torch 2.10.0+cu128`, CUDA build
  12.8, cuDNN 91002, `sm_120` (Blackwell), 31.8 GiB VRAM, **bf16 supported**, 1024×1024
  GPU matmul OK. Device-name gate (`"5090" in name`) enforced by `gpu_guard`.

### Pinned versions (`training/requirements-lock.txt`, key entries)

| package | version |
|---------|---------|
| torch | 2.10.0+cu128 |
| unsloth | 2026.7.2 |
| unsloth_zoo | 2026.7.2 |
| transformers | 5.5.0 |
| trl | 0.24.0 |
| datasets | 4.3.0 |
| bitsandbytes | 0.49.2 |
| peft | 0.19.1 |
| accelerate | 1.14.0 |
| triton-windows | 3.7.1.post27 |
| gguf | 0.19.0 |

**Gotcha recorded:** installing `unsloth` downgraded torch to `2.10.0+cpu`; fixed by
force-reinstalling the cu128 build of the same version (`--no-deps`). Sequence captured
in the lockfile header. An optional fused cpp-extension kernel wants torch≥2.11 and is
skipped on 2.10 — non-fatal (pure-torch fallback).

---

## Phase 2 — Data formatter (PASS)

- **Real traces:** 20 in `Jarvis/vault/traces/smartlane.jsonl` (all pure-chat, 0 tool
  calls, all `success`). Rendered to `data/train.jsonl` with Qwen3's no_think template.
- **no_think correctness:** the empty think block `<think>\n\n</think>` is emitted
  exactly as the official template does (tokenizer reports `enable_thinking` support).
- **Loss masking:** assistant-tokens-only, wired into the trainer via
  `train_on_responses_only` using `INSTRUCTION_PART="<|im_start|>user\n"` /
  `RESPONSE_PART="<|im_start|>assistant\n"`.
- **Dry-run set:** real traces (20) < 50, so **60 THROWAWAY synthetic tool-call
  examples** were generated (`data/dryrun_synthetic.jsonl`), schema-valid against a
  static snapshot of the **47-tool** callable registry, covering all 47 tools. Tagged
  `SYNTHETIC-THROWAWAY`; never mixed with real data. (`train.jsonl` is gitignored like
  the source vault traces — it contains private utterances.)
- **Acceptance (`logs/format_sample.txt`):** one sample tokenized and decoded back;
  round-trip identical; shows the empty think block + a valid `<tool_call>`
  `{"name":"app_open","arguments":{"name":"OBS"}}`.

---

## Phase 3 — 4B dry run (PASS)

Unsloth QLoRA on `unsloth/Qwen3-4B-unsloth-bnb-4bit` (4-bit), r=16/alpha=32, ctx 2048,
bf16, gradient checkpointing, on the 5090 (VRAM freed first — `ollama ps` showed nothing
resident). The 1-epoch config (8 steps) was too undertrained to emit tool calls, so the
throwaway config was bumped to **8 epochs** to memorise the format.

| Stage | Time | Notes |
|-------|-----:|-------|
| train | 90.0 s | 8 epochs / 64 steps, **peak VRAM 4.02 GiB**, **645 tok/s**, loss → ~0.0003 |
| merge → fp16 | 380 s | folds LoRA into the fp16 base; 7.68 GB (first ever merge was 1022 s incl. a one-time 7.5 GB fp16-base download) |
| convert → GGUF f16 | 202 s | `convert_hf_to_gguf.py`; 7.68 GB |
| quantize → Q4_K_M | ~106 s | prebuilt `llama-quantize.exe`; **2.33 GB** |
| ollama create | 50 s | warm (layers cached); cold first import was 120 s |
| smoke | 0.45 s | — |

**Acceptance:** `ollama run dryrun-4b "Open Spotify."` →
`{"name": "app_open", "arguments": {"name": "Spotify"}}` — a syntactically valid,
schema-valid tool call (`logs/export_stats.json`, `valid_tool_call: true`). `dryrun-4b`
is a NEW tag; no existing Ollama model was modified or deleted.

**Fixes applied during Phase 3** (each a distinct root cause, all resolved):
1. TRL 0.24 API drift — `SFTConfig.max_length` (not `max_seq_length`), `SFTTrainer.processing_class` (not `tokenizer`).
2. Windows cp1252 `subprocess` decode crash on Ollama's UTF-8 output → forced UTF-8 + None-safe writes.
3. Export made resumable (skips completed merge/convert/quantize on re-run).
4. Ollama served Qwen3 in **thinking mode**, mismatching the no_think training format → added a custom Modelfile `TEMPLATE` reproducing the exact training prompt + a `num_predict` cap (verified first via raw `/api/generate`).

---

## Phase 4 — Training daemon (PASS)

`train_daemon.py` wraps `train_qlora.py`. Proven in `logs/daemon_test.log` (**OVERALL: PASS**):

- **Run 1 (fresh):** trained; `PAUSE` touched mid-run → sentinel seen at **step 11** →
  checkpoint saved → exit 0 → `daemon_state.json` `status: paused`.
- **Run 2 (`--resume auto`):** cleared the stale sentinel → **RESUMING** from step 11 →
  checkpoints at 20…120 → finished at **step 120** → exit 0 → `status: completed`
  (152.6 s, peak 4.12 GiB, 714 tok/s).
- **`--power-limit 550`** exercised: `nvidia-smi -pl` needs elevation, so it reported
  "Insufficient Permissions", logged it, and continued — the default (600 W) restore is
  in a `try/finally` (5090 limits: default 600 W, max 600 W, min 400 W).
- **ntfy:** wired for start / each checkpoint / completion / failure, reusing the project's
  `NTFY_TOPIC`/`NTFY_SERVER`. **Push is currently disabled because `NTFY_TOPIC` is blank**
  in `Jarvis/.env` (the user's own "leave blank to disable" setting). Calls no-op fail-soft;
  no topic was fabricated.

---

## Launching the real 30B-A3B run later (DO NOT RUN NOW)

Gated on honesty-verified, council/human-**graded** traces, which do not exist yet
(only 20 ungraded traces today). The config is staged at
`training/configs/brain_30b.yaml` (base `unsloth/Qwen3-30B-A3B-unsloth-bnb-4bit`, the HF
counterpart of Ollama `qwen3:30b-a3b`). When the graded set exists at
`training/data/train_graded.jsonl`, launch with:

```powershell
# from C:\Users\NEILG\Desktop\Jarvis\training  (with .venv active)
.\.venv\Scripts\python.exe train_daemon.py --config configs/brain_30b.yaml --power-limit 500
```

(Run PowerShell **as Administrator** if you want `--power-limit` to actually apply; it
degrades gracefully otherwise. Pause anytime with `New-Item PAUSE`; resume by re-running
the same command with `--resume auto`.)

---

## Open blockers

- **None blocking tonight's deliverable.** The pipeline is proven end-to-end on the 5090.
- **Gating (expected, not a defect):** the real 30B-A3B run needs graded trace data that
  does not exist yet — deliberately not started.
- **`--power-limit` needs elevation:** `nvidia-smi -pl` returns "Insufficient Permissions"
  unless PowerShell runs as Administrator. Handled gracefully (logged, run continues).
- **ntfy disabled:** `NTFY_TOPIC` is blank in `Jarvis/.env`; set it to receive phone pushes.
- **Duplicate `jarvis_phase0.py`** (root 7281 B vs `Jarvis/` 305 B) is an import-shadow
  risk in general but does **not** affect `training/` (self-contained). Not deleted.
- **`CLAUDE (2).md`** untracked stray left in place (nothing deleted, per instructions).
