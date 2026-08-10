"""
Offscreen smoke test for the HUD (dev-only; not part of the runtime).

Renders several frames of every panel to a plain 1920x1080 surface — no window,
no display — so layout/typo/crash bugs surface as a stack trace here instead of
a dead overlay process mid-session. Exercises all four pipeline states and both
empty and populated conversation/event histories.

Run from the code dir:  python -m ui._overlay_smoke
"""

import math
import os
import random
import sys
import time

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

import pygame


def main() -> int:
    pygame.init()
    pygame.display.set_mode((64, 64))      # dummy driver: fonts/convert need it

    from ui import panels, state_bus, theme
    from ui.particles import ParticleSphere

    W, H = 1920, 1080
    screen = pygame.Surface((W, H))

    sphere = ParticleSphere(count=400, radius=int(min(W, H) * 0.16))
    bg = panels.NeuralBG(W, H)
    scan = panels.make_scanlines(W, H)

    st = state_bus._default()
    st.update({"cpu_pct": 37, "ram_pct": 62, "gpu_temp": 71,
               "vram_used_mb": 8100, "vram_total_mb": 12282,
               "tokens_per_sec": 42.5, "latency_ms": 850, "mic_level": 0.55,
               "model": "llama3.1:8b", "ts": time.time(),
               "events": [f"12:00:0{i} event {i}" for i in range(8)],
               "user_text": "what time is it",
               "jarvis_text": "It's 6:58 PM, sir."})

    histories = [
        [],
        [("user", "hey jarvis what's the weather like today in a very long "
                   "sentence that needs wrapping"),
         ("jarvis", "Partly cloudy, sir. Eighteen degrees with light wind."),
         ("user", "thanks"),
         ("jarvis", "Of course, sir.")],
    ]
    blips = [(random.uniform(0, math.tau), random.uniform(0.2, 0.9), 0.8)
             for _ in range(5)]
    wave = [math.sin(i / 5) * 0.4 for i in range(90)]

    col_w = int(W * 0.225)
    vit_h = int(H * 0.40)
    radar_h = int(H * 0.20)
    rx = W - col_w - 24
    rects = {
        "topbar": (0, 0, W, 72),
        "comm": (24, 96, col_w, int(H * 0.52)),
        "telem": (24, 96 + int(H * 0.54), col_w, int(H * 0.22)),
        "vitals": (rx, 96, col_w, vit_h),
        "radar": (rx, 96 + vit_h + 12, col_w, radar_h),
        "procs": (rx, 96 + vit_h + 12 + radar_h + 12, col_w, int(H * 0.165)),
        "dock": (W // 2 - int(W * 0.23), H - 96, int(W * 0.46), 72),
        "convo": (W // 2 - int(W * 0.30), int(H * 0.74), int(W * 0.60), 64),
    }
    procs = [("ollama", 41.2), ("python", 18.6), ("chrome", 9.3),
             ("obs64", 4.4), ("explorer", 1.0)]

    frames = 0
    for state in (state_bus.IDLE, state_bus.LISTENING, state_bus.THINKING,
                  state_bus.SPEAKING):
        st["state"] = state
        for hist in histories:
            for alpha in (60, 255):                 # boot fade + steady state
                now = time.time()
                screen.fill(theme.BLACK)
                bg.draw(screen, now, 1 / 45)
                panels.frame(screen, W, H, alpha=alpha)
                sphere.update(1 / 45, state, mic_level=st["mic_level"],
                              tokens_per_sec=st["tokens_per_sec"])
                sphere.draw(screen, (W // 2, int(H * 0.44)), state)
                panels.top_bar(screen, rects["topbar"], st, True, 123.0, alpha=alpha)
                panels.comm_log(screen, rects["comm"], hist, alpha=alpha)
                panels.telemetry(screen, rects["telem"], st, alpha=alpha)
                panels.vitals(screen, rects["vitals"], st, alpha=alpha)
                panels.tasks(screen, rects["radar"],
                             [{"label": "plan the launch event", "pct": 40,
                               "status": "running"},
                              {"label": "research spacex ipo", "pct": 100,
                               "status": "done"},
                              {"label": "sort downloads", "pct": 70,
                               "status": "wrapping"}], alpha=alpha)
                panels.processes(screen, rects["procs"], procs, alpha=alpha)
                panels.dock(screen, rects["dock"], st, wave, now, alpha=alpha)
                panels.conversation(screen, rects["convo"], st, 0.8, alpha=alpha)
                screen.blit(scan, (0, 0))
                panels.link_lost(screen, W, H)
                frames += 1

    # edge cases: missing stats (None), empty wave, empty events
    st.update({"cpu_pct": None, "ram_pct": None, "gpu_temp": None,
               "vram_total_mb": None, "vram_used_mb": None, "events": [],
               "tokens_per_sec": 0.0, "latency_ms": 0, "mic_level": 0.0,
               "model": ""})
    screen.fill(theme.BLACK)
    panels.top_bar(screen, rects["topbar"], st, False, 0.0)
    panels.vitals(screen, rects["vitals"], st)
    panels.telemetry(screen, rects["telem"], st)
    panels.dock(screen, rects["dock"], st, [], time.time())
    panels.comm_log(screen, rects["comm"], [("user", ""), ("jarvis", "ok")])
    panels.processes(screen, rects["procs"], [])      # empty -> "scanning..."
    panels.tasks(screen, rects["radar"], [])          # empty -> "just ask"
    frames += 1

    print(f"[smoke] rendered {frames} frames OK "
          f"({len(histories)} histories x 4 states x 2 alphas + edge cases)")
    pygame.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
