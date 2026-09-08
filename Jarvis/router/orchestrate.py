"""Tier orchestration — a director bucket -> a target model that is RESIDENT.

    python -m router.orchestrate --status     # /api/ps on every local tier host
    python -m router.orchestrate --warm       # load micro + standard, keep_alive=-1

Mapping (router.BUCKETS -> tier):

  trivial       micro tier    qwen3:1.7b        4070 Ti (CUDA 1)  :11435
  standard      standard tier the live 30B      5090    (CUDA 0)  :11434
  long-horizon  cloud tier when JARVIS_CLOUD=on (dispatch.cloud owns the hop
                and its confirm gate); otherwise the standard tier — the
                cascade tops out at the 30B and nothing leaves the machine.

Residency is the point. One Ollama daemon cannot pin different models to
different cards, so the layout is TWO daemons, each pinned with
CUDA_VISIBLE_DEVICES before `ollama serve` (scripts/start_ollama_tiers.cmd):
the 5090 daemon serves the standard tier on OLLAMA_HOST_URL, the 4070 Ti
daemon serves the micro tier (and the embedding model) on
JARVIS_MICRO_HOST_URL. Each daemon runs with OLLAMA_MAX_LOADED_MODELS=3 and
OLLAMA_KEEP_ALIVE=-1 so a second model never evicts the first and nothing is
unloaded between requests. ensure_resident() loads a model with keep_alive=-1
and NEVER sends keep_alive=0 or an unload; a model that is already in
/api/ps is left alone.

Flag: JARVIS_ROUTER (router.enabled), default OFF. With it off, route()
returns the standard tier without consulting the director and without
touching any daemon. Nothing in the live turn loop imports this module.
"""
from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass, asdict

from . import BUCKETS, DEFAULT_BUCKET, enabled, normalize_bucket

_TRUE = ("1", "on", "true", "yes")
MAX_LOADED_MODELS = 3            # documented daemon setting; see module docstring
KEEP_ALIVE = -1                  # forever; the only keep_alive this module sends


@dataclass(frozen=True)
class Tier:
    name: str                    # "micro" | "standard" | "cloud"
    model: str                   # Ollama tag, or the cloud model id
    host: str                    # daemon base URL; "" for the cloud tier
    cuda_device: int             # card the daemon is pinned to; -1 for cloud
    cloud: bool = False

    def as_dict(self) -> dict:
        return asdict(self)


def cloud_enabled() -> bool:
    """JARVIS_CLOUD switch (default off). dispatch.cloud is the authority on
    WHETHER a given hop may happen; this only says whether the tier exists."""
    return os.getenv("JARVIS_CLOUD", "off").strip().lower() in _TRUE


def _standard_model() -> str:
    m = os.getenv("OLLAMA_MODEL", "").strip()
    if m:
        return m
    try:
        from dispatch import model_config as mc      # type: ignore
        return mc.MAIN_BRAIN.model
    except Exception:
        return "qwen3:30b-a3b"


def tiers() -> dict[str, Tier]:
    """Resolved from env on every call so tests (and .env edits) take effect."""
    micro = Tier("micro", os.getenv("JARVIS_MICRO_MODEL", "qwen3:1.7b").strip(),
                 os.getenv("JARVIS_MICRO_HOST_URL", "http://localhost:11435").rstrip("/"),
                 int(os.getenv("JARVIS_MICRO_DEVICE", "1")))
    standard = Tier("standard", _standard_model(),
                    os.getenv("OLLAMA_HOST_URL", "http://localhost:11434").rstrip("/"),
                    int(os.getenv("JARVIS_MAIN_DEVICE", "0")))
    cloud = Tier("cloud", os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini").strip(),
                 "", -1, cloud=True)
    return {"micro": micro, "standard": standard, "cloud": cloud}


def target_for(bucket: str, *, cloud: bool | None = None) -> Tier:
    """Bucket -> Tier. `cloud` overrides the JARVIS_CLOUD read (tests)."""
    b = normalize_bucket(bucket)
    t = tiers()
    if b == "trivial":
        return t["micro"]
    if b == "standard":
        return t["standard"]
    use_cloud = cloud_enabled() if cloud is None else bool(cloud)
    return t["cloud"] if use_cloud else t["standard"]


def route(text: str, *, predict=None, cloud: bool | None = None) -> dict:
    """{"bucket", "tier", "reason", "trained"}. Flag off -> standard, no model."""
    if not enabled():
        return {"bucket": DEFAULT_BUCKET, "tier": tiers()["standard"].as_dict(),
                "trained": False, "reason": "router disabled (JARVIS_ROUTER=0)"}
    from . import predict as _predict
    p = (predict or _predict)(text)
    tier = target_for(p["bucket"], cloud=cloud)
    return {"bucket": p["bucket"], "tier": tier.as_dict(), "trained": p.get("trained", False),
            "reason": p.get("reason", ""), "proba": p.get("proba")}


# ---- residency ---------------------------------------------------------------
def _http(method: str, url: str, body: dict | None = None, timeout: float = 120.0) -> dict:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8")
    return json.loads(raw) if raw.strip() else {}


def _canon(tag: str) -> str:
    return tag if ":" in tag else tag + ":latest"


def resident(host: str, *, http=None) -> list[dict]:
    """Models loaded on `host` per /api/ps: [{name, size_vram, size, expires_at}]."""
    try:
        out = (http or _http)("GET", host + "/api/ps")
    except Exception as e:  # noqa: BLE001 — a dead daemon is a state, not a crash
        return [{"error": f"{type(e).__name__}: {e}"}]
    return [{"name": m.get("name"), "size_vram": m.get("size_vram"),
             "size": m.get("size"), "expires_at": m.get("expires_at")}
            for m in (out.get("models") or [])]


def is_resident(tier: Tier, *, http=None) -> bool:
    if tier.cloud:
        return False
    names = {_canon(str(m.get("name") or "")) for m in resident(tier.host, http=http)}
    return _canon(tier.model) in names


def ensure_resident(tier: Tier, *, http=None) -> dict:
    """Load `tier.model` on its daemon with keep_alive=-1 if it is not already
    resident. Never unloads, never reloads, never sends keep_alive=0."""
    if tier.cloud:
        return {"tier": tier.name, "model": tier.model, "resident": False,
                "action": "none", "note": "cloud tier has no local residency"}
    if is_resident(tier, http=http):
        return {"tier": tier.name, "model": tier.model, "resident": True,
                "action": "none", "note": "already resident"}
    try:
        (http or _http)("POST", tier.host + "/api/generate",
                        {"model": tier.model, "keep_alive": KEEP_ALIVE})
    except Exception as e:  # noqa: BLE001
        return {"tier": tier.name, "model": tier.model, "resident": False,
                "action": "load", "error": f"{type(e).__name__}: {e}"}
    return {"tier": tier.name, "model": tier.model,
            "resident": is_resident(tier, http=http), "action": "load"}


def warm_local_tiers(*, http=None) -> list[dict]:
    t = tiers()
    return [ensure_resident(t["micro"], http=http), ensure_resident(t["standard"], http=http)]


def residency_report(*, http=None) -> dict:
    t = tiers()
    hosts = {}
    for name in ("micro", "standard"):
        tier = t[name]
        hosts.setdefault(tier.host, {"tiers": [], "models": None})
        hosts[tier.host]["tiers"].append({"tier": name, "model": tier.model,
                                          "cuda_device": tier.cuda_device})
    for host in hosts:
        hosts[host]["models"] = resident(host, http=http)
    return {"router_enabled": enabled(), "cloud_enabled": cloud_enabled(),
            "max_loaded_models": MAX_LOADED_MODELS, "keep_alive": KEEP_ALIVE,
            "hosts": hosts}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--warm", action="store_true", help="ensure micro + standard are resident")
    ap.add_argument("--status", action="store_true", help="print /api/ps per tier host")
    args = ap.parse_args(argv)
    if args.warm:
        print(json.dumps(warm_local_tiers(), indent=2))
    if args.status or not args.warm:
        print(json.dumps(residency_report(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
