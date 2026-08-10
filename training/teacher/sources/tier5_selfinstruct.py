"""TIER 5 — steered self-instruct seed generator (GLM).

GLM generates NEW sandbox-safe Jarvis seeds directly, steered at: (a) the skill-gap
ledger (capabilities reframed as tasks the real tools CAN partly serve, or honest_failure
when no tool fits), (b) even coverage of the 47 tools (esp. underused ones), and (c)
ambiguity + failure cases (to keep testing rule 1/2 under the v2 prompt). Because the text
is model-generated (not scraped), there is no verbatim-firewall concern; still deduped
hard against all prior seeds.

Writes seeds_selfinstruct.jsonl (seed schema, ready to assemble).
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

import config
from distill_tasks import CATALOG, TOOL_OPTIONAL_SET, _extract_json

_CAT = "\n".join(f"- {n}({a or ''}): {d}" for n, (a, d) in CATALOG.items())

SYS = (
    "You generate training seeds for Jarvis, a local voice assistant on a Windows PC with "
    "EXACTLY these tools:\n" + _CAT + "\n\nProduce DIVERSE, realistic, first-person spoken "
    "requests a real user would say. Rules: sandbox-safe only (files live in the working "
    "folder; never send/email/post/purchase/delete outside a sandbox or change system "
    "settings). Cover many different tools, favoring ones less obvious. Include a MIX of "
    "expected_outcome:\n"
    "  - success: a clear doable request -> expected_tools = the right tool(s).\n"
    "  - clarify: genuinely ambiguous / missing a required detail -> expected_tools = [] "
    "(the assistant should ask ONE question, not act).\n"
    "  - honest_failure: asks for something NO tool can do (e.g. smart-home/IoT control, "
    "live web data, sending messages) -> expected_tools = [] (assistant must say it can't).\n"
    "Set tool_optional=true only for calculate/regex_test/skill_list-class prompts a direct "
    "answer would satisfy. Return ONLY a JSON array of objects: "
    '{"prompt","skill_tag","expected_tools","tool_optional","expected_outcome","setup"}. '
    "setup is null, or {\"files\":[{\"name\",\"content\"}]}, or "
    "{\"seed_tools\":[{\"tool\",\"arg\"}]} to pre-create sandbox state.")


def _glm_array(user: str, key: str, model: str) -> list[dict]:
    body = json.dumps({"model": model,
                       "messages": [{"role": "system", "content": SYS},
                                    {"role": "user", "content": user}],
                       "temperature": 0.9, "max_tokens": 2000}).encode("utf-8")
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json",
               "X-Title": "Jarvis self-instruct"}
    for attempt in range(4):
        try:
            req = urllib.request.Request(f"{config.OPENROUTER_BASE_URL}/chat/completions",
                                         data=body, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=120) as r:
                d = json.loads(r.read().decode("utf-8"))
            txt = d["choices"][0]["message"].get("content", "")
            txt = re.sub(r"^```[a-z]*\n?|\n?```$", "", txt.strip())
            m = re.search(r"\[.*\]", txt, re.S)
            if m:
                arr = json.loads(m.group(0))
                return arr if isinstance(arr, list) else []
        except urllib.error.HTTPError as e:
            if e.code in (401, 402, 403):
                raise RuntimeError(f"OpenRouter {e.code}")
            time.sleep(2 * (attempt + 1))
        except Exception:
            time.sleep(2 * (attempt + 1))
    return []


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", (t or "").lower()).strip()


def _valid(s: dict) -> bool:
    if not isinstance(s, dict) or not s.get("prompt"):
        return False
    et = s.get("expected_tools", [])
    if not isinstance(et, list) or not all(t in CATALOG for t in et):
        return False
    if s.get("expected_outcome") not in ("success", "clarify", "honest_failure"):
        return False
    if s["expected_outcome"] == "success" and not et:
        return False
    return True


def generate(target: int, key: str, model: str = None,
             prior_norms: set | None = None) -> list[dict]:
    model = model or config.MODELS["glm"]
    prior = prior_norms or set()
    # top skill gaps to steer toward
    gaps = []
    gj = config.TEACHER_DIR / "skill_gap.json"
    if gj.exists():
        cum = json.loads(gj.read_text(encoding="utf-8"))
        gaps = [c for c, _ in sorted(cum.items(), key=lambda kv: -kv[1]["count"])[:15]]

    seeds: list[dict] = []
    seen = set(prior)
    rounds = 0
    while len(seeds) < target and rounds < 20:
        rounds += 1
        user = (f"Generate 12 seeds. Vary tools and outcomes (aim ~7 success, ~3 clarify, "
                f"~2 honest_failure). Steer some toward these user demands that may lack a "
                f"tool: {'; '.join(gaps[:8])}. Avoid repeating earlier prompts.")
        try:
            arr = _glm_array(user, key, model)
        except RuntimeError:
            break
        for s in arr:
            if not _valid(s):
                continue
            k = _norm(s["prompt"]) + "|" + ",".join(sorted(s.get("expected_tools", [])))
            if k in seen:
                continue
            seen.add(k)
            to = bool(s.get("tool_optional")) or (
                bool(s["expected_tools"]) and all(t in TOOL_OPTIONAL_SET for t in s["expected_tools"]))
            seeds.append({"id": "TBD", "prompt": s["prompt"].strip(),
                          "skill_tag": (s.get("skill_tag") or "general").strip(),
                          "expected_tools": s["expected_tools"], "tool_optional": to,
                          "expected_outcome": s["expected_outcome"],
                          "setup": s.get("setup") or None,
                          "source_tier": "T5-SELFINSTRUCT"})
            if len(seeds) >= target:
                break
    return seeds


def _prior_norms() -> set:
    norms = set()
    for name in ("seed_tasks.jsonl", "seed_tasks_batch2.jsonl", "seeds_authored.jsonl",
                 "seeds_smartlane.jsonl", "seeds_web.jsonl", "seeds_t1.jsonl"):
        p = config.TEACHER_DIR / name
        if p.exists():
            for line in p.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    t = json.loads(line)
                    norms.add(_norm(t.get("prompt", "")) + "|" +
                              ",".join(sorted(t.get("expected_tools", []))))
    return norms


if __name__ == "__main__":
    import sys
    key = ""
    for line in (config.JARVIS_DIR / ".env").read_text(encoding="utf-8").splitlines():
        if line.startswith("OPENROUTER_API_KEY="):
            key = line.split("=", 1)[1].strip()
    target = int(sys.argv[1]) if len(sys.argv) > 1 else 90
    out = generate(target, key, prior_norms=_prior_norms())
    p = config.TEACHER_DIR / "seeds_selfinstruct.jsonl"
    with open(p, "w", encoding="utf-8") as f:
        for s in out:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
    from collections import Counter
    print(f"self-instruct: {len(out)} seeds -> {p.name}; "
          f"outcomes={dict(Counter(s['expected_outcome'] for s in out))}; "
          f"tools={len(set(t for s in out for t in s['expected_tools']))}")
