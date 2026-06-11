"""
Theme: palette, fonts, and shared draw primitives for the HUD (Phase 5 v3).

Cinematic pass — deep blue-black canvas, electric cyan, rounded translucent
"holographic" cards with soft glow borders, ring gauges, chat bubbles, pills.

Imported only by the overlay process (panels/particles/overlay), so it may import
pygame at module top — overlay.py does its friendly "pygame missing" check BEFORE
importing this module, so a missing pygame never reaches here.
"""

import math

import pygame

# --- palette (cinematic dark) ---
BLACK = (6, 8, 12)                  # canvas: near-black with a blue cast
CYAN = (0, 240, 255)                # primary "Jarvis blue"
CYAN_HI = (160, 255, 255)           # white-hot cyan for peaks/glow cores
DIM_CYAN = (0, 145, 165)
FAINT_CYAN = (0, 75, 92)
GRID = (14, 38, 50)
WHITE = (238, 246, 252)
GREY = (140, 152, 164)
DARK_GREY = (58, 66, 76)
HUD_GREEN = (90, 255, 130)
AMBER = (255, 170, 60)
RED = (255, 80, 56)                 # alert accent (#FF5038, tomato-leaning)
INDIGO = (86, 70, 170)              # secondary depth tone for backgrounds

# Card fills (RGBA) — translucent, slightly blue so panels read as "glass".
CARD_FILL = (8, 28, 38, 150)
CARD_FILL_DARK = (6, 18, 26, 170)


# Gauge color ramps by fill fraction (calm cyan -> amber -> red as it climbs).
def ramp(frac: float):
    frac = max(0.0, min(1.0, frac))
    if frac < 0.7:
        return CYAN
    if frac < 0.88:
        return AMBER
    return RED


_font_cache: dict = {}


def font(size: int, bold: bool = False):
    """Cached monospace font (data readouts). Consolas on Windows."""
    key = ("mono", size, bold)
    if key not in _font_cache:
        _font_cache[key] = pygame.font.SysFont(
            "consolas,couriernew,monospace", size, bold=bold)
    return _font_cache[key]


def ui_font(size: int, bold: bool = False):
    """Cached condensed display font (headers/labels). Bahnschrift ships with
    Windows 10/11 and has the Eurostile-like MCU-HUD look; falls back cleanly."""
    key = ("ui", size, bold)
    if key not in _font_cache:
        _font_cache[key] = pygame.font.SysFont(
            "bahnschrift,segoeui,verdana", size, bold=bold)
    return _font_cache[key]


def text(surface, s, pos, size=18, color=CYAN, bold=False, center=False,
         right=False, ui=False, alpha=255):
    f = (ui_font if ui else font)(size, bold)
    surf = f.render(s, True, color)
    if alpha < 255:
        surf.set_alpha(alpha)
    x, y = pos
    if center:
        x -= surf.get_width() // 2
    elif right:
        x -= surf.get_width()
    surface.blit(surf, (x, y))
    return surf.get_width(), surf.get_height()


# Glow text is ~25 surface renders per call; the composite is cached per string
# (wordmark and clock are the heavy repeat offenders — clock changes only 1/s).
_glow_text_cache: dict = {}
_GLOW_CACHE_MAX = 64


def _glow_composite(s, size, color, glow, passes, ui):
    f = (ui_font if ui else font)(size, bold=True)
    base = f.render(s, True, color)
    w, h = base.get_size()
    m = passes + 1
    comp = pygame.Surface((w + m * 2, h + m * 2), pygame.SRCALPHA)
    for r in range(passes, 0, -1):
        layer = f.render(s, True, glow)
        layer.set_alpha(int(50 / r))
        for dx, dy in ((-r, 0), (r, 0), (0, -r), (0, r),
                       (-r, -r), (r, r), (-r, r), (r, -r)):
            comp.blit(layer, (m + dx, m + dy))
    comp.blit(base, (m, m))
    return comp, (w, h), m


def glow_text(surface, s, pos, size=18, color=CYAN, glow=CYAN, passes=3,
              center=False, ui=True, alpha=255):
    """Bright text with a soft neon glow (cached composite)."""
    key = (s, size, color, glow, passes, ui)
    entry = _glow_text_cache.get(key)
    if entry is None:
        if len(_glow_text_cache) >= _GLOW_CACHE_MAX:
            _glow_text_cache.clear()
        entry = _glow_composite(s, size, color, glow, passes, ui)
        _glow_text_cache[key] = entry
    comp, (w, h), m = entry
    x, y = pos
    if center:
        x -= w // 2
    if alpha < 255:
        comp = comp.copy()
        comp.set_alpha(alpha)
    surface.blit(comp, (x - m, y - m))
    return w, h


# --- cached radial glow sprites (additive halos for orb cores, mic dot, blips) --
_glow_cache: dict = {}


def glow_sprite(radius: int, color=CYAN, peak_alpha: int = 90):
    """A cached radial-gradient disc for BLEND_ADD halos."""
    key = (radius, color, peak_alpha)
    if key not in _glow_cache:
        s = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
        steps = max(4, radius // 2)
        for i in range(steps, 0, -1):
            a = int(peak_alpha * (1 - i / steps) ** 2)
            if a <= 0:
                continue
            pygame.draw.circle(s, (*color, a), (radius, radius),
                               int(radius * i / steps))
        _glow_cache[key] = s
    return _glow_cache[key]


# Finished panel chrome is identical frame-to-frame for fixed params, so it's
# rendered once and cached — building 1-3 full-card SRCALPHA surfaces per panel
# per frame was a measurable chunk of the "orb feels laggy" frame cost.
_panel_cache: dict = {}
_PANEL_CACHE_MAX = 96


def _panel_chrome(w, h, fill, border, radius, glow_border, alpha):
    pad = 4 if glow_border else 0
    s = pygame.Surface((w + pad * 2, h + pad * 2), pygame.SRCALPHA)
    f = (fill[0], fill[1], fill[2], int(fill[3] * alpha / 255))
    pygame.draw.rect(s, f, (pad, pad, w, h), border_radius=radius)
    if glow_border:
        for i, ga in ((3, 18), (1, 40)):
            pygame.draw.rect(s, (*CYAN, int(ga * alpha / 255)),
                             (pad - i, pad - i, w + i * 2, h + i * 2), 1,
                             border_radius=radius + i)
    pygame.draw.rect(s, (*border, alpha), (pad, pad, w, h), 1,
                     border_radius=radius)
    # holo accents: brighter top-edge segment + corner notch ticks
    pygame.draw.line(s, (*CYAN, int(alpha * 0.45)),
                     (pad + radius + 2, pad),
                     (pad + min(w - radius - 2, radius + 46), pad), 1)
    nl = 9
    pygame.draw.line(s, (*CYAN, int(alpha * 0.8)),
                     (pad, pad + radius + 4), (pad, pad + radius + 4 + nl), 2)
    pygame.draw.line(s, (*CYAN, int(alpha * 0.8)),
                     (pad + w - 1, pad + h - radius - 4 - nl),
                     (pad + w - 1, pad + h - radius - 4), 2)
    return s, pad


def panel(surface, rect, fill=CARD_FILL, border=FAINT_CYAN, radius=12,
          glow_border=False, alpha=255):
    """Rounded translucent 'holo-glass' card with a thin border.
    glow_border adds two soft expanded outlines for the floating-card look."""
    x, y, w, h = (int(v) for v in rect)
    if w <= 0 or h <= 0:
        return
    a_bucket = min(255, (int(alpha) // 16) * 16 + 15)   # quantize boot fade
    key = (w, h, fill, border, radius, glow_border, a_bucket)
    entry = _panel_cache.get(key)
    if entry is None:
        if len(_panel_cache) >= _PANEL_CACHE_MAX:
            _panel_cache.clear()
        entry = _panel_chrome(w, h, fill, border, radius, glow_border, a_bucket)
        _panel_cache[key] = entry
    chrome, pad = entry
    surface.blit(chrome, (x - pad, y - pad))


def sweep_line(surface, rect, now, speed=26.0, alpha=26):
    """A slow vertical scan line drifting down a card — the 'live hologram' tell."""
    x, y, w, h = (int(v) for v in rect)
    if h <= 8:
        return
    sy = y + 4 + int((now * speed) % (h - 8))
    s = pygame.Surface((w - 8, 1), pygame.SRCALPHA)
    s.fill((*CYAN, alpha))
    surface.blit(s, (x + 4, sy))


def pill(surface, pos, label, value="", color=CYAN, size=13, alpha=255):
    """Small rounded status chip: `LABEL value`. Returns total width."""
    x, y = pos
    f = ui_font(size, bold=True)
    lab = f.render(label, True, color)
    val = f.render(value, True, WHITE) if value else None
    pad, gap = 9, 6
    w = lab.get_width() + (val.get_width() + gap if val else 0) + pad * 2
    h = lab.get_height() + 8
    panel(surface, (x, y, w, h), fill=(8, 34, 44, int(130 * alpha / 255)),
          border=color, radius=h // 2, alpha=alpha)
    lab.set_alpha(alpha)
    surface.blit(lab, (x + pad, y + 4))
    if val:
        val.set_alpha(alpha)
        surface.blit(val, (x + pad + lab.get_width() + gap, y + 4))
    return w


def bar(surface, rect, frac, label="", value="", size=14, color=None, alpha=255):
    """A slim rounded gauge bar that fills to `frac` (0..1)."""
    x, y, w, h = (int(v) for v in rect)
    frac = max(0.0, min(1.0, frac))
    track = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(track, (*GRID, int(200 * alpha / 255)), (0, 0, w, h),
                     border_radius=h // 2)
    pygame.draw.rect(track, (*FAINT_CYAN, alpha), (0, 0, w, h), 1,
                     border_radius=h // 2)
    fw = int((w - 4) * frac)
    if fw > 2:
        c = color or ramp(frac)
        pygame.draw.rect(track, (*c, alpha), (2, 2, fw, h - 4),
                         border_radius=(h - 4) // 2)
    surface.blit(track, (x, y))
    if label:
        text(surface, label, (x, y - size - 4), size=size, color=DIM_CYAN,
             ui=True, alpha=alpha)
    if value:
        text(surface, value, (x + w, y - size - 4), size=size, color=CYAN,
             right=True, alpha=alpha)


def ring(surface, center, radius, frac, label="", value="", color=None,
         ticks=32, alpha=255):
    """Circular tick-segment gauge (instrument ring). Fills clockwise from 12
    o'clock. Value sits in the middle, label underneath."""
    cx, cy = (int(v) for v in center)
    frac = max(0.0, min(1.0, frac))
    lit = color or ramp(frac)
    n_lit = round(ticks * frac)
    r0, r1 = radius - 6, radius
    for i in range(ticks):
        ang = -math.pi / 2 + math.tau * i / ticks
        c = lit if i < n_lit else GRID
        x0 = cx + r0 * math.cos(ang)
        y0 = cy + r0 * math.sin(ang)
        x1 = cx + r1 * math.cos(ang)
        y1 = cy + r1 * math.sin(ang)
        pygame.draw.line(surface, c, (x0, y0), (x1, y1), 2)
    if value:
        text(surface, value, (cx, cy - 9), size=16, color=WHITE, bold=True,
             center=True, alpha=alpha)
    if label:
        text(surface, label, (cx, cy + radius + 6), size=12, color=DIM_CYAN,
             center=True, ui=True, alpha=alpha)


def wrap(s: str, f, max_w: int) -> list[str]:
    """Word-wrap `s` to rendered width `max_w` using font `f`."""
    words, lines, cur = s.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if f.size(t)[0] <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def ease_out(t: float) -> float:
    """Cubic ease-out for slide/fade animations (0..1 -> 0..1)."""
    t = max(0.0, min(1.0, t))
    return 1 - (1 - t) ** 3
