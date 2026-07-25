"""Phase 3 mock proof for the v5 train-chain quality gate.

Builds a FAKE completed-generation state in a temp dir and asserts the gate
PASSES on a healthy fixture and FAILS correctly on each broken one. Also
exercises staging + the launch path in --dry (stops short of real training).
No GPU, no API calls, ntfy stubbed via CHAIN_V5_NTFY=0.

  python test_chain_v5_gate.py
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ["CHAIN_V5_NTFY"] = "0"

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import chain_v5_train as chain  # noqa: E402

RESULTS: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    RESULTS.append((name, bool(cond), detail))


# ------------------------------------------------------------- fixtures ----
def _row(cat: str, beh: str, i: int) -> dict:
    return {"text": f"<|im_start|>user\nfixture {cat} {beh} {i}<|im_end|>\n",
            "task_id": f"v5-{cat}-{i:05d}", "teacher": "deepseek/deepseek-v4-flash",
            "teacher_tier": "primary", "category": cat, "domain": "ABC"[i % 3],
            "behavior": beh, "hard": False, "source": "v5-gen"}


def build_fixture(root: Path, *, volume_factor: float = 1.0,
                  action_share: float = 0.5,
                  phase: str = "done",
                  coverage: float = 1.0,
                  drop_slice: str | None = None,
                  corrupt_sha: str | None = None,
                  surrender_category: str | None = None) -> chain.Paths:
    """Create a worktree-shaped training/ dir. Knobs produce the broken cases."""
    wt = root / "worktree" / "training"
    main = root / "main" / "training"
    (wt / "data").mkdir(parents=True, exist_ok=True)
    (wt / "teacher").mkdir(parents=True, exist_ok=True)
    (wt / "configs").mkdir(parents=True, exist_ok=True)
    (wt / "scripts").mkdir(parents=True, exist_ok=True)
    (main / "data").mkdir(parents=True, exist_ok=True)
    (main / "configs").mkdir(parents=True, exist_ok=True)

    # v5-only rows, per category, honoring the volume + action-share knobs
    rows: list[dict] = []
    for cat, target in chain.PASS_TARGETS.items():
        n = max(1, int(target * volume_factor))
        share = 0.0 if cat == surrender_category else action_share
        n_action = int(n * share)
        for i in range(n):
            beh = "action" if i < n_action else (
                "clarify" if i % 2 == 0 else "honest_failure")
            rows.append(_row(cat, beh, i))

    def write_jsonl(p: Path, recs: list[dict]) -> None:
        with open(p, "w", encoding="utf-8") as f:
            for r in recs:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")

    write_jsonl(wt / "data" / "train_v5_new_only.jsonl", rows)
    write_jsonl(wt / "data" / "train_v5_big.jsonl", rows)
    for d in "ABC":
        write_jsonl(wt / "data" / f"train_v5_domain{d}.jsonl",
                    [r for r in rows if r["domain"] == d])

    shas = {}
    for s in chain.SLICES:
        shas[s] = chain.sha256_file(wt / "data" / s)
    if corrupt_sha:
        shas[corrupt_sha] = "0" * 64
    (wt / "data" / "train_v5_big.manifest.json").write_text(
        json.dumps({"dataset": "train_v5_big.jsonl", "version": "v5",
                    "n_total": len(rows), "sha256": shas}, indent=2),
        encoding="utf-8")

    # `coverage` is required since the credit-halt fix: a checkpoint without it
    # predates that fix and is treated as untrustworthy (see
    # V5_CONTAMINATION_DIAGNOSIS.md §7). A healthy fixture reports full coverage.
    (wt / "teacher" / "generate_v5_checkpoint.json").write_text(
        json.dumps({"phase": phase, "n_pass": len(rows), "spend": 12.34,
                    "attempted": len(rows), "total_seeds": len(rows),
                    "coverage": coverage}),
        encoding="utf-8")
    (wt / "DATASET_V5_REPORT.md").write_text("# fixture report\n", encoding="utf-8")

    real_cfg = HERE / "configs"
    for name in ["queue_v5.yaml", "queue_8b_domainA_v5.yaml",
                 "queue_8b_domainB_v5.yaml", "queue_8b_domainC_v5.yaml",
                 "queue_30b_general_v5.yaml"]:
        if (real_cfg / name).is_file():
            shutil.copy2(real_cfg / name, wt / "configs" / name)
    shutil.copy2(HERE / "scripts" / "run_queue_v5_launcher.cmd",
                 wt / "scripts" / "run_queue_v5_launcher.cmd")

    if drop_slice:
        (wt / "data" / drop_slice).unlink()

    return chain.Paths(worktree_training=wt, main_training=main)


def data_gate(P: chain.Paths) -> chain.GateResult:
    """Gate items 1-4 (the data checks). Item 5 hits the real machine and is
    covered separately so the fixture tests stay hermetic and fast."""
    g = chain.GateResult()
    chain.gate_1_completion(P, g)
    if g.ok:
        chain.gate_2_integrity(P, g)
        chain.gate_3_volume(P, g)
        chain.gate_4_anti_surrender(P, g)
    return g


def failed_names(g: chain.GateResult) -> list[str]:
    return [n for n, ok, _d in g.checks if not ok]


# ---------------------------------------------------------------- tests ----
def test_healthy_passes(root: Path) -> None:
    P = build_fixture(root / "healthy")
    g = data_gate(P)
    check("HEALTHY fixture passes gate items 1-4", g.ok,
          str([(n, d) for n, ok, d in g.checks if not ok]))


def test_incomplete_generation(root: Path) -> None:
    for phase in ("paused", "main", "halted"):
        P = build_fixture(root / f"phase_{phase}", phase=phase)
        g = data_gate(P)
        check(f"phase={phase!r} FAILS completion (must never trigger training)",
              not g.ok and "1 completion" in failed_names(g), str(failed_names(g)))

    # phase=done but the run only covered a fraction of the seed pool — the
    # exact 2026-07-25 credit-halt shape.
    P = build_fixture(root / "lowcov", coverage=0.23)
    g = data_gate(P)
    check("phase=done with 23% coverage FAILS completion",
          not g.ok and "1 completion" in failed_names(g), str(failed_names(g)))


def test_missing_slice(root: Path) -> None:
    P = build_fixture(root / "missing", drop_slice="train_v5_domainB.jsonl")
    g = data_gate(P)
    check("MISSING SLICE fails integrity",
          not g.ok and "2 integrity" in failed_names(g), str(failed_names(g)))
    detail = [d for n, ok, d in g.checks if n == "2 integrity"][0]
    check("missing-slice failure names the file",
          "train_v5_domainB.jsonl" in detail, detail)


def test_bad_sha(root: Path) -> None:
    P = build_fixture(root / "badsha", corrupt_sha="train_v5_domainA.jsonl")
    g = data_gate(P)
    check("BAD SHA256 fails integrity",
          not g.ok and "2 integrity" in failed_names(g), str(failed_names(g)))
    detail = [d for n, ok, d in g.checks if n == "2 integrity"][0]
    check("bad-sha failure reports a mismatch",
          "sha256 mismatch" in detail, detail)


def test_under_volume(root: Path) -> None:
    P = build_fixture(root / "undervol", volume_factor=0.40)   # floor is 0.60
    g = data_gate(P)
    check("UNDER-VOLUME (40% of target) fails volume",
          not g.ok and "3 volume" in failed_names(g), str(failed_names(g)))
    detail = [d for n, ok, d in g.checks if n == "3 volume"][0]
    check("under-volume reports actuals", "%" in detail, detail)

    P2 = build_fixture(root / "okvol", volume_factor=0.65)
    g2 = data_gate(P2)
    check("65% of target PASSES volume (floor is 60%)", g2.ok,
          str(failed_names(g2)))


def test_surrender_mix(root: Path) -> None:
    P = build_fixture(root / "surrender", surrender_category="screen_grounded")
    g = data_gate(P)
    check("SURRENDER MIX (screen_grounded action=0%) fails anti-surrender",
          not g.ok and "4 anti-surrender" in failed_names(g), str(failed_names(g)))
    detail = [d for n, ok, d in g.checks if n == "4 anti-surrender"][0]
    check("anti-surrender failure names the category + says it teaches giving up",
          "screen_grounded" in detail and "giving up" in detail, detail)

    # just under the 25% floor must fail; just over must pass
    P_low = build_fixture(root / "share20", action_share=0.20)
    check("action share 20% fails (floor 25%)",
          "4 anti-surrender" in failed_names(data_gate(P_low)))
    P_ok = build_fixture(root / "share30", action_share=0.30)
    check("action share 30% passes", data_gate(P_ok).ok)


def test_anti_surrender_reports_either_way(root: Path) -> None:
    P = build_fixture(root / "report_share", action_share=0.50)
    g = data_gate(P)
    detail = [d for n, ok, d in g.checks if n == "4 anti-surrender"][0]
    check("action-share is reported for EVERY category even on pass",
          all(c in detail for c in chain.PASS_TARGETS), detail)


def test_gate_failed_md(root: Path) -> None:
    P = build_fixture(root / "gatefail", volume_factor=0.10)
    g = data_gate(P)
    chain.write_gate_failed(P, g)
    check("GATE_FAILED.md is written on failure", P.gate_failed.is_file())
    txt = P.gate_failed.read_text(encoding="utf-8")
    check("GATE_FAILED.md says training was NOT started",
          "NOT started" in txt, txt[:200])
    check("GATE_FAILED.md lists the specific failing check",
          "3 volume" in txt, txt[:400])


def test_staging_and_dry_launch(root: Path) -> None:
    P = build_fixture(root / "staging")
    ok, detail = chain.stage_dataset(P)
    check("staging copies datasets + configs into the main repo", ok, detail)
    for s in chain.SLICES:
        check(f"staged {s} exists in main repo", (P.main_data / s).is_file())
    check("staged config exists in main repo",
          (P.main_configs / "queue_v5.yaml").is_file())
    check("staging re-verified sha256 AFTER the copy",
          "re-verified after copy" in detail, detail)

    ok2, detail2 = chain.launch_queue(P, dry=True)
    check("--dry launch stops short of real training", ok2 and "skipped" in detail2,
          detail2)


def test_staging_detects_post_copy_corruption(root: Path) -> None:
    """The gate verifies sha BEFORE staging; staging must verify again AFTER,
    because a truncated copy is exactly what must not reach a 34-hour job."""
    P = build_fixture(root / "postcopy")
    real_copy = shutil.copy2

    def truncating_copy(src, dst, *a, **k):
        out = real_copy(src, dst, *a, **k)
        if str(dst).endswith("train_v5_domainC.jsonl"):
            Path(dst).write_text("truncated\n", encoding="utf-8")
        return out

    shutil.copy2 = truncating_copy
    try:
        ok, detail = chain.stage_dataset(P)
    finally:
        shutil.copy2 = real_copy
    check("staging FAILS when a copy lands corrupt",
          not ok and "POST-COPY" in detail, detail)


def test_arm_waits_then_gives_up(root: Path) -> None:
    """--arm must NOT launch while generation is unfinished."""
    P = build_fixture(root / "armwait", phase="main")
    rc = chain.mode_arm(P, dry=True, poll=0, max_polls=2)
    check("--arm does not launch while generation is incomplete", rc == 2,
          f"rc={rc}")


def test_arm_respects_watcher_pause(root: Path) -> None:
    P = build_fixture(root / "armpause")
    P.watcher_pause.write_text("operator", encoding="utf-8")
    rc = chain.mode_arm(P, dry=True, poll=0, max_polls=3)
    check("--arm exits WITHOUT launching when the watcher sentinel exists",
          rc == 0, f"rc={rc}")


def test_arm_full_dry_path(root: Path) -> None:
    """Healthy fixture end-to-end: gate -> stage -> (dry) launch.

    Gate item 5 is stubbed HERE ONLY, because it inspects the venv under
    `main_training`, and this fixture's main_training is a temp dir by design —
    pointing it at the real main repo would make the test write real datasets
    into it. Item 5 is proven for real, unstubbed, in
    test_real_environment_check() below; this test is about the orchestration
    path (gate -> stage -> launch), not the environment probe.
    """
    P = build_fixture(root / "armfull")
    real_env = chain.gate_5_environment

    def stub_env(paths, g):
        g.add("5 environment", True, "STUBBED in test_arm_full_dry_path; the "
              "real probe is covered by test_real_environment_check")

    chain.gate_5_environment = stub_env
    try:
        rc = chain.mode_arm(P, dry=True, poll=0, max_polls=1)
    finally:
        chain.gate_5_environment = real_env
    check("--arm on a healthy fixture runs gate->stage->(dry)launch", rc == 0,
          f"rc={rc}")
    check("full dry path staged the data into the fixture main repo",
          (P.main_data / "train_v5_big.jsonl").is_file())


def test_real_environment_check() -> None:
    """Gate item 5 against the REAL machine (not a fixture)."""
    P = chain.default_paths()
    g = chain.GateResult()
    chain.gate_5_environment(P, g)
    name, ok, detail = g.checks[0]
    check("gate item 5 runs against the real machine", True, detail)
    check("real machine satisfies gate item 5 (5090 + 60GB + venv imports)",
          ok, detail)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="chain_v5_fixt_") as td:
        root = Path(td)
        for fn in [test_healthy_passes, test_incomplete_generation,
                   test_missing_slice, test_bad_sha, test_under_volume,
                   test_surrender_mix, test_anti_surrender_reports_either_way,
                   test_gate_failed_md, test_staging_and_dry_launch,
                   test_staging_detects_post_copy_corruption,
                   test_arm_waits_then_gives_up,
                   test_arm_respects_watcher_pause,
                   test_arm_full_dry_path]:
            try:
                fn(root)
            except Exception as e:  # noqa: BLE001
                check(f"{fn.__name__} raised", False, f"{type(e).__name__}: {e}")
        try:
            test_real_environment_check()
        except Exception as e:  # noqa: BLE001
            check("test_real_environment_check raised", False,
                  f"{type(e).__name__}: {e}")

    n_fail = sum(1 for _n, ok, _d in RESULTS if not ok)
    for name, ok, detail in RESULTS:
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}"
              + (f"\n         {detail[:300]}" if detail and not ok else ""))
    print(f"\n{len(RESULTS) - n_fail}/{len(RESULTS)} checks passed")
    return 1 if n_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
