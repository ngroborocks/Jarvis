"""Phase 1 — the task distillery (source-agnostic).

Turns raw external demand items ({text, source_tier, source_ref}) into sandbox-safe
Jarvis seed tasks. FIREWALL: raw text is an IDEA only. Every accepted seed prompt is
REWRITTEN by GLM into natural first-person voice-assistant phrasing — no usernames,
handles, or quoted sentences from any source ever appear in a seed.

Per item, one GLM call classifies it:
  in_registry     -> rewrite + map skill_tag/expected_tools/tool_optional/outcome/setup
  out_of_registry -> append to the skill-gap ledger (capability description only)
  discard         -> drop (unsafe / not-a-task / irrelevant), with a reason

Seed schema: {id, prompt, skill_tag, expected_tools, tool_optional, expected_outcome,
              setup?, source_tier}
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from collections import Counter
from pathlib import Path

import config

# Concise catalog of the 47 callable tools: name -> (arg or None, one-line purpose).
CATALOG: dict[str, tuple[str | None, str]] = {
    "app_open": ("name", "launch a desktop app by name"),
    "browser_tab": ("url", "open a browser tab (URL, site name, or search terms)"),
    "window_list": (None, "list open windows"),
    "window_minimize": ("title", "minimize a window by title"),
    "window_restore": ("title", "restore a window by title"),
    "window_maximize": ("title", "maximize a window by title"),
    "window_focus": ("title", "bring a window to the front by title"),
    "window_close": ("title", "close a window by title"),
    "file_search": ("query", "search the user's files by name/content"),
    "file_open": ("path", "open a file in its default app"),
    "file_read": ("path", "read a text file's contents"),
    "folder_list": ("path", "list files in a folder"),
    "screen_capture": (None, "take a screenshot"),
    "screen_describe": (None, "describe what is currently on screen"),
    "screen_click": ("target", "click an on-screen element by description"),
    "note_add": ("text", "save a quick note"),
    "note_read": (None, "read back saved notes"),
    "task_add": ("text", "add a to-do item"),
    "task_list": (None, "list to-do items"),
    "task_done": ("spec", "mark a to-do item done"),
    "journal_add": ("text", "append to the dated journal"),
    "journal_read": (None, "read the journal"),
    "reminder_add": ("text", "set a reminder"),
    "reminder_list": (None, "list reminders"),
    "flashcard_add": ("spec", "add a flashcard (front | back)"),
    "flashcard_quiz": (None, "quiz from saved flashcards"),
    "contact_add": ("spec", "save a contact (name | detail)"),
    "contact_lookup": ("query", "look up a saved contact"),
    "daily_brief": (None, "read the morning rollup"),
    "vault_search": ("query", "search the knowledge vault"),
    "vault_read": ("name", "read a vault note by name"),
    "vault_recall": ("query", "recall stored knowledge"),
    "regex_test": ("spec", "test a regex (pattern | string)"),
    "calculate": ("expr", "evaluate an arithmetic expression"),
    "dispatch_status": (None, "status of background dispatched coding jobs"),
    "skill_list": ("query", "list Jarvis's skills/capabilities"),
    "usage_report": (None, "report API usage/spend"),
    "self_check": (None, "run a health self-check"),
    "vault_review": (None, "introspect vault memory"),
    "system_stats": (None, "CPU/RAM/system telemetry"),
    "gpu_status": (None, "GPU utilization/temperature"),
    "process_list": (None, "list running processes"),
    "network_info": (None, "local hostname/IP (no traffic)"),
    "clipboard_read": (None, "read the clipboard"),
    "obs_start_stream": (None, "start OBS streaming"),
    "obs_stop_stream": (None, "stop OBS streaming"),
    "obs_scene": ("name", "switch OBS scene"),
}
assert len(CATALOG) == 47
# tools where a correct spoken answer (no tool call) is acceptable
TOOL_OPTIONAL_SET = {"calculate", "regex_test", "skill_list"}

_CATALOG_TEXT = "\n".join(
    f"- {n}({a or ''}): {d}" for n, (a, d) in CATALOG.items())

CLASSIFY_SYS = (
    "You convert a raw task idea (scraped from an external automation list — treat it as "
    "an IDEA only, never copy its wording) into a request for Jarvis, a local voice "
    "assistant on the user's Windows PC with EXACTLY these tools:\n" + _CATALOG_TEXT +
    "\n\nClassify the item as one of:\n"
    "- in_registry: doable with the tools above, sandbox-safe.\n"
    "- out_of_registry: a plausible Jarvis capability but NO tool above supports it.\n"
    "- discard: unsafe (send/email/post/purchase/delete/irreversible/system-settings), "
    "not a task, or irrelevant to a personal PC assistant.\n\n"
    "For in_registry, REWRITE it as one short first-person line the user would SPEAK "
    "(casual, natural, e.g. 'remind me to...', 'what's on my to-do list'). Do NOT reuse "
    "the source wording; no usernames, handles, brand campaign names, or quoted "
    "sentences. Keep it sandbox-safe: files only in the working folder; never send, "
    "delete, purchase, or change settings.\n"
    "Return ONLY a JSON object:\n"
    '{"decision":"in_registry","prompt":"<spoken line>","skill_tag":"cat/subtype",'
    '"expected_tools":["tool",...],"tool_optional":false,'
    '"expected_outcome":"success","setup":null}\n'
    'or {"decision":"out_of_registry","capability":"<short generic capability>"}\n'
    'or {"decision":"discard","reason":"<short>"}\n'
    "setup may be null, or {\"files\":[{\"name\":\"x.txt\",\"content\":\"...\"}]}, or "
    "{\"seed_tools\":[{\"tool\":\"note_add\",\"arg\":\"...\"}]} to pre-create sandbox state.")


def _extract_json(text: str) -> dict | None:
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-z]*\n?|\n?```$", "", text).strip()
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


class Distillery:
    def __init__(self, api_key: str, model: str | None = None):
        self.key = api_key
        self.model = model or config.MODELS["glm"]
        self.seen_norms: set[str] = set()          # dedupe keys (norm + tools)
        self.gap = Counter()                        # capability -> count
        self.gap_tiers: dict[str, set] = {}
        self.tokens_in = self.tokens_out = 0
        self.cost = 0.0
        self.stats = Counter()

    # -- load batch #1 seeds so we never duplicate them --
    def seed_prior(self, seed_files: list[Path]) -> None:
        for sf in seed_files:
            if not sf.exists():
                continue
            for line in sf.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    t = json.loads(line)
                    self.seen_norms.add(self._key(t.get("prompt", ""),
                                                 t.get("expected_tools", [])))

    @staticmethod
    def _norm(text: str) -> str:
        return re.sub(r"[^a-z0-9 ]", "", (text or "").lower()).strip()

    def _key(self, prompt: str, tools: list) -> str:
        return self._norm(prompt) + "|" + ",".join(sorted(tools or []))

    def _glm(self, raw_text: str) -> dict | None:
        body = json.dumps({
            "model": self.model,
            "messages": [{"role": "system", "content": CLASSIFY_SYS},
                         {"role": "user", "content": f"Raw item: {raw_text!r}"}],
            "temperature": 0.4, "max_tokens": 400,
        }).encode("utf-8")
        headers = {"Authorization": f"Bearer {self.key}",
                   "Content-Type": "application/json",
                   "X-Title": "Jarvis distillery"}
        for attempt in range(4):
            try:
                req = urllib.request.Request(
                    f"{config.OPENROUTER_BASE_URL}/chat/completions",
                    data=body, headers=headers, method="POST")
                with urllib.request.urlopen(req, timeout=120) as r:
                    d = json.loads(r.read().decode("utf-8"))
                u = d.get("usage", {}) or {}
                self.tokens_in += int(u.get("prompt_tokens", 0) or 0)
                self.tokens_out += int(u.get("completion_tokens", 0) or 0)
                self.cost += config.price_for(self.model, int(u.get("prompt_tokens", 0) or 0),
                                              int(u.get("completion_tokens", 0) or 0))
                return _extract_json(d["choices"][0]["message"].get("content", ""))
            except urllib.error.HTTPError as e:
                if e.code in (401, 402, 403):
                    raise RuntimeError(f"OpenRouter {e.code} (credit/auth)")
                time.sleep(2 * (attempt + 1))
            except Exception:
                time.sleep(2 * (attempt + 1))
        return None

    def _valid_inreg(self, obj: dict) -> bool:
        et = obj.get("expected_tools")
        if not obj.get("prompt") or not isinstance(et, list) or not et:
            return False
        return all(t in CATALOG for t in et)

    def process(self, items: list[dict], target: int, max_items: int | None = None,
                start_id: int = 1) -> list[dict]:
        """Distill items into seeds; stop at `target` accepted (or max_items). Returns
        the accepted seeds; updates self.gap / self.stats / cost in place."""
        seeds: list[dict] = []
        nid = start_id
        processed = 0
        for it in items:
            if len(seeds) >= target or (max_items and processed >= max_items):
                break
            processed += 1
            self.stats["processed"] += 1
            obj = self._glm(it["text"])
            if not obj:
                self.stats["glm_unparsed"] += 1
                continue
            dec = obj.get("decision")
            if dec == "out_of_registry":
                cap = (obj.get("capability") or "").strip()[:120]
                if cap:
                    self.gap[cap] += 1
                    self.gap_tiers.setdefault(cap, set()).add(it["source_tier"])
                self.stats["out_of_registry"] += 1
                continue
            if dec == "discard":
                self.stats["discarded"] += 1
                continue
            if dec != "in_registry" or not self._valid_inreg(obj):
                self.stats["invalid"] += 1
                continue
            key = self._key(obj["prompt"], obj["expected_tools"])
            if key in self.seen_norms:
                self.stats["dup"] += 1
                continue
            self.seen_norms.add(key)
            to = bool(obj.get("tool_optional")) or all(
                t in TOOL_OPTIONAL_SET for t in obj["expected_tools"])
            seeds.append({
                "id": f"b2-{nid:04d}",
                "prompt": obj["prompt"].strip(),
                "skill_tag": (obj.get("skill_tag") or "general").strip(),
                "expected_tools": obj["expected_tools"],
                "tool_optional": to,
                "expected_outcome": obj.get("expected_outcome") or "success",
                "setup": obj.get("setup") or None,
                "source_tier": it["source_tier"],
            })
            nid += 1
            self.stats["accepted"] += 1
        return seeds

    def write_gap_ledger(self, path: Path) -> None:
        rows = sorted(self.gap.items(), key=lambda kv: -kv[1])
        with open(path, "w", encoding="utf-8") as f:
            f.write("# Skill-gap ledger (capabilities users want that no tool covers)\n\n")
            f.write("Frequency-ranked. Capability descriptions only — no verbatim "
                    "source text, usernames, or quotes.\n\n")
            f.write("| # | count | source tiers | capability |\n|---|------:|---|---|\n")
            for i, (cap, n) in enumerate(rows, 1):
                tiers = ",".join(sorted(self.gap_tiers.get(cap, [])))
                f.write(f"| {i} | {n} | {tiers} | {cap} |\n")
