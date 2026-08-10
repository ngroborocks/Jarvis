# LIVE_TEST_V4_NOTES — v4 tags + live-drive ground truth

**Date:** 2026-07-24 · **Host:** RTX 5090 (32 GB) + RTX 4070 Ti · **Ollama:** 0.30.6

Records the four registered v4 Ollama tags and the ground-truth findings from a
live voice-drive session. Findings are written as observed; where a claim was
independently checkable against the code this session, the check result is noted
inline so nothing here is transcribed on faith (see finding **(e)**).

---

## Registered v4 tags

| Tag | Id | Size | Arch / source |
|---|---|---|---|
| `jarvis-brain-v4-30b:latest` | `851180ffb4ce` | **18 GB** | Qwen3-30B-A3B generalist, v4-big data — merged on RunPod (Neil), Q4_K_M GGUF |
| `jarvis-brain-v4-8b-domainA:latest` | `f1e6328ebd88` | **5.0 GB** | Qwen3-8B specialist — system/apps/desktop |
| `jarvis-brain-v4-8b-domainB:latest` | `7b4350fe9936` | **5.0 GB** | Qwen3-8B specialist — files/notes/data |
| `jarvis-brain-v4-8b-domainC:latest` | `a447cb64e413` | **5.0 GB** | Qwen3-8B specialist — info/web/meta/comms |

All four carry the qwen3 TEMPLATE + `<|im_start|>`/`<|im_end|>` stop tokens
copied verbatim from `Modelfile.brain-v3`. The 8B trio was merged + registered
on-box (see `training/merge/`); the 30B was merged on a rented A100 per
`training/merge/MERGE_30B_RUNPOD.md` and registered on-box.

### 30B smoke — PASS (independently verified this session)

```
$ ollama run jarvis-brain-v4-30b "Reply in one short sentence: what are you?"
I'm Qwen, a large language model developed by Alibaba Cloud.
```

Single clean sentence, terminated on its own in ~10.7 s, **no runaway loop** —
the `<|im_end|>` stop is honored (the v2 bare-Modelfile bug does not recur).
Exit 0. (The three 8B tags also smoke-passed at registration — see
`training/merge/REGISTER_{A,B,C}.md`.)

---

## Live findings

**(a) Valorant launch failed — stale configured path, not a code hardcode.**
Observed: `launch_valorant` did not launch; the install now lives at
`N:\Riot Games`. *Code check:* `Jarvis/tools/launch.py` is NOT hardcoded — it
runs `config.VALORANT_LAUNCH` from `.env` (launch.py:61), falling back to "no
Valorant launch command configured" when unset. So the live failure is a **stale
`.env` value** (points at the old `C:\Riot Games\...`) versus the actual
`N:\Riot Games` install — a config fix (update `VALORANT_LAUNCH` in `.env`), not
a code change. Recording the corrected root cause rather than "hardcoded path."

**(b) No `window_focus` chaining before screen ops.** The `window_focus` tool
exists and works (`Jarvis/tools/desktop.py:231`, registered :534), but nothing
auto-focuses the target window before a screen action — the model/router does
not chain `window_focus` → screen op, so screen actions can fire against the
wrong foreground window. Behavioral gap (routing), not a missing tool.

**(c) Screen clicking needs a coordinate-returning `screen_locate`.**
`screen_describe` returns *prose* (a description), which the planner can't turn
into a click. The vision-guided hands (`screen_click/type/press/scroll`,
`Jarvis/tools/screen_control.py:368-375`) DO ground internally via qwen2.5vl, but
there is **no exposed `screen_locate` primitive** that returns coordinates for
the reasoner to inspect/verify before acting (grep for `screen_locate`: none).
The gap: a first-class locate tool (qwen2.5vl grounding → coordinates) so
perceive→reason can decide on a target before the act step.

**(d) No multi-step decomposition — planner branch still unmerged.** Compound
goals aren't decomposed into steps at runtime. *Git check:* `feat/planner-prototype`
is NOT contained in `main` (still behind the `JARVIS_PLANNER` flag, default OFF).
Until it lands, only single-step turns execute.

**(e) HONESTY HELD — zero fabricated successes this session.** No action was
reported as succeeding when it did not. The failures above (Valorant launch, no
window focus, no locate, no decomposition) were surfaced as failures, not papered
over — which is the v3 honesty behavior holding under live load. Consistent with
this, the claims in (a),(c),(d) were re-checked against the source before being
written here.

---

## Suggested next steps (not done here — docs/merge task only)

1. `.env`: update `VALORANT_LAUNCH` to the `N:\Riot Games` path (config, not code).
2. Add a `screen_locate` tool returning coordinates (reuse the qwen2.5vl grounding
   already inside `screen_click`).
3. Chain `window_focus` ahead of screen ops in the router.
4. Land the planner (`feat/planner-prototype`) for multi-step decomposition.

These are behavior/tooling changes for a future coding dispatch, gated by the
usual review — recorded here as ground truth, not actioned.
