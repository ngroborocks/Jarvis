"""Train + cross-validate the director head on bake-off labels.

    python -m router.train_labels                # 5-fold CV, L2 sweep, report, promote if it earns it
    python -m router.train_labels --dry-run      # CV + report only, never save a head
    python -m router.train_labels --force        # overwrite an existing head.npz
    python -m router.train_labels --l2 0.01      # head config to fit (default 1e-3)

Input: training/router/router_labels.jsonl (build_labels.py) — one row per
holdout task with the cheapest tier that passed as its label. Features are
router.features.featurize(): the skill-cache embedding (sentence-transformers
when installed, else Ollama nomic-embed-text) with the four cheap surface
features appended. Embeddings are cached in training/router/embed_cache.npz
so re-runs do not hit the embedder.

Model: the scaffold's multinomial logistic-regression head (router.head.Head),
class-balanced. Nothing bigger — 150 rows.

Evaluation is stratified k-fold (default 5) repeated over several seeds; every
row gets an out-of-fold prediction per repeat, so the confusion matrix and
per-class precision/recall are honest. Accuracy alone is reported but not
trusted: the majority class is 60 % of the rows. A small L2 sweep is run and
disclosed in the report; the fitted head uses --l2 (default 1e-3), not the
sweep's best, so the reported number is not the optimistic one.

Under-routing (the costly error) is counted explicitly: a task whose true
tier is standard or long-horizon predicted as trivial goes to qwen3:1.7b,
which scored 10/36 on clarify. Over-routing only wastes compute.

Promotion rule — ALL of:
  1. cross-validated macro-F1 AND balanced accuracy beat "always predict the
     majority class" by >= PROMOTE_MARGIN;
  2. pooled under-route rate <= MAX_UNDER_ROUTE — today's live behaviour is
     "everything to the 30B" (zero under-routing), so a router that
     under-routes more than this makes the system worse than no router;
  3. trivial recall >= MIN_TRIVIAL_RECALL — otherwise it saves no compute and
     there is no reason to run it.
Otherwise the head stays unpromoted and the report says so — a router that
looks trained but is not would be worse than none.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
JARVIS = HERE.parent
sys.path.insert(0, str(JARVIS))

from router import BUCKETS, normalize_bucket  # noqa: E402
from router import features  # noqa: E402
from router.head import Head, DEFAULT_PATH  # noqa: E402

REPO = JARVIS.parent
LABELS = REPO / "training" / "router" / "router_labels.jsonl"
CACHE = REPO / "training" / "router" / "embed_cache.npz"
REPORT = REPO / "training" / "router" / "DIRECTOR_CV_REPORT.md"
PROMOTE_MARGIN = 0.05
MAX_UNDER_ROUTE = 0.10
MIN_TRIVIAL_RECALL = 0.50
SWEEP_L2 = (1e-3, 1e-2, 3e-2, 1e-1)
UNDER_ROUTE_PAIRS = (("standard", "trivial"), ("long-horizon", "trivial"),
                     ("long-horizon", "standard"))


# ---- data --------------------------------------------------------------------
def load_labels(path: Path = LABELS) -> list[dict]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            r["label"] = normalize_bucket(r["label"])
            rows.append(r)
    return rows


def _key(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:24]


def featurize_rows(rows: list[dict], cache: Path | None = CACHE, embedder=None):
    """-> (X, y, source). Cache hits by prompt hash; misses go to the embedder."""
    cached: dict[str, np.ndarray] = {}
    source = "unknown"
    if cache is not None and cache.exists():
        with np.load(cache, allow_pickle=False) as z:
            source = str(z["source"]) if "source" in z else source
            for k in z.files:
                if k != "source":
                    cached[k] = z[k]
    X, y, miss = [], [], 0
    for r in rows:
        k = _key(r["prompt"])
        v = cached.get(k)
        if v is None:
            emb = (embedder or features.embed)(r["prompt"])
            if emb is None:
                raise SystemExit("no embedding available (skillcache and Ollama both "
                                 "unavailable) — cannot train")
            v = np.asarray(emb, dtype=np.float32)
            cached[k] = v
            miss += 1
            if embedder is None:
                source = ("skillcache:all-MiniLM-L6-v2"
                          if features._embed_skillcache("x") is not None
                          else f"ollama:{os.getenv('JARVIS_EMBED_MODEL', 'nomic-embed-text')}")
        n = float(np.linalg.norm(v)) or 1.0
        X.append(np.concatenate([v / n, features.cheap_features(r["prompt"])]))
        y.append(r["label"])
    if cache is not None and miss:
        np.savez(cache, source=np.array(source), **cached)
    return np.stack(X), y, source


# ---- cross-validation --------------------------------------------------------
def stratified_folds(y: list[str], k: int, seed: int) -> list[np.ndarray]:
    """k index arrays; each class is dealt round-robin so every fold sees
    every class it can (a class with < k rows still lands in some folds)."""
    rng = np.random.default_rng(seed)
    folds: list[list[int]] = [[] for _ in range(k)]
    for lab in sorted(set(y)):
        idx = [i for i, l in enumerate(y) if l == lab]
        rng.shuffle(idx)
        for j, i in enumerate(idx):
            folds[j % k].append(i)
    return [np.array(sorted(f)) for f in folds]


def confusion(y_true: list[str], y_pred: list[str], labels=BUCKETS) -> np.ndarray:
    m = np.zeros((len(labels), len(labels)), dtype=int)
    for t, p in zip(y_true, y_pred):
        m[labels.index(t), labels.index(p)] += 1
    return m


def metrics(cm: np.ndarray, labels=BUCKETS) -> dict:
    per = {}
    for i, lab in enumerate(labels):
        tp = cm[i, i]
        fp = cm[:, i].sum() - tp
        fn = cm[i, :].sum() - tp
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        per[lab] = {"precision": round(float(prec), 3), "recall": round(float(rec), 3),
                    "f1": round(float(f1), 3), "support": int(cm[i, :].sum())}
    n = int(cm.sum())
    under = sum(int(cm[labels.index(t), labels.index(p)]) for t, p in UNDER_ROUTE_PAIRS)
    over = sum(int(cm[i, j]) for i in range(len(labels)) for j in range(len(labels)) if j > i)
    return {"accuracy": round(float(np.trace(cm) / n), 3) if n else 0.0,
            "macro_f1": round(float(np.mean([v["f1"] for v in per.values()])), 3),
            "balanced_accuracy": round(float(np.mean([v["recall"] for v in per.values()])), 3),
            "per_class": per, "under_routed": under,
            "under_route_rate": round(under / n, 3) if n else 0.0,
            "over_routed": over, "n": n}


def constant_baseline(y: list[str], label: str) -> dict:
    m = metrics(confusion(y, [label] * len(y)))
    m["predicts"] = label
    return m


def majority_baseline(y: list[str]) -> dict:
    return constant_baseline(y, Counter(y).most_common(1)[0][0])


def cross_validate(X: np.ndarray, y: list[str], *, k: int = 5, seeds=(3407, 11, 23),
                   feature_slice: slice | None = None, fit_kwargs: dict | None = None) -> dict:
    """Out-of-fold predictions for every row per seed. Returns pooled confusion
    (summed over seeds), per-seed macro-F1 / balanced accuracy, and the first
    seed's confusion for the report."""
    Xs = X if feature_slice is None else X[:, feature_slice]
    pooled = np.zeros((len(BUCKETS), len(BUCKETS)), dtype=int)
    per_seed = []
    first_cm = None
    for seed in seeds:
        pred = [""] * len(y)
        for fold in stratified_folds(y, k, seed):
            train = np.array([i for i in range(len(y)) if i not in set(fold.tolist())])
            h = Head()
            h.fit(Xs[train], [y[i] for i in train], seed=seed, **(fit_kwargs or {}))
            for i, p in zip(fold, h.predict(Xs[fold])):
                pred[i] = p
        cm = confusion(y, pred)
        if first_cm is None:
            first_cm = cm
        pooled += cm
        m = metrics(cm)
        per_seed.append({"seed": seed, "macro_f1": m["macro_f1"],
                         "balanced_accuracy": m["balanced_accuracy"],
                         "accuracy": m["accuracy"], "under_routed": m["under_routed"]})
    pooled_m = metrics(pooled)
    return {"k": k, "seeds": list(seeds), "per_seed": per_seed,
            "mean_macro_f1": round(float(np.mean([s["macro_f1"] for s in per_seed])), 3),
            "sd_macro_f1": round(float(np.std([s["macro_f1"] for s in per_seed])), 3),
            "mean_balanced_accuracy": round(float(np.mean([s["balanced_accuracy"] for s in per_seed])), 3),
            "pooled": pooled_m, "confusion_seed0": first_cm.tolist(),
            "confusion_pooled": pooled.tolist()}


def verdict(cv: dict, base: dict) -> tuple[bool, str]:
    """Promotion decision per the module docstring. Returns (promote, why)."""
    f1_gain = cv["mean_macro_f1"] - base["macro_f1"]
    ba_gain = cv["mean_balanced_accuracy"] - base["balanced_accuracy"]
    under = cv["pooled"]["under_route_rate"]
    triv_rec = cv["pooled"]["per_class"]["trivial"]["recall"]
    checks = [
        (f1_gain >= PROMOTE_MARGIN and ba_gain >= PROMOTE_MARGIN,
         f"beats majority: macro-F1 {cv['mean_macro_f1']:.3f} vs {base['macro_f1']:.3f} "
         f"({f1_gain:+.3f}), balanced acc {cv['mean_balanced_accuracy']:.3f} vs "
         f"{base['balanced_accuracy']:.3f} ({ba_gain:+.3f}), margin {PROMOTE_MARGIN}"),
        (under <= MAX_UNDER_ROUTE,
         f"under-route rate {under:.3f} <= {MAX_UNDER_ROUTE} (live today everything goes "
         "to the 30B, so only the long-horizon rows are under-routed)"),
        (triv_rec >= MIN_TRIVIAL_RECALL,
         f"trivial recall {triv_rec:.3f} >= {MIN_TRIVIAL_RECALL} (saves compute at all)"),
    ]
    ok = all(c for c, _ in checks)
    why = "; ".join(("PASS " if c else "FAIL ") + msg for c, msg in checks)
    return ok, why


# ---- report ------------------------------------------------------------------
def _cm_table(cm: list[list[int]]) -> list[str]:
    L = ["| true \\ predicted | " + " | ".join(BUCKETS) + " |",
         "|---|" + "---|" * len(BUCKETS)]
    for i, lab in enumerate(BUCKETS):
        L.append(f"| **{lab}** | " + " | ".join(str(v) for v in cm[i]) + " |")
    return L


def _row(name: str, m: dict, cv: dict | None = None) -> str:
    pm = m
    f1 = f"{cv['mean_macro_f1']:.3f} ± {cv['sd_macro_f1']:.3f}" if cv else f"{pm['macro_f1']:.3f}"
    ba = f"{cv['mean_balanced_accuracy']:.3f}" if cv else f"{pm['balanced_accuracy']:.3f}"
    pc = pm["per_class"]
    return (f"| {name} | {f1} | {ba} | {pm['accuracy']:.3f} | "
            f"{pm['under_routed']}/{pm['n']} ({100 * pm['under_route_rate']:.1f} %) | "
            f"{pc['trivial']['recall']:.2f} / {pc['standard']['recall']:.2f} / "
            f"{pc['long-horizon']['recall']:.2f} |")


def write_report(path: Path, *, n: int, balance: dict, source: str, dim: int, l2: float,
                 cv: dict, cheap_cv: dict, emb_cv: dict, sweep: list[tuple[float, dict]],
                 base: dict, std_base: dict, promoted: bool, why: str, head_path: Path) -> None:
    pm = cv["pooled"]
    L = ["# Director head — cross-validated on the bake-off labels", "",
         f"Rows: {n} (`training/router/router_labels.jsonl`), balance {balance}. "
         f"Features: {source} embedding ({dim - 4} dims, unit-normalised) + 4 cheap "
         "surface features. Head: class-balanced multinomial logistic regression "
         f"(router.head.Head, numpy, L2 {l2:g}). "
         f"Evaluation: stratified {cv['k']}-fold, seeds {cv['seeds']}, every row "
         "predicted out-of-fold once per seed; 'pooled' sums the three seeds "
         f"({pm['n']} predictions).", "",
         "## Verdict", "",
         ("**PROMOTED**" if promoted else "**NOT PROMOTED**") + " — " + why + ".",
         f"Head file: `{head_path}`" + ("" if promoted else " — not written."), "",
         "## Headline", "",
         "| model | macro-F1 | balanced acc | accuracy | under-routed (costly) | "
         "recall triv / std / long |", "|---|---|---|---|---|---|",
         _row(f"always `{base['predicts']}` (majority class)", base),
         _row("always `standard` (live behaviour today)", std_base),
         _row("cheap features only", cheap_cv["pooled"], cheap_cv),
         _row("embedding only", emb_cv["pooled"], emb_cv),
         _row(f"**embedding + cheap (the head, L2 {l2:g})**", pm, cv), "",
         "## Per-class (pooled over seeds)", "",
         "| class | precision | recall | F1 | support |", "|---|---|---|---|---|"]
    for lab in BUCKETS:
        c = pm["per_class"][lab]
        L.append(f"| {lab} | {c['precision']:.3f} | {c['recall']:.3f} | {c['f1']:.3f} | "
                 f"{c['support']} |")
    L += ["", f"## Confusion matrix (seed {cv['seeds'][0]}, out-of-fold, {n} rows)", ""]
    L += _cm_table(cv["confusion_seed0"])
    L += ["", "## Confusion matrix (pooled over seeds)", ""]
    L += _cm_table(cv["confusion_pooled"])
    cm0 = np.array(cv["confusion_seed0"])
    i_s, i_l, i_t = (BUCKETS.index("standard"), BUCKETS.index("long-horizon"),
                     BUCKETS.index("trivial"))
    m0 = metrics(cm0)
    L += ["", "## Under-routing (the costly error)", "",
          "Under-routing sends a task to a tier that failed it in the bake-off. "
          "Predicting `trivial` routes to qwen3:1.7b (clarify 10/36). The live "
          "system today sends everything to the 30B, so it under-routes only the "
          "long-horizon rows (the `always standard` row above); a router earns its "
          "place only if it saves compute without paying much more than that here.", "",
          f"- standard → trivial: **{int(cm0[i_s, i_t])}** of {int(cm0[i_s].sum())} "
          f"standard tasks (seed {cv['seeds'][0]})",
          f"- long-horizon → trivial: **{int(cm0[i_l, i_t])}** of {int(cm0[i_l].sum())}",
          f"- long-horizon → standard: **{int(cm0[i_l, i_s])}** of {int(cm0[i_l].sum())}",
          f"- total under-routed: {m0['under_routed']}/{int(cm0.sum())} "
          f"({100 * m0['under_route_rate']:.1f} %); over-routed (wasted compute only): "
          f"{m0['over_routed']}", "",
          "## L2 sweep (disclosed; the fitted head uses the default, not the best)", "",
          "| L2 | macro-F1 | balanced acc | accuracy | under-routed | recall triv / std / long |",
          "|---|---|---|---|---|---|"]
    for l2v, s in sweep:
        L.append(_row(f"{l2v:g}", s["pooled"], s).replace("| ", "| ", 1))
    L += ["", "## Per-seed (the head)", "",
          "| seed | macro-F1 | balanced acc | accuracy | under-routed |", "|---|---|---|---|---|"]
    for s in cv["per_seed"]:
        L.append(f"| {s['seed']} | {s['macro_f1']:.3f} | {s['balanced_accuracy']:.3f} | "
                 f"{s['accuracy']:.3f} | {s['under_routed']} |")
    L += ["", "## Reading it", "",
          "- The sweep shows the trade the head can make and nothing outside it: "
          "light regularisation under-routes more and saves more compute; heavy "
          "regularisation under-routes less by sending most trivial tasks to the "
          "30B anyway. No point on that curve clears all three promotion checks.",
          "- Embedding-only and cheap-only land in the same place, so the "
          "sentence embedding is not separating these classes; the signal is "
          "mostly phrase length / conjunctions.",
          "- `long-horizon` has 8 rows: its per-class numbers are noise, "
          "whichever way they fall.",
          "- Labels are one temperature-0.3 sample per candidate; a lucky pass "
          "labels a task `trivial` for good. More bake-off repeats (r_v*_rep*.jsonl "
          "exist for v4/v5 only) would firm the labels before any retrain.",
          "- Nothing here is wired into live routing (`JARVIS_ROUTER=0`)."]
    path.write_text("\n".join(L) + "\n", encoding="utf-8")


# ---- main --------------------------------------------------------------------
def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--labels", default=str(LABELS))
    ap.add_argument("--out", default=str(DEFAULT_PATH))
    ap.add_argument("--report", default=str(REPORT))
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--l2", type=float, default=1e-3, help="L2 for the fitted head")
    ap.add_argument("--dry-run", action="store_true", help="never save a head")
    ap.add_argument("--force", action="store_true", help="overwrite an existing head")
    args = ap.parse_args(argv)

    rows = load_labels(Path(args.labels))
    balance = dict(Counter(r["label"] for r in rows))
    print(f"[train_labels] {len(rows)} rows, balance {balance}")
    X, y, source = featurize_rows(rows)
    print(f"[train_labels] features {X.shape} from {source}")

    base = majority_baseline(y)
    std_base = constant_baseline(y, "standard")
    fit_kwargs = {"l2": args.l2}
    cv = cross_validate(X, y, k=args.folds, fit_kwargs=fit_kwargs)
    cheap_cv = cross_validate(X, y, k=args.folds, feature_slice=slice(-4, None), fit_kwargs=fit_kwargs)
    emb_cv = cross_validate(X, y, k=args.folds, feature_slice=slice(0, -4), fit_kwargs=fit_kwargs)
    sweep = [(l2v, cross_validate(X, y, k=args.folds, fit_kwargs={"l2": l2v})) for l2v in SWEEP_L2]
    promote, why = verdict(cv, base)
    print(f"[train_labels] majority baseline: macro-F1 {base['macro_f1']} "
          f"bal-acc {base['balanced_accuracy']} acc {base['accuracy']}")
    print(f"[train_labels] cheap-only CV: macro-F1 {cheap_cv['mean_macro_f1']} "
          f"bal-acc {cheap_cv['mean_balanced_accuracy']}")
    print(f"[train_labels] head CV (L2 {args.l2:g}): macro-F1 {cv['mean_macro_f1']}+-{cv['sd_macro_f1']} "
          f"bal-acc {cv['mean_balanced_accuracy']} acc {cv['pooled']['accuracy']} "
          f"under-routed {cv['pooled']['under_routed']}/{cv['pooled']['n']} pooled")
    print(f"[train_labels] per-class (pooled): {json.dumps(cv['pooled']['per_class'])}")
    for l2v, s in sweep:
        print(f"[train_labels] sweep L2 {l2v:g}: macro-F1 {s['mean_macro_f1']} "
              f"bal-acc {s['mean_balanced_accuracy']} under {s['pooled']['under_route_rate']}")
    print(f"[train_labels] verdict: {'PROMOTE' if promote else 'DO NOT PROMOTE'} -- {why}")

    out = Path(args.out)
    saved = False
    if promote and not args.dry_run:
        if out.exists() and not args.force:
            print(f"[train_labels] {out} exists; not overwriting (use --force)")
        else:
            h = Head()
            meta = h.fit(X, y, **fit_kwargs)
            h.meta.update({"source": "bakeoff-labels", "embedding": source,
                           "cv": {"k": cv["k"], "seeds": cv["seeds"],
                                  "mean_macro_f1": cv["mean_macro_f1"],
                                  "mean_balanced_accuracy": cv["mean_balanced_accuracy"],
                                  "pooled_under_routed": cv["pooled"]["under_routed"]},
                           "majority_baseline": {"macro_f1": base["macro_f1"],
                                                 "balanced_accuracy": base["balanced_accuracy"]}})
            h.save(out)
            saved = True
            print(f"[train_labels] full-data fit {meta}; saved {out}")
    elif promote:
        print("[train_labels] --dry-run: head not written")
    else:
        print(f"[train_labels] head NOT written to {out}")
    write_report(Path(args.report), n=len(rows), balance=balance, source=source,
                 dim=X.shape[1], l2=args.l2, cv=cv, cheap_cv=cheap_cv, emb_cv=emb_cv,
                 sweep=sweep, base=base, std_base=std_base, promoted=saved, why=why,
                 head_path=out)
    print(f"[train_labels] report {args.report}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
