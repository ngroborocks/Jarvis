"""
Theme: colors, fonts, and shared draw primitives for the HUD.

Imported only by the overlay process (panels/particles/overlay), so it may import
pygame at module top — overlay.py does its friendly "pygame missing" check BEFORE
importing this module, so a missing pygame never reaches here.
"""

import pygame

# --- palette ---
BLACK = (0, 0, 0)
CYAN = (0, 255, 255)
DIM_CYAN = (0, 150, 165)
FAINT_CYAN = (0, 80, 95)
GRID = (0, 45, 55)
HUD_GREEN = (90, 255, 130)
AMBER = (255, 180, 40)
RED = (255, 70, 70)
WHITE = (220, 240, 245)

# Bar gauge color ramps by fill fraction (calm cyan -> amber -> red as it climbs).
def ramp(frac: float):
    frac = max(0.0, min(1.0, frac))
    if frac < 0.7:
        return CYAN
    if frac < 0.88:
        return AMBER
    return RED


_font_cache: dict = {}


def font(size: int, bold: bool = False):
    """Cached monospace font. Consolas on Windows; pygame default otherwise."""
    key = (size, bold)
    if key not in _font_cache:
        f = pygame.font.SysFont("consolas,couriernew,monospace", size, bold=bold)
        _font_cache[key] = f
    return _font_cache[key]


def text(surface, s, pos, size=18, color=CYAN, bold=False, center=False, right=False):
    surf = font(size, bold).render(s, True, color)
    x, y = pos
    if center:
        x -= surf.get_width() // 2
    elif right:
        x -= surf.get_width()
    surface.blit(surf, (x, y))
    return surf.get_width(), surf.get_height()


def glow_text(surface, s, pos, size=18, color=CYAN, glow=CYAN, passes=3, center=False):
    """Bright text with a soft neon glow (offset translucent copies underneath)."""
    f = font(size, bold=True)
    base = f.render(s, True, color)
    w, h = base.get_size()
    x, y = pos
    if center:
        x -= w // 2
    for r in range(passes, 0, -1):
        layer = f.render(s, True, glow)
        layer.set_alpha(int(50 / r))
        for dx, dy in ((-r, 0), (r, 0), (0, -r), (0, r), (-r, -r), (r, r), (-r, r), (r, -r)):
            surface.blit(layer, (x + dx, y + dy))
    surface.blit(base, (x, y))
    return w, h


def panel(surface, rect, fill=(0, 40, 50, 90), border=FAINT_CYAN):
    """Translucent panel with a thin border."""
    x, y, w, h = rect
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    s.fill(fill)
    surface.blit(s, (x, y))
    pygame.draw.rect(surface, border, rect, 1)


def bar(surface, rect, frac, label="", value="", size=15):
    """A labeled horizontal gauge bar that fills to `frac` (0..1)."""
    x, y, w, h = rect
    frac = max(0.0, min(1.0, frac))
    # track
    pygame.draw.rect(surface, GRID, rect, 0)
    pygame.draw.rect(surface, FAINT_CYAN, rect, 1)
    # fill
    fw = int((w - 2) * frac)
    if fw > 0:
        pygame.draw.rect(surface, ramp(frac), (x + 1, y + 1, fw, h - 2), 0)
    # segment ticks for the instrument look
    for i in range(1, 10):
        tx = x + int(w * i / 10)
        pygame.draw.line(surface, BLACK, (tx, y), (tx, y + h), 1)
    if label:
        text(surface, label, (x, y - size - 2), size=size, color=DIM_CYAN)
    if value:
        text(surface, value, (x + w, y - size - 2), size=size, color=CYAN, right=True)
