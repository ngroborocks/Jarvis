"""
Panel renderers for the HUD (Phase 5 v3 — cinematic pass).

One function/class per module so each is independent and testable. Renderers take
(surface, rect, st, ...) where `st` is the state_bus.read() dict, plus an `alpha`
for the boot fade-in. Imported only by the overlay process — pygame at module top
is fine.

Layout language (from the reference reel):
  - thin top status bar: wordmark + version chip left, metric pills + clock right
  - left sidebar: COMM LOG chat bubbles (user grey/right, Jarvis cyan/left)
  - right column: SYSTEM VITALS card (ring gauges + bars) and PROXIMITY radar card
  - bottom dock: state badge, pulsing mic icon, live waveform, objective bar
  - background: faint animated neural net + drifting motes, corner brackets
"""

import math
import random
import time

import pygame

from ui import state_bus, sysstats, theme


def _fmt(v, suffix="", na="n/a"):
    return na if v is None else f"{v}{suffix}"


# --- animated background: neural lattice + drifting motes -------------------
class NeuralBG:
    """Faint living-circuit backdrop: dim nodes joined by lines, pulsing slowly,
    plus tiny cyan motes drifting upward. All direct dim-RGB draws on black —
    no per-frame alpha surfaces, so it stays cheap."""

    def __init__(self, W, H, n_nodes=42, n_motes=70):
        self.W, self.H = W, H
        cx, cy, r_excl = W / 2, H * 0.44, min(W, H) * 0.30
        self.nodes = []
        while len(self.nodes) < n_nodes:
            x, y = random.uniform(0, W), random.uniform(0, H)
            if math.hypot(x - cx, y - cy) > r_excl:      # keep the orb area clean
                self.nodes.append((x, y, random.random() * math.tau))
        # precompute pairs within reach so we never scan n^2 per frame
        self.links = []
        for i in range(len(self.nodes)):
            for j in range(i + 1, len(self.nodes)):
                d = math.hypot(self.nodes[i][0] - self.nodes[j][0],
                               self.nodes[i][1] - self.nodes[j][1])
                if d < min(W, H) * 0.18:
                    self.links.append((i, j))
        self.motes = [[random.uniform(0, W), random.uniform(0, H),
                       random.uniform(6, 18)] for _ in range(n_motes)]

    def draw(self, surface, now, dt):
        for (i, j) in self.links:
            x0, y0, p0 = self.nodes[i]
            x1, y1, p1 = self.nodes[j]
            pulse = 0.5 + 0.5 * math.sin(now * 0.6 + p0 + p1)
            v = int(10 + 14 * pulse)
            pygame.draw.line(surface, (v // 3, v, int(v * 1.25)),
                             (x0, y0), (x1, y1), 1)
        for (x, y, p) in self.nodes:
            pulse = 0.5 + 0.5 * math.sin(now * 0.9 + p)
            v = int(26 + 36 * pulse)
            pygame.draw.circle(surface, (0, v, int(v * 1.2)), (int(x), int(y)), 2)
        for m in self.motes:
            m[1] -= m[2] * dt                      # drift up
            if m[1] < -4:
                m[0], m[1] = random.uniform(0, self.W), self.H + 4
            pygame.draw.circle(surface, (0, 60, 72), (int(m[0]), int(m[1])), 1)


# --- whole-screen framing: corner brackets + edge ticks ----------------------
def frame(surface, W, H, alpha=255):
    L = 36
    col = theme.CYAN if alpha >= 255 else theme.DIM_CYAN
    for (cx, cy, dx, dy) in ((0, 0, 1, 1), (W, 0, -1, 1), (0, H, 1, -1), (W, H, -1, -1)):
        pygame.draw.line(surface, col, (cx + dx * 8, cy + dy * 8),
                         (cx + dx * (8 + L), cy + dy * 8), 2)
        pygame.draw.line(surface, col, (cx + dx * 8, cy + dy * 8),
                         (cx + dx * 8, cy + dy * (8 + L)), 2)
    for x in range(0, W, 48):
        pygame.draw.line(surface, theme.GRID, (x, 0), (x, 5), 1)
        pygame.draw.line(surface, theme.GRID, (x, H - 5), (x, H), 1)
    for y in range(0, H, 48):
        pygame.draw.line(surface, theme.GRID, (0, y), (5, y), 1)
        pygame.draw.line(surface, theme.GRID, (W - 5, y), (W, y), 1)


def make_scanlines(W, H):
    """Pre-rendered scanline texture: blit once per frame for the CRT/holo feel."""
    s = pygame.Surface((W, H), pygame.SRCALPHA)
    for y in range(0, H, 4):
        pygame.draw.line(s, (0, 0, 0, 26), (0, y), (W, y), 1)
    return s


# --- top bar ------------------------------------------------------------------
def top_bar(surface, rect, st, online, uptime_s, alpha=255):
    x, y, w, h = rect
    # wordmark + tagline
    theme.glow_text(surface, "J.A.R.V.I.S", (x + 26, y + 10), size=34,
                    color=theme.CYAN_HI, glow=theme.CYAN, alpha=alpha)
    theme.text(surface, "JUST A RATHER VERY INTELLIGENT SYSTEM",
               (x + 28, y + 48), size=12, color=theme.GREY, ui=True, alpha=alpha)
    # version / online chip
    chip_col = theme.CYAN if online else theme.RED
    chip_lab = "v2.5 — ONLINE" if online else "v2.5 — LINK LOST"
    theme.pill(surface, (x + 252, y + 18), chip_lab, color=chip_col, alpha=alpha)

    # right cluster: metric pills then the clock
    now = time.localtime()
    clock = time.strftime("%H:%M:%S", now)
    cw = theme.font(32, bold=True).size(clock)[0]
    clock_x = x + w - 26 - cw
    theme.glow_text(surface, clock, (clock_x, y + 8), size=32,
                    color=theme.WHITE, glow=theme.CYAN, ui=False, alpha=alpha)
    theme.text(surface, time.strftime("%a %d %b %Y", now).upper(),
               (x + w - 26, y + 46), size=12, color=theme.GREY, right=True,
               ui=True, alpha=alpha)

    pills = [("CPU", _fmt(st["cpu_pct"], "%"),
              theme.ramp((st["cpu_pct"] or 0) / 100.0)),
             ("RAM", _fmt(st["ram_pct"], "%"),
              theme.ramp((st["ram_pct"] or 0) / 100.0)),
             ("GPU", _fmt(st["gpu_temp"], "°C"),
              theme.ramp((st["gpu_temp"] or 0) / 90.0))]
    px = clock_x - 24
    for label, val, col in reversed(pills):
        pw = theme.ui_font(13, bold=True).size(label)[0] + \
             theme.ui_font(13, bold=True).size(val)[0] + 24
        px -= pw + 10
        theme.pill(surface, (px, y + 18), label, val, color=col, alpha=alpha)

    um, us = divmod(int(uptime_s), 60)
    uh, um = divmod(um, 60)
    theme.text(surface, f"{sysstats.location()}   UPTIME {uh:02d}:{um:02d}:{us:02d}",
               (px - 18, y + 24), size=12, color=theme.FAINT_CYAN, right=True,
               ui=True, alpha=alpha)
    # hairline under the bar
    pygame.draw.line(surface, theme.FAINT_CYAN, (x + 16, y + h), (x + w - 16, y + h), 1)


# --- left sidebar: COMM LOG chat bubbles ---------------------------------------
def comm_log(surface, rect, history, alpha=255):
    """`history` is a list of (who, text) tuples, oldest first. Bubbles render
    bottom-up, newest at the bottom; user right-aligned grey, Jarvis left cyan."""
    x, y, w, h = rect
    theme.panel(surface, rect, fill=theme.CARD_FILL_DARK, glow_border=True,
                alpha=alpha)
    theme.sweep_line(surface, rect, time.time(), speed=22.0)
    theme.text(surface, "COMM LOG", (x + 14, y + 10), size=15, color=theme.CYAN,
               bold=True, ui=True, alpha=alpha)
    pygame.draw.line(surface, theme.FAINT_CYAN, (x + 14, y + 32),
                     (x + w - 14, y + 32), 1)

    f = theme.font(15)
    max_bw = int(w * 0.78)
    by = y + h - 14                                   # build upward from bottom
    for idx, (who, txt) in enumerate(reversed(history)):
        lines = theme.wrap(txt, f, max_bw - 24)
        if not lines:                                 # empty/whitespace text
            continue
        bh = len(lines) * 19 + 14
        bw = min(max_bw, max(f.size(l)[0] for l in lines) + 24)
        by -= bh
        if by < y + 44:
            break
        a = int(alpha * max(0.45, 1.0 - idx * 0.13))  # older = dimmer
        if who == "user":
            bx = x + w - 14 - bw
            fill, border, tcol = (34, 40, 48, 165), theme.DARK_GREY, theme.WHITE
        else:
            bx = x + 14
            fill, border, tcol = (0, 48, 62, 165), theme.DIM_CYAN, theme.CYAN_HI
        theme.panel(surface, (bx, by, bw, bh), fill=fill, border=border,
                    radius=10, alpha=a)
        ty = by + 7
        for l in lines:
            s = f.render(l, True, tcol)
            s.set_alpha(a)
            surface.blit(s, (bx + 12, ty))
            ty += 19
        by -= 8                                       # gap between bubbles


# --- left lower: telemetry feed -------------------------------------------------
def telemetry(surface, rect, st, alpha=255):
    x, y, w, h = rect
    theme.panel(surface, rect, fill=theme.CARD_FILL_DARK, alpha=alpha)
    theme.text(surface, "TELEMETRY", (x + 14, y + 8), size=13, color=theme.CYAN,
               bold=True, ui=True, alpha=alpha)
    f = theme.font(12)
    max_chars = max(8, (w - 24) // max(1, f.size("M")[0]))   # mono: fixed width
    lines = st["events"][-10:]
    ly = y + h - 24
    for i, line in enumerate(reversed(lines)):        # newest at bottom
        if len(line) > max_chars:                     # clip to the panel
            line = line[:max_chars - 1] + "…"
        a = int(min(alpha, max(60, 255 - i * 22)))
        surf = f.render(line, True, theme.HUD_GREEN)
        surf.set_alpha(a)
        surface.blit(surf, (x + 12, ly))
        ly -= 17
        if ly < y + 28:
            break


# --- right column: SYSTEM VITALS card -------------------------------------------
def vitals(surface, rect, st, alpha=255):
    x, y, w, h = rect
    theme.panel(surface, rect, glow_border=True, alpha=alpha)
    theme.sweep_line(surface, rect, time.time())
    theme.text(surface, "SYSTEM VITALS", (x + 14, y + 10), size=15,
               color=theme.CYAN, bold=True, ui=True, alpha=alpha)
    pygame.draw.line(surface, theme.FAINT_CYAN, (x + 14, y + 32),
                     (x + w - 14, y + 32), 1)

    # four ring gauges across the top of the card (CPU / RAM / GPU load / temp)
    rr = max(26, int(w * 0.082))
    ry = y + 50 + rr
    quarter = w // 4
    gpu_util = st.get("gpu_util")
    rings = [
        ("CPU", (st["cpu_pct"] or 0) / 100.0, _fmt(st["cpu_pct"], "%")),
        ("MEMORY", (st["ram_pct"] or 0) / 100.0, _fmt(st["ram_pct"], "%")),
        ("GPU LOAD", (gpu_util or 0) / 100.0, _fmt(gpu_util, "%")),
        ("GPU TEMP", min((st["gpu_temp"] or 0) / 90.0, 1.0), _fmt(st["gpu_temp"], "°")),
    ]
    for i, (lab, frac, val) in enumerate(rings):
        theme.ring(surface, (x + quarter * i + quarter // 2, ry), rr, frac,
                   label=lab, value=val, alpha=alpha)

    # slim bars underneath: signal / throughput / latency / vram
    bx, bw_ = x + 16, w - 32
    by = ry + rr + 36
    vram_frac = ((st["vram_used_mb"] or 0) / st["vram_total_mb"]) \
        if st["vram_total_mb"] else 0.0
    rows = [
        ("SIGNAL", st["mic_level"], f"{round(st['mic_level'] * 100)}%", theme.CYAN),
        ("THROUGHPUT", min((st["tokens_per_sec"] or 0) / 80.0, 1.0),
         f"{round(st['tokens_per_sec'], 1)} tok/s", theme.CYAN),
        ("LATENCY", min((st["latency_ms"] or 0) / 3000.0, 1.0),
         _fmt(st["latency_ms"], "ms"), None),
        ("VRAM", vram_frac,
         f"{(st['vram_used_mb'] or 0) / 1024:.1f}/{st['vram_total_mb'] / 1024:.1f} GB"
         if st["vram_total_mb"] else "n/a", None),
    ]
    for lab, frac, val, col in rows:
        theme.bar(surface, (bx, by + 16, bw_, 10), frac, label=lab, value=val,
                  color=col, alpha=alpha)
        by += 42

    # temps + RAM + model lines at the card foot
    cpu_t = st.get("cpu_temp")
    gpu_t = st.get("gpu_temp")
    ram_txt = ""
    if st.get("ram_used_gb") and st.get("ram_total_gb"):
        ram_txt = (f"  ·  RAM {st['ram_used_gb']:.1f}/"
                   f"{st['ram_total_gb']:.0f} GB")
    temp_txt = (f"TEMPS  CPU {_fmt(cpu_t, '°C')}  ·  GPU {_fmt(gpu_t, '°C')}"
                + ram_txt)
    hot = (cpu_t or 0) > 85 or (gpu_t or 0) > 83
    theme.text(surface, temp_txt, (x + 16, y + h - 42), size=12,
               color=theme.RED if hot else theme.DIM_CYAN, ui=True, alpha=alpha)
    model = st["model"] or "n/a"
    theme.text(surface, f"CORE MODEL  {model}", (x + 16, y + h - 24), size=12,
               color=theme.GREY, ui=True, alpha=alpha)


# --- right lower: top processes (mini task manager) -------------------------------
def processes(surface, rect, procs, alpha=255):
    """`procs` is [(name, cpu_pct), ...] — top 5 by CPU, task-manager style."""
    x, y, w, h = rect
    theme.panel(surface, rect, fill=theme.CARD_FILL_DARK, alpha=alpha)
    theme.sweep_line(surface, rect, time.time(), speed=18.0)
    theme.text(surface, "PROCESSES", (x + 14, y + 8), size=13, color=theme.CYAN,
               bold=True, ui=True, alpha=alpha)
    if not procs:
        theme.text(surface, "scanning...", (x + 14, y + 34), size=12,
                   color=theme.FAINT_CYAN, ui=True, alpha=alpha)
        return
    row_y = y + 32
    name_w = int(w * 0.46)
    bar_x = x + 14 + name_w
    bar_w = w - name_w - 76
    for name, cpu in procs[:5]:
        if row_y + 22 > y + h:
            break
        label = name if len(name) <= 22 else name[:21] + "…"
        theme.text(surface, label, (x + 14, row_y), size=13, color=theme.WHITE,
                   alpha=alpha)
        theme.bar(surface, (bar_x, row_y + 4, max(20, bar_w), 8),
                  min(1.0, cpu / 100.0), alpha=alpha)
        theme.text(surface, f"{cpu:.1f}%", (x + w - 14, row_y), size=13,
                   color=theme.CYAN, right=True, alpha=alpha)
        row_y += 24


# --- right middle: AGENT TASKS board (replaces the decorative radar) --------------
_TASK_COL = {"running": theme.CYAN, "done": theme.HUD_GREEN,
             "failed": theme.RED, "queued": theme.DIM_CYAN,
             "wrapping": theme.AMBER}


def tasks(surface, rect, task_list, alpha=255):
    """Live task board: one row + progress bar per spoken task.
    Each task: {"label": str, "pct": 0-100, "status": running|done|failed|...}."""
    x, y, w, h = rect
    theme.panel(surface, rect, fill=theme.CARD_FILL_DARK, glow_border=True,
                alpha=alpha)
    theme.sweep_line(surface, rect, time.time(), speed=20.0)
    theme.text(surface, "AGENT TASKS", (x + 14, y + 10), size=13,
               color=theme.CYAN, bold=True, ui=True, alpha=alpha)
    if not task_list:
        theme.text(surface, "no active tasks — just ask, sir",
                   (x + 14, y + 38), size=12, color=theme.FAINT_CYAN,
                   ui=True, alpha=alpha)
        return
    row_y = y + 34
    f = theme.ui_font(13)
    for t in task_list[-5:]:
        if row_y + 34 > y + h:
            break
        col = _TASK_COL.get(t.get("status", "running"), theme.CYAN)
        label = t.get("label", "?")
        if f.size(label)[0] > w - 90:
            while label and f.size(label + "…")[0] > w - 90:
                label = label[:-1]
            label += "…"
        theme.text(surface, label, (x + 14, row_y), size=13, color=theme.WHITE,
                   ui=True, alpha=alpha)
        theme.text(surface, t.get("status", ""), (x + w - 14, row_y), size=11,
                   color=col, right=True, ui=True, alpha=alpha)
        theme.bar(surface, (x + 14, row_y + 18, w - 28, 7),
                  (t.get("pct") or 0) / 100.0, color=col, alpha=alpha)
        row_y += 34


# --- bottom dock: badge + mic + waveform + objective ------------------------------
_STATE_COL = {
    state_bus.IDLE: theme.DIM_CYAN,
    state_bus.LISTENING: theme.CYAN,
    state_bus.THINKING: theme.AMBER,
    state_bus.SPEAKING: theme.CYAN_HI,
}


def dock(surface, rect, st, samples, now, alpha=255):
    x, y, w, h = rect
    theme.panel(surface, rect, glow_border=True, radius=16, alpha=alpha)
    state = st["state"]
    col = _STATE_COL.get(state, theme.CYAN)

    # left: state dot + badge
    pulse = 0.5 + 0.5 * math.sin(now * 3.0)
    dot_r = 6 + int(2 * pulse)
    pygame.draw.circle(surface, col, (x + 28, y + h // 2), dot_r)
    g = theme.glow_sprite(16, col, 70)
    surface.blit(g, (x + 28 - 16, y + h // 2 - 16),
                 special_flags=pygame.BLEND_ADD)
    theme.text(surface, state_bus.badge_text(state), (x + 46, y + h // 2 - 10),
               size=17, color=col, bold=True, ui=True, alpha=alpha)

    # mic icon: circle + arcs, radius pulses with the live level
    mic_x = x + int(w * 0.30)
    mic_y = y + h // 2
    lvl = st["mic_level"]
    pygame.draw.circle(surface, col, (mic_x, mic_y), 5 + int(4 * lvl))
    for i in range(1, 4):
        a_r = 10 + i * 6 + int(6 * lvl)
        arc_col = col if lvl * 3 >= i else theme.GRID
        pygame.draw.arc(surface, arc_col,
                        (mic_x - a_r, mic_y - a_r, a_r * 2, a_r * 2),
                        -0.7, 0.7, 2)

    # center: live waveform
    wx = x + int(w * 0.36)
    ww = int(w * 0.36)
    mid = y + h // 2
    n = len(samples)
    if n >= 2:
        step = ww / (n - 1)
        amp = h * 0.34
        pts = [(wx + i * step, mid - s_ * amp) for i, s_ in enumerate(samples)]
        pygame.draw.lines(surface, col, False, pts, 2)
    else:
        pygame.draw.line(surface, theme.FAINT_CYAN, (wx, mid), (wx + ww, mid), 1)

    # right: objective slim bar
    obj = st.get("objective") or {"label": "STANDBY", "pct": 100}
    label, pct = obj.get("label", "STANDBY"), obj.get("pct", 100)
    ox = x + int(w * 0.76)
    ow = int(w * 0.21)
    theme.text(surface, "OBJECTIVE", (ox, y + 12), size=11, color=theme.GREY,
               ui=True, alpha=alpha)
    theme.text(surface, label, (ox, y + 26), size=13, color=theme.WHITE,
               bold=True, ui=True, alpha=alpha)
    theme.bar(surface, (ox, y + h - 22, ow, 8), pct / 100.0,
              color=theme.CYAN, alpha=alpha)
    theme.text(surface, f"{pct}%", (ox + ow + 6, y + h - 26), size=12,
               color=theme.CYAN, alpha=alpha)


# --- center conversation pop text (current turn, fading in) -----------------------
def conversation(surface, rect, st, fade, alpha=255):
    """Pop text for the CURRENT exchange only — shown while Jarvis is working
    or speaking (plus a short linger handled by the caller via `fade`). The
    permanent record lives in the COMM LOG; keeping this up forever made the
    same exchange appear 'repeated' on screen."""
    if st["state"] not in (state_bus.THINKING, state_bus.SPEAKING):
        return
    x, y, w, h = rect
    a = int(min(alpha, 255 * fade))

    def _fit(text, f):
        """Clip to the rect width with an ellipsis (long replies were running
        off both edges of the screen)."""
        if f.size(text)[0] <= w:
            return text
        while text and f.size(text + "…")[0] > w:
            text = text[:-1]
        return text + "…"

    if st["user_text"]:
        f = theme.ui_font(20)
        s = f.render(_fit(st["user_text"], f), True, theme.GREY)
        s.set_alpha(a)
        surface.blit(s, (x + w // 2 - s.get_width() // 2, y))
    if st["jarvis_text"]:
        f = theme.ui_font(22, bold=True)
        s = f.render(_fit(st["jarvis_text"], f), True, theme.CYAN_HI)
        s.set_alpha(a)
        surface.blit(s, (x + w // 2 - s.get_width() // 2, y + 30))


def link_lost(surface, W, H):
    theme.glow_text(surface, "LINK LOST", (W // 2, H // 2 - 20), size=44,
                    color=theme.RED, glow=theme.RED, center=True)
    theme.text(surface, "waiting for voice stack...", (W // 2, H // 2 + 30),
               size=16, color=theme.AMBER, center=True, ui=True)
