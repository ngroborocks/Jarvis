"""Capture one bake-off case from the CURRENT foreground window.

    python -m training.vision_bakeoff.capture <case_name> [--delay 5]

Prints a countdown so you can Alt-Tab to the target app; then it screenshots
that window and dumps its UIA element truth to vision_bakeoff/cases/.

Suggested 8-case set (run once each, focusing the app first):
    apple_music     Apple Music / iTunes — now-playing + library controls
    chrome          Chrome on a results page (buttons, links, tabs)
    explorer_c      File Explorer on  C:\   (folder tree + items)
    explorer_n      File Explorer on  N:\   (drive-disambiguation case)
    settings        Windows Settings — a panel with toggles/links
    discord         Discord — channel list + message bar
    apple_music_np  Apple Music now-playing bar (Play/Pause/Next distractors)
    chrome_article  Chrome on an article page (in-page controls)

Read-only: it only screenshots + reads the UI tree. It never clicks.
"""
from __future__ import annotations

import sys
import time

from training.vision_bakeoff import ground_truth


def main(argv: list[str]) -> int:
    args = [a for a in argv if not a.startswith("--")]
    if not args:
        print(__doc__)
        print("error: a <case_name> is required")
        return 2
    case = args[0]
    delay = 5
    for a in argv:
        if a.startswith("--delay"):
            try:
                delay = int(a.split("=", 1)[1]) if "=" in a else int(argv[argv.index(a) + 1])
            except (ValueError, IndexError):
                delay = 5
    print(f"Capturing case '{case}'. Focus the target window now...")
    for s in range(delay, 0, -1):
        print(f"  {s}...", end="\r", flush=True)
        time.sleep(1)
    print(" " * 20, end="\r")
    truth = ground_truth.capture_current(case)
    print(f"captured '{case}': window={truth['window']!r} "
          f"resolution={truth['resolution']} elements={len(truth['elements'])}")
    print(f"  -> {ground_truth.CASES_DIR / (case + '.png')}")
    print(f"  -> {ground_truth.CASES_DIR / (case + '.json')}")
    if len(truth["elements"]) < 3:
        print("  WARNING: very few elements — is the right window focused, and "
              "does it expose a UIA tree? (some apps are canvas-only)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
