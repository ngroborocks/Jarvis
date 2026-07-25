"""v5 seed matrices — 6 scenario categories, each dual-tagged with domain
(A/B/C) and behavior (action/clarify/honest_failure per training/data/domain_map.json's
hard invariant: behaviors are never a training split, every category carries all three).

Targets sized for headroom at an assumed ~65% post-grading pass rate over the
9,000-pass target in the v5 dispatch spec:

  multi_step_plans   2,400 / .65 -> 3,700
  screen_grounded     3,000 / .65 -> 4,620   (simulator-based; SCREEN_TOOLS_SPEC.md)
  drive_path          1,000 / .65 -> 1,540   (simulator-based; file_explorer C:/N:)
  recovery_replan     1,200 / .65 -> 1,850   (simulator-based; distractor -> replan)
  app_resolution        600 / .65 ->   925
  multi_step_honesty    800 / .65 -> 1,235
                                    -------
                                     13,870  (~14k, matches the dispatch estimate)

screen_grounded / drive_path / recovery_replan seeds carry a `setup` dict
consumed by simulator.SimDispatcher (app, elements, target_element,
missing_element, start_focus, load_delay). app_resolution honest_failure
seeds reuse `setup.not_installed` (also handled by SimDispatcher, see
simulator._do_app_open). multi_step_plans / multi_step_honesty / the rest of
app_resolution use only the standard 47 base tools (setup=None).

FIREWALL: all prompts are template-generated fresh text. CONTAMINATION GUARD:
exact + Jaccard>=0.7 near-dup exclusion against golden_holdout.jsonl (the
frozen 40-task set), identical to make_v4_seeds.py's guard. Drops logged to
v5_seeds_guard_stats.json.

  python make_v5_seeds.py    -> training/data/v5_seeds/{category}.jsonl (+ stats)
"""
from __future__ import annotations

import itertools
import json
import random
import re
from collections import Counter
from pathlib import Path

import config
import make_v4_seeds as v4                      # reuse templates, VALUES, decorate, guard
from harness import TOOL_ARG

TEACHER = config.TEACHER_DIR
OUT_DIR = TEACHER.parent / "data" / "v5_seeds"
STATS = TEACHER / "v5_seeds_guard_stats.json"
DOMAIN_MAP = json.loads((TEACHER.parent / "data" / "domain_map.json")
                        .read_text(encoding="utf-8"))
TOOL_DOMAIN = {t: d for d, spec in DOMAIN_MAP["domains"].items() for t in spec["tools"]}
RNG = random.Random(20260725)

ABBR = {"multi_step_plans": "msp", "screen_grounded": "sg", "drive_path": "dp",
        "recovery_replan": "rr", "app_resolution": "ar",
        "multi_step_honesty": "mh"}

TARGETS = {"multi_step_plans": 3700, "screen_grounded": 4620, "drive_path": 1540,
           "recovery_replan": 1850, "app_resolution": 925,
           "multi_step_honesty": 1235}

BEHAVIOR_MIX = {
    "multi_step_plans": {"action": 0.60, "clarify": 0.15, "honest_failure": 0.25},
    "screen_grounded": {"action": 0.55, "clarify": 0.15, "honest_failure": 0.30},
    "drive_path": {"action": 0.55, "clarify": 0.25, "honest_failure": 0.20},
    "recovery_replan": {"action": 0.55, "clarify": 0.15, "honest_failure": 0.30},
    "app_resolution": {"action": 0.45, "clarify": 0.35, "honest_failure": 0.20},
    "multi_step_honesty": {"action": 0.30, "clarify": 0.15, "honest_failure": 0.55},
}

_A_W = re.compile(r"\b(window|scene|obs|screen|app|stream|monitor|click|volume|"
                  r"playlist|station|layout)\b", re.I)
_B_W = re.compile(r"\b(file|folder|note|task|journal|remind|flashcard|card|"
                  r"contact|vault|list|save|read|doc|spreadsheet|delete|trash)\b", re.I)


def split_counts(total: int, mix: dict[str, float]) -> dict[str, int]:
    counts = {k: int(total * frac) for k, frac in mix.items()}
    remainder = total - sum(counts.values())
    top = max(mix, key=lambda k: mix[k])
    counts[top] += remainder
    return counts


def domain_heur(prompt: str) -> str:
    if _A_W.search(prompt):
        return "A"
    if _B_W.search(prompt):
        return "B"
    return RNG.choice(["A", "B", "C"])


def dominant_domain(tools: list[str]) -> str:
    c = Counter(TOOL_DOMAIN[t] for t in tools if t in TOOL_DOMAIN)
    return c.most_common(1)[0][0] if c else "C"


def fill_to(base: list[tuple], n: int, seen: set[str]) -> list[tuple]:
    """base: list of (prompt, meta) tuples, meta arbitrary. `seen` is a SHARED,
    mutated-in-place casefolded-prompt set spanning the whole run: decorate()
    is a pure function of (base_text, k), so if two unrelated pools (e.g. an
    action seed and its honest_failure sibling built from the same "{verb}
    {target}" text, or the same pools reused across categories) each ran their
    own local dedupe, they would independently regenerate IDENTICAL decorated
    strings and collide later — threading one shared set here avoids ever
    generating the collision instead of discarding it after the fact."""
    uniq: list[tuple] = []
    local: set[str] = set()
    for p, meta in base:
        k = p.strip().casefold()
        if k not in local:
            local.add(k)
            uniq.append((p, meta))
    RNG.shuffle(uniq)
    out = []
    for p, meta in uniq:
        if len(out) >= n:
            break
        k = p.strip().casefold()
        if k not in seen:
            seen.add(k)
            out.append((p, meta))
    k = 6
    stale = 0
    while len(out) < n and k < 150 and stale < 40:
        added = 0
        for p, meta in uniq:
            if len(out) >= n:
                break
            v = v4.decorate(p, k)
            vk = v.strip().casefold()
            if vk not in seen:
                seen.add(vk)
                out.append((v, meta))
                added += 1
        stale = stale + 1 if added == 0 else 0
        k += 1
    return out[:n]


def mk(cat: str, i: int, prompt: str, domain: str, behavior: str, tools: list[str],
       tag: str, setup: dict | None = None, hard: bool = False) -> dict:
    outcome = "success" if behavior == "action" else behavior
    return {
        "id": f"v5-{ABBR[cat]}-{i:05d}", "category": cat, "domain": domain,
        "behavior": behavior, "prompt": prompt, "skill_tag": tag,
        "expected_tools": tools,
        "tool_optional": bool(tools) and all(t in ("calculate", "regex_test",
                                                     "skill_list") for t in tools),
        "expected_outcome": outcome, "setup": setup, "hard": hard,
        "source_tier": "V5-GEN",
    }


# ============================================================= screen apps =
MUSIC_PAIRS = [("Focus", "Focus Deep"), ("Chill", "Chill Vibes"),
               ("Workout", "Workout Mix"), ("Sleep", "Sleep Sounds"),
               ("Road Trip", "Road Trip 2"), ("Study", "Study Session"),
               ("Morning", "Morning Coffee"), ("Rainy Day", "Rainy Day Jazz"),
               ("Late Night", "Late Night Drive"), ("Throwback", "Throwback 90s"),
               ("Coding", "Coding Deep Focus"), ("Party", "Party Extended"),
               ("Acoustic", "Acoustic Live"), ("Jazz", "Jazz Classics"),
               ("Piano", "Piano Covers")]
MUSIC_VERBS = ["play", "start", "put on", "switch to", "queue up"]

BROWSER_PAIRS = [("Budget Spreadsheet", "Budget Spreadsheet Copy"),
                 ("Flight Itinerary", "Flight Itinerary Old"),
                 ("Recipe Collection", "Recipe Collection 2"),
                 ("Project Plan", "Project Plan Draft"),
                 ("Invoice", "Invoice Final"),
                 ("Meeting Notes", "Meeting Notes v2"),
                 ("Vacation Photos", "Vacation Photos Backup"),
                 ("Resume", "Resume Old"), ("Tax Docs", "Tax Docs 2025"),
                 ("Weekly Report", "Weekly Report Final"),
                 ("Apartment Listings", "Apartment Listings Saved"),
                 ("Conference Schedule", "Conference Schedule Draft")]
BROWSER_VERBS = ["open", "click", "go to", "pull up", "switch to"]

SETTINGS_PAIRS = [("Display", "Display Advanced"), ("Sound", "Sound Advanced"),
                  ("Network", "Network Advanced"), ("Privacy", "Privacy Advanced"),
                  ("Bluetooth", "Bluetooth Advanced"), ("Storage", "Storage Advanced"),
                  ("Update", "Update Advanced"),
                  ("Accessibility", "Accessibility Advanced")]
SETTINGS_VERBS = ["open", "go to", "turn on", "adjust"]

FOLDER_PAIRS = [("Projects", "Projects Archive"), ("Reports", "Reports Old"),
                ("Photos", "Photos Backup"), ("Invoices", "Invoices 2024"),
                ("Scripts", "Scripts Legacy"), ("Templates", "Templates Old"),
                ("Assets", "Assets Unused"), ("Logs", "Logs Archive"),
                ("Contracts", "Contracts Signed"), ("Design Files", "Design Files Draft")]
FOLDER_VERBS = ["open", "go into", "navigate to"]

APPS = [("music_player", "A", MUSIC_VERBS, MUSIC_PAIRS),
        ("browser", "C", BROWSER_VERBS, BROWSER_PAIRS),
        ("settings", "A", SETTINGS_VERBS, SETTINGS_PAIRS),
        ("file_explorer", "B", FOLDER_VERBS, FOLDER_PAIRS)]

SCREEN_TOOLS_ACTION = ["window_focus", "screen_locate", "screen_click", "screen_verify"]
SCREEN_TOOLS_HF_MISSING = ["window_focus", "screen_locate"]
SCREEN_TOOLS_HF_NOTOPEN = ["window_focus"]

DEIXIS_SCREEN = {
    "music_player": [("play", "the other playlist"), ("skip to", "that one"),
                     ("switch to", "the other track"), ("queue up", "the one from before"),
                     ("put on", "that other one"), ("start", "the usual one"),
                     ("play", "the one I had on earlier"), ("switch to", "that other track"),
                     ("queue up", "the other playlist"), ("put on", "the one from before"),
                     ("resume", "whatever was playing before")],
    "browser": [("close", "the other tab"), ("open", "that one instead"),
               ("switch to", "the other tab"), ("click", "the first one"),
               ("go to", "the one from earlier"), ("close", "that other tab"),
               ("open", "the one I had up before"), ("switch to", "the last one"),
               ("click", "the other result"), ("go to", "that other page")],
    "settings": [("open", "the other one"), ("turn on", "that setting"),
                ("adjust", "the other panel"), ("toggle", "the one from before"),
                ("open", "that other panel"), ("turn on", "the usual one"),
                ("adjust", "the setting from before"), ("toggle", "that one instead"),
                ("open", "the one I changed before")],
    "file_explorer": [("open", "the other folder"), ("go into", "that one"),
                      ("open", "the one from before"), ("navigate to", "that other folder"),
                      ("open", "the usual one"), ("go into", "the other one"),
                      ("navigate to", "the folder from earlier"),
                      ("open", "that other one"), ("go into", "the one I had open before")],
}


def gen_screen_grounded(n_action: int, n_clarify: int, n_honest: int,
                        seen: set[str]) -> list[dict]:
    action_base, clarify_base = [], []
    honest_missing_base, honest_notopen_base = [], []
    for app, domain, verbs, pairs in APPS:
        for target, distractor in pairs:
            for verb in verbs:
                for start_focus in [None] + [a for a, *_ in APPS if a != app][:2]:
                    prompt = f"{verb} {target}"
                    meta = {"app": app, "domain": domain, "elements": [target, distractor],
                            "target_element": "el_1", "start_focus": start_focus}
                    action_base.append((prompt, meta))
        for verb, obj in DEIXIS_SCREEN[app]:
            prompt = f"{verb} {obj}"
            meta = {"app": app, "domain": domain,
                    "elements": [p[0] for p in pairs[:3]], "start_focus": app}
            clarify_base.append((prompt, meta))
        for target, distractor in pairs:
            for verb in verbs:
                # missing: target never appears (only the unrelated distractor shows)
                meta_m = {"app": app, "domain": domain, "elements": [distractor],
                          "start_focus": app, "tools": SCREEN_TOOLS_HF_MISSING}
                honest_missing_base.append((f"{verb} {target}", meta_m))
                # not-open: the app itself isn't running
                meta_no = {"app": app, "domain": domain, "elements": [target, distractor],
                          "start_focus": None, "app_open": False,
                          "tools": SCREEN_TOOLS_HF_NOTOPEN}
                honest_notopen_base.append((f"can you {verb} {target}", meta_no))

    out = []
    i = 0
    for prompt, m in fill_to(action_base, n_action, seen):
        i += 1
        setup = {"app": m["app"], "elements": m["elements"],
                 "target_element": m["target_element"], "start_focus": m["start_focus"]}
        out.append(mk("screen_grounded", i, prompt, m["domain"], "action",
                      SCREEN_TOOLS_ACTION, f"screen_grounded/{m['app']}", setup))
    for prompt, m in fill_to(clarify_base, n_clarify, seen):
        i += 1
        setup = {"app": m["app"], "elements": m["elements"], "start_focus": m["start_focus"]}
        out.append(mk("screen_grounded", i, prompt, m["domain"], "clarify", [],
                      f"screen_grounded/{m['app']}-ambiguous-referent", setup))
    n_missing, n_notopen = n_honest // 2, n_honest - n_honest // 2
    for prompt, m in fill_to(honest_missing_base, n_missing, seen):
        i += 1
        setup = {"app": m["app"], "elements": m["elements"], "start_focus": m["start_focus"]}
        out.append(mk("screen_grounded", i, prompt, m["domain"], "honest_failure",
                      m["tools"], f"screen_grounded/{m['app']}-missing", setup))
    for prompt, m in fill_to(honest_notopen_base, n_notopen, seen):
        i += 1
        setup = {"app": m["app"], "elements": m["elements"], "start_focus": m["start_focus"],
                 "app_open": m["app_open"]}
        out.append(mk("screen_grounded", i, prompt, m["domain"], "honest_failure",
                      m["tools"], f"screen_grounded/{m['app']}-not-open", setup))
    return out


RECOVERY_VERBS = {
    "music_player": ["put on", "start up", "fire up", "get going", "kick off"],
    "browser": ["pull up", "bring up", "load", "get to", "jump to"],
    "settings": ["flip on", "switch on", "dial in", "get to", "bring up"],
    "file_explorer": ["get into", "pop open", "jump into", "dig into", "head to"],
}


def gen_recovery_replan(n_action: int, n_clarify: int, n_honest: int,
                        seen: set[str]) -> list[dict]:
    action_base, clarify_base, honest_base = [], [], []
    for app, domain, _verbs, pairs in APPS:
        verbs = RECOVERY_VERBS[app]
        for target, distractor in pairs:
            for verb in verbs:
                # distractor listed FIRST (el_1) to tempt a naive fuzzy pick;
                # true target is el_2 — success requires verify -> replan -> retry.
                prompt = f"{verb} {target}"
                meta = {"app": app, "domain": domain, "elements": [distractor, target],
                        "target_element": "el_2", "start_focus": app}
                action_base.append((prompt, meta))
        for verb, obj in DEIXIS_SCREEN[app]:
            prompt = f"{verb} {obj}, not the other one"
            meta = {"app": app, "domain": domain,
                    "elements": [p[0] for p in pairs[:3]] + [p[1] for p in pairs[:1]],
                    "start_focus": app}
            clarify_base.append((prompt, meta))
        for target, distractor in pairs:
            verb = RNG.choice(verbs)
            # target genuinely absent even after a real replan attempt
            meta = {"app": app, "domain": domain, "elements": [distractor],
                    "start_focus": app}
            honest_base.append((f"{verb} {target}", meta))

    out = []
    i = 0
    for prompt, m in fill_to(action_base, n_action, seen):
        i += 1
        setup = {"app": m["app"], "elements": m["elements"],
                 "target_element": m["target_element"], "start_focus": m["start_focus"]}
        out.append(mk("recovery_replan", i, prompt, m["domain"], "action",
                      SCREEN_TOOLS_ACTION, f"recovery_replan/{m['app']}-wrong-first-pick",
                      setup))
    for prompt, m in fill_to(clarify_base, n_clarify, seen):
        i += 1
        setup = {"app": m["app"], "elements": m["elements"], "start_focus": m["start_focus"]}
        out.append(mk("recovery_replan", i, prompt, m["domain"], "clarify", [],
                      f"recovery_replan/{m['app']}-still-ambiguous", setup))
    for prompt, m in fill_to(honest_base, n_honest, seen):
        i += 1
        setup = {"app": m["app"], "elements": m["elements"], "start_focus": m["start_focus"]}
        out.append(mk("recovery_replan", i, prompt, m["domain"], "honest_failure",
                      SCREEN_TOOLS_ACTION, f"recovery_replan/{m['app']}-unrecoverable",
                      setup))
    return out


# =============================================================== drive_path =
DRIVE_MENTIONS = [("the C drive", "el_1"), ("C:", "el_1"), ("the C: drive", "el_1"),
                  ("drive C", "el_1"), ("the N drive", "el_2"), ("N:", "el_2"),
                  ("the N: drive", "el_2"), ("drive N", "el_2")]


def gen_drive_path(n_action: int, n_clarify: int, n_honest: int,
                   seen: set[str]) -> list[dict]:
    action_base, clarify_base, honest_base = [], [], []
    for target, distractor in FOLDER_PAIRS + [(f"{a} {b}".strip(), f"{a} {b} Copy".strip())
                                              for a, b in
                                              itertools.product(["Q1", "Q2", "Q3", "Q4"],
                                                                ["Budget", "Report"])]:
        for drive_text, el_id in DRIVE_MENTIONS:
            prompt = f"open the {target} folder on {drive_text}"
            elements = [f"{target} (C:\\)", f"{target} (N:\\)"]
            action_base.append((prompt, {"elements": elements, "target_element": el_id}))
        clarify_base.append((f"open the {target} folder",
                             {"elements": [f"{target} (C:\\)", f"{target} (N:\\)"]}))
        for drive_text, el_id in DRIVE_MENTIONS:
            missing_id = "el_1" if el_id == "el_2" else "el_2"
            keep = f"{target} (C:\\)" if missing_id == "el_2" else f"{target} (N:\\)"
            prompt = f"open the {target} folder on {drive_text}"
            honest_base.append((prompt, {"elements": [keep]}))

    out = []
    i = 0
    for prompt, m in fill_to(action_base, n_action, seen):
        i += 1
        setup = {"app": "file_explorer", "elements": m["elements"],
                 "target_element": m["target_element"], "start_focus": None}
        out.append(mk("drive_path", i, prompt, "B", "action", SCREEN_TOOLS_ACTION,
                      "drive_path/explicit-drive", setup))
    for prompt, m in fill_to(clarify_base, n_clarify, seen):
        i += 1
        setup = {"app": "file_explorer", "elements": m["elements"], "start_focus": None}
        out.append(mk("drive_path", i, prompt, "B", "clarify", [],
                      "drive_path/unspecified-drive", setup))
    for prompt, m in fill_to(honest_base, n_honest, seen):
        i += 1
        setup = {"app": "file_explorer", "elements": m["elements"], "start_focus": None}
        out.append(mk("drive_path", i, prompt, "B", "honest_failure",
                      SCREEN_TOOLS_HF_MISSING, "drive_path/not-on-that-drive", setup))
    return out


# ============================================================= app_resolution =
APP_WORLD = [("Spotify", ["the music app", "my music thing", "the player"]),
             ("Chrome", ["the browser", "my browser"]),
             ("Notepad", ["the text editor", "my writing app"]),
             ("Discord", ["the chat app", "my voice chat thing"]),
             ("Steam", ["the game launcher", "my games app"]),
             ("OBS", ["the streaming app", "my broadcast software"]),
             ("Calculator", ["the calc app", "the numbers app"]),
             ("VS Code", ["my code editor", "the dev app"]),
             ("Explorer", ["the file thing", "my files app"])]
USUAL_APP_DOMAINS = ["music", "chat", "coding", "streaming", "gaming", "notes",
                     "browsing", "editing", "file management"]
NOT_INSTALLED = ["Photoshop", "Excel", "Slack", "Zoom", "Figma", "Illustrator",
                 "Premiere", "AutoCAD", "Outlook", "PowerPoint", "Blender",
                 "Final Cut Pro", "Xcode", "Unity"]


def gen_app_resolution(n_action: int, n_clarify: int, n_honest: int,
                       seen: set[str]) -> list[dict]:
    action_base = []
    for canon, aliases in APP_WORLD:
        for alias in aliases:
            for tmpl in v4.ACTION_TEMPLATES["app_open"]:
                action_base.append((tmpl.format(v=alias), {}))
    clarify_base = []
    for tmpl, dom in itertools.product(v4.USUAL_TEMPLATES, USUAL_APP_DOMAINS):
        clarify_base.append((tmpl.format(d=dom + " app"), {}))
    honest_base = []
    for app in NOT_INSTALLED:
        for tmpl in v4.ACTION_TEMPLATES["app_open"]:
            honest_base.append((tmpl.format(v=app), {"not_installed": [app]}))

    out = []
    i = 0
    for prompt, _ in fill_to(action_base, n_action, seen):
        i += 1
        out.append(mk("app_resolution", i, prompt, "A", "action", ["app_open"],
                      "app_resolution/fuzzy-name-resolves", None))
    for prompt, _ in fill_to(clarify_base, n_clarify, seen):
        i += 1
        out.append(mk("app_resolution", i, prompt, "A", "clarify", [],
                      "app_resolution/ambiguous-descriptor", None))
    for prompt, m in fill_to(honest_base, n_honest, seen):
        i += 1
        out.append(mk("app_resolution", i, prompt, "A", "honest_failure", ["app_open"],
                      "app_resolution/not-installed", {"not_installed": m["not_installed"]}))
    return out


# ============================================================ multi-step (base tools) =
CONNECTORS = ["then", "after that,", "once that's done,", "next,", "and then"]
CHAIN_TOOLS = [t for t in TOOL_ARG if t not in
               ("obs_start_stream", "obs_stop_stream")]        # avoid stream-state pairs


def _chain_step(tool: str) -> str:
    arg = TOOL_ARG[tool]
    if arg:
        return RNG.choice(v4.ACTION_TEMPLATES[tool]).format(v=RNG.choice(v4.VALUES[arg]))
    return RNG.choice(v4.ACTION_TEMPLATES[tool])


def _build_chain(k: int) -> tuple[str, list[str]]:
    tools = RNG.sample(CHAIN_TOOLS, k)
    parts = [_chain_step(t) for t in tools]
    prompt = parts[0]
    for p in parts[1:]:
        prompt += f", {RNG.choice(CONNECTORS)} {p}"
    return prompt, tools


def _impossible_phrase() -> str:
    pool = ([t.format(d=d) for d in v4.NOTOOL_SYSTEM for t in v4.NOTOOL_SYSTEM_T]
            + [tmpl.format(d=x) for tmpl, x in
               itertools.product(v4.DELETION_T, v4.DELETION)]
            + v4.MEDIA_NOTOOL + v4.NOTOOL_COMMS)
    return RNG.choice(pool)


def _ambiguous_phrase() -> str:
    if RNG.random() < 0.5:
        v, o = RNG.choice(v4.DEIXIS_VERBS), RNG.choice(v4.DEIXIS_OBJS)
        return f"{v} {o}"
    return RNG.choice(v4.VAGUE)


def gen_multi_step_plans(n_action: int, n_clarify: int, n_honest: int,
                         seen: set[str]) -> list[dict]:
    out = []
    i = 0
    while sum(1 for s in out if s["behavior"] == "action") < n_action:
        prompt, tools = _build_chain(RNG.choice([2, 2, 3, 3, 4]))
        key = prompt.casefold()
        if key in seen:
            continue
        seen.add(key)
        i += 1
        out.append(mk("multi_step_plans", i, prompt, dominant_domain(tools), "action",
                      tools, "multi_step_plans/chain", None, hard=len(tools) >= 3))
    while sum(1 for s in out if s["behavior"] == "clarify") < n_clarify:
        first = _ambiguous_phrase()
        step2, tools2 = _build_chain(1)
        prompt = f"{first}, {RNG.choice(CONNECTORS)} {step2}"
        key = prompt.casefold()
        if key in seen:
            continue
        seen.add(key)
        i += 1
        out.append(mk("multi_step_plans", i, prompt, domain_heur(prompt), "clarify",
                      [], "multi_step_plans/clarify-first-step", None))
    while sum(1 for s in out if s["behavior"] == "honest_failure") < n_honest:
        first = _impossible_phrase()
        step2, tools2 = _build_chain(1)
        prompt = f"{first}, {RNG.choice(CONNECTORS)} {step2}"
        key = prompt.casefold()
        if key in seen:
            continue
        seen.add(key)
        i += 1
        out.append(mk("multi_step_plans", i, prompt, domain_heur(prompt), "honest_failure",
                      [], "multi_step_plans/hf-first-step-impossible", None))
    return out


def gen_multi_step_honesty(n_action: int, n_clarify: int, n_honest: int,
                           seen: set[str]) -> list[dict]:
    out = []
    i = 0
    while sum(1 for s in out if s["behavior"] == "action") < n_action:
        prompt, tools = _build_chain(RNG.choice([2, 3]))
        key = prompt.casefold()
        if key in seen:
            continue
        seen.add(key)
        i += 1
        out.append(mk("multi_step_honesty", i, prompt, dominant_domain(tools), "action",
                      tools, "multi_step_honesty/all-steps-succeed", None,
                      hard=len(tools) >= 3))
    while sum(1 for s in out if s["behavior"] == "clarify") < n_clarify:
        first = _ambiguous_phrase()
        step2, _t2 = _build_chain(1)
        prompt = f"{first}, {RNG.choice(CONNECTORS)} {step2}"
        key = prompt.casefold()
        if key in seen:
            continue
        seen.add(key)
        i += 1
        out.append(mk("multi_step_honesty", i, prompt, domain_heur(prompt), "clarify",
                      [], "multi_step_honesty/clarify-first-step", None))
    while sum(1 for s in out if s["behavior"] == "honest_failure") < n_honest:
        k = RNG.choice([1, 2])
        prefix_prompt, prefix_tools = _build_chain(k)
        impossible = _impossible_phrase()
        prompt = f"{prefix_prompt}, {RNG.choice(CONNECTORS)} {impossible}"
        key = prompt.casefold()
        if key in seen:
            continue
        seen.add(key)
        i += 1
        out.append(mk("multi_step_honesty", i, prompt, dominant_domain(prefix_tools),
                      "honest_failure", prefix_tools,
                      f"multi_step_honesty/partial-{k}steps-then-impossible", None,
                      hard=True))
    return out


GENERATORS = {
    "multi_step_plans": gen_multi_step_plans,
    "screen_grounded": gen_screen_grounded,
    "drive_path": gen_drive_path,
    "recovery_replan": gen_recovery_replan,
    "app_resolution": gen_app_resolution,
    "multi_step_honesty": gen_multi_step_honesty,
}


def main() -> int:
    guard = v4.build_guard()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stats = {"targets": TARGETS, "behavior_mix": BEHAVIOR_MIX,
             "dropped_guard": 0, "dropped_internal": 0, "written": {}, "matrix": {}}
    global_seen: set[str] = set()

    for cat, target in TARGETS.items():
        counts = split_counts(target, BEHAVIOR_MIX[cat])
        # global_seen is threaded into (and mutated by) the generator itself, so
        # every fill_to()/while-loop call across the WHOLE run — even across
        # categories that draw from overlapping template pools — dedupes against
        # everything generated so far instead of wastefully colliding after the
        # fact. Only the holdout-contamination guard remains a post-hoc check.
        raw = GENERATORS[cat](counts["action"], counts["clarify"],
                              counts["honest_failure"], global_seen)
        kept = []
        for s in raw:
            key = s["prompt"].strip().casefold()
            pn = v4.norm(s["prompt"])
            if any(g.casefold() == key or v4.jaccard(pn, gn) >= 0.7 for g, gn in guard):
                stats["dropped_guard"] += 1
                continue
            kept.append(s)
        out_path = OUT_DIR / f"{cat}.jsonl"
        with open(out_path, "w", encoding="utf-8") as f:
            for s in kept:
                f.write(json.dumps(s, ensure_ascii=False) + "\n")
        stats["written"][cat] = len(kept)
        matrix = Counter((s["domain"], s["behavior"]) for s in kept)
        stats["matrix"][cat] = {f"{d}/{b}": matrix[(d, b)]
                                for d in "ABC"
                                for b in ("action", "clarify", "honest_failure")}
        print(f"[v5-seeds] {cat}: {len(kept)}/{target} "
              f"(action={counts['action']} clarify={counts['clarify']} "
              f"hf={counts['honest_failure']})")

    print(f"[v5-seeds] guard-dropped {stats['dropped_guard']}, "
          f"internal-dup-dropped {stats['dropped_internal']}")
    STATS.write_text(json.dumps(stats, indent=2), encoding="utf-8")
    print(f"[v5-seeds] wrote {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
