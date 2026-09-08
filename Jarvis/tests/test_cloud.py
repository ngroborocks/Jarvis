"""
Cloud-escalation tests (dispatch.cloud + dispatch.providers) — fully offline.
Every socket/urlopen is trapped and recorded, so the tests PROVE no request
leaves the machine with the flag off rather than assuming it. Run:
    python -m tests.test_cloud

Covers: JARVIS_CLOUD default off -> top tier is the local 30B and nothing
egresses; on -> long-horizon may escalate but only with an explicit trigger
or a confirm-gate yes (never silent); the cloud provider returns a
schema-validated plan and never executes a tool; the OpenRouter stub honours
the contract with an injected transport and reports itself as a stub without
one; the confirm gate stages the hop behind tools.confirm.
"""

import os
import socket
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

for k in ("JARVIS_CLOUD", "JARVIS_CLOUD_PROVIDER", "OPENROUTER_API_KEY", "JARVIS_ROUTER"):
    os.environ.pop(k, None)
os.environ["OLLAMA_MODEL"] = "jarvis-brain-v5-30b"

# ---- egress trap: any network attempt is recorded; non-local ones are flagged ----
ATTEMPTS: list[str] = []
_LOCAL = ("localhost", "127.0.0.1")


def _trap_urlopen(req, *a, **kw):
    url = req.full_url if hasattr(req, "full_url") else str(req)
    ATTEMPTS.append(url)
    host = url.split("//", 1)[-1].split("/", 1)[0].split(":")[0]
    if host not in _LOCAL:
        raise AssertionError(f"EGRESS ATTEMPTED: {url}")
    raise ConnectionError("no daemon in tests")


def _trap_connect(*a, **kw):
    ATTEMPTS.append(f"socket:{a}")
    raise AssertionError(f"EGRESS ATTEMPTED (socket): {a}")


urllib.request.urlopen = _trap_urlopen
socket.create_connection = _trap_connect
socket.socket.connect = _trap_connect

from dispatch import cloud, providers  # noqa: E402
from dispatch.providers import CloudNotAuthorized  # noqa: E402
from tools import registry  # noqa: E402

TOOLS = ("note_add", "app_open")
ARGS = {"note_add": "text", "app_open": "name"}


class Sentinel(providers.BrainProvider):
    name = "sentinel"
    egress = True

    def _complete(self, prompt):
        raise AssertionError("provider must not be called")


def _no_run(*a, **kw):
    raise AssertionError("registry.run must never be called by a provider or escalate()")


def test_default_off_top_tier_is_local_and_nothing_egresses():
    ATTEMPTS.clear()
    assert cloud.enabled() is False
    assert cloud.top_tier().name == "standard" and cloud.top_tier().cloud is False
    assert cloud.top_tier().model == "jarvis-brain-v5-30b"
    r = cloud.escalate("plan my whole week and email everyone", bucket="long-horizon",
                       tools=TOOLS, arg_names=ARGS, explicit_trigger=True, confirmed=True,
                       provider=Sentinel())
    assert r["cloud"] is False and r["tier"]["name"] == "standard" and r["plan"] is None
    assert r["provider"] is None and "JARVIS_CLOUD=off" in r["reason"]
    assert r["executed"] is False
    # even holding an egress provider directly, the flag blocks it
    for p in (providers.OpenRouterProvider(api_key="k", transport=lambda *a: "[]"),
              providers.AnthropicProvider()):
        try:
            p.plan("x", TOOLS, ARGS)
            assert False, f"{p.name} planned with JARVIS_CLOUD off"
        except CloudNotAuthorized:
            pass
    assert ATTEMPTS == [], f"network touched with the flag off: {ATTEMPTS}"
    # the local provider may talk to localhost only (and only localhost was tried)
    lp = providers.OllamaProvider()
    assert lp.egress is False
    assert lp.plan("note that x", TOOLS, ARGS) is None          # daemon trapped -> None
    assert ATTEMPTS and all(a.startswith("http://localhost:11434") for a in ATTEMPTS), ATTEMPTS
    print("ok  JARVIS_CLOUD off: top tier = local 30B; zero egress; egress providers refuse")


def test_on_requires_explicit_trigger_or_confirm_never_silent():
    os.environ["JARVIS_CLOUD"] = "on"
    try:
        ATTEMPTS.clear()
        assert cloud.enabled() is True and cloud.top_tier().cloud is True
        ok, why = cloud.may_escalate("long-horizon")
        assert ok is False and "never silent" in why
        assert cloud.may_escalate("long-horizon", explicit_trigger=True) == (True, "explicit trigger")
        assert cloud.may_escalate("long_horizon", confirmed=True)[0] is True
        ok, why = cloud.may_escalate("standard", explicit_trigger=True)
        assert ok is False and "served locally" in why
        try:
            cloud.escalate("x", bucket="long-horizon", tools=TOOLS, arg_names=ARGS,
                           provider=Sentinel())
            assert False, "silent cloud hop went through"
        except CloudNotAuthorized as e:
            assert "never silent" in str(e)
        # a standard-bucket request never goes to the cloud even when asked
        r = cloud.escalate("x", bucket="standard", tools=TOOLS, arg_names=ARGS,
                           explicit_trigger=True, provider=Sentinel())
        assert r["cloud"] is False and r["tier"]["name"] == "standard"
        assert ATTEMPTS == []
    finally:
        os.environ.pop("JARVIS_CLOUD", None)
    print("ok  JARVIS_CLOUD on: long-horizon needs explicit trigger or confirm; standard stays local")


def test_cloud_plan_is_validated_and_never_executed():
    os.environ["JARVIS_CLOUD"] = "on"
    real_run = registry.run
    registry.run = _no_run
    try:
        good = providers.OpenRouterProvider(
            api_key="k", transport=lambda p, m, k: '[{"name": "note_add", "args": {"text": "hi"}}]')
        r = cloud.escalate("note hi", bucket="long-horizon", tools=TOOLS, arg_names=ARGS,
                           explicit_trigger=True, provider=good)
        assert r["cloud"] is True and r["tier"]["name"] == "cloud"
        assert r["plan"] == [{"name": "note_add", "args": {"text": "hi"}}]
        assert r["executed"] is False and r["provider"]["name"] == "openrouter"
        assert r["provider"]["egress"] is True
        # confirm-gate path is equivalent
        r2 = cloud.escalate("note hi", bucket="long-horizon", tools=TOOLS, arg_names=ARGS,
                            confirmed=True, provider=good)
        assert r2["plan"] == r["plan"] and r2["reason"] == "confirm gate answered yes"
        # an invented tool, an unknown arg, a gated tool: the whole plan is rejected
        for raw in ('[{"name": "shell_exec", "args": {"cmd": "rm -rf"}}]',
                    '[{"name": "note_add", "args": {"cmd": "x"}}]',
                    '[{"name": "web_search", "args": {"query": "x"}}]',
                    'CANNOT', 'not json'):
            bad = providers.OpenRouterProvider(api_key="k", transport=lambda p, m, k, raw=raw: raw)
            assert bad.plan("x", TOOLS, ARGS) is None, raw
        # the prompt the cloud sees lists ONLY the real tools
        seen = {}
        probe = providers.OpenRouterProvider(api_key="k",
                                             transport=lambda p, m, k: seen.update(p=p, m=m) or "CANNOT")
        probe.plan("x", TOOLS, ARGS)
        assert "note_add(text: string)" in seen["p"] and "app_open(name: string)" in seen["p"]
        assert "web_search" not in seen["p"] and seen["m"] == probe.model
    finally:
        registry.run = real_run
        os.environ.pop("JARVIS_CLOUD", None)
    print("ok  cloud plan: schema-validated over real tools, handed back unexecuted")


def test_openrouter_stub_without_transport_and_provider_flags():
    os.environ["JARVIS_CLOUD"] = "on"
    try:
        ATTEMPTS.clear()
        stub = providers.OpenRouterProvider()
        assert stub.plan("x", TOOLS, ARGS) is None
        assert stub.last_error and stub.last_error.startswith("stub"), stub.last_error
        nokey = providers.OpenRouterProvider(api_key="", transport=lambda *a: "[]")
        assert nokey.plan("x", TOOLS, ARGS) is None and "OPENROUTER_API_KEY" in nokey.last_error
        assert ATTEMPTS == [], "the stub must not open a connection"
        assert providers.OllamaProvider().egress is False
        assert providers.AnthropicProvider().egress is True
        assert providers.OpenRouterProvider().egress is True
        assert providers.default_cloud_provider().name == "openrouter"
        os.environ["JARVIS_CLOUD_PROVIDER"] = "anthropic"
        assert providers.default_cloud_provider().name == "anthropic-cli"
    finally:
        os.environ.pop("JARVIS_CLOUD", None)
        os.environ.pop("JARVIS_CLOUD_PROVIDER", None)
    print("ok  OpenRouter stub: contract intact, no transport -> None + 'stub' error, no socket")


def test_confirm_gate_stages_the_hop():
    from tools import confirm
    os.environ["JARVIS_CLOUD"] = "on"
    try:
        ran = []
        q = cloud.confirm_gate("book the whole trip", lambda: ran.append(1) or "cloud plan staged")
        assert "leave this machine" in q and "proceed" in q
        assert confirm.pending() is True and ran == []
        out = confirm.resolve("yes")
        assert out == "cloud plan staged" and ran == [1]
        assert confirm.pending() is False
    finally:
        os.environ.pop("JARVIS_CLOUD", None)
    print("ok  confirm_gate: hop staged behind tools.confirm, runs only on yes")


if __name__ == "__main__":
    test_default_off_top_tier_is_local_and_nothing_egresses()
    test_on_requires_explicit_trigger_or_confirm_never_silent()
    test_cloud_plan_is_validated_and_never_executed()
    test_openrouter_stub_without_transport_and_provider_flags()
    test_confirm_gate_stages_the_hop()
    print("\nALL CLOUD TESTS PASSED")
