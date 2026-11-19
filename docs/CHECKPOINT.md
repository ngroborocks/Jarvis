# CHECKPOINT — Restore Point `baseline-working-v1`

Known-good snapshot of Project Jarvis. Use this to return to a verified working
state after experimenting. **Documentation only — no app behavior is defined here.**

- **Checkpoint recorded:** 2026-06-29

---

## Git restore point

| Field | Value |
|-------|-------|
| Tag | `baseline-working-v1` (annotated) |
| Commit (full) | `133ef709bd3624176096aa82b739f5aba5092c62` |
| Commit (short) | `133ef70` |
| Branch | `main` (identical to `integration/converge` at tag time) |
| Commit date | 2026-06-24 18:10:52 -0500 |
| Remote | `origin` → https://github.com/ngroborocks/Jarvis.git |
| Tag message | "Honest merged baseline: qwen3:30b-a3b, real stream, trace collection on (133ef70)" |

**Restore to this point:**

```bash
git checkout baseline-working-v1        # detached HEAD at the snapshot
# or, to move a branch back to it:
git checkout main && git reset --hard baseline-working-v1
```

---

## Model state (Ollama) — for reproducibility

Captured via `ollama list` / `ollama show`. IDs are the short digests Ollama reports.

### Chat / brain model — `qwen3:30b-a3b`

| Property | Value |
|----------|-------|
| ID (digest) | `ad815644918f` |
| Size | 18 GB |
| Architecture | qwen3moe |
| Parameters | 30.5B (MoE, A3B active) |
| Context length | 262144 |
| Embedding length | 2048 |
| Quantization | Q4_K_M |
| Capabilities | completion, tools, thinking |

### Vision / screen-describe model — `qwen2.5vl:7b`

| Property | Value |
|----------|-------|
| ID (digest) | `5ced39dfa4ba` |
| Size | 6.0 GB |
| Architecture | qwen25vl |
| Parameters | 8.3B |
| Context length | 128000 |
| Embedding length | 3584 |
| Quantization | Q4_K_M |
| Capabilities | completion, vision |

**Re-pull these exact tags if missing:**

```bash
ollama pull qwen3:30b-a3b
ollama pull qwen2.5vl:7b
```

---

## Env var → model mapping (NAMES only — set values in `.env`, never committed)

| Env var | Selects | This baseline's model | Defined in |
|---------|---------|-----------------------|------------|
| `OLLAMA_MODEL` | local chat / brain model | `qwen3:30b-a3b` | `Jarvis/brain/llm.py` |
| `JARVIS_VISION_MODEL` | vision / screen-describe model | `qwen2.5vl:7b` | `Jarvis/tools/screen.py` |
| `JARVIS_ROUTER_MODEL` | fast intent router | (local, e.g. `llama3.2:1b`) | `Jarvis/dispatch/model_config.py` |
| `JARVIS_EMBED_MODEL` | embeddings / vector store | (local embed model) | app code |
| `JARVIS_SMART_CLAUDE_MODEL` | smart-lane Claude (cloud) | (Claude id) | `Jarvis/dispatch/model_config.py` |
| `JARVIS_TASK_MANAGER_MODEL` | task-board manager (cloud) | (Claude id) | `Jarvis/dispatch/model_config.py` |

Actual values live in `.env` (gitignored, holds secrets) — not reproduced here.
To reproduce this baseline, point `OLLAMA_MODEL` at `qwen3:30b-a3b` and
`JARVIS_VISION_MODEL` at `qwen2.5vl:7b`.

---

## Not captured here (back up by hand — they hold secrets / private data)

These are **intentionally excluded** from git and from this checkpoint. Copy them
yourself if you want them preserved alongside this restore point:

- **`.env`** — API keys and secrets. Copy to a safe location OUTSIDE the repo.
- **`vault/`** — traces and working-memory outputs (private data). Copy if you want
  to preserve the current traces.
