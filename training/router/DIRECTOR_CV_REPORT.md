# Director head — cross-validated on the bake-off labels

Rows: 150 (`training/router/router_labels.jsonl`), balance {'trivial': 90, 'long-horizon': 8, 'standard': 52}. Features: ollama:nomic-embed-text embedding (768 dims, unit-normalised) + 4 cheap surface features. Head: class-balanced multinomial logistic regression (router.head.Head, numpy, L2 0.001). Evaluation: stratified 5-fold, seeds [3407, 11, 23], every row predicted out-of-fold once per seed; 'pooled' sums the three seeds (450 predictions).

## Verdict

**NOT PROMOTED** — PASS beats majority: macro-F1 0.401 vs 0.250 (+0.151), balanced acc 0.411 vs 0.333 (+0.078), margin 0.05; FAIL under-route rate 0.180 <= 0.1 (live today everything goes to the 30B, so only the long-horizon rows are under-routed); PASS trivial recall 0.544 >= 0.5 (saves compute at all).
Head file: `C:\Users\NEILG\Desktop\Jarvis\Jarvis\router\head.npz` — not written.

## Headline

| model | macro-F1 | balanced acc | accuracy | under-routed (costly) | recall triv / std / long |
|---|---|---|---|---|---|
| always `trivial` (majority class) | 0.250 | 0.333 | 0.600 | 60/150 (40.0 %) | 1.00 / 0.00 / 0.00 |
| always `standard` (live behaviour today) | 0.172 | 0.333 | 0.347 | 8/150 (5.3 %) | 0.00 / 1.00 / 0.00 |
| cheap features only | 0.352 ± 0.010 | 0.485 | 0.387 | 29/450 (6.4 %) | 0.26 / 0.57 / 0.62 |
| embedding only | 0.383 ± 0.024 | 0.388 | 0.522 | 89/450 (19.8 %) | 0.57 / 0.51 / 0.08 |
| **embedding + cheap (the head, L2 0.001)** | 0.401 ± 0.019 | 0.411 | 0.529 | 81/450 (18.0 %) | 0.54 / 0.56 / 0.12 |

## Per-class (pooled over seeds)

| class | precision | recall | F1 | support |
|---|---|---|---|---|
| trivial | 0.653 | 0.544 | 0.594 | 270 |
| standard | 0.476 | 0.564 | 0.516 | 156 |
| long-horizon | 0.075 | 0.125 | 0.094 | 24 |

## Confusion matrix (seed 3407, out-of-fold, 150 rows)

| true \ predicted | trivial | standard | long-horizon |
|---|---|---|---|
| **trivial** | 49 | 31 | 10 |
| **standard** | 17 | 34 | 1 |
| **long-horizon** | 6 | 1 | 1 |

## Confusion matrix (pooled over seeds)

| true \ predicted | trivial | standard | long-horizon |
|---|---|---|---|
| **trivial** | 147 | 94 | 29 |
| **standard** | 60 | 88 | 8 |
| **long-horizon** | 18 | 3 | 3 |

## Under-routing (the costly error)

Under-routing sends a task to a tier that failed it in the bake-off. Predicting `trivial` routes to qwen3:1.7b (clarify 10/36). The live system today sends everything to the 30B, so it under-routes only the long-horizon rows (the `always standard` row above); a router earns its place only if it saves compute without paying much more than that here.

- standard → trivial: **17** of 52 standard tasks (seed 3407)
- long-horizon → trivial: **6** of 8
- long-horizon → standard: **1** of 8
- total under-routed: 24/150 (16.0 %); over-routed (wasted compute only): 42

## L2 sweep (disclosed; the fitted head uses the default, not the best)

| L2 | macro-F1 | balanced acc | accuracy | under-routed | recall triv / std / long |
|---|---|---|---|---|---|
| 0.001 | 0.401 ± 0.019 | 0.411 | 0.529 | 81/450 (18.0 %) | 0.54 / 0.56 / 0.12 |
| 0.01 | 0.388 ± 0.027 | 0.412 | 0.493 | 64/450 (14.2 %) | 0.45 / 0.62 / 0.17 |
| 0.03 | 0.391 ± 0.025 | 0.442 | 0.473 | 53/450 (11.8 %) | 0.39 / 0.64 / 0.29 |
| 0.1 | 0.397 ± 0.030 | 0.493 | 0.456 | 42/450 (9.3 %) | 0.35 / 0.63 / 0.50 |

## Per-seed (the head)

| seed | macro-F1 | balanced acc | accuracy | under-routed |
|---|---|---|---|---|
| 3407 | 0.427 | 0.441 | 0.560 | 24 |
| 11 | 0.392 | 0.400 | 0.520 | 28 |
| 23 | 0.384 | 0.392 | 0.507 | 29 |

## Reading it

- The sweep shows the trade the head can make and nothing outside it: light regularisation under-routes more and saves more compute; heavy regularisation under-routes less by sending most trivial tasks to the 30B anyway. No point on that curve clears all three promotion checks.
- Embedding-only and cheap-only land in the same place, so the sentence embedding is not separating these classes; the signal is mostly phrase length / conjunctions.
- `long-horizon` has 8 rows: its per-class numbers are noise, whichever way they fall.
- Labels are one temperature-0.3 sample per candidate; a lucky pass labels a task `trivial` for good. More bake-off repeats (r_v*_rep*.jsonl exist for v4/v5 only) would firm the labels before any retrain.
- Nothing here is wired into live routing (`JARVIS_ROUTER=0`).
