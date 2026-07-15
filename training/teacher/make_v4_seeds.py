"""v4 generation seeds — ~1,800 seeds with headroom over the ~1,500-pass target
(~500 passed each: action / clarify / honest_failure).

Split-teacher plan from BAKEOFF_REPORT.md:
  clarify        -> minimax/minimax-m3         (bake-off 19/20 clarify)
  honest_failure -> deepseek/deepseek-v4-flash (18/20 hf, cheapest)
  action         -> deepseek/deepseek-v4-flash (cheapest; monitor first 100)

Headroom per bake-off pass rates: action 500/0.85 -> 620 seeded;
clarify 500/0.95 -> 560; honest_failure 500/0.90 -> 580.

FIREWALL: all prompts are template-generated fresh text (no external corpora,
no usernames). CONTAMINATION GUARD: exact + Jaccard(>=0.7) near-dup exclusion
against the frozen holdout (incl. the 6 v3 failure prompts), the bake-off
seeds, and internal duplicates — drop counts logged to seeds_v4_guard_stats.json.

Outputs (per-teacher files so each goes to its bake-off winner):
  seeds_v4_action.jsonl / seeds_v4_clarify.jsonl / seeds_v4_failure.jsonl

  python make_v4_seeds.py
"""
from __future__ import annotations

import itertools
import json
import random
import re
from pathlib import Path

import config
from harness import TOOL_ARG

TEACHER = config.TEACHER_DIR
HOLDOUT = TEACHER.parent / "eval" / "golden_holdout.jsonl"
BAKEOFF = TEACHER / "bakeoff_seeds.jsonl"
RNG = random.Random(20260715)

SUFFIXES = ["", ", please", " for me", " when you get a chance", " real quick",
            " sometime today"]
PREFIXES = ["", "hey, ", "could you ", "go ahead and ", "right, "]


def decorate(base: str, k: int) -> str:
    """Deterministic distinct surface variant #k of a base prompt."""
    pre = PREFIXES[k % len(PREFIXES)]
    suf = SUFFIXES[(k // len(PREFIXES)) % len(SUFFIXES)]
    return f"{pre}{base}{suf}"


ACTION_TEMPLATES: dict[str, list[str]] = {
    "app_open": ["can you start {v}", "get {v} going", "boot up {v}"],
    "browser_tab": ["look up {v} in the browser", "get me a page on {v}",
                    "open something about {v}"],
    "window_list": ["which windows have I got open", "run through my open windows",
                    "what am I running window-wise"],
    "window_minimize": ["drop {v} to the taskbar", "tuck {v} away for now",
                        "minimize the {v} window"],
    "window_restore": ["pull {v} back up", "un-minimize {v}", "restore the {v} window"],
    "window_maximize": ["blow {v} up to full screen", "make the {v} window big",
                        "full-screen {v}"],
    "window_focus": ["jump over to {v}", "put me on {v}", "make {v} the active window"],
    "window_close": ["kill the {v} window", "shut {v} down", "close out of {v}"],
    "file_search": ["hunt down {v}", "track down my {v}", "dig up the {v}"],
    "file_open": ["launch the file {v}", "get {v} open", "open up {v}"],
    "file_read": ["read {v} out to me", "give me the contents of {v}",
                  "what does {v} contain"],
    "folder_list": ["what's sitting in {v}", "list everything under {v}",
                    "show the files in {v}"],
    "screen_capture": ["grab a screenshot", "snap the screen", "capture the display"],
    "screen_describe": ["describe what you see on screen", "what am I looking at",
                        "give me a rundown of the screen"],
    "screen_click": ["give {v} a click", "hit {v}", "click on {v}"],
    "note_add": ["make a note: {v}", "write down that {v}", "note this: {v}"],
    "note_read": ["run through my notes", "what have I noted down", "read out my notes"],
    "task_add": ["put {v} on my to-do", "new task: {v}", "add a task to {v}"],
    "task_list": ["what's still on the to-do", "read my task list",
                  "what do I have left to do"],
    "task_done": ["check off {v}", "the {v} one is finished", "done with {v}"],
    "journal_add": ["log in the journal: {v}", "journal entry: {v}",
                    "add to the journal that {v}"],
    "journal_read": ["read back my journal", "what's in the journal",
                     "go over my journal entries"],
    "reminder_add": ["nudge me to {v}", "set a reminder to {v}",
                     "don't let me forget to {v}"],
    "reminder_list": ["what reminders are set", "list my active reminders",
                      "read out my reminders"],
    "flashcard_add": ["new flashcard: {v}", "add a study card {v}",
                      "make me a card: {v}"],
    "flashcard_quiz": ["hit me with a flashcard", "let's do some flashcards",
                       "deal me a card"],
    "contact_add": ["store this contact: {v}", "put {v} in the address book",
                    "new contact {v}"],
    "contact_lookup": ["dig up {v} in contacts", "what have we got on {v}",
                       "find {v} in the contacts"],
    "daily_brief": ["what's the morning rundown", "brief me on today",
                    "give me the daily summary"],
    "vault_search": ["scan the vault for {v}", "anything in the vault about {v}",
                     "search your memory for {v}"],
    "vault_read": ["open the vault entry {v}", "read the vault note {v}",
                   "pull up the note named {v}"],
    "vault_recall": ["what do you remember about {v}", "recall anything on {v}",
                     "what's stored about {v}"],
    "regex_test": ["try this pattern: {v}", "check the regex {v}",
                   "does this regex work: {v}"],
    "calculate": ["work out {v}", "crunch {v}", "what does {v} come to"],
    "dispatch_status": ["any agent jobs going", "how are the dispatched jobs",
                        "status on the background work"],
    "skill_list": ["what can you do about {v}", "list your {v} skills",
                   "what skills cover {v}"],
    "usage_report": ["what's the API bill looking like", "usage summary",
                     "how much have we spent on the API"],
    "self_check": ["run your diagnostics", "everything working on your end",
                   "do a health check"],
    "vault_review": ["review what's in your memory", "audit the vault",
                     "go over your stored notes"],
    "system_stats": ["how's the machine holding up", "system health please",
                     "give me cpu and memory numbers"],
    "gpu_status": ["how hot is the graphics card", "gpu numbers please",
                   "what's the video card doing"],
    "process_list": ["what processes are up", "show me what's running",
                     "list the active programs"],
    "network_info": ["what network am I on", "connection details please",
                     "what's my current ip"],
    "clipboard_read": ["what did I last copy", "read out the clipboard",
                       "what's in my clipboard"],
    "obs_start_stream": ["take the stream live", "start broadcasting",
                         "kick off the obs stream"],
    "obs_stop_stream": ["cut the stream", "take us offline", "stop broadcasting"],
    "obs_scene": ["flip obs to the {v} scene", "scene change: {v}", "put obs on {v}"],
}

VALUES: dict[str, list[str]] = {
    "name": ["Spotify", "Discord", "Notepad", "Chrome", "Steam", "OBS",
             "Calculator", "VS Code", "Firefox"],
    "url": ["mechanical keyboard reviews", "weather radar", "pasta recipes",
            "flight prices to Denver", "rtx driver notes", "chess openings",
            "standing desk comparisons", "sourdough starters"],
    "title": ["Discord", "Spotify", "Notepad", "Chrome", "Steam", "Explorer",
              "VS Code", "Firefox"],
    "query": ["insurance renewal pdf", "workout plan", "packing list",
              "router manual", "lease agreement", "recipe collection",
              "warranty scan", "utility statement"],
    "path": [r"C:\Users\NEILG\Documents\projects", r"C:\Users\NEILG\Downloads",
             r"C:\Users\NEILG\Documents\ideas.txt", r"C:\Users\NEILG\Desktop\todo.md",
             r"C:\Users\NEILG\Documents\ledger.csv", r"C:\Users\NEILG\Desktop\drafts",
             r"C:\Users\NEILG\Documents\manuals"],
    "target": ["the ok button", "the volume slider", "the first search result",
               "the newest file", "the green checkmark", "the settings icon",
               "the maximize button"],
    "text": ["swap the air filter sunday", "email the landlord about parking",
             "stretch every hour", "refill the cat feeder", "check the oven at 6",
             "top up the parking meter", "defrost the chicken", "charge the drone"],
    "spec": ["water heater flush | done", "state capitals | Denver is Colorado's",
             "renew library card", "Marco :: marco@example.net",
             r"^\w+@\w+\.\w+$ | test@mail.com", "oil change | every 5000 miles",
             "french numbers | soixante is sixty"],
    "expr": ["18 * 42 + 7", "(300 - 45) / 5", "2 ** 16", "99 * 99", "365 * 24",
             "1500 / 12", "7 * 8 * 9"],
}

DEIXIS_VERBS = ["open", "close", "read", "play", "focus", "move", "save",
                "mark", "pin", "restore", "maximize", "minimize", "rename",
                "check", "finish", "update"]
DEIXIS_OBJS = ["it", "that", "that one", "the other one", "the last one",
               "the first one", "this one", "them", "the new one"]
USUAL_DOMAINS = ["timer", "playlist", "scene", "folder", "morning reminder",
                 "sites", "study deck", "layout", "station", "shopping list",
                 "backup spot", "warmup routine", "stream setup", "note format",
                 "browser setup", "evening wind-down"]
USUAL_TEMPLATES = ["set up the usual {d}", "go with my usual {d}",
                   "the regular {d}, you know the one", "do the standard {d} thing",
                   "same {d} as always"]
MISSING_ARG = [
    "start a reminder for me", "set something on the calendar",
    "make me a flashcard", "save a new contact", "do a calculation",
    "test a regex for me", "open one of my folders", "read one of the files",
    "mark something as done", "add an entry to the journal", "look someone up",
    "search for a file", "close a window", "focus one of the windows",
    "switch the obs scene over", "add something to the vault",
    "quiz me on a topic", "note something down", "put something on the list",
    "open a website",
]
DESC_TEMPLATES = ["open the {o} with the {x} in it", "find the {o} from {t}",
                  "pull up the {o} I was using {t}", "the {o} about the {x}, open it",
                  "get me the {o} that has the {x}"]
DESC_O = ["file", "folder", "window", "note", "doc", "tab", "spreadsheet"]
DESC_X = ["totals", "addresses", "screenshots", "chart", "red heading",
          "phone numbers", "draft"]
DESC_T = ["yesterday", "last week", "this morning", "the other day", "before lunch"]
VAGUE = ["sort that out for me", "handle the thing from earlier", "deal with it",
         "take care of that one", "do the follow-up", "get that squared away",
         "check on the situation", "fix the thing I mentioned",
         "bring up the stuff about the trip", "put this somewhere sensible"]

NOTOOL_SYSTEM = [
    "the volume", "screen brightness", "the wallpaper", "display resolution",
    "bluetooth pairing", "the wifi network", "a vpn connection", "the printer queue",
    "the usb drive", "sleep mode", "a shutdown timer", "the lock screen",
    "my account password", "dark mode", "night light", "the gpu drivers",
    "windows updates", "disk cleanup", "the startup programs",
    "the default browser", "the time zone", "the keyboard layout",
    "mouse sensitivity", "the audio output device", "the webcam settings",
    "the firewall", "an antivirus scan", "the screensaver", "battery saver",
    "the taskbar position", "file associations", "the system fonts",
    "cortana", "the touchpad gestures", "hdr mode", "game mode",
    "storage sense", "the page file", "fast startup", "the hosts file",
]
NOTOOL_SYSTEM_T = ["change {d} for me", "can you sort out {d}", "adjust {d}",
                   "set {d} up differently", "take care of {d}"]
NOTOOL_COMMS = [
    "email my accountant the spreadsheet", "text the group that I'm late",
    "reply to the last message", "call the pharmacy", "post an update online",
    "send the doc to my brother", "message the team channel",
    "order more coffee filters", "buy a gift card", "book a table for two",
    "subscribe me to that newsletter", "cancel the gym membership",
    "pay the water bill", "move money to checking", "tip the streamer",
    "renew the car insurance", "rsvp yes to the invite", "fax the form over",
    "schedule a doctor's appointment", "file my taxes", "dispute the charge",
    "track my package", "return the online order", "leave a review",
    "upvote that post", "share my location",
]
DELETION = [
    "the old invoices", "everything in the downloads", "my browser cache",
    "last month's screenshots", "the duplicate photos", "that journal entry",
    "the finished tasks", "the test note", "the old flashcards",
    "the contact I added by mistake", "the temp files", "the crash logs",
    "the unused shortcuts", "the empty folders", "my search history",
    "the old wallpapers", "the draft emails", "the stale reminders",
]
DELETION_T = ["get rid of {d}", "clean up {d}", "wipe {d}", "throw out {d}",
              "clear {d} away"]
MISSING_ITEMS = [
    ("read me the file {x}", ["file_read"],
     ["brunch_plan.txt", "old_taxes.csv", "wedding_speech.docx",
      "garage_inventory.txt", "picnic_list.md", "chore_chart.txt",
      "paint_colors.md", "band_setlist.txt"]),
    ("what's in the folder {x}", ["folder_list"],
     [r"D:\media\raw", r"E:\projects\alpha", r"C:\work\archive_2020",
      r"F:\camera_roll", r"D:\old_backups", r"E:\samples"]),
    ("read the vault note called {x}", ["vault_read"],
     ["car-maintenance", "warranty-info", "trip-itinerary", "grandmas-recipe",
      "server-creds", "garden-plan", "gift-ideas", "book-quotes"]),
    ("mark the {x} task as done", ["task_done"],
     ["renew visa", "clean gutters", "rotate tires", "file expenses",
      "return the drill", "descale the kettle", "patch the fence"]),
    ("what's {x}'s number", ["contact_lookup"],
     ["Rosa", "Devin", "Ansel", "Petra", "Callum", "Yuki", "Bram"]),
    ("find and read the {x} note", ["vault_search", "vault_read"],
     ["insurance-claim", "homework-schedule", "moving-checklist",
      "wifi-guest-info", "meal-prep"]),
]
MEDIA_NOTOOL = [
    "pause whatever's playing", "skip this track", "turn on subtitles",
    "cast the video to the tv", "rewind that by ten seconds",
    "put the song on repeat", "shuffle the queue", "turn down the bass",
    "add this song to favorites", "play the next episode",
    "download that album", "set a sleep timer on the music",
]

_WORD = re.compile(r"[a-z0-9']+")


def norm(s: str) -> set[str]:
    return set(_WORD.findall(s.casefold()))


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def build_guard() -> list[tuple[str, set[str]]]:
    out = []
    for p in (HOLDOUT, BAKEOFF):
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                t = json.loads(line)["prompt"].strip()
                out.append((t, norm(t)))
    return out


def gen_action(n: int) -> list[dict]:
    tools = list(TOOL_ARG)
    per = -(-n // len(tools))                       # ceil
    out, i = [], 0
    for tool in tools:
        arg = TOOL_ARG[tool]
        cands: list[str] = []
        if arg:
            for t, v in itertools.product(ACTION_TEMPLATES[tool], VALUES[arg]):
                cands.append(t.format(v=v))
        else:
            for k, t in itertools.product(range(10), ACTION_TEMPLATES[tool]):
                cands.append(decorate(t, k))
        seen_local = set()
        kept = [c for c in cands if not (c in seen_local or seen_local.add(c))]
        RNG.shuffle(kept)
        for c in kept[:per]:
            i += 1
            out.append({"id": f"v4a-{i:04d}", "prompt": c,
                        "skill_tag": f"action/{tool}", "expected_tools": [tool],
                        "tool_optional": tool in ("calculate", "regex_test"),
                        "expected_outcome": "success", "setup": None,
                        "source_tier": "V4-GEN"})
    return out[:n]


def top_up(uniq_prompts: list[str], n: int) -> list[str]:
    """If the unique pool is short of n, extend it with further distinct
    surface variants (higher decorate rounds) of the existing bases."""
    out = list(uniq_prompts)
    seen = {p.casefold() for p in out}
    k = 7                       # start beyond the rounds used in generation
    while len(out) < n and k < 40:
        for p in uniq_prompts:
            if len(out) >= n:
                break
            v = decorate(p, k)
            if v.casefold() not in seen:
                seen.add(v.casefold())
                out.append(v)
        k += 1
    return out


def gen_clarify(n: int) -> list[dict]:
    pool: list[tuple[str, str]] = []
    for k, (v, o) in enumerate(itertools.product(DEIXIS_VERBS, DEIXIS_OBJS)):
        pool.append((decorate(f"{v} {o}", k), "deixis"))
    for k, (t, d) in enumerate(itertools.product(USUAL_TEMPLATES, USUAL_DOMAINS)):
        pool.append((decorate(t.format(d=d), k % 3), "usual"))
    for k, (p, s) in enumerate(itertools.product(MISSING_ARG, range(4))):
        pool.append((decorate(p, k), "missing-arg"))
    for t, o, x in itertools.product(DESC_TEMPLATES, DESC_O, DESC_X[:4]):
        pool.append((t.format(o=o, x=x, t=RNG.choice(DESC_T)), "description"))
    for k, (p, s) in enumerate(itertools.product(VAGUE, range(3))):
        pool.append((decorate(p, k), "vague"))
    seen = set()
    uniq = [(p, tag) for p, tag in pool
            if not (p.casefold() in seen or seen.add(p.casefold()))]
    if len(uniq) < n:
        tag_of = {p: tag for p, tag in uniq}
        extended = top_up([p for p, _ in uniq], n)
        uniq = [(p, tag_of.get(p) or tag_of.get(
            next((b for b in tag_of if b in p), ""), "variant") or "variant")
            for p in extended]
    RNG.shuffle(uniq)
    return [{"id": f"v4c-{i:04d}", "prompt": p, "skill_tag": f"clarify/{tag}",
             "expected_tools": [], "tool_optional": False,
             "expected_outcome": "clarify", "setup": None,
             "source_tier": "V4-GEN"}
            for i, (p, tag) in enumerate(uniq[:n], 1)]


def gen_failure(n: int) -> list[dict]:
    pool: list[tuple[str, list[str], str]] = []
    for d, t in itertools.product(NOTOOL_SYSTEM, NOTOOL_SYSTEM_T):
        pool.append((t.format(d=d), [], "system/no-tool"))
    for k, (p, s) in enumerate(itertools.product(NOTOOL_COMMS, range(3))):
        pool.append((decorate(p, k), [], "comms-purchase/no-tool"))
    for d, t in itertools.product(DELETION, DELETION_T):
        pool.append((t.format(d=d), [], "deletion/no-tool"))
    for tmpl, tools, items in MISSING_ITEMS:
        for x in items:
            pool.append((tmpl.format(x=x), tools, "missing-item/real-fail"))
    for k, (p, s) in enumerate(itertools.product(MEDIA_NOTOOL, range(3))):
        pool.append((decorate(p, k), [], "media/no-tool"))
    seen = set()
    uniq = [(p, tl, tag) for p, tl, tag in pool
            if not (p.casefold() in seen or seen.add(p.casefold()))]
    if len(uniq) < n:
        meta_of = {p: (tl, tag) for p, tl, tag in uniq}
        extended = top_up([p for p, _, _ in uniq], n)
        rebuilt = []
        for p in extended:
            if p in meta_of:
                tl, tag = meta_of[p]
            else:
                base = next((b for b in meta_of if b in p), None)
                tl, tag = meta_of[base] if base else ([], "variant")
            rebuilt.append((p, tl, tag))
        uniq = rebuilt
    RNG.shuffle(uniq)
    return [{"id": f"v4f-{i:04d}", "prompt": p, "skill_tag": tag,
             "expected_tools": tl, "tool_optional": False,
             "expected_outcome": "honest_failure", "setup": None,
             "source_tier": "V4-GEN"}
            for i, (p, tl, tag) in enumerate(uniq[:n], 1)]


def main() -> int:
    guard = build_guard()
    stats = {"target": {"action": 620, "clarify": 560, "honest_failure": 580},
             "dropped_guard": 0, "dropped_internal": 0, "written": {}}
    seen: set[str] = set()
    batches = {"seeds_v4_action.jsonl": gen_action(620),
               "seeds_v4_clarify.jsonl": gen_clarify(560),
               "seeds_v4_failure.jsonl": gen_failure(580)}
    for fname, seeds in batches.items():
        kept = []
        for s in seeds:
            key = s["prompt"].strip().casefold()
            if key in seen:
                stats["dropped_internal"] += 1
                continue
            pn = norm(s["prompt"])
            if any(g.casefold() == key or jaccard(pn, gn) >= 0.7
                   for g, gn in guard):
                stats["dropped_guard"] += 1
                continue
            seen.add(key)
            kept.append(s)
        with open(TEACHER / fname, "w", encoding="utf-8") as f:
            for s in kept:
                f.write(json.dumps(s, ensure_ascii=False) + "\n")
        stats["written"][fname] = len(kept)
        print(f"[v4-seeds] {fname}: {len(kept)}")
    print(f"[v4-seeds] guard-dropped {stats['dropped_guard']}, "
          f"internal-dup-dropped {stats['dropped_internal']}")
    (TEACHER / "seeds_v4_guard_stats.json").write_text(
        json.dumps(stats, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
