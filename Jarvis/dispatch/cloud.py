"""Cloud escalation flag + the one path to the cloud tier.

    JARVIS_CLOUD=off (default)   the cascade's top tier is the local 30B; no
                                 request leaves the machine through the cascade
    JARVIS_CLOUD=on              long-horizon MAY escalate to the cloud provider
                                 (dispatch.providers.OpenRouterProvider stub, or
                                 the Claude CLI via JARVIS_CLOUD_PROVIDER=anthropic)

CLAUDE.md invariant, enforced here in code: escalation to the cloud tier is
NEVER silent. Local-tier auto-escalation (cache -> micro -> 8B -> 30B) is the
honesty backstop and needs no gate; the cloud hop requires an explicit
trigger (the user asked for it in their own words) or a confirm-gate "yes"
(tools.confirm). escalate() raises CloudNotAuthorized otherwise, and the
provider layer refuses independently while the flag is off, so a caller
cannot reach the cloud by skipping this module.

The cloud model returns a schema-validated plan; it never executes tools
(see dispatch.providers). escalate() hands the plan back with
executed=False — staging behind confirm, execution by the local dispatcher,
and honesty verification stay where they are today.

Nothing in the live turn loop calls this module.
"""
from __future__ import annotations

from typing import Callable

from router import normalize_bucket
from router.orchestrate import Tier, cloud_enabled as enabled, tiers  # noqa: F401 — re-export
from .providers import BrainProvider, CloudNotAuthorized, default_cloud_provider

CLOUD_BUCKET = "long-horizon"


def top_tier() -> Tier:
    """Where the cascade ends: the cloud tier when the flag is on, else the 30B."""
    t = tiers()
    return t["cloud"] if enabled() else t["standard"]


def may_escalate(bucket: str, *, explicit_trigger: bool = False,
                 confirmed: bool = False) -> tuple[bool, str]:
    """Pure decision. (allowed, reason). Never raises."""
    if not enabled():
        return False, ("JARVIS_CLOUD=off: cascade tops out at the local 30B; "
                       "no request leaves the machine")
    if normalize_bucket(bucket) != CLOUD_BUCKET:
        return False, f"bucket {bucket!r} is served locally; only {CLOUD_BUCKET} may escalate"
    if explicit_trigger:
        return True, "explicit trigger"
    if confirmed:
        return True, "confirm gate answered yes"
    return False, ("cloud hop requires an explicit trigger or a confirm-gate yes — "
                   "never silent")


def escalate(utterance: str, *, bucket: str, tools: tuple, arg_names: dict,
             snippets: list[dict] | tuple = (), explicit_trigger: bool = False,
             confirmed: bool = False, provider: BrainProvider | None = None) -> dict:
    """The only path to the cloud tier.

    Returns {"tier", "cloud", "plan", "executed": False, "provider", "reason"}.
    With the flag off or a non-long-horizon bucket the answer is the local
    standard tier and no provider is constructed or called. With the flag on
    and neither an explicit trigger nor a confirm, raises CloudNotAuthorized.
    """
    ok, reason = may_escalate(bucket, explicit_trigger=explicit_trigger, confirmed=confirmed)
    if not ok:
        if enabled() and normalize_bucket(bucket) == CLOUD_BUCKET:
            raise CloudNotAuthorized(reason)
        return {"tier": tiers()["standard"].as_dict(), "cloud": False, "plan": None,
                "executed": False, "provider": None, "reason": reason}
    prov = provider or default_cloud_provider()
    plan = prov.plan(utterance, tools, arg_names, snippets)
    return {"tier": tiers()["cloud"].as_dict(), "cloud": True, "plan": plan,
            "executed": False, "provider": prov.describe(), "reason": reason,
            "provider_error": prov.last_error}


def confirm_gate(utterance: str, run: Callable[[], str]) -> str:
    """Stage the cloud hop behind tools.confirm. Returns the question to speak;
    `run` executes only if the next utterance resolves the gate with a yes."""
    from tools import confirm
    model = tiers()["cloud"].model
    return confirm.stage(f"That needs the cloud model ({model}); your request "
                         "would leave this machine", run)
