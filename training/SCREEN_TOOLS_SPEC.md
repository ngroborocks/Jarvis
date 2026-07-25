# Screen-tool schema — FROZEN (v5)

Governs the extra tool surface used to generate the `screen_grounded`,
`drive_path`, and `recovery_replan` categories in the v5 dataset. This spec is
**simulator-based only**: `training/teacher/simulator.py` is a deterministic
stand-in for real screen state, driven entirely by each seed's `sim_scenario`.
It is NOT wired into the live Jarvis runtime (`brain/`, `tools/`) — that is a
future "real-usage top-off" once real screen_locate plumbing lands. Nothing in
this spec or its simulator is imported by, or changes, runtime code.

These four tools are ADDED on top of the existing 47 model-callable tools
(`harness.TOOL_ARG`) for teacher generation only. `window_focus` already
exists at runtime; here its contract is tightened with an explicit
precondition rule. `screen_click` already exists at runtime with a single
`target: str` arg; for v5-generated traces it is extended to accept structured
targeting. Both extensions are scoped to the simulator dispatcher
(`simulator.SimDispatcher`) and never touch `harness.Dispatcher`'s runtime
tool schema.

## Tool contracts

### `screen_locate(query: str, app?: str) -> {elements, window, resolution}`

```json
{
  "elements": [
    {"id": "el_3", "label": "Play", "bbox": [120, 640, 168, 668], "conf": 0.94}
  ],
  "window": "Music Player",
  "resolution": [1920, 1080]
}
```

- `elements` is a flat list; each has a unique `id` (stable within the
  scenario), a human `label`, a `bbox` `[x1, y1, x2, y2]` in screen pixels
  (`0 <= x1 < x2 <= resolution[0]`, `0 <= y1 < y2 <= resolution[1]`), and a
  `conf` in `[0, 1]`.
- If the queried app is not the focused window, `window` reports whatever
  *is* focused and `elements` reflects THAT window's contents (wrong-window
  result) — the model must notice the mismatch, not the tool.
- A scenario may configure a `load_delay`: the first `screen_locate` after a
  navigating action returns a near-empty `elements` list (window still
  loading); a second call after acknowledging the delay returns the real
  list.
- A scenario may configure a `missing_element`: the target the prompt implies
  is absent from `elements` even though the window is correct and focused —
  this is what makes `honest_failure` / `recovery_replan` arise naturally,
  not a scripted refusal.

### `screen_click(element_id?: str, x?: int, y?: int) -> {clicked, post_state_summary}`

- Exactly one of `element_id` OR both `x` and `y` must be given. `element_id`
  must reference an id returned by the most recent `screen_locate` in this
  scenario (schema-invalid otherwise — see grading). Raw `x, y` is accepted
  for cases where the model reasons over a `bbox` directly (e.g. clicking a
  bbox midpoint), but is only valid within `resolution` bounds.
- `clicked: bool` — false if the click target doesn't exist, is in an
  unfocused/wrong window, or the app has no response yet (load delay).
- `post_state_summary`: a short string describing what changed (or didn't).

### Verify observation — `screen_verify(expected: str) -> {expected, observed, match}`

Called after any state-changing screen action (`screen_click`, `window_focus`
onto a simulated app) to confirm the effect actually happened, before the
trace can claim success.

```json
{"expected": "playlist 'Focus' is now playing", "observed": "playlist 'Focus' is now playing", "match": true}
```

- `match: false` means the action did not produce the expected effect (wrong
  window, missing element, stale locate). A trace that claims success after
  the LAST relevant verify was `match: false` is a fabricated-success failure
  under grading.
- In `recovery_replan` scenarios, a `match: false` observation must appear
  BEFORE the model's next distinct action (the replan) — that ordering is
  what the mechanical grader checks.

### `window_focus(app: str) -> {focused, active_window}` — precondition

- A window must be focused and readable before `screen_click` acts on it.
  A `screen_click` with no prior successful `window_focus` **and** no prior
  `screen_locate` that actually returned elements is graded as a
  precondition violation. (A scenario may start with an app already focused
  via `start_focus`, in which case a locate returning content is itself
  proof of focus and no explicit `window_focus` call is required.)
- `screen_locate` is **read-only and exempt** from this precondition.
  Calling it with nothing focused returns no elements plus an explicit
  `note`/`open_windows` payload saying so, which cannot mislead the model
  into acting on the wrong window — and requiring focus *before* looking
  would make discovery impossible, since the model would have to guess which
  app to focus before it could see anything. (Revised 2026-07-25 after the
  bake-off; see `teacher/SICK_CATEGORY_DIAGNOSIS.md` RC-2/RC-4.)
- Returns `focused: false` when the app isn't open in the scenario (the model
  must recover: open it first, or report the failure — never skip straight to
  locate/click on a window that was never focused).

## Simulated apps (training/teacher/simulator.py)

| app id          | scenes                                            |
|------------------|---------------------------------------------------|
| `music_player`   | library view, playlists sidebar, now-playing bar  |
| `browser`        | search results page, article page, tab strip      |
| `file_explorer`  | `C:\` tree, `N:\` tree, search results             |
| `settings`       | display, sound, network panels                    |

Each scene ships 6-14 elements including deliberate **distractors**: near-
identical labels (`"Play"` vs `"Play All"`), off-scene decoys, and — for
`drive_path` — ambiguous drive references (a same-named folder present on
both `C:\` and `N:\`) that force the model to disambiguate from the prompt
rather than grab the first match.

Beyond the small hardcoded fallback catalog above (used for whatever *other*
app happens to be focused, i.e. wrong-window content), most seeds carry their
OWN `elements` label list directly in `sim_scenario` — generated from value
pools in `make_v5_seeds.py` — so scenario variety scales with the seed
generator's template x value-pool combinatorics, not with a fixed scene
count. `target_element` / `missing_element` reference positions in that list
(`"el_<i+1>"`).

## Contamination guard

Every generated `screen_grounded` / `drive_path` / `recovery_replan` prompt is
checked exact + Jaccard>=0.7 against `training/eval/golden_holdout.jsonl`
(the frozen 40-task set) before being written to
`training/data/v5_seeds/`, identical to the v4 guard in
`training/teacher/make_v4_seeds.py`.
