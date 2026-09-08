"""
Tier-orchestration tests (router.orchestrate) — fully offline: the daemon
HTTP layer is injected, no Ollama is touched, no head file is read. Run:
    python -m tests.test_orchestrate

Proves the bucket -> model mapping (both label spellings), that the flag off
means "standard tier, no director, no daemon call", that JARVIS_CLOUD=off
keeps long-horizon on the local 30B, that residency is ensured with
keep_alive=-1 only (never 0, never an unload, never a reload of a resident
model), and that the launcher script pins the two daemons to different
cards with the documented residency settings.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

for k in ("JARVIS_ROUTER", "JARVIS_CLOUD", "OLLAMA_MODEL", "JARVIS_MICRO_MODEL",
          "JARVIS_MICRO_HOST_URL", "OLLAMA_HOST_URL", "JARVIS_MICRO_DEVICE",
          "JARVIS_MAIN_DEVICE", "OPENROUTER_MODEL"):
    os.environ.pop(k, None)
os.environ["OLLAMA_MODEL"] = "jarvis-brain-v5-30b"
os.environ["JARVIS_ROUTER_EMBED_FALLBACK"] = "none"

import router  # noqa: E402
from router import orchestrate as orc  # noqa: E402

JARVIS = Path(__file__).resolve().parent.parent
LAUNCHER = JARVIS / "scripts" / "start_ollama_tiers.cmd"


class FakeDaemons:
    """Two fake hosts; records every call; models loaded by /api/generate."""

    def __init__(self, loaded=None):
        self.loaded = {h: set(v) for h, v in (loaded or {}).items()}
        self.calls = []

    def __call__(self, method, url, body=None, timeout=None):
        host, _, path = url.partition("/api/")
        self.calls.append((method, host, path, body))
        if path == "ps":
            return {"models": [{"name": m, "size_vram": 1} for m in self.loaded.get(host, ())]}
        if path == "generate":
            assert body["keep_alive"] == -1, "only keep_alive=-1 may ever be sent"
            assert "prompt" not in body, "load-only: no prompt"
            self.loaded.setdefault(host, set()).add(orc._canon(body["model"]))
            return {"done": True}
        raise AssertionError(f"unexpected call {method} {url}")


def test_bucket_to_tier_mapping():
    t = orc.tiers()
    assert t["micro"].model == "qwen3:1.7b" and t["micro"].cuda_device == 1
    assert t["micro"].host == "http://localhost:11435"
    assert t["standard"].model == "jarvis-brain-v5-30b" and t["standard"].cuda_device == 0
    assert t["standard"].host == "http://localhost:11434"
    assert t["micro"].host != t["standard"].host, "two daemons, two cards"
    assert orc.target_for("trivial") == t["micro"]
    assert orc.target_for("standard") == t["standard"]
    assert orc.target_for("long-horizon", cloud=False) == t["standard"]
    assert orc.target_for("long_horizon", cloud=False) == t["standard"]
    c = orc.target_for("long-horizon", cloud=True)
    assert c.cloud is True and c.host == "" and c.cuda_device == -1
    try:
        orc.target_for("medium")
        assert False
    except ValueError:
        pass
    print("ok  trivial->1.7b@4070Ti(:11435), standard->30B@5090(:11434), long-horizon->cloud|30B")


def test_cloud_flag_default_off_keeps_long_horizon_local():
    assert orc.cloud_enabled() is False
    assert orc.target_for("long-horizon").name == "standard"
    os.environ["JARVIS_CLOUD"] = "on"
    try:
        assert orc.cloud_enabled() is True
        assert orc.target_for("long-horizon").name == "cloud"
    finally:
        os.environ.pop("JARVIS_CLOUD", None)
    assert orc.target_for("long-horizon").name == "standard"
    print("ok  JARVIS_CLOUD off (default): long-horizon tops out at the local 30B")


def test_router_flag_off_routes_standard_without_director_or_daemon():
    assert router.enabled() is False
    called = []
    r = orc.route("open spotify then play jazz", predict=lambda t: called.append(t) or {"bucket": "trivial"})
    assert r["bucket"] == "standard" and r["tier"]["name"] == "standard"
    assert r["trained"] is False and "disabled" in r["reason"]
    assert called == [], "director must not run with the flag off"
    os.environ["JARVIS_ROUTER"] = "1"
    try:
        r = orc.route("open spotify", predict=lambda t: {"bucket": "trivial", "trained": True,
                                                         "reason": "fake"})
        assert r["bucket"] == "trivial" and r["tier"]["model"] == "qwen3:1.7b"
    finally:
        os.environ.pop("JARVIS_ROUTER", None)
    print("ok  JARVIS_ROUTER=0 -> standard tier, director not consulted; =1 -> director's bucket")


def test_ensure_resident_loads_once_with_keep_alive_forever():
    d = FakeDaemons()
    t = orc.tiers()
    r = orc.ensure_resident(t["micro"], http=d)
    assert r["action"] == "load" and r["resident"] is True
    gens = [c for c in d.calls if c[2] == "generate"]
    assert len(gens) == 1 and gens[0][1] == t["micro"].host
    assert gens[0][3] == {"model": "qwen3:1.7b", "keep_alive": -1}
    # second call: already resident -> no generate, no reload
    d.calls.clear()
    r = orc.ensure_resident(t["micro"], http=d)
    assert r["action"] == "none" and r["resident"] is True
    assert not [c for c in d.calls if c[2] == "generate"]
    # standard tier goes to the OTHER host; both end up resident, neither evicted
    orc.ensure_resident(t["standard"], http=d)
    assert orc._canon("qwen3:1.7b") in d.loaded[t["micro"].host]
    assert orc._canon("jarvis-brain-v5-30b") in d.loaded[t["standard"].host]
    assert orc.is_resident(t["micro"], http=d) and orc.is_resident(t["standard"], http=d)
    # cloud tier: nothing to load, nothing called
    d.calls.clear()
    r = orc.ensure_resident(t["cloud"], http=d)
    assert r["action"] == "none" and d.calls == []
    print("ok  ensure_resident: load once with keep_alive=-1, never reload/evict; cloud no-op")


def test_warm_and_report_cover_both_hosts_and_dead_daemon_is_a_state():
    d = FakeDaemons()
    out = orc.warm_local_tiers(http=d)
    assert [o["tier"] for o in out] == ["micro", "standard"] and all(o["resident"] for o in out)
    rep = orc.residency_report(http=d)
    assert set(rep["hosts"]) == {"http://localhost:11435", "http://localhost:11434"}
    assert rep["max_loaded_models"] == 3 and rep["keep_alive"] == -1

    def dead(method, url, body=None, timeout=None):
        raise ConnectionError("refused")

    r = orc.resident("http://localhost:11435", http=dead)
    assert r and "error" in r[0]
    r = orc.ensure_resident(orc.tiers()["micro"], http=dead)
    assert r["resident"] is False and "error" in r
    print("ok  warm covers both hosts; a dead daemon is reported, not raised")


def test_launcher_pins_two_daemons_with_residency_settings():
    src = LAUNCHER.read_text(encoding="utf-8")
    assert "CUDA_VISIBLE_DEVICES=0" in src and "CUDA_VISIBLE_DEVICES=1" in src
    assert "OLLAMA_HOST=127.0.0.1:11434" in src and "OLLAMA_HOST=127.0.0.1:11435" in src
    assert f"OLLAMA_MAX_LOADED_MODELS={orc.MAX_LOADED_MODELS}" in src
    assert "OLLAMA_KEEP_ALIVE=-1" in src
    starts = [l for l in src.splitlines() if l.lower().startswith("start ") and "ollama serve" in l]
    assert len(starts) == 2, starts
    print("ok  launcher: two `ollama serve`, pinned to CUDA 0 / 1, max-loaded 3, keep-alive forever")


if __name__ == "__main__":
    test_bucket_to_tier_mapping()
    test_cloud_flag_default_off_keeps_long_horizon_local()
    test_router_flag_off_routes_standard_without_director_or_daemon()
    test_ensure_resident_loads_once_with_keep_alive_forever()
    test_warm_and_report_cover_both_hosts_and_dead_daemon_is_a_state()
    test_launcher_pins_two_daemons_with_residency_settings()
    print("\nALL ORCHESTRATE TESTS PASSED")
