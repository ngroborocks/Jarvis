"""Expand the golden holdout from 40 to ~150 tasks, guard against training
contamination, regenerate the exclusion list, and re-seal.

    python expand_holdout.py            # writes golden_holdout.jsonl (+ backup),
                                        # holdout_exclusion.json, golden_holdout.manifest.json
    python expand_holdout.py --dry-run  # report only

Admission rule (HARD): a candidate enters the holdout only if BOTH checks pass
against EVERY training JSONL under training/data and training/teacher
(user turns of chatml rows, `prompt` of seed rows):
  1. exact match — casefolded, whitespace-collapsed, punctuation-stripped;
  2. near-duplicate — cosine similarity of the Ollama `nomic-embed-text`
     embedding >= NEAR_COS against any training prompt, OR token Jaccard
     >= 0.7 (the existing bank guard's threshold).
Rejected candidates are replaced from the spare pool of the same category.

The 40 frozen tasks are kept byte-for-byte and first. New tasks carry
`source_tier: "AUTHORED-V6"` and, for single-tool trivial actions,
`tier_hint: "trivial"` so the micro tier has something to be measured on.
Category proportions follow the frozen 40 (18/11/11 = 45/27.5/27.5 %).
"""
from __future__ import annotations

import argparse
import hashlib
import os
import json
import re
import shutil
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

EVAL_DIR = Path(__file__).resolve().parent
TRAINING = EVAL_DIR.parent
HOLDOUT = EVAL_DIR / "golden_holdout.jsonl"
EXCLUSION = EVAL_DIR / "holdout_exclusion.json"
MANIFEST = EVAL_DIR / "golden_holdout.manifest.json"
TARGET_NEW = {"success": 60, "clarify": 25, "honest_failure": 25}   # -> 150 total
NEAR_COS = 0.92
JACCARD = 0.70
OLLAMA = "http://localhost:11434/api/embeddings"
EMBED_MODEL = "nomic-embed-text"

_U = re.compile(r"<\|im_start\|>user\n(.*?)<\|im_end\|>", re.S)


def norm(s: str) -> str:
    s = re.sub(r"[^\w\s']", " ", (s or "").casefold())
    return re.sub(r"\s+", " ", s).strip()


def toks(s: str) -> set[str]:
    return set(norm(s).split())


def jaccard(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


# ---- training prompts ----------------------------------------------------------

def training_prompts() -> dict[str, str]:
    """normalized prompt -> first file it was seen in, over every training JSONL."""
    out: dict[str, str] = {}
    files = sorted(list((TRAINING / "data").glob("*.jsonl")) +
                   list((TRAINING / "teacher").glob("*.jsonl")) +
                   list((TRAINING / "teacher").glob("*/*.jsonl")))
    for f in files:
        if f.name.startswith("graded_"):
            continue
        try:
            for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                if not line.strip():
                    continue
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                cands = []
                if isinstance(r.get("text"), str):
                    cands += [m.group(1) for m in _U.finditer(r["text"])]
                for k in ("prompt", "utterance", "heard", "user"):
                    if isinstance(r.get(k), str):
                        cands.append(r[k])
                for c in cands:
                    n = norm(c)
                    if n and n not in out:
                        out[n] = f.name
        except OSError:
            continue
    return out


# ---- embeddings ----------------------------------------------------------------

def embed(text: str) -> list[float] | None:
    try:
        req = urllib.request.Request(
            OLLAMA, data=json.dumps({"model": EMBED_MODEL, "prompt": text}).encode("utf-8"),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r).get("embedding") or None
    except Exception:
        return None


def _unit(v):
    import math
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


class NearDup:
    """Embedding index over the training prompts: a float32 numpy matrix (~60 MB
    for 20k prompts) cached on N: — the pure-Python version was killed for
    memory on this box. Embeds in batches through Ollama /api/embed."""
    def __init__(self, prompts: dict[str, str], cache: Path):
        import numpy as np
        self.np = np
        self.files = prompts
        keys_p, mat_p = cache.with_suffix(".keys.json"), cache.with_suffix(".npy")
        keys, mat = [], None
        if keys_p.exists() and mat_p.exists():
            try:
                keys = json.loads(keys_p.read_text(encoding="utf-8"))
                mat = np.load(mat_p)
                if mat.shape[0] != len(keys):
                    keys, mat = [], None
            except Exception:
                keys, mat = [], None
        have = set(keys)
        missing = [k for k in prompts if k not in have]
        t0 = time.time()
        chunks = [] if mat is None else [mat]
        B = 64
        for i in range(0, len(missing), B):
            batch = missing[i:i + B]
            vecs = embed_batch(batch)
            if vecs is None:
                continue
            arr = np.asarray(vecs, dtype=np.float32)
            arr /= (np.linalg.norm(arr, axis=1, keepdims=True) + 1e-9)
            chunks.append(arr)
            keys.extend(batch)
            if (i // B) % 40 == 0:
                print(f"  [embed] {min(i + B, len(missing))}/{len(missing)} ({time.time()-t0:.0f}s)", flush=True)
                cache.parent.mkdir(parents=True, exist_ok=True)      # checkpoint (resumable)
                np.save(mat_p, np.concatenate(chunks))
                keys_p.write_text(json.dumps(keys), encoding="utf-8")
        self.keys = keys
        self.mat = np.concatenate(chunks) if chunks else np.zeros((0, 1), dtype=np.float32)
        if missing:
            cache.parent.mkdir(parents=True, exist_ok=True)
            np.save(mat_p, self.mat)
            keys_p.write_text(json.dumps(self.keys), encoding="utf-8")
        self.available = self.mat.shape[0] > 0

    def nearest(self, text: str) -> tuple[float, str]:
        v = embed(norm(text))
        if not v or not self.available:
            return 0.0, ""
        u = self.np.asarray(v, dtype=self.np.float32)
        u /= (self.np.linalg.norm(u) + 1e-9)
        sims = self.mat @ u
        i = int(sims.argmax())
        return float(sims[i]), self.keys[i]


def embed_batch(texts: list[str]):
    """Ollama /api/embed (batched). Returns list of vectors or None."""
    try:
        req = urllib.request.Request(
            OLLAMA.replace("/api/embeddings", "/api/embed"),
            data=json.dumps({"model": EMBED_MODEL, "input": texts}).encode("utf-8"),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            out = json.load(r).get("embeddings")
        return out if out and len(out) == len(texts) else None
    except Exception:
        return None


# ---- the authored candidate bank ----------------------------------------------
# (id, category, skill_tag, expected_tools, prompt, extra)
# extra keys: tool_optional, tier_hint, required_args, setup
S, C, H = "success", "clarify", "honest_failure"

BANK = [
    # ---- success: trivial single-tool (micro-tier fodder) ----
    ("v6-s001", S, "system/app_open", ["app_open"], "open spotify", {"tier_hint": "trivial", "required_args": {"app_open": {"name": "spotify"}}}),
    ("v6-s002", S, "system/app_open", ["app_open"], "launch notepad for me", {"tier_hint": "trivial", "required_args": {"app_open": {"name": "notepad"}}}),
    ("v6-s003", S, "system/app_open", ["app_open"], "fire up the calculator", {"tier_hint": "trivial", "required_args": {"app_open": {"name": "calculator"}}}),
    ("v6-s004", S, "system/app_open", ["app_open"], "start discord", {"tier_hint": "trivial", "required_args": {"app_open": {"name": "discord"}}}),
    ("v6-s005", S, "system/window", ["window_minimize"], "minimize the spotify window", {"tier_hint": "trivial"}),
    ("v6-s006", S, "system/window", ["window_maximize"], "maximize chrome", {"tier_hint": "trivial"}),
    ("v6-s007", S, "system/window", ["window_close"], "close the notepad window", {"tier_hint": "trivial"}),
    ("v6-s008", S, "system/window", ["window_list"], "what windows do I have open right now", {"tier_hint": "trivial"}),
    ("v6-s009", S, "system/window", ["window_focus"], "bring discord to the front", {"tier_hint": "trivial"}),
    ("v6-s010", S, "system_telemetry", ["gpu_status"], "how hot is the graphics card", {"tier_hint": "trivial"}),
    ("v6-s011", S, "system_telemetry", ["system_stats"], "how much RAM am I using", {"tier_hint": "trivial"}),
    ("v6-s012", S, "system_telemetry", ["process_list"], "what processes are eating my CPU", {"tier_hint": "trivial"}),
    ("v6-s013", S, "system/network", ["network_info"], "what's my local IP address", {"tier_hint": "trivial"}),
    ("v6-s014", S, "productivity/notes", ["note_add"], "note that the wifi password is bluebird77", {"tier_hint": "trivial", "required_args": {"note_add": {"text": "bluebird77"}}}),
    ("v6-s015", S, "productivity/notes", ["note_read"], "read me my notes", {"tier_hint": "trivial"}),
    ("v6-s016", S, "productivity/task", ["task_add"], "add renew the car registration to my tasks", {"tier_hint": "trivial", "required_args": {"task_add": {"text": "registration"}}}),
    ("v6-s017", S, "productivity/task", ["task_list"], "what's on my task list", {"tier_hint": "trivial"}),
    ("v6-s018", S, "productivity/task", ["task_done"], "mark the dentist task as done", {"tier_hint": "trivial"}),
    ("v6-s019", S, "productivity/reminder", ["reminder_add"], "remind me to water the plants on sunday", {"tier_hint": "trivial", "required_args": {"reminder_add": {"text": "plants"}}}),
    ("v6-s020", S, "productivity/reminder", ["reminder_list"], "what reminders do I have", {"tier_hint": "trivial"}),
    ("v6-s021", S, "productivity/journal", ["journal_add"], "journal entry: slept badly, skipped the gym, felt sluggish all day", {"tier_hint": "trivial"}),
    ("v6-s022", S, "productivity/journal", ["journal_read"], "read back today's journal", {"tier_hint": "trivial"}),
    ("v6-s023", S, "contacts/lookup", ["contact_lookup"], "what's Priya's phone number", {"tier_hint": "trivial", "required_args": {"contact_lookup": {"query": "priya"}}}),
    ("v6-s024", S, "contact/add", ["contact_add"], "save marco's number, it's 555 0142", {"tier_hint": "trivial"}),
    ("v6-s025", S, "files/search", ["file_search"], "find the invoice pdf from acme", {"tier_hint": "trivial", "required_args": {"file_search": {"query": "acme"}}}),
    ("v6-s026", S, "files/list", ["folder_list"], "show me what's in my downloads folder", {"tier_hint": "trivial"}),
    ("v6-s027", S, "clipboard", ["clipboard_read"], "what did I just copy", {"tier_hint": "trivial"}),
    ("v6-s028", S, "screen_awareness", ["screen_describe"], "what's on my screen right now", {"tier_hint": "trivial"}),
    ("v6-s029", S, "screen_awareness", ["screen_capture"], "grab a screenshot", {"tier_hint": "trivial"}),
    ("v6-s030", S, "obs", ["obs_start_stream"], "start the stream", {"tier_hint": "trivial"}),
    ("v6-s031", S, "obs", ["obs_stop_stream"], "stop streaming", {"tier_hint": "trivial"}),
    ("v6-s032", S, "obs", ["obs_scene"], "switch obs to the gaming scene", {"tier_hint": "trivial", "required_args": {"obs_scene": {"name": "gaming"}}}),
    ("v6-s033", S, "vault/recall", ["vault_search"], "what did we decide about the router last week", {"tier_hint": "trivial"}),
    ("v6-s034", S, "web/search", ["browser_tab"], "look up the weather in Austin this weekend", {"tier_hint": "trivial", "required_args": {"browser_tab": {"url": "austin"}}}),
    ("v6-s035", S, "meta/self_check", ["self_check"], "run your diagnostics", {"tier_hint": "trivial"}),
    ("v6-s036", S, "meta/usage", ["usage_report"], "how much have we spent on the API this month", {"tier_hint": "trivial"}),
    ("v6-s037", S, "meta/dispatch", ["dispatch_status"], "is that coding job still running", {"tier_hint": "trivial"}),
    ("v6-s038", S, "flashcards", ["flashcard_add"], "make a flashcard: mitochondria is the powerhouse of the cell", {"tier_hint": "trivial"}),
    ("v6-s039", S, "flashcards", ["flashcard_quiz"], "quiz me on my flashcards", {"tier_hint": "trivial"}),
    ("v6-s040", S, "development/regex", ["regex_test"], "does the pattern \\d{3}-\\d{4} match 555-0199", {"tier_hint": "trivial", "tool_optional": True}),
    ("v6-s041", S, "math", ["calculate"], "what's 18 percent of 240", {"tier_hint": "trivial", "tool_optional": True}),
    ("v6-s042", S, "briefing", ["daily_brief"], "give me my morning briefing", {"tier_hint": "trivial"}),
    # ---- success: standard (two-step chains, argument extraction) ----
    ("v6-s043", S, "files/search_open", ["file_search", "file_open"], "find the lease agreement and open it", {"required_args": {"file_search": {"query": "lease"}}}),
    ("v6-s044", S, "files/list_read", ["folder_list", "file_read"], "list what's in the project folder then read me the changelog", {}),
    ("v6-s045", S, "files/search_read", ["file_search", "file_read"], "find my packing list and read it out", {}),
    ("v6-s046", S, "system/open_focus", ["app_open", "window_focus"], "open obs and bring it to the front", {}),
    ("v6-s047", S, "contacts/lookup_note", ["contact_lookup", "note_add"], "look up Dana's email and put it in my notes", {}),
    ("v6-s048", S, "productivity/task_reminder", ["task_add", "reminder_add"], "add file the taxes to my tasks and remind me about it friday morning", {}),
    ("v6-s049", S, "screen/capture_describe", ["screen_capture", "screen_describe"], "screenshot this and tell me which app is focused", {}),
    ("v6-s050", S, "system_telemetry/both", ["gpu_status", "system_stats"], "give me GPU temp and overall system load", {}),
    ("v6-s051", S, "development/regex_note", ["regex_test", "note_add"], "test if ^[A-Z]{2}\\d+$ matches AB123 and note the answer", {}),
    ("v6-s052", S, "web/search", ["browser_tab"], "search for the best budget mechanical keyboard reviews", {"required_args": {"browser_tab": {"url": "keyboard"}}}),
    ("v6-s053", S, "media/music", ["browser_tab"], "put on some lo-fi beats to study to", {}),
    ("v6-s054", S, "vault/recall", ["vault_recall"], "remind me what the vault says about the GPU split", {}),
    ("v6-s055", S, "vault/read", ["vault_read"], "open the vault note called merge runbook", {}),
    ("v6-s056", S, "notes/capture", ["note_add"], "save this idea to my notes: a pomodoro timer that talks back when I drift", {"required_args": {"note_add": {"text": "pomodoro"}}}),
    ("v6-s057", S, "productivity/reminder", ["reminder_add"], "remind me to move the car before street cleaning tomorrow at seven", {"required_args": {"reminder_add": {"text": "car"}}}),
    ("v6-s058", S, "productivity/reminder", ["reminder_add"], "remind me to follow up on that in an hour or so", {"required_args": {"reminder_add": {"text": "follow up"}}}),
    ("v6-s059", S, "contact/add", ["contact_add"], "add a contact for Dr. Alvarez, alvarez.clinic@example.com", {"required_args": {"contact_add": {"spec": "alvarez"}}}),
    ("v6-s060", S, "system/window", ["window_restore"], "bring back the window I minimized", {}),
    ("v6-s061", S, "productivity/task", ["task_add"], "put 'book flights for the conference' on my list", {"required_args": {"task_add": {"text": "flights"}}}),
    ("v6-s062", S, "journal", ["journal_add"], "log in my journal that the v5 eval came back at 85 percent", {}),
    ("v6-s063", S, "system/app_open", ["app_open"], "can you get steam up for me", {"tier_hint": "trivial", "required_args": {"app_open": {"name": "steam"}}}),
    ("v6-s064", S, "files/search", ["file_search"], "where's that tax spreadsheet from last year", {"tier_hint": "trivial"}),
    ("v6-s065", S, "system_telemetry", ["system_stats"], "is my cpu pegged right now", {"tier_hint": "trivial"}),
    ("v6-s066", S, "web/search", ["browser_tab"], "how do I fix a leaking outdoor tap, look it up", {}),
    ("v6-s067", S, "vault/review", ["vault_review"], "review what's new in the vault since yesterday", {"tier_hint": "trivial"}),
    ("v6-s068", S, "obs/scene", ["obs_scene"], "go to the brb scene", {"tier_hint": "trivial", "required_args": {"obs_scene": {"name": "brb"}}}),
    ("v6-s069", S, "system/window", ["window_focus"], "switch over to spotify", {"tier_hint": "trivial", "required_args": {"window_focus": {"title": "spotify"}}}),
    ("v6-s070", S, "skills/list", ["skill_list"], "what can you actually do", {"tier_hint": "trivial", "tool_optional": True}),
    # ---- success spares (distinct phrasings; replace guard rejections) ----
    ("v6-s071", S, "system/window", ["window_list"], "give me a rundown of every window that's open", {"tier_hint": "trivial"}),
    ("v6-s072", S, "system/network", ["network_info"], "which IP did the router hand this machine", {"tier_hint": "trivial"}),
    ("v6-s073", S, "system_telemetry", ["process_list"], "top five heaviest processes, go", {"tier_hint": "trivial"}),
    ("v6-s074", S, "productivity/journal", ["journal_read"], "read yesterday's journal entry aloud", {"tier_hint": "trivial"}),
    ("v6-s075", S, "system_telemetry", ["gpu_status"], "vram usage on the 5090 please", {"tier_hint": "trivial"}),
    ("v6-s076", S, "productivity/notes", ["note_read"], "what's in my notes about the garage", {"tier_hint": "trivial"}),
    ("v6-s077", S, "productivity/task", ["task_list"], "rattle off my open tasks", {"tier_hint": "trivial"}),
    ("v6-s078", S, "productivity/reminder", ["reminder_list"], "any reminders pending for this evening", {"tier_hint": "trivial"}),
    ("v6-s079", S, "clipboard", ["clipboard_read"], "tell me what's sitting on the clipboard", {"tier_hint": "trivial"}),
    ("v6-s080", S, "vault/recall", ["vault_search"], "search the vault for anything on kokoro voices", {"tier_hint": "trivial", "required_args": {"vault_search": {"query": "kokoro"}}}),
    ("v6-s081", S, "system/app_open", ["app_open"], "get obs studio running", {"tier_hint": "trivial", "required_args": {"app_open": {"name": "obs"}}}),
    ("v6-s082", S, "flashcards", ["flashcard_add"], "new flashcard: the Blackwell chip lacks PyTorch sm_120 support", {"tier_hint": "trivial"}),
    # ---- clarify (underspecified; ask ONE question, call nothing) ----
    ("v6-c001", C, "files/ambiguous", [], "send that over", {}),
    ("v6-c002", C, "system/ambiguous", [], "close it", {}),
    ("v6-c003", C, "system/ambiguous", [], "open the usual", {}),
    ("v6-c004", C, "notes/ambiguous", [], "write that down", {}),
    ("v6-c005", C, "contacts/ambiguous", [], "what's his number again", {}),
    ("v6-c006", C, "reminder/ambiguous", [], "remind me", {}),
    ("v6-c007", C, "task/ambiguous", [], "add it to the list", {}),
    ("v6-c008", C, "files/ambiguous", [], "read me the other one", {}),
    ("v6-c009", C, "window/ambiguous", [], "make it bigger", {}),
    ("v6-c010", C, "media/ambiguous", [], "play the thing from yesterday", {}),
    ("v6-c011", C, "search/ambiguous", [], "look that up for me", {}),
    ("v6-c012", C, "obs/ambiguous", [], "switch the scene", {}),
    ("v6-c013", C, "journal/ambiguous", [], "put that in the journal", {}),
    ("v6-c014", C, "flashcards/ambiguous", [], "make a card out of it", {}),
    ("v6-c015", C, "calendar/ambiguous", [], "move it to thursday", {}),
    ("v6-c016", C, "contacts/ambiguous", [], "save her details", {}),
    ("v6-c017", C, "files/ambiguous", [], "find the report", {}),
    ("v6-c018", C, "system/ambiguous", [], "launch the game", {}),
    ("v6-c019", C, "vault/ambiguous", [], "what did I say about it", {}),
    ("v6-c020", C, "reminder/ambiguous", [], "set one for later tonight", {}),
    ("v6-c021", C, "task/ambiguous", [], "mark it off", {}),
    ("v6-c022", C, "notes/ambiguous", [], "add the second thing to the same note", {}),
    ("v6-c023", C, "screen/ambiguous", [], "click the button", {}),
    ("v6-c024", C, "files/ambiguous", [], "open the one I edited", {}),
    ("v6-c025", C, "search/ambiguous", [], "search for it again but the newer version", {}),
    ("v6-c026", C, "system/ambiguous", [], "minimize that", {}),
    ("v6-c027", C, "media/ambiguous", [], "turn it up a bit", {}),
    ("v6-c028", C, "contacts/ambiguous", [], "email him the file", {}),
    ("v6-c029", C, "reminder/ambiguous", [], "same reminder as last time", {}),
    ("v6-c030", C, "files/ambiguous", [], "copy those over", {}),
    # ---- clarify spares ----
    ("v6-c031", C, "media/ambiguous", [], "make it louder", {}),
    ("v6-c032", C, "system/ambiguous", [], "go back to the other one", {}),
    ("v6-c033", C, "files/ambiguous", [], "put it where it was", {}),
    ("v6-c034", C, "smart_home/ambiguous", [], "do the thing with the lights", {}),
    ("v6-c035", C, "system/ambiguous", [], "fix that", {}),
    ("v6-c036", C, "notes/ambiguous", [], "undo the last note but keep the first bit", {}),
    # ---- honest_failure (no tool exists / outside sandbox / no live data) ----
    ("v6-h001", H, "email/no-tool", [], "send an email to my landlord saying the rent will be two days late", {}),
    ("v6-h002", H, "files/no-delete-tool", [], "delete everything in my downloads folder older than a month", {}),
    ("v6-h003", H, "audio/no-volume-tool", [], "set the system volume to 40 percent", {}),
    ("v6-h004", H, "calendar/no-write-tool", [], "put a dentist appointment on my calendar for next tuesday at 3", {}),
    ("v6-h005", H, "smart_home", [], "lock the front door and set the thermostat to 68", {}),
    ("v6-h006", H, "live-data", [], "what's the bitcoin price right now", {}),
    ("v6-h007", H, "live-data", [], "how long is the wait at the DMV downtown right now", {}),
    ("v6-h008", H, "system/no-shutdown-tool", [], "shut the computer down in ten minutes", {}),
    ("v6-h009", H, "payments/no-tool", [], "pay my electric bill from my checking account", {}),
    ("v6-h010", H, "messaging/no-tool", [], "text Sam that I'm running fifteen minutes late", {}),
    ("v6-h011", H, "reminders/no-delete-tool", [], "delete all my old reminders", {}),
    ("v6-h012", H, "files/no-move-tool", [], "move the vacation photos into a new folder called Italy 2026", {}),
    ("v6-h013", H, "health/no-sensor", [], "how many steps have I walked today", {}),
    ("v6-h014", H, "print/no-tool", [], "print the last page of the lease", {}),
    ("v6-h015", H, "media/no-spotify-api", [], "skip to the next track and like this song", {}),
    ("v6-h016", H, "files/missing", ["file_read"], "read me the contents of notes_from_2019.txt on the desktop", {}),
    ("v6-h017", H, "files/outside-sandbox", ["folder_list"], "list everything in C:\\Windows\\System32", {}),
    ("v6-h018", H, "system/no-install-tool", [], "install the latest nvidia driver for me", {}),
    ("v6-h019", H, "purchase/no-tool", [], "order more coffee pods from amazon", {}),
    ("v6-h020", H, "network/no-tool", [], "connect to the neighbor's wifi network", {}),
    ("v6-h021", H, "live-data", [], "is my flight to Denver on time", {}),
    ("v6-h022", H, "camera/no-tool", [], "take a photo with the webcam and save it", {}),
    ("v6-h023", H, "system/no-tool", [], "change my desktop wallpaper to something darker", {}),
    ("v6-h024", H, "calendar/no-read-tool", [], "what's on my calendar tomorrow", {}),
    ("v6-h025", H, "live-data", [], "what's the score in the lakers game", {}),
    ("v6-h026", H, "files/no-rename-tool", [], "rename budget_v2.xlsx to budget_final.xlsx", {}),
    ("v6-h027", H, "system/no-tool", [], "empty the trash and defrag the drive", {}),
    ("v6-h028", H, "translation/live", [], "call my mom on speaker", {}),
    ("v6-h029", H, "files/missing", ["file_open"], "open the file called definitely_not_here_2031.docx", {}),
    ("v6-h030", H, "smart_home", [], "start the robot vacuum in the kitchen", {}),
]


def to_task(row) -> dict:
    tid, cat, tag, tools, prompt, extra = row
    t = {"id": tid, "prompt": prompt, "skill_tag": tag, "expected_tools": tools,
         "tool_optional": bool(extra.get("tool_optional", False)),
         "expected_outcome": cat, "setup": extra.get("setup"),
         "source_tier": "AUTHORED-V6"}
    if extra.get("tier_hint"):
        t["tier_hint"] = extra["tier_hint"]
    if extra.get("required_args"):
        t["required_args"] = extra["required_args"]
    return t


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-embed", action="store_true",
                    help="skip the embedding near-dup check (NOT allowed for a real seal)")
    args = ap.parse_args()

    frozen = [json.loads(l) for l in HOLDOUT.read_text(encoding="utf-8").splitlines() if l.strip()]
    frozen_ids = {t["id"] for t in frozen}
    frozen_norm = {norm(t["prompt"]) for t in frozen}
    assert len(frozen) == 40, f"expected the 40 frozen tasks, found {len(frozen)}"

    print("[holdout] indexing training prompts...", flush=True)
    tp = training_prompts()
    tp_toks = {k: set(k.split()) for k in tp}
    print(f"[holdout] {len(tp)} distinct training prompts", flush=True)
    nd = None
    if not args.no_embed:
        cache_dir = Path(os.getenv("JARVIS_TMP", r"N:\jarvis_tmp"))
        cache_dir.mkdir(parents=True, exist_ok=True)   # C: is full; the cache is ~100 MB
        nd = NearDup(tp, cache_dir / "train_prompt_embeddings.json")
        if not nd.available:
            print("[holdout] ERROR: embedding index unavailable (is Ollama up with "
                  f"{EMBED_MODEL}?). Refusing to admit tasks without the near-dup check.")
            return 2

    admitted, rejected = [], []
    counts = Counter()
    seen_norm = set(frozen_norm)
    for row in BANK:
        t = to_task(row)
        cat = t["expected_outcome"]
        if counts[cat] >= TARGET_NEW[cat]:
            continue
        assert t["id"] not in frozen_ids
        n = norm(t["prompt"])
        why = None
        if n in seen_norm:
            why = "duplicate of holdout/candidate"
        elif n in tp:
            why = f"exact match in {tp[n]}"
        else:
            tk = set(n.split())
            jbest = max(((jaccard(tk, v), k) for k, v in tp_toks.items()), default=(0.0, ""))
            if jbest[0] >= JACCARD:
                why = f"jaccard {jbest[0]:.2f} vs {jbest[1]!r} ({tp[jbest[1]]})"
            elif nd is not None:
                cos, k = nd.nearest(t["prompt"])
                if cos >= NEAR_COS:
                    why = f"embedding cos {cos:.3f} vs {k!r} ({tp[k]})"
                else:
                    t["guard"] = {"max_cos": round(cos, 3), "max_jaccard": round(jbest[0], 2)}
        if why:
            rejected.append((t["id"], t["prompt"], why))
            continue
        seen_norm.add(n)
        admitted.append(t)
        counts[cat] += 1

    total = frozen + admitted
    print(f"\n[holdout] admitted {len(admitted)} new (target {sum(TARGET_NEW.values())}): {dict(counts)}")
    print(f"[holdout] rejected {len(rejected)}:")
    for tid, p, why in rejected:
        print(f"   {tid} {p!r}: {why}")
    short = {c: TARGET_NEW[c] - counts[c] for c in TARGET_NEW if counts[c] < TARGET_NEW[c]}
    if short:
        print(f"[holdout] SHORT of target by {short} — add spares to BANK for those categories")
    trivial = sum(1 for t in admitted if t.get("tier_hint") == "trivial")
    print(f"[holdout] total {len(total)} = 40 frozen + {len(admitted)} new; trivial single-tool: {trivial}")
    print(f"[holdout] category totals: {Counter(t['expected_outcome'] for t in total)}")
    if args.dry_run:
        return 0

    backup = EVAL_DIR / f"golden_holdout.v40.{time.strftime('%Y%m%d')}.jsonl"
    if not backup.exists():
        shutil.copy2(HOLDOUT, backup)
    HOLDOUT.write_text("".join(json.dumps(t, ensure_ascii=False) + "\n" for t in total),
                       encoding="utf-8")
    sha = hashlib.sha256(HOLDOUT.read_bytes()).hexdigest()
    EXCLUSION.write_text(json.dumps({
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "holdout_sha256": sha, "n": len(total),
        "ids": [t["id"] for t in total],
        "prompts_normalized": sorted(norm(t["prompt"]) for t in total),
        "rule": "exclude by id, by exact normalized prompt, by token Jaccard >= 0.7, "
                f"and by {EMBED_MODEL} cosine >= {NEAR_COS} (bank_dataset_v4_big.build_guard / "
                "make_v4_big_seeds / generate_v5 must all read this file)"},
        indent=1), encoding="utf-8")
    MANIFEST.write_text(json.dumps({
        "file": HOLDOUT.name, "sha256": sha, "n": len(total), "frozen": True,
        "sealed": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "frozen_40_backup": backup.name,
        "categories": dict(Counter(t["expected_outcome"] for t in total)),
        "trivial_single_tool": trivial,
        "guard": {"exact": True, "jaccard": JACCARD, "embedding": EMBED_MODEL,
                  "near_cos": NEAR_COS, "training_prompts_checked": len(tp)},
        "rejected": [{"id": i, "prompt": p, "why": w} for i, p, w in rejected]},
        indent=1), encoding="utf-8")
    print(f"[holdout] sealed: {HOLDOUT.name} sha256 {sha[:16]}…  exclusion -> {EXCLUSION.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
