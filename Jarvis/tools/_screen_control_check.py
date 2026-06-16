"""
Check for vision-guided screen control. Run: python -m tools._screen_control_check

Pure logic first (no mouse moves), then a LIVE end-to-end: opens Notepad,
locates it with the vision model, clicks it with the real cursor, and types a
line. The Notepad window is LEFT OPEN with the test text as visible proof —
close it by hand. Skip the live part with JARVIS_SCREEN_CHECK_LIVE=0.
"""

import os
import sys
import time

from tools import confirm, registry
from tools import screen_control as sc

_results = []


def check(name, ok, detail=""):
    _results.append(ok)
    print(f"[{'  ok ' if ok else 'FAIL!'}] {name}"
          + (f"  ->  {detail}" if detail else ""))


def main():
    # --- 1. point parsing (every reply shape the VLM produces) -------------
    cases = (
        ('{"x": 123, "y": 456}', (123, 456)),
        ('Here you go: {"x": 10, "y": 20} as requested.', (10, 20)),
        ('{"bbox_2d": [100, 200, 300, 400]}', (200, 300)),
        ('{"bbox": [0, 0, 10, 10]}', (5, 5)),
        ("[50, 60]", (50, 60)),
        ("[10, 20, 30, 40]", (20, 30)),
        ('{"error": "not found"}', None),
        ("I cannot see that element.", None),
    )
    for raw, want in cases:
        got = sc._parse_point(raw)
        check(f"parse {raw[:36]!r}", got == want, f"got {got}")

    # --- 1b. grounding parse: native qwen2.5vl bbox answers ----------------
    probe = ('```json\n[\n  {"bbox_2d": [0, 0, 1344, 756], "label": "ENTIRE '
             'image"},\n  {"bbox_2d": [489, 737, 517, 756], "label": '
             '"Windows Start button"}\n]\n```')
    boxes = sc._parse_boxes(probe)
    check("grounding: anchor + target parsed",
          len(boxes) == 2 and boxes[0][1] == [0, 0, 1344, 756]
          and boxes[1][1] == [489, 737, 517, 756], str(boxes))
    nulls = sc._parse_boxes('[{"bbox_2d": null, "label": "x"}]')
    check("grounding: null bbox -> None", nulls == [("x", None)], str(nulls))

    # --- 2. key whitelist (F-keys are kill switches — must refuse) ---------
    try:
        sc._screen_press("f5")
        check("press f5 refused", False)
    except registry.ToolError as e:
        check("press f5 refused", "kill" in str(e).lower(), str(e)[:60])
    try:
        sc._screen_press("ctrl alt del")
        check("unknown key refused", False)
    except registry.ToolError:
        check("unknown key refused", True)

    # --- 3. foreground guards (rule #2 / rule #8) ---------------------------
    real_fg = sc._foreground_title
    try:
        sc._foreground_title = lambda: "VALORANT"
        check("valorant foreground refused",
              "never send input" in (sc._guard() or ""), sc._guard())
        sc._foreground_title = lambda: "JARVIS HUD"
        check("jarvis window refused",
              "own" in (sc._guard() or ""), sc._guard())
        sc._foreground_title = lambda: "Untitled - Notepad"
        check("normal window allowed", sc._guard() is None)
    finally:
        sc._foreground_title = real_fg

    # --- 4. danger targets stage a confirm, never click directly -----------
    real_locate = sc._locate
    try:
        sc._locate = lambda t: (100, 100)
        q = sc._screen_click("the submit button")
        staged = confirm.pending()
        check("danger target staged (not clicked)",
              staged and "proceed" in q.lower(), q)
        if staged:
            out = confirm.resolve("no")
            check("staged click cancellable", bool(out), out)
    finally:
        sc._locate = real_locate

    # --- 5. scroll arg validation ------------------------------------------
    try:
        sc._screen_scroll("sideways")
        check("bad scroll direction refused", False)
    except registry.ToolError:
        check("bad scroll direction refused", True)

    # --- 6. voice intent extractor (skipped if the audio stack won't import)
    try:
        from voice.loop import _screen_control_intent as intent
        for text, want in (
                ("Hey Jarvis, click the submit button",
                 ("screen_click", "submit button")),
                ("click on the start menu", ("screen_click", "start menu")),
                ("press enter", ("screen_press", "enter")),
                ("hit tab", ("screen_press", "tab")),
                ("press the login button", ("screen_click", "login button")),
                ("scroll down", ("screen_scroll", "down")),
                ("scroll up a bit", ("screen_scroll", "up")),
                ("open notepad", None),
                ("what time is it", None)):
            got = intent(text)
            check(f"intent: {text[:38]!r}", got == want, f"got {got}")
    except Exception as e:
        print(f"[ -- ] intent extractor SKIPPED (voice.loop import: {e})")

    # --- 7. LIVE: vision grounding on whatever is really on screen ---------
    # Locate-only (no click): proves screenshot -> VLM -> real coordinates
    # without stealing the cursor from an active user.
    if os.getenv("JARVIS_SCREEN_CHECK_LIVE", "1") != "0":
        # Informational only — which monitor is foreground (and whether it
        # shows a taskbar) varies, so this can't be a hard pass/fail. The
        # Notepad click+type below is the real grounding E2E.
        try:
            x, y = sc._locate("the Windows Start button in the taskbar")
            print(f"[ -- ] info: locate('Start button') -> ({x},{y}) "
                  "(monitor-dependent, not asserted)")
        except (registry.ToolError, Exception) as e:
            print(f"[ -- ] info: locate('Start button') failed non-fatally: {e}")

        # Full click+type E2E needs Notepad VISIBLE and the user idle —
        # Windows denies foreground switches while the user is working,
        # so SKIP (not FAIL) when we can't get Notepad in front.
        from tools import desktop  # registers app_open/window_*
        try:
            registry.run("app_open", "notepad")
            time.sleep(2.0)
            registry.run("window_focus", "notepad")
            time.sleep(0.8)
            if "notepad" not in sc._foreground_title().lower():
                print("[ -- ] LIVE click+type SKIPPED — couldn't bring "
                      "Notepad to the foreground (user is using the "
                      "machine, or it's on another monitor)")
            else:
                out = sc._screen_click("the Notepad window")
                check("LIVE vision click on Notepad", "Clicked" in out, out)
                out = sc._screen_type("jarvis click test ok")
                check("LIVE typed into Notepad", "Typed" in out, out)
                print("        (Notepad left open with the test text as "
                      "proof — close it by hand, don't save)")
        except (registry.ToolError, Exception) as e:
            check("LIVE notepad click+type", False, f"{type(e).__name__}: {e}")
    else:
        print("[ -- ] LIVE section skipped (JARVIS_SCREEN_CHECK_LIVE=0)")

    fails = _results.count(False)
    print(f"\n{len(_results) - fails}/{len(_results)} passed")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
