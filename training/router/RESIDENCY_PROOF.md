# Tier residency proof — micro tier and 30B resident together, on separate cards

Captured 2026-09-07 21:18 (local) on this box, Ollama 0.30.6, by
`python -m router.orchestrate --warm` followed by one `/api/chat` request to
each tier, then `/api/ps` on each daemon and `nvidia-smi`.

## Layout under test

Two Ollama daemons pinned with `CUDA_VISIBLE_DEVICES` before `ollama serve`,
each with `OLLAMA_MAX_LOADED_MODELS=3` and `OLLAMA_KEEP_ALIVE=-1`
(`scripts/start_ollama_tiers.cmd`). For this capture the daemons ran on spare
ports so the user's Ollama tray app (unpinned, `:11434`) was left untouched;
the orchestrator was pointed at them with `OLLAMA_HOST_URL` /
`JARVIS_MICRO_HOST_URL`.

| daemon | env | listening | GPU discovered (daemon log) |
|---|---|---|---|
| ollama-4070ti | `CUDA_VISIBLE_DEVICES=1` | `127.0.0.1:11435` | `inference compute id=0 filter_id=1 library=CUDA compute=8.9 description="NVIDIA GeForce RTX 4070 Ti"` |
| ollama-5090 | `CUDA_VISIBLE_DEVICES=0` | `127.0.0.1:11436` | `inference compute id=0 filter_id=0 library=CUDA compute=12.0 description="NVIDIA GeForce RTX 5090"` |

Each daemon saw exactly one card. GPU discovery took ~90 s per daemon on
first start (`llama-server GPU discovery watchdog timed out` warning, then
the card was found); requests before that point queue.

## `--warm` output

```json
[
  {"tier": "micro",    "model": "qwen3:1.7b",          "resident": true, "action": "load"},
  {"tier": "standard", "model": "jarvis-brain-v5-30b", "resident": true, "action": "load"}
]
```

## One request to each tier

- micro, `qwen3:1.7b` on `:11435`: replied (`"Sure!"`, with thinking).
- standard, `jarvis-brain-v5-30b` on `:11436`: replied `"OK."`,
  `load_duration` 133 ms (already resident), `total_duration` 534 ms.

## `/api/ps` AFTER both requests — both still loaded, nothing evicted

`:11435` (4070 Ti daemon):

```json
{"models":[{"name":"qwen3:1.7b","size":1702593821,"size_vram":1702593821,
  "details":{"family":"qwen3","parameter_size":"2.0B","quantization_level":"Q4_K_M"},
  "expires_at":"2318-12-18T20:05:33.229498207-06:00","context_length":4096}]}
```

`:11436` (5090 daemon):

```json
{"models":[{"name":"jarvis-brain-v5-30b:latest","size":21840212786,"size_vram":21840212786,
  "details":{"family":"qwen3moe","parameter_size":"30.5B","quantization_level":"Q4_K_M"},
  "expires_at":"2318-12-18T20:05:33.788814407-06:00","context_length":32768}]}
```

`size_vram == size` on both: each model is fully on its GPU, not split or
offloaded. `expires_at` in the year 2318 is Ollama's rendering of
`keep_alive=-1` (never unload).

## `nvidia-smi` at the same moment

```
index, name,                        memory.used [MiB], memory.total [MiB]
0,     NVIDIA GeForce RTX 5090,     21403,             32607
1,     NVIDIA GeForce RTX 4070 Ti,  3030,              12282
```

5090: 21.4 GB used = the 30B (21.8 GB reported by Ollama, KV cache included).
4070 Ti: 3.0 GB used = qwen3:1.7b (1.7 GB) + the tray app's resident
`nomic-embed-text` + desktop. Neither model touched the other card.

## What this does and does not show

- Shows: with per-daemon pinning, the micro tier and the 30B are resident at
  the same time on their intended cards, and a request to one does not evict
  or reload the other.
- Does not show: the production `:11434` layout. The tray app's server is
  unpinned (both cards visible) and would have to be replaced by
  `start_ollama_tiers.cmd`'s 5090 daemon; until then `router.orchestrate`
  with default hosts talks to the unpinned daemon for the standard tier and
  to nothing on `:11435`. That is an ops step, flagged in `.env.example`.
- Nothing here is wired into the live turn loop (`JARVIS_ROUTER=0`).
