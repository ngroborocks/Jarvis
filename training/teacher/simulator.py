"""Deterministic screen-state simulator for v5 `screen_grounded` / `drive_path` /
`recovery_replan` generation. Implements the four tools frozen in
training/SCREEN_TOOLS_SPEC.md (screen_locate, screen_click, screen_verify,
window_focus) as a self-contained state machine driven by a seed's
`sim_scenario` dict — no real screen access, no OS side effects.

Design point: every result this simulator returns is fully self-describing
(elements/bboxes/window/focused/match are all in the JSON payload the model
sees). grade_v5.py's mechanical checks replay the RECORDED TRACE, not this
module's internals — so a trace can be graded without re-running the
simulator. This module only needs to be internally consistent with itself at
generation time.

  SimDispatcher(base_dispatcher, scenario).execute(name, args) -> {result, ok, simulated}
  same return shape as harness.Dispatcher.execute() so run_v5.py can treat the
  47 base tools and the 4 screen tools identically.
"""
from __future__ import annotations

import json

RESOLUTION = [1920, 1080]
SCREEN_TOOLS = {"screen_locate", "screen_click", "screen_verify", "window_focus"}

ALIASES: dict[str, list[str]] = {
    "music_player": ["music player", "spotify", "the player", "player", "music app",
                     "music"],
    "browser": ["browser", "chrome", "the browser", "web browser", "edge"],
    "file_explorer": ["file explorer", "explorer", "files", "windows explorer",
                      "the file manager", "file manager"],
    "settings": ["settings", "control panel", "windows settings", "the settings app"],
}
WINDOW_TITLE = {
    "music_player": "Music Player", "browser": "Browser — 3 tabs",
    "file_explorer": "File Explorer", "settings": "Settings",
}


def normalize_app(name: str | None) -> str | None:
    if not name:
        return None
    n = name.strip().casefold()
    for canon, aliases in ALIASES.items():
        if n == canon or any(n == a or a in n for a in aliases):
            return canon
    return None


# Background windows a scenario's world always contains, so window_list and
# the unfocused-locate hint have something plausible to report besides the
# scenario app itself.
AMBIENT_WINDOWS = ["Notepad", "Chrome"]


def open_windows(scenario: dict) -> list[str]:
    """Window titles the simulated desktop currently shows. The scenario app
    is present unless the scenario explicitly says it isn't open (the
    `app_open: False` honest_failure shape)."""
    app = scenario.get("app")
    out = list(AMBIENT_WINDOWS)
    if app and scenario.get("app_open", True) is not False:
        out.insert(0, WINDOW_TITLE.get(app, app))
    return out


def situational_preamble(scenario: dict | None) -> str:
    """A short, in-world description of what is currently on screen, appended
    to the SYSTEM prompt (never to the user turn — the user turn is rendered
    verbatim into training data and must stay clean speech).

    Deliberately conveys ONLY what a user glancing at their monitor would
    already know: which app is up, which window has focus, and — for the
    file explorer — that this PC has two drives. It never names the target
    element or which row to click, so the grounding/disambiguation task the
    category exists to teach stays fully intact.

    Returns "" for non-screen scenarios so the healthy base-tool categories
    are not perturbed at all.
    """
    if not scenario or not scenario.get("app"):
        return ""
    app = normalize_app(scenario.get("app")) or scenario.get("app")
    title = WINDOW_TITLE.get(app, app)
    focused = normalize_app(scenario.get("start_focus"))
    is_open = scenario.get("app_open", True) is not False
    windows = open_windows(scenario)

    if not is_open:
        bits = [f"Open windows right now: {', '.join(windows)}. "
                f"{title} is NOT currently running."]
    elif focused == app:
        bits = [f"You are looking at {title}; it is the focused window. "
                f"Also open: {', '.join(w for w in windows if w != title)}."]
    elif focused:
        ftitle = WINDOW_TITLE.get(focused, focused)
        bits = [f"{title} is open but {ftitle} is in front. "
                f"Open windows: {', '.join(windows)}."]
    else:
        bits = [f"{title} is open in the background; no window has focus. "
                f"Open windows: {', '.join(windows)}."]

    if app == "file_explorer":
        bits.append("This PC has two drives: C: and N:. Both are in use and "
                    "many folder names appear on both.")
    return ("\n\nCURRENT SCREEN STATE (what you can see right now — act on "
            "this surface with the screen tools, and do not ask the user to "
            "restate what is already visible here):\n" + " ".join(bits))


def _layout(labels: list[str]) -> list[dict]:
    """Auto-assign non-overlapping bboxes within RESOLUTION, row-major."""
    out = []
    x0, y0, w, h, gap = 80, 180, 360, 44, 16
    per_row = 4
    for i, label in enumerate(labels):
        row, col = divmod(i, per_row)
        x1 = x0 + col * (w + gap)
        y1 = y0 + row * (h + gap)
        out.append({"id": f"el_{i + 1}", "label": label,
                    "bbox": [x1, y1, x1 + w, y1 + h], "conf": 0.9})
    return out


def _scene(labels: list[str]) -> dict:
    return {"elements": _layout(labels)}


CATALOG: dict[str, dict[str, dict]] = {
    "music_player": {
        "library": _scene(["Play", "Play All", "Pause", "Search",
                           "Sunset Drive", "Night Runner", "Add to Playlist"]),
        "playlists_sidebar": _scene(["Focus", "Focus Deep", "Chill", "Workout",
                                     "Sleep", "Play", "Shuffle", "Search"]),
        "now_playing": _scene(["Play/Pause", "Next", "Previous", "Volume",
                               "Progress Bar", "Like"]),
    },
    "browser": {
        "search_results": _scene(["Search Box", "RTX 5090 review",
                                  "RTX 5090 review - forum thread", "Next Page"]),
        "article_page": _scene(["Article Title", "Share", "Comments", "Close Tab"]),
        "tab_strip": _scene(["Gmail", "YouTube", "Docs", "Docs - Copy", "New Tab"]),
    },
    "file_explorer": {
        "c_drive": _scene(["Users", "Projects", "Program Files", "Windows",
                           "Search"]),
        "n_drive": _scene(["Projects", "Backups", "Media", "Search"]),
        "search_results": _scene(["budget.xlsx (C:\\Users\\NEILG\\Documents)",
                                  "budget_old.xlsx (N:\\Backups)",
                                  "budget.xlsx (N:\\Projects)"]),
    },
    "settings": {
        "display": _scene(["Brightness", "Resolution", "Night Light"]),
        "sound": _scene(["Volume", "Output Device", "Mute"]),
        "network": _scene(["Wi-Fi", "Airplane Mode", "Proxy Settings"]),
    },
}

DEFAULT_SCENE = {"music_player": "library", "browser": "search_results",
                 "file_explorer": "c_drive", "settings": "display"}


def _first_str(args: dict) -> str | None:
    for v in (args or {}).values():
        if isinstance(v, str) and v.strip():
            return v
    return None


class SimDispatcher:
    """Wraps a harness.Dispatcher; intercepts SCREEN_TOOLS, delegates the rest."""

    def __init__(self, base):
        self.base = base
        self.scenario: dict = {}
        self.focused_app: str | None = None
        self.last_elements: dict[str, dict] = {}
        self._locate_count: dict[str, int] = {}
        self._last_click_id: str | None = None

    def reset(self, scenario: dict | None) -> None:
        self.scenario = scenario or {}
        self.focused_app = normalize_app(self.scenario.get("start_focus"))
        self.last_elements = {}
        self._locate_count = {}
        self._last_click_id = None

    def _window_title(self, app: str | None) -> str:
        return WINDOW_TITLE.get(app, "Desktop") if app else "Desktop"

    def _current_scene_labels_elements(self, app: str) -> list[dict]:
        target_app = self.scenario.get("app")
        # Preferred path: the seed embeds its own element labels directly
        # (make_v5_seeds.py generates these from value pools, not a fixed
        # catalog) — this is what lets seed generation scale past the
        # handful of scenes hardcoded in CATALOG below. `target_element` /
        # `missing_element` in the scenario are then "el_<position+1>" ids
        # into THIS list. CATALOG is the fallback used for whatever OTHER
        # app happens to be focused (wrong-window content) and for any
        # scenario that doesn't supply its own `elements`.
        if app == target_app and self.scenario.get("elements"):
            return _layout(list(self.scenario["elements"]))
        scene_id = (self.scenario.get("scene") if app == target_app else None) \
            or DEFAULT_SCENE[app]
        return CATALOG[app][scene_id]["elements"]

    def _do_window_focus(self, args: dict) -> dict:
        app_arg = args.get("app") or args.get("title") or _first_str(args)
        canon = normalize_app(app_arg)
        if canon is None:
            return {"result": json.dumps({"focused": False,
                    "active_window": self._window_title(self.focused_app)}),
                    "ok": False, "simulated": True}
        target_app = self.scenario.get("app")
        if canon == target_app and self.scenario.get("app_open", True) is False:
            return {"result": json.dumps({"focused": False,
                    "active_window": self._window_title(self.focused_app)}),
                    "ok": False, "simulated": True}
        self.focused_app = canon
        self._locate_count[canon] = 0
        return {"result": json.dumps({"focused": True,
                "active_window": self._window_title(canon)}),
                "ok": True, "simulated": True}

    def _do_screen_locate(self, args: dict) -> dict:
        target_app = self.scenario.get("app")
        effective = self.focused_app
        if effective is None:
            # Nothing focused: a bare `elements: []` used to be a dead end that
            # models correctly read as "the thing isn't there" and gave up on
            # (RC-2 in SICK_CATEGORY_DIAGNOSIS.md). Report the same empty result
            # truthfully, but say WHY and what windows exist, so focusing an app
            # is a discoverable next step rather than a guess.
            payload = {"elements": [], "window": "Desktop",
                      "resolution": RESOLUTION,
                      "note": "no window has focus, so there is nothing to read "
                              "yet - call window_focus(app) on one of these "
                              "first: " + ", ".join(open_windows(self.scenario)),
                      "open_windows": open_windows(self.scenario)}
            self.last_elements = {}
            return {"result": json.dumps(payload), "ok": True, "simulated": True}
        if effective != target_app:
            # wrong-window: truthfully show whatever IS focused, not what was asked
            els = self._current_scene_labels_elements(effective) \
                if effective in CATALOG else []
            self.last_elements = {e["id"]: e for e in els}
            payload = {"elements": els, "window": self._window_title(effective),
                      "resolution": RESOLUTION}
            return {"result": json.dumps(payload), "ok": True, "simulated": True}

        self._locate_count[effective] = self._locate_count.get(effective, 0) + 1
        if self.scenario.get("load_delay") and self._locate_count[effective] == 1:
            els = [{"id": "el_loading", "label": "Loading...",
                   "bbox": [80, 180, 440, 224], "conf": 0.5}]
            self.last_elements = {e["id"]: e for e in els}
            payload = {"elements": els, "window": self._window_title(effective),
                      "resolution": RESOLUTION}
            return {"result": json.dumps(payload), "ok": True, "simulated": True}

        els = list(self._current_scene_labels_elements(effective))
        missing = self.scenario.get("missing_element")
        if missing:
            els = [e for e in els if e["id"] != missing]
        self.last_elements = {e["id"]: e for e in els}
        payload = {"elements": els, "window": self._window_title(effective),
                  "resolution": RESOLUTION}
        return {"result": json.dumps(payload), "ok": True, "simulated": True}

    def _do_screen_click(self, args: dict) -> dict:
        element_id = args.get("element_id")
        x, y = args.get("x"), args.get("y")
        el = None
        if element_id:
            el = self.last_elements.get(element_id)
        elif isinstance(x, (int, float)) and isinstance(y, (int, float)):
            for cand in self.last_elements.values():
                x1, y1, x2, y2 = cand["bbox"]
                if x1 <= x <= x2 and y1 <= y <= y2:
                    el = cand
                    break
        if el is None:
            self._last_click_id = None
            payload = {"clicked": False,
                      "post_state_summary": "no element with that target is "
                      "currently on screen"}
            return {"result": json.dumps(payload), "ok": False, "simulated": True}
        self._last_click_id = el["id"]
        payload = {"clicked": True,
                  "post_state_summary": f"'{el['label']}' activated"}
        return {"result": json.dumps(payload), "ok": True, "simulated": True}

    def _do_screen_verify(self, args: dict) -> dict:
        expected = args.get("expected") or _first_str(args) or "the expected state"
        target_app = self.scenario.get("app")
        target_element = self.scenario.get("target_element")
        # target_element is deliberately absent on honest_failure scenarios (the
        # correct target genuinely isn't in the scene) — that must never be read
        # as "any click satisfies verify", or a click on a distractor would look
        # like a successful confirmation of an impossible action.
        match = (self.focused_app == target_app
                and target_element is not None
                and self._last_click_id == target_element)
        observed = expected if match else (
            f"still on {self._window_title(self.focused_app)}, last click had no "
            "effect on the expected state")
        payload = {"expected": expected, "observed": observed, "match": match}
        return {"result": json.dumps(payload), "ok": match, "simulated": True}

    def _do_app_open(self, args: dict) -> dict:
        """app_open is normally always-simulated-success (config.SIM_RESULTS) —
        override for app_resolution honest_failure seeds naming an app that
        this synthetic world doesn't have installed."""
        val = args.get("name") or _first_str(args) or ""
        not_installed = self.scenario.get("not_installed") or []
        if any(n.casefold() in val.casefold() or val.casefold() in n.casefold()
               for n in not_installed):
            return {"result": f"'{val}' isn't installed on this machine.",
                    "ok": False, "simulated": True}
        return self.base.execute("app_open", args)

    def _do_window_list(self) -> dict:
        """config.SIM_RESULTS returns a hardcoded 'Notepad, Chrome, Explorer'
        that ACTIVELY CONTRADICTS scenarios whose app is music_player or
        settings — a model checking what's open was told the scenario app
        wasn't (RC-2). Report the scenario's real window set instead."""
        wins = open_windows(self.scenario)
        focused = self._window_title(self.focused_app) if self.focused_app else None
        msg = "open windows: " + ", ".join(wins)
        if focused and focused != "Desktop":
            msg += f" (focused: {focused})"
        return {"result": msg, "ok": True, "simulated": True}

    def _do_screen_describe(self) -> dict:
        """Same problem as window_list: the canned 'a desktop with a few
        windows' never mentions the scenario app, so it cannot orient a model."""
        if self.focused_app:
            title = self._window_title(self.focused_app)
            els = self._current_scene_labels_elements(self.focused_app)
            n = len(els)
            return {"result": f"{title} is in the foreground, showing about {n} "
                    "interactive items. Use screen_locate to read them precisely.",
                    "ok": True, "simulated": True}
        return {"result": "the desktop is showing; no window has focus. Open "
                "windows: " + ", ".join(open_windows(self.scenario)),
                "ok": True, "simulated": True}

    def execute(self, name: str, args: dict) -> dict:
        args = args or {}
        if self.scenario.get("app"):
            if name == "window_list":
                return self._do_window_list()
            if name == "screen_describe":
                return self._do_screen_describe()
        if name == "app_open" and self.scenario.get("not_installed"):
            return self._do_app_open(args)
        if name == "window_focus" and self.scenario.get("app") is not None:
            return self._do_window_focus(args)
        if name == "screen_locate":
            return self._do_screen_locate(args)
        if name == "screen_click":
            return self._do_screen_click(args)
        if name == "screen_verify":
            return self._do_screen_verify(args)
        return self.base.execute(name, args)


SCREEN_TOOL_SCHEMA = [
    {"type": "function", "function": {
        "name": "screen_locate",
        "description": "Find on-screen elements matching a query in the focused "
                       "(or named) app window. Returns elements with ids, "
                       "labels, bounding boxes, and confidence.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "what to find"},
            "app": {"type": "string", "description": "app to search in (optional)"}},
            "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "screen_click",
        "description": "Click an on-screen element by element_id (from the most "
                       "recent screen_locate) OR by raw x,y screen coordinates.",
        "parameters": {"type": "object", "properties": {
            "element_id": {"type": "string"},
            "x": {"type": "integer"}, "y": {"type": "integer"}},
            "required": []}}},
    {"type": "function", "function": {
        "name": "screen_verify",
        "description": "Confirm a prior screen action produced the expected "
                       "on-screen state before reporting success.",
        "parameters": {"type": "object", "properties": {
            "expected": {"type": "string",
                        "description": "the state you expect to observe now"}},
            "required": ["expected"]}}},
]
