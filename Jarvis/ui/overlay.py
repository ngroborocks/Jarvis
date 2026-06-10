"""
The JARVIS HUD overlay (Phase 5 v2).

Full-screen, borderless, always-on-top instrument dashboard. Reads the shared
state file (ui/state_bus.py) every frame and draws all panels. Runs as its OWN
process so a crash here can never touch the voice stack:
    python -m ui.overlay
or the Supervisor spawns it when JARVIS_UI=on.

Graceful failure: if pygame isn't installed we print a pip hint and exit 0 —
the voice stack, which never imports this module, is unaffected. ESC/Q closes
the overlay only.

Tunables (env): JARVIS_UI_FPS, JARVIS_UI_PARTICLES, JARVIS_UI_MONITOR.
"""

import math
import os
import random
import sys
import time

from ui import state_bus


def _missing_pygame() -> None:
    print("[ui] pygame is not installed — the overlay needs it.\n"
          "     Install it with:  pip install pygame\n"
          "     (The voice stack runs fine without the overlay.)")


def run() -> int:
    try:
        import pygame
    except ImportError:
        _missing_pygame()
        return 0

    # Import the rest only after the pygame check so a missing pygame surfaces
    # the friendly message above rather than an ImportError from these modules.
    from ui import theme, panels
    from ui.particles import ParticleSphere

    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    pygame.init()

    fps = int(os.getenv("JARVIS_UI_FPS", "45"))
    n_particles = int(os.getenv("JARVIS_UI_PARTICLES", "2000"))
    monitor = int(os.getenv("JARVIS_UI_MONITOR", "0"))

    try:
        screen = pygame.display.set_mode((0, 0), pygame.NOFRAME | pygame.FULLSCREEN,
                                         display=monitor)
    except Exception:
        screen = pygame.display.set_mode((0, 0), pygame.NOFRAME | pygame.FULLSCREEN)
    pygame.display.set_caption("JARVIS")
    pygame.mouse.set_visible(False)
    W, H = screen.get_size()
    clock = pygame.time.Clock()

    sphere = ParticleSphere(count=n_particles, radius=int(min(W, H) * 0.16))

    # layout rects (scale to resolution)
    topbar = (0, 0, W, 76)
    col_w = int(W * 0.26)
    vitals_rect = (24, 100, col_w, int(H * 0.40))
    telem_rect = (24, 100 + int(H * 0.42), col_w, int(H * 0.34))
    radar_sz = int(min(W, H) * 0.22)
    radar_rect = (W - radar_sz - 30, int(H * 0.50), radar_sz, radar_sz)
    wave_rect = (W - radar_sz - 30, int(H * 0.50) + radar_sz + 26, radar_sz, 70)
    obj_rect = (W // 2 - int(W * 0.18), int(H * 0.88), int(W * 0.36), 48)
    convo_rect = (W // 2 - int(W * 0.30), int(H * 0.78), int(W * 0.60), 70)

    # runtime state
    start = time.time()
    sweep = 0.0
    blips = []                      # (angle, dist, life)
    wave = [0.0] * 90
    last_user = last_jarvis = ""
    fade_start = 0.0
    prev_state = state_bus.IDLE
    prev_events_len = 0

    running = True
    while running:
        dt = clock.tick(fps) / 1000.0
        now = time.time()

        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                running = False
            elif ev.type == pygame.KEYDOWN and ev.key in (pygame.K_ESCAPE, pygame.K_q):
                running = False

        st = state_bus.read()
        state = st["state"]
        # poll real CPU/RAM/GPU here (overlay side) and fold into the dict
        from ui import sysstats
        st.update(sysstats.cpu_ram())
        st.update(sysstats.gpu_stats(now))
        if not st["model"]:
            st["model"] = sysstats.active_model()

        online = (now - st["ts"]) < 3.0 and st["ts"] > 0

        # conversation fade
        if st["user_text"] != last_user or st["jarvis_text"] != last_jarvis:
            last_user, last_jarvis = st["user_text"], st["jarvis_text"]
            fade_start = now
        fade = max(0.0, min(1.0, (now - fade_start) / 0.6))

        # radar: spawn a blip on real voice activity — a new telemetry event,
        # a state change into listening, or a mic-level threshold crossing.
        ev_len = len(st["events"])
        if ev_len != prev_events_len or (state != prev_state and state == state_bus.LISTENING):
            blips.append((random.uniform(0, math.tau), random.uniform(0.3, 0.95), 1.0))
        if st["mic_level"] > 0.6 and random.random() < 0.3:
            blips.append((random.uniform(0, math.tau), st["mic_level"], 1.0))
        prev_events_len = ev_len
        prev_state = state
        sweep += 1.8 * dt
        # decrement life, then drop fully-faded blips (keeps life >= 0 for drawing)
        blips = [(a, d, life - dt * 0.4) for (a, d, life) in blips]
        blips = [b for b in blips if b[2] > 0]

        # waveform: push the real live audio envelope
        wave.append(st["mic_level"] * (1 if random.random() > 0.5 else -1))
        wave = wave[-90:]

        # sphere
        sphere.update(dt, state, mic_level=st["mic_level"],
                      tokens_per_sec=st["tokens_per_sec"])

        # ---- draw ----
        screen.fill(theme.BLACK)
        panels.frame(screen, W, H)
        sphere.draw(screen, (W // 2, int(H * 0.46)), state)

        panels.top_bar(screen, topbar, st, online, now - start)
        panels.vitals(screen, vitals_rect, st)
        panels.telemetry(screen, telem_rect, st)
        panels.radar(screen, radar_rect, st, sweep, blips)
        panels.waveform(screen, wave_rect, wave)
        panels.objective(screen, obj_rect, st)
        panels.conversation(screen, convo_rect, st, fade)

        # status badge top-right under the clock
        badge = state_bus.badge_text(state)
        theme.text(screen, badge, (W - 30, 70), size=18, color=theme.CYAN,
                   right=True, bold=True)

        if not online:
            panels.link_lost(screen, W, H)

        pygame.display.flip()

    pygame.quit()
    return 0


if __name__ == "__main__":
    sys.exit(run())
