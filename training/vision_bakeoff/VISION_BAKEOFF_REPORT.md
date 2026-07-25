# VISION_BAKEOFF_REPORT — local VLM grounding bake-off

**Branch:** `feat/screen-locate` · **Status:** built + mock-proven; **operator runs
the real bake-off**. This session did **no** model pulls and **no** real VLM
calls.

## What it measures

Which on-box vision model best grounds a named UI element to a clickable box.
Every candidate is scored through the **same runtime path** the live tool uses
(`tools.screen_locate.ground`), so the winner transfers directly.

- **PRIMARY — click-point-in-true-box:** the predicted box's centroid (what a
  click would hit) must land inside the UI-Automation truth box. This is the
  metric that actually matters for clicking.
- **SECONDARY — IoU:** overlap quality of predicted vs. true box.
- **Also logged:** mean latency per locate, peak VRAM (nvidia-smi) while that
  model is resident.

Ground truth is the **exact UIA element rect** (`ground_truth.py`), not a model's
opinion — so the score is objective.

## Candidates

| model | local now? | approx size | how to get it |
|---|---|---|---|
| `qwen2.5vl:7b` | ✅ yes (6.0 GB) | ~6 GB | incumbent — `JARVIS_VISION_MODEL` default |
| `llama3.2-vision:11b` | ❌ | ~7.8 GB | `ollama pull llama3.2-vision:11b` |
| `minicpm-v` | ❌ | ~5.5 GB | `ollama pull minicpm-v` (v2.6; strong at UI text) |
| `qwen3-vl` | ❌ | check | `ollama pull qwen3-vl` — **verify the tag exists** before relying on it |

Only `qwen2.5vl:7b` was present in `ollama list` at build time. Trim to the 3-4
you actually pull. **Do not** pull inside the harness — pull once, up front.

## How to run (operator)

1. **Capture 8 cases** — focus each app, then:
   ```
   python -m training.vision_bakeoff.capture apple_music
   python -m training.vision_bakeoff.capture chrome
   python -m training.vision_bakeoff.capture explorer_c      # File Explorer on C:\
   python -m training.vision_bakeoff.capture explorer_n      # File Explorer on N:\
   python -m training.vision_bakeoff.capture settings
   python -m training.vision_bakeoff.capture discord
   python -m training.vision_bakeoff.capture apple_music_np  # now-playing bar
   python -m training.vision_bakeoff.capture chrome_article
   ```
   Each writes `cases/<name>.png` + `cases/<name>.json` (UIA truth). `cases/` is
   gitignored (personal screenshots). Aim for windows that expose a UIA tree —
   canvas-only apps yield few elements (the tool warns).

2. **Pull** the candidates you want (sizes above), then **run**:
   ```
   python -m training.vision_bakeoff.run_vision_bakeoff
   ```
   Models load sequentially and unload between candidates. Results print as a
   matrix and save to `results/last_run.json`.

## Results matrix — FILL FROM THE REAL RUN

| model | hit@box (primary) | mean IoU | mean latency (ms) | peak VRAM (MB) |
|---|---|---|---|---|
| qwen2.5vl:7b | _tbd_ | _tbd_ | _tbd_ | _tbd_ |
| llama3.2-vision:11b | _tbd_ | _tbd_ | _tbd_ | _tbd_ |
| minicpm-v | _tbd_ | _tbd_ | _tbd_ | _tbd_ |
| qwen3-vl | _tbd_ | _tbd_ | _tbd_ | _tbd_ |

**Winner:** _tbd — highest hit@box, IoU as tiebreak, weighed against VRAM/latency
for the always-on budget._

## Applying the winner (operator — never edited here)

Set the winner in `.env` (this session never touches `.env`):
```
JARVIS_VISION_MODEL=<winning-model-tag>
```
`screen_locate`, `screen_describe`, and `screen_click` all read
`JARVIS_VISION_MODEL`, so the whole vision path switches with that one line.

## Mock proof (this session)

`python -m training.vision_bakeoff.run_vision_bakeoff --mock` → **GREEN**: a fake
VLM answer runs through the full parse → scale → score path for every candidate
(hit-rate 1.000, IoU 1.000), with zero model calls, pulls, or GPU. Unit tests:
`tests.test_screen_locate` 7/7, `training.vision_bakeoff.test_bakeoff` 6/6.

## READY

screen_locate tool + bake-off harness are built and mock-proven. The real
bake-off (capture → pull → run → pick winner → set `JARVIS_VISION_MODEL`) is the
operator's to run.
