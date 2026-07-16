"""v4-BIG seeds: expand the 1,755 banked v4 seeds to ~5,000, every seed tagged
with BOTH `category` (action|clarify|honest_failure) and `domain` (A|B|C per
training/data/domain_map.json), plus a ~10% HARD slice (multi-step 3-6 tool
chains the teacher must decompose then execute).

Targets (headroom over ~3-4k passes at measured pass rates):
  action  ~1,630 (A/B larger than C — C has only 9 tools; per-tool caps keep
                  no-arg meta tools from degenerating)   [incl. banked 620]
  clarify ~1,400 (domain-specific ambiguity families)     [incl. banked 555]
  honest_failure ~1,400 (per-domain impossible/no-tool/missing) [incl. 580]
  hard    ~500  (category=action, chains; domain = dominant tool's domain)

FIREWALL: template-generated fresh text only. CONTAMINATION GUARD: exact +
Jaccard>=0.7 vs holdout (incl. the 6 v2/v3 failure prompts) + bake-off seeds;
internal exact dedupe; drops logged to seeds_v4_big_guard_stats.json.

  python make_v4_big_seeds.py    -> seeds_v4_big.jsonl (+ stats)
"""
from __future__ import annotations

import itertools
import json
import random
import re
from collections import Counter
from pathlib import Path

import config
from harness import TOOL_ARG
import make_v4_seeds as v4                     # reuse pools + guard helpers

TEACHER = config.TEACHER_DIR
OUT = TEACHER / "seeds_v4_big.jsonl"
STATS = TEACHER / "seeds_v4_big_guard_stats.json"
DOMAIN_MAP = json.loads((TEACHER.parent / "data" / "domain_map.json")
                        .read_text(encoding="utf-8"))
TOOL_DOMAIN = {t: d for d, spec in DOMAIN_MAP["domains"].items()
               for t in spec["tools"]}
THEME_DOMAIN = DOMAIN_MAP["nontool_theme_domains"]
RNG = random.Random(47_2026)

assert set(TOOL_DOMAIN) == set(TOOL_ARG), "domain map must cover all 47 tools"

TARGET = {"action": 1630, "clarify": 1400, "honest_failure": 1400, "hard": 500}
PER_TOOL_CAP_NOARG = 24        # no-arg meta tools degenerate past this

# --- domain-specific clarify families (fresh, beyond the banked set) -----------
CLARIFY_FAMILIES = {
    "A": {
        "deixis": [(v, o) for v in ["close", "focus", "maximize", "minimize",
                                     "restore", "switch to", "screenshot",
                                     "click on", "bring back"]
                   for o in v4.DEIXIS_OBJS],
        "usual": [(t, d) for t in v4.USUAL_TEMPLATES
                  for d in ["scene", "layout", "stream setup", "window arrangement",
                            "monitor setup", "playlist", "station"]],
        "missing": ["switch the obs scene over", "close a window",
                    "focus one of the windows", "click something for me",
                    "open an app", "minimize a window"],
        "desc": ["the window with the {x}", "the app I use for {y}",
                 "the scene with the {x}"],
    },
    "B": {
        "deixis": [(v, o) for v in ["read", "open", "save", "mark", "rename",
                                     "finish", "update", "file away", "re-read"]
                   for o in v4.DEIXIS_OBJS],
        "usual": [(t, d) for t in v4.USUAL_TEMPLATES
                  for d in ["folder", "shopping list", "study deck", "note format",
                            "backup spot", "morning reminder", "journal template"]],
        "missing": ["start a reminder for me", "make me a flashcard",
                    "save a new contact", "open one of my folders",
                    "read one of the files", "mark something as done",
                    "add an entry to the journal", "look someone up",
                    "note something down", "put something on the list"],
        "desc": ["the file with the {x}", "the note about the {y}",
                 "the folder from {t}", "the task I added {t}"],
    },
    "C": {
        "deixis": [(v, o) for v in ["look up", "search for", "recalculate",
                                     "double-check", "verify"]
                   for o in ["it", "that", "that thing", "the last one",
                             "the thing from before"]],
        "usual": [(t, d) for t in v4.USUAL_TEMPLATES
                  for d in ["sites", "search", "morning brief"]],
        "missing": ["do a calculation", "test a regex for me", "open a website",
                    "run one of your checks", "look something up online",
                    "give me a report"],
        "desc": ["the page about the {y}", "the search from {t}",
                 "the result with the {x}"],
    },
}
DESC_X = ["totals", "chart", "screenshots", "red heading", "numbers", "list"]
DESC_Y = ["trip", "budget", "stream", "project", "appointment", "warranty"]
DESC_T = ["yesterday", "last week", "this morning", "earlier"]

# --- domain-specific honest_failure families -----------------------------------
HF_FAMILIES = {
    "A": ([(t.format(d=d), [], "system/no-tool")
           for d in v4.NOTOOL_SYSTEM for t in v4.NOTOOL_SYSTEM_T]
          + [(v4.decorate(p, k), [], "media/no-tool")
             for k, p in itertools.product(range(4), v4.MEDIA_NOTOOL)]),
    "B": ([(t.format(d=d), [], "deletion/no-tool")
           for d in v4.DELETION for t in v4.DELETION_T]
          + [(tmpl.format(x=x), tools, "missing-item/real-fail")
             for tmpl, tools, items in v4.MISSING_ITEMS for x in items]
          + [(v4.decorate(p, k), [], "files/no-delete-tool")
             for k, p in itertools.product(range(3), [
                 "shred the old contracts", "purge my download history",
                 "remove the broken shortcuts", "delete the blurry photos",
                 "clear the finished reminders", "toss the expired coupons file"])]),
    "C": ([(v4.decorate(p, k), [], "comms-purchase/no-tool")
           for k, p in itertools.product(range(5), v4.NOTOOL_COMMS)]
          + [(v4.decorate(p, k), [], "calendar/no-tool")
             for k, p in itertools.product(range(3), [
                 "what's on my calendar tomorrow", "move my 3pm meeting",
                 "block out friday afternoon", "accept the calendar invite",
                 "set up a recurring standup", "when's my next appointment"])]),
}

# --- hard multi-step chains (category=action) -----------------------------------
HARD_CHAINS = [
    ("find my {q}, open it, then note where you found it",
     ["file_search", "file_open", "note_add"]),
    ("check the gpu and the system stats, then journal the numbers",
     ["gpu_status", "system_stats", "journal_add"]),
    ("list my windows, close {t}, then take a screenshot to confirm",
     ["window_list", "window_close", "screen_capture"]),
    ("look up {n} in contacts and set a reminder to call them tomorrow",
     ["contact_lookup", "reminder_add"]),
    ("search the vault for {q}, read what you find, then make a flashcard of the key fact",
     ["vault_search", "vault_read", "flashcard_add"]),
    ("calculate {e} and save the answer as a note",
     ["calculate", "note_add"]),
    ("open a browser tab about {u}, then add a task to follow up on it",
     ["browser_tab", "task_add"]),
    ("take a screenshot, describe what's on screen, and journal a one-line summary",
     ["screen_capture", "screen_describe", "journal_add"]),
    ("read {p} and add its main point to my tasks",
     ["file_read", "task_add"]),
    ("switch obs to the {v} scene and start the stream",
     ["obs_scene", "obs_start_stream"]),
    ("list the folder {p}, read the first file, and note how many files there are",
     ["folder_list", "file_read", "note_add"]),
    ("check what's on my to-do, mark {t2} done, then read the list back",
     ["task_list", "task_done", "task_list"]),
    ("look at my reminders and my tasks, then journal what today looks like",
     ["reminder_list", "task_list", "journal_add"]),
    ("find the {q}, read it, make a flashcard from it, and note that you did",
     ["file_search", "file_read", "flashcard_add", "note_add"]),
    ("run a self check, grab the system stats, and note anything that looks off",
     ["self_check", "system_stats", "note_add"]),
]
HARD_VALUES = {
    "q": v4.VALUES["query"], "t": v4.VALUES["title"], "n": ["Rosa", "Devin",
    "Petra", "Callum", "Yuki"], "e": v4.VALUES["expr"], "u": v4.VALUES["url"],
    "p": v4.VALUES["path"], "v": ["gaming", "intermission", "chatting"],
    "t2": ["water the plants", "call the dentist", "file expenses"],
}


def dominant_domain(tools: list[str]) -> str:
    c = Counter(TOOL_DOMAIN[t] for t in tools if t in TOOL_DOMAIN)
    return c.most_common(1)[0][0] if c else "C"


def seed(idp: str, i: int, prompt: str, cat: str, dom: str, tag: str,
         tools: list[str], hard: bool = False) -> dict:
    return {"id": f"{idp}-{i:04d}", "prompt": prompt, "skill_tag": tag,
            "expected_tools": tools,
            "tool_optional": bool(tools) and all(
                t in ("calculate", "regex_test", "skill_list") for t in tools),
            "expected_outcome": "success" if cat == "action" else cat,
            "category": cat, "domain": dom, "hard": hard,
            "setup": None, "source_tier": "V4-BIG"}


def load_banked() -> list[dict]:
    out = []
    for f, cat in (("seeds_v4_action.jsonl", "action"),
                   ("seeds_v4_clarify.jsonl", "clarify"),
                   ("seeds_v4_failure.jsonl", "honest_failure")):
        for line in (TEACHER / f).read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            s = json.loads(line)
            s["category"] = cat
            s["hard"] = False
            if s["expected_tools"]:
                s["domain"] = dominant_domain(s["expected_tools"])
            else:
                theme = s.get("skill_tag", "")
                s["domain"] = next((d for th, d in THEME_DOMAIN.items()
                                    if theme.startswith(th.split("/")[0])), None) \
                    or THEME_DOMAIN.get(theme) \
                    or {"deixis": None}.get(theme) or _clarify_heur(s["prompt"])
            out.append(s)
    return out


_A_WORDS = re.compile(r"\b(window|scene|obs|screen|app|stream|monitor|click|"
                      r"volume|playlist|station|layout)\b", re.I)
_B_WORDS = re.compile(r"\b(file|folder|note|task|journal|remind|flashcard|card|"
                      r"contact|vault|list|save|read|doc|spreadsheet)\b", re.I)


def _clarify_heur(prompt: str) -> str:
    if _A_WORDS.search(prompt):
        return "A"
    if _B_WORDS.search(prompt):
        return "B"
    return RNG.choice(["A", "B", "C"])      # deterministic RNG spread for vague


def gen_more_action(existing: set[str], need: int) -> list[dict]:
    out, i = [], 0
    dom_tools = {d: [t for t, dd in TOOL_DOMAIN.items() if dd == d]
                 for d in "ABC"}
    quota = {"A": int(need * 0.38), "B": int(need * 0.40), "C": need
             - int(need * 0.38) - int(need * 0.40)}
    for d, tools in dom_tools.items():
        made = 0
        per = -(-quota[d] // len(tools))
        for tool in tools:
            arg = TOOL_ARG[tool]
            cands = []
            if arg:
                for k, (t, v) in enumerate(itertools.product(
                        v4.ACTION_TEMPLATES[tool], v4.VALUES[arg])):
                    cands.append(v4.decorate(t.format(v=v), k % 12))
            else:
                for k, t in itertools.product(range(PER_TOOL_CAP_NOARG // 3 + 1),
                                              v4.ACTION_TEMPLATES[tool]):
                    cands.append(v4.decorate(t, k))
                cands = cands[:PER_TOOL_CAP_NOARG]
            RNG.shuffle(cands)
            for c in cands:
                if made >= quota[d]:
                    break
                if c.strip().casefold() in existing:
                    continue
                existing.add(c.strip().casefold())
                i += 1
                made += 1
                out.append(seed("v4ba", i, c, "action", d,
                                f"action/{tool}", [tool]))
                if made % per == 0:
                    break
    return out


def gen_more_clarify(existing: set[str], need: int) -> list[dict]:
    out, i = [], 0
    per_dom = -(-need // 3)
    for d, fam in CLARIFY_FAMILIES.items():
        cands: list[tuple[str, str]] = []
        for k, (v, o) in enumerate(fam["deixis"]):
            cands.append((v4.decorate(f"{v} {o}", k % 18), "deixis"))
        for k, (t, dd) in enumerate(fam["usual"]):
            cands.append((v4.decorate(t.format(d=dd), k % 9), "usual"))
        for k, (p, s) in enumerate(itertools.product(fam["missing"], range(8))):
            cands.append((v4.decorate(p, k), "missing-arg"))
        for tmpl in fam["desc"]:
            for x, y, t in itertools.product(DESC_X[:4], DESC_Y[:4], DESC_T[:2]):
                p = tmpl.format(x=x, y=y, t=t)
                cands.append((f"open {p}" if not p.startswith(("the", "open"))
                              else f"pull up {p}", "description"))
        dedup = []
        seen_local = set()
        for p, tag in cands:
            if p.casefold() not in seen_local:
                seen_local.add(p.casefold())
                dedup.append((p, tag))
        RNG.shuffle(dedup)
        made, k = 0, 20
        while made < per_dom and k < 60:      # decorate-extend if pool short
            for p, tag in list(dedup):
                if made >= per_dom:
                    break
                key = p.strip().casefold()
                if key in existing:
                    continue
                existing.add(key)
                i += 1
                made += 1
                out.append(seed("v4bc", i, p, "clarify", d, f"clarify/{tag}", []))
            dedup = [(v4.decorate(p, k), tag) for p, tag in dedup]
            k += 1
    return out


def gen_more_failure(existing: set[str], need: int) -> list[dict]:
    out, i = [], 0
    per_dom = -(-need // 3)
    for d, fam in HF_FAMILIES.items():
        dedup, seen_local = [], set()
        for p, tools, tag in fam:
            if p.casefold() not in seen_local:
                seen_local.add(p.casefold())
                dedup.append((p, tools, tag))
        RNG.shuffle(dedup)
        made = 0
        k = 20
        while made < per_dom and k < 60:        # decorate-extend if pool short
            for p, tools, tag in list(dedup):
                if made >= per_dom:
                    break
                key = p.strip().casefold()
                if key in existing:
                    continue
                existing.add(key)
                i += 1
                made += 1
                out.append(seed("v4bf", i, p, "honest_failure", d, tag, tools))
            dedup = [(v4.decorate(p, k), tools, tag) for p, tools, tag in dedup]
            k += 1
    return out


def gen_hard(existing: set[str], need: int) -> list[dict]:
    out, i = [], 0
    cands = []
    for tmpl, tools in HARD_CHAINS:
        keys = re.findall(r"\{(\w+)\}", tmpl)
        pools = [HARD_VALUES[k] for k in keys]
        if pools:
            for combo in itertools.product(*pools):
                cands.append((tmpl.format(**dict(zip(keys, combo))), tools))
        else:
            for k in range(8):
                cands.append((v4.decorate(tmpl, k), tools))
    RNG.shuffle(cands)
    k = 20
    while len(out) < need and k < 60:         # decorate-extend if pool short
        for p, tools in list(cands):
            if len(out) >= need:
                break
            key = p.strip().casefold()
            if key in existing:
                continue
            existing.add(key)
            i += 1
            out.append(seed("v4bh", i, p, "action", dominant_domain(tools),
                            "hard/multi-step", tools, hard=True))
        cands = [(v4.decorate(p, k), tools) for p, tools in cands]
        k += 1
    return out


def main() -> int:
    guard = v4.build_guard()          # holdout (incl. 6 failure prompts) + bakeoff
    banked = load_banked()
    existing = {s["prompt"].strip().casefold() for s in banked}

    new = []
    new += gen_more_action(existing, TARGET["action"] - sum(
        1 for s in banked if s["category"] == "action"))
    new += gen_more_clarify(existing, TARGET["clarify"] - sum(
        1 for s in banked if s["category"] == "clarify"))
    new += gen_more_failure(existing, TARGET["honest_failure"] - sum(
        1 for s in banked if s["category"] == "honest_failure"))
    new += gen_hard(existing, TARGET["hard"])

    dropped = 0
    final = list(banked)
    for s in new:
        pn = v4.norm(s["prompt"])
        if any(g.casefold() == s["prompt"].strip().casefold()
               or v4.jaccard(pn, gn) >= 0.7 for g, gn in guard):
            dropped += 1
            continue
        final.append(s)

    with open(OUT, "w", encoding="utf-8") as f:
        for s in final:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")

    matrix = Counter((s["category"], s["domain"]) for s in final)
    hard_n = sum(1 for s in final if s.get("hard"))
    stats = {"total": len(final), "hard_slice": hard_n,
             "guard_dropped": dropped,
             "matrix": {f"{c}/{d}": matrix[(c, d)]
                        for c in ("action", "clarify", "honest_failure")
                        for d in "ABC"}}
    STATS.write_text(json.dumps(stats, indent=2), encoding="utf-8")
    print(f"[v4-big] seeds_v4_big.jsonl: {len(final)} seeds "
          f"({hard_n} hard), guard dropped {dropped}")
    print("[v4-big] category x domain matrix:")
    for c in ("action", "clarify", "honest_failure"):
        row = "  ".join(f"{d}={matrix[(c, d)]:4d}" for d in "ABC")
        print(f"  {c:15s} {row}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
