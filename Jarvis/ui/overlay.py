"""
The JARVIS HUD overlay (Phase 5 v3 — cinematic pass).

Full-screen, borderless, always-on-top instrument dashboard. Reads the shared
state file (ui/state_bus.py) every frame and draws all panels. Runs as its OWN
process so a crash here can never touch the voice stack:
    python -m ui.overlay
or the Supervisor spawns it when JARVIS_UI=on.

Keys (overlay window only): ESC/Q close · F11 toggles fullscreen/windowed.

Performance: on displays wider than ~2200px everything renders to an internal
1920-wide surface and is scaled up once per frame — per-pixel work stays at
1080p cost no matter the monitor. Panel chrome and glow text are cached in
theme.py; system polling runs on sysstats' own thread.

Tunables (env): JARVIS_UI_FPS, JARVIS_UI_PARTICLES, JARVIS_UI_MONITOR,
JARVIS_UI_RENDER_W (internal render width cap, default 1920).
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

    from ui import panels, sysstats, theme
    from ui.particles import ParticleSphere

    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    pygame.init()

    fps = int(os.getenv("JARVIS_UI_FPS", "60"))
    n_particles = int(os.getenv("JARVIS_UI_PARTICLES", "1400"))
    monitor = int(os.getenv("JARVIS_UI_MONITOR", "0"))
    render_w_cap = int(os.getenv("JARVIS_UI_RENDER_W", "1920"))

    fullscreen = True

    # Never use EXCLUSIVE fullscreen: SDL minimizes it the moment focus moves
    # to another window ("clicking off Jarvis closes it"). Borderless windowed
    # at desktop size looks identical and stays visible when unfocused.
    os.environ.setdefault("SDL_VIDEO_MINIMIZE_ON_FOCUS_LOSS", "0")

    def make_display():
        if fullscreen:
            os.environ["SDL_VIDEO_WINDOW_POS"] = "0,0"
            info = pygame.display.Info()
            return pygame.display.set_mode(
                (info.current_w, info.current_h), pygame.NOFRAME,
                display=monitor)
        os.environ.pop("SDL_VIDEO_WINDOW_POS", None)
        info = pygame.display.Info()
        ww, wh = int(info.current_w * 0.72), int(info.current_h * 0.72)
        return pygame.display.set_mode((ww, wh), pygame.RESIZABLE)

    display = make_display()
    pygame.display.set_caption("JARVIS")
    pygame.mouse.set_visible(not fullscreen)
    clock = pygame.time.Clock()

    # --- size-dependent objects, rebuilt on any display/size change ----------
    screen = sphere = bg = scanlines = None
    W = H = 0
    scaled = False
    L = {}                                   # layout rects

    def rebuild():
        nonlocal screen, sphere, bg, scanlines, W, H, scaled, L
        nw, nh = display.get_size()
        scaled = nw > render_w_cap + 280
        if scaled:
            W = render_w_cap
            H = max(1, int(nh * render_w_cap / nw))
            screen = pygame.Surface((W, H))
        else:
            W, H = nw, nh
            screen = display
        sphere = ParticleSphere(count=n_particles, radius=int(min(W, H) * 0.16))
        bg = panels.NeuralBG(W, H)
        scanlines = panels.make_scanlines(W, H)
        col_w = int(W * 0.225)
        vit_h = int(H * 0.40)
        radar_h = int(H * 0.20)
        rx = W - col_w - 24
        L = {
            "topbar": (0, 0, W, 72),
            "comm": (24, 96, col_w, int(H * 0.52)),
            "telem": (24, 96 + int(H * 0.54), col_w, int(H * 0.22)),
            "vitals": (rx, 96, col_w, vit_h),
            "radar": (rx, 96 + vit_h + 12, col_w, radar_h),
            "procs": (rx, 96 + vit_h + 12 + radar_h + 12, col_w, int(H * 0.165)),
            "dock": (W // 2 - int(W * 0.23), H - 96, int(W * 0.46), 72),
            "convo": (W // 2 - int(W * 0.30), int(H * 0.74), int(W * 0.60), 64),
            "orb": (W // 2, int(H * 0.44)),
        }

    rebuild()

    # --- runtime state --------------------------------------------------------
    start = time.time()
    sweep = 0.0
    blips = []
    wave = [0.0] * 90
    last_user = last_jarvis = ""
    fade_start = 0.0
    prev_state = state_bus.IDLE
    prev_events_len = 0
    history: list[tuple[str, str]] = []
    bloom_t0 = -10.0
    BOOT_S = 1.1

    def push_bubble(who: str, txt: str) -> None:
        """Append a COMM LOG bubble unless it duplicates that speaker's most
        recent line (state-file re-reads and repeated publishes must not spam
        the log — the 'chat keeps repeating itself' fix)."""
        for w_, t_ in reversed(history):
            if w_ == who:
                if t_ == txt:
                    return
                break
        history.append((who, txt))

    _sm: dict = {}

    def smooth(key, target, dt, k=6.0):
        if target is None:
            _sm.pop(key, None)
            return None
        v = _sm.get(key, float(target))
        v += (float(target) - v) * min(1.0, k * dt)
        _sm[key] = v
        return v

    def shifted(rect, dx, dy):
        x, y, w, h = rect
        return (x + dx, y + dy, w, h)

    running = True
    while running:
        dt = clock.tick(fps) / 1000.0
        now = time.time()

        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                running = False
            elif ev.type == pygame.KEYDOWN and ev.key in (pygame.K_ESCAPE, pygame.K_q):
                running = False
            elif ev.type == pygame.KEYDOWN and ev.key == pygame.K_F11:
                fullscreen = not fullscreen
                display = make_display()
                pygame.mouse.set_visible(not fullscreen)
                rebuild()
            elif ev.type == pygame.VIDEORESIZE and not fullscreen:
                rebuild()

        try:
            st = state_bus.read()
        except KeyboardInterrupt:
            break                 # Ctrl+C during the state read -> quit cleanly
        state = st["state"]
        st.update(sysstats.stats())
        if not st["model"]:
            st["model"] = sysstats.active_model()

        st["mic_level"] = smooth("mic", st["mic_level"], dt, k=14.0) or 0.0
        st["tokens_per_sec"] = smooth("tps", st["tokens_per_sec"], dt, k=5.0) or 0.0
        for key, kk in (("cpu_pct", 3.0), ("ram_pct", 3.0),
                        ("gpu_util", 3.0), ("gpu_temp", 2.0)):
            v = smooth(key, st.get(key), dt, k=kk)
            st[key] = None if v is None else round(v, 1)

        online = (now - st["ts"]) < 3.0 and st["ts"] > 0

        if st["user_text"] != last_user and st["user_text"]:
            push_bubble("user", st["user_text"])
        if st["jarvis_text"] != last_jarvis and st["jarvis_text"]:
            push_bubble("jarvis", st["jarvis_text"])
        if st["user_text"] != last_user or st["jarvis_text"] != last_jarvis:
            last_user, last_jarvis = st["user_text"], st["jarvis_text"]
            fade_start = now
        history = history[-12:]
        fade = max(0.0, min(1.0, (now - fade_start) / 0.6))

        if state != prev_state:
            bloom_t0 = now

        ev_len = len(st["events"])
        if ev_len != prev_events_len or (state != prev_state and state == state_bus.LISTENING):
            blips.append((random.uniform(0, math.tau), random.uniform(0.3, 0.95), 1.0))
        if st["mic_level"] > 0.6 and random.random() < 0.3:
            blips.append((random.uniform(0, math.tau), st["mic_level"], 1.0))
        prev_events_len = ev_len
        prev_state = state
        sweep += 1.8 * dt
        blips = [(a_, d, life - dt * 0.4) for (a_, d, life) in blips]
        blips = [b for b in blips if b[2] > 0]

        wave.append(st["mic_level"] * (1 if random.random() > 0.5 else -1))
        wave = wave[-90:]

        sphere.update(dt, state, mic_level=st["mic_level"],
                      tokens_per_sec=st["tokens_per_sec"])

        boot = theme.ease_out((now - start) / BOOT_S)
        a = int(255 * boot)
        off = int((1.0 - boot) * 140)

        # ---- draw ----
        screen.fill(theme.BLACK)
        bg.draw(screen, now, dt)
        panels.frame(screen, W, H, alpha=a)

        bloom_age = now - bloom_t0
        if 0.0 <= bloom_age < 0.7:
            br = int(60 + bloom_age * 900)
            ba = max(0, int(110 * (1.0 - bloom_age / 0.7)))
            bs = pygame.Surface((br * 2 + 4, br * 2 + 4), pygame.SRCALPHA)
            pygame.draw.circle(bs, (0, 240, 255, ba), (br + 2, br + 2), br, 2)
            screen.blit(bs, (L["orb"][0] - br - 2, L["orb"][1] - br - 2))

        sphere.draw(screen, L["orb"], state)

        panels.top_bar(screen, shifted(L["topbar"], 0, -off // 2), st, online,
                       now - start, alpha=a)
        panels.comm_log(screen, shifted(L["comm"], -off, 0), history, alpha=a)
        panels.telemetry(screen, shifted(L["telem"], -off, 0), st, alpha=a)
        panels.vitals(screen, shifted(L["vitals"], off, 0), st, alpha=a)
        panels.tasks(screen, shifted(L["radar"], off, 0),
                     st.get("tasks") or [], alpha=a)
        panels.processes(screen, shifted(L["procs"], off, 0),
                         st.get("top_procs") or [], alpha=a)
        panels.dock(screen, shifted(L["dock"], 0, off // 2), st, wave, now, alpha=a)
        panels.conversation(screen, L["convo"], st, fade, alpha=a)

        screen.blit(scanlines, (0, 0))

        if not online:
            panels.link_lost(screen, W, H)

        if scaled:
            pygame.transform.scale(screen, display.get_size(), display)
        pygame.display.flip()

    pygame.quit()
    return 0


if __name__ == "__main__":
    sys.exit(run())
