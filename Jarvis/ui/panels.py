"""
Panel renderers for the HUD. One function per panel so each is independent and
testable. All take (surface, rect, st) where `st` is the state_bus.read() dict.

Imported only by the overlay process — pygame at module top is fine.
"""

import math
import time

import pygame

from ui import state_bus, sysstats, theme


def _fmt(v, suffix="", na="n/a"):
    return na if v is None else f"{v}{suffix}"


# --- whole-screen framing: grid ticks + corner brackets ---------------------
def frame(surface, W, H):
    # corner brackets
    L = 34
    for (cx, cy, dx, dy) in ((0, 0, 1, 1), (W, 0, -1, 1), (0, H, 1, -1), (W, H, -1, -1)):
        pygame.draw.line(surface, theme.CYAN, (cx + dx * 6, cy + dy * 6),
                         (cx + dx * (6 + L), cy + dy * 6), 2)
        pygame.draw.line(surface, theme.CYAN, (cx + dx * 6, cy + dy * 6),
                         (cx + dx * 6, cy + dy * (6 + L)), 2)
    # edge tick marks
    for x in range(0, W, 40):
        pygame.draw.line(surface, theme.GRID, (x, 0), (x, 6), 1)
        pygame.draw.line(surface, theme.GRID, (x, H - 6), (x, H), 1)
    for y in range(0, H, 40):
        pygame.draw.line(surface, theme.GRID, (0, y), (6, y), 1)
        pygame.draw.line(surface, theme.GRID, (W - 6, y), (W, y), 1)


# --- top bar ----------------------------------------------------------------
def top_bar(surface, rect, st, online, uptime_s):
    x, y, w, h = rect
    theme.glow_text(surface, "J.A.R.V.I.S", (x + 8, y + 6), size=30, color=theme.CYAN)
    theme.text(surface, "JUST A RATHER VERY INTELLIGENT SYSTEM",
               (x + 8, y + 42), size=13, color=theme.DIM_CYAN)

    # status chips
    chips = [("ONLINE", online), ("SECURE", True), ("ENCRYPTED", True), ("AUTO-LOG", True)]
    cx = x + 360
    for label, on in chips:
        col = theme.CYAN if on else theme.FAINT_CYAN
        tw = theme.font(14, bold=True).size(label)[0]
        theme.panel(surface, (cx, y + 14, tw + 18, 26),
                    fill=(0, 50, 60, 110) if on else (0, 20, 25, 90), border=col)
        theme.text(surface, label, (cx + 9, y + 18), size=14, color=col, bold=True)
        cx += tw + 30

    # clock + date + location + uptime (right)
    now = time.localtime()
    sub = (time.time() % 1)
    clock = time.strftime("%H:%M:%S", now) + f".{int(sub*100):02d}"
    theme.glow_text(surface, clock, (x + w - 8, y + 4), size=34, color=theme.CYAN,
                    center=False)
    cw = theme.font(34, bold=True).size(clock)[0]
    theme.text(surface, clock, (x + w - 8 - cw, y + 4), size=34, color=theme.CYAN, bold=True)
    theme.text(surface, time.strftime("%a %d %b %Y", now).upper(),
               (x + w - 8, y + 44), size=14, color=theme.DIM_CYAN, right=True)
    um, us = divmod(int(uptime_s), 60)
    uh, um = divmod(um, 60)
    theme.text(surface, f"{sysstats.location()}   UPTIME {uh:02d}:{um:02d}:{us:02d}",
               (x + w - 8, y + 62), size=13, color=theme.FAINT_CYAN, right=True)


# --- left column: system vitals ---------------------------------------------
def vitals(surface, rect, st):
    x, y, w, h = rect
    theme.text(surface, "SYSTEM VITALS", (x, y), size=16, color=theme.CYAN, bold=True)
    rows = [
        ("NEURAL CORE", st["cpu_pct"], "%", (st["cpu_pct"] or 0) / 100.0),
        ("MEMORY", st["ram_pct"], "%", (st["ram_pct"] or 0) / 100.0),
        ("LATENCY", st["latency_ms"], "ms", min((st["latency_ms"] or 0) / 3000.0, 1.0)),
        ("SIGNAL", round(st["mic_level"] * 100), "%", st["mic_level"]),
        ("THERMAL", st["gpu_temp"], "°C", min((st["gpu_temp"] or 0) / 90.0, 1.0)),
        ("THROUGHPUT", round(st["tokens_per_sec"], 1), " tok/s",
         min((st["tokens_per_sec"] or 0) / 80.0, 1.0)),
    ]
    by = y + 34
    for label, val, suf, frac in rows:
        theme.bar(surface, (x, by + 18, w, 16), frac, label=label, value=_fmt(val, suf))
        by += 50
    # VRAM line under the bars
    if st["vram_total_mb"]:
        theme.text(surface, f"VRAM {st['vram_used_mb']}/{st['vram_total_mb']} MB",
                   (x, by + 4), size=14, color=theme.DIM_CYAN)
    else:
        theme.text(surface, "VRAM n/a", (x, by + 4), size=14, color=theme.FAINT_CYAN)


# --- left lower: telemetry log feed -----------------------------------------
def telemetry(surface, rect, st):
    x, y, w, h = rect
    theme.text(surface, "TELEMETRY", (x, y), size=16, color=theme.CYAN, bold=True)
    theme.panel(surface, (x, y + 24, w, h - 24), fill=(0, 30, 38, 90))
    lines = st["events"][-12:]
    ly = y + h - 22
    for i, line in enumerate(reversed(lines)):       # newest at bottom
        alpha = max(60, 255 - i * 18)
        surf = theme.font(13).render(line, True, theme.HUD_GREEN)
        surf.set_alpha(alpha)
        surface.blit(surf, (x + 8, ly))
        ly -= 18
        if ly < y + 30:
            break


# --- bottom-right: radar sweep ----------------------------------------------
def radar(surface, rect, st, sweep_angle, blips):
    x, y, w, h = rect
    r = min(w, h) // 2 - 6
    cx, cy = x + w // 2, y + h // 2
    theme.text(surface, "PROXIMITY", (x, y - 18), size=14, color=theme.DIM_CYAN)
    for rr in range(1, 4):
        pygame.draw.circle(surface, theme.GRID, (cx, cy), int(r * rr / 3), 1)
    pygame.draw.line(surface, theme.GRID, (cx - r, cy), (cx + r, cy), 1)
    pygame.draw.line(surface, theme.GRID, (cx, cy - r), (cx, cy + r), 1)
    # sweep wedge
    ex = cx + r * math.cos(sweep_angle)
    ey = cy + r * math.sin(sweep_angle)
    pygame.draw.line(surface, theme.CYAN, (cx, cy), (ex, ey), 2)
    # fading trail
    for k in range(1, 14):
        a = sweep_angle - k * 0.06
        col = (0, 255, 255, max(0, 90 - k * 7))
        s = pygame.Surface((w, h), pygame.SRCALPHA)
        pygame.draw.line(s, col, (cx - x, cy - y),
                         (cx - x + r * math.cos(a), cy - y + r * math.sin(a)), 2)
        surface.blit(s, (x, y))
    # blips (real voice events): each is (angle, dist0..1, life0..1)
    for ang, dist, life in blips:
        bx = cx + r * dist * math.cos(ang)
        by = cy + r * dist * math.sin(ang)
        alpha = max(0, min(255, int(220 * life)))     # clamp: life can dip <0 mid-fade
        col = (0, 255, 255, alpha)
        s = pygame.Surface((10, 10), pygame.SRCALPHA)
        pygame.draw.circle(s, col, (5, 5), 4)
        surface.blit(s, (bx - 5, by - 5))


# --- bottom-right lower: live waveform --------------------------------------
def waveform(surface, rect, samples):
    x, y, w, h = rect
    theme.panel(surface, rect, fill=(0, 25, 32, 80))
    mid = y + h // 2
    n = len(samples)
    if n < 2:
        pygame.draw.line(surface, theme.FAINT_CYAN, (x, mid), (x + w, mid), 1)
        return
    step = w / (n - 1)
    pts = [(x + i * step, mid - s * (h // 2 - 2)) for i, s in enumerate(samples)]
    pygame.draw.lines(surface, theme.CYAN, False, pts, 1)


# --- bottom center: primary objective + conversation -----------------------
def objective(surface, rect, st):
    x, y, w, h = rect
    obj = st.get("objective") or {"label": "STANDBY", "pct": 100}
    label, pct = obj.get("label", "STANDBY"), obj.get("pct", 100)
    theme.text(surface, "PRIMARY OBJECTIVE", (x, y), size=14, color=theme.DIM_CYAN)
    theme.bar(surface, (x, y + 22, w, 20), pct / 100.0, value=f"{pct}%")
    theme.text(surface, label, (x + w // 2, y + 24), size=15, color=theme.WHITE,
               center=True, bold=True)


def conversation(surface, rect, st, fade):
    x, y, w, h = rect
    if st["user_text"]:
        s = theme.font(24).render(f"You:    {st['user_text']}", True, theme.DIM_CYAN)
        s.set_alpha(int(255 * fade))
        surface.blit(s, (x + w // 2 - s.get_width() // 2, y))
    if st["jarvis_text"]:
        s = theme.font(24).render(f"Jarvis: {st['jarvis_text']}", True, theme.WHITE)
        s.set_alpha(int(255 * fade))
        surface.blit(s, (x + w // 2 - s.get_width() // 2, y + 32))


def link_lost(surface, W, H):
    theme.glow_text(surface, "LINK LOST", (W // 2, H // 2 - 20), size=40,
                    color=theme.RED, glow=theme.RED, center=True)
    theme.text(surface, "waiting for voice stack...", (W // 2, H // 2 + 28),
               size=16, color=theme.AMBER, center=True)
