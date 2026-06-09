"""
The Jarvis overlay window (Phase 5).

Full-screen, borderless, black, always-on-top. Reads the shared state file
(ui/state_bus.py) ~30x/second and renders:

  center        cyan particle sphere, reacting to state (ui/particles.py)
  bottom        JARVIS wordmark with neon-cyan glow
  above logo    last user line + Jarvis reply, fading in
  top-right     status badge (ALWAYS LISTENING / LISTENING / PROCESSING / SPEAKING)
  top-left      green terminal HUD: GPU temp, VRAM, model, phase

Runs as its OWN process so a crash here can never touch the voice stack:
    python -m ui.overlay
or the Supervisor spawns it when JARVIS_UI=on.

Graceful failure (CLAUDE.md / Neil's "fail clean" rule): if pygame isn't
installed we print a clear pip hint and exit 0 — the voice stack, which never
imports this module, is unaffected. ESC or Q closes the overlay only.
"""

import os
import sys
import time

from ui import state_bus, sysstats
from ui.particles import ParticleSphere

# ---- look & feel ----------------------------------------------------------
BLACK = (0, 0, 0)
CYAN = (0, 255, 255)
DIM_CYAN = (0, 150, 160)
HUD_GREEN = (90, 255, 130)
WHITE = (220, 240, 245)

FPS = int(os.getenv("JARVIS_UI_FPS", "30"))
PARTICLES = int(os.getenv("JARVIS_UI_PARTICLES", "600"))
MONITOR = int(os.getenv("JARVIS_UI_MONITOR", "0"))      # display index (multi-mon)


def _missing_pygame() -> None:
    print("[ui] pygame is not installed — the overlay needs it.\n"
          "     Install it with:  pip install pygame\n"
          "     (The voice stack runs fine without the overlay.)")


def _glow_text(pygame, font, text, color, glow_color, glow_passes=4):
    """Render `text` with a soft neon glow by blitting offset translucent copies."""
    base = font.render(text, True, color)
    w, h = base.get_size()
    pad = glow_passes * 2 + 4
    surf = pygame.Surface((w + pad * 2, h + pad * 2), pygame.SRCALPHA)
    for r in range(glow_passes, 0, -1):
        alpha = int(60 / r)
        layer = font.render(text, True, glow_color)
        layer.set_alpha(alpha)
        for dx, dy in ((-r, 0), (r, 0), (0, -r), (0, r), (-r, -r), (r, r), (-r, r), (r, -r)):
            surf.blit(layer, (pad + dx, pad + dy))
    surf.blit(base, (pad, pad))
    return surf


def run() -> int:
    try:
        import pygame
    except ImportError:
        _missing_pygame()
        return 0

    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    pygame.init()

    # Borderless full-screen on the chosen monitor.
    try:
        flags = pygame.NOFRAME | pygame.FULLSCREEN
        screen = pygame.display.set_mode((0, 0), flags, display=MONITOR)
    except Exception:
        # Older pygame without the display= kwarg, or a single-monitor box.
        screen = pygame.display.set_mode((0, 0), pygame.NOFRAME | pygame.FULLSCREEN)
    pygame.display.set_caption("JARVIS")
    pygame.mouse.set_visible(False)

    W, H = screen.get_size()
    clock = pygame.time.Clock()

    # Fonts (default font keeps this dependency-free — no font files to ship).
    f_logo = pygame.font.SysFont("consolas", 64, bold=True)
    f_badge = pygame.font.SysFont("consolas", 22, bold=True)
    f_convo = pygame.font.SysFont("consolas", 26)
    f_hud = pygame.font.SysFont("consolas", 18)

    sphere = ParticleSphere(count=PARTICLES, radius=int(min(W, H) * 0.16))

    # Conversation fade-in tracking: when the text changes, restart the fade.
    last_user = last_jarvis = ""
    fade_start = 0.0

    running = True
    while running:
        dt = clock.tick(FPS) / 1000.0
        now = time.time()

        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                running = False
            elif ev.type == pygame.KEYDOWN and ev.key in (pygame.K_ESCAPE, pygame.K_q):
                running = False

        st = state_bus.read()
        state = st["state"]

        # Restart the conversation fade when either line changes.
        if st["user_text"] != last_user or st["jarvis_text"] != last_jarvis:
            last_user, last_jarvis = st["user_text"], st["jarvis_text"]
            fade_start = now
        fade = max(0.0, min(1.0, (now - fade_start) / 0.6))

        # ---- draw ----
        screen.fill(BLACK)
        sphere.update(dt, state)
        sphere.draw(screen, (W // 2, int(H * 0.42)), state)

        # JARVIS wordmark (bottom center) with glow.
        logo = _glow_text(pygame, f_logo, "JARVIS", CYAN, CYAN)
        screen.blit(logo, (W // 2 - logo.get_width() // 2, int(H * 0.80)))

        # Conversation text just above the logo, fading in.
        cy = int(H * 0.66)
        if last_user:
            u = f_convo.render(f"You:    {last_user}", True, DIM_CYAN)
            u.set_alpha(int(255 * fade))
            screen.blit(u, (W // 2 - u.get_width() // 2, cy))
        if last_jarvis:
            j = f_convo.render(f"Jarvis: {last_jarvis}", True, WHITE)
            j.set_alpha(int(255 * fade))
            screen.blit(j, (W // 2 - j.get_width() // 2, cy + 34))

        # Status badge (top right), translucent panel.
        badge = state_bus.badge_text(state)
        bsurf = f_badge.render(badge, True, CYAN)
        pad = 12
        panel = pygame.Surface((bsurf.get_width() + pad * 2, bsurf.get_height() + pad),
                               pygame.SRCALPHA)
        panel.fill((0, 60, 70, 120))
        screen.blit(panel, (W - panel.get_width() - 24, 24))
        screen.blit(bsurf, (W - panel.get_width() - 24 + pad, 24 + pad // 2))

        # HUD (top left), green terminal readout.
        gs = sysstats.gpu_stats(now)
        temp = f"{gs['gpu_temp']}C" if gs["gpu_temp"] is not None else "n/a"
        if gs["vram_used_mb"] is not None and gs["vram_total_mb"]:
            vram = f"{gs['vram_used_mb']}/{gs['vram_total_mb']} MB"
        else:
            vram = "n/a"
        model = st["model"] or sysstats.active_model()
        phase = st["phase"] or sysstats.current_phase()
        hud_lines = [
            "= JARVIS HUD =",
            f"GPU temp : {temp}",
            f"VRAM     : {vram}",
            f"Model    : {model}",
            f"Phase    : {phase}",
            f"State    : {state}",
        ]
        hpad = 14
        hud_h = len(hud_lines) * 22 + hpad
        hud_w = 320
        hpanel = pygame.Surface((hud_w, hud_h), pygame.SRCALPHA)
        hpanel.fill((0, 40, 30, 110))
        screen.blit(hpanel, (24, 24))
        for i, line in enumerate(hud_lines):
            surf = f_hud.render(line, True, HUD_GREEN)
            screen.blit(surf, (24 + hpad, 24 + hpad // 2 + i * 22))

        pygame.display.flip()

    pygame.quit()
    return 0


if __name__ == "__main__":
    sys.exit(run())
