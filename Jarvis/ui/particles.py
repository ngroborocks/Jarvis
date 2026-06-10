"""
The particle sphere — centerpiece of the HUD.

~N points on a unit sphere (even Fibonacci distribution), continuously rotated,
projected to 2D. Behaviour is driven by the live state PLUS two real continuous
signals from the state file: mic_level (0..1) and tokens_per_sec.

  idle       tight & calm, slow drift, gentle breathe.
  listening  pulse/expand with REAL mic_level (louder = bigger).
  thinking   turbulent/spiky — per-point jitter/noise; faster spin.
  speaking   pulse with REAL TTS amplitude (also arrives as mic_level).

Rotation speed also scales with real tokens_per_sec during thinking/speaking, so
a fast answer visibly spins faster. State parameters are eased (~0.3s) so the
sphere never snaps between states.

Concentric rotating ring outlines + a faint radial grid sit behind it.
Imported only by the overlay process, so pygame at module top is fine.
"""

import math
import random

import pygame

from ui import state_bus
from ui import theme

# Per-state targets: (spin rad/s, breathe speed, breathe amp, jitter px, brightness)
_TARGET = {
    state_bus.IDLE:      (0.22, 1.2, 0.035, 0.0, 0.55),
    state_bus.LISTENING: (0.55, 3.0, 0.110, 0.0, 0.85),
    state_bus.THINKING:  (1.20, 5.0, 0.060, 6.0, 0.85),
    state_bus.SPEAKING:  (0.80, 6.0, 0.130, 1.5, 1.00),
}
_EASE = 6.0          # higher = snappier easing toward the target (~0.3s settle)


def _fibonacci_sphere(n: int):
    pts = []
    golden = math.pi * (3.0 - math.sqrt(5.0))
    for i in range(n):
        y = 1.0 - (i / float(n - 1)) * 2.0
        r = math.sqrt(max(0.0, 1.0 - y * y))
        theta = golden * i
        pts.append((math.cos(theta) * r, y, math.sin(theta) * r))
    return pts


class ParticleSphere:
    def __init__(self, count: int = 2000, radius: int = 200):
        self.points = _fibonacci_sphere(count)
        # static per-point phase so jitter looks organic, not uniform
        self.phase = [random.random() * math.tau for _ in range(count)]
        self.base_radius = radius
        self.ay = self.ax = 0.0
        self.t = 0.0
        self.ring_a = [0.0, 1.0, 2.0]
        # eased live parameters
        self.spin = self.breathe_spd = self.breathe_amp = self.jitter = 0.0
        self.bright = 0.55

    def _ease_toward(self, state, tokens_per_sec, dt):
        spin, bspd, bamp, jit, br = _TARGET.get(state, _TARGET[state_bus.IDLE])
        # token throughput speeds up the spin during active states
        if state in (state_bus.THINKING, state_bus.SPEAKING) and tokens_per_sec:
            spin += min(tokens_per_sec / 40.0, 1.5)
        k = min(1.0, _EASE * dt)
        self.spin += (spin - self.spin) * k
        self.breathe_spd += (bspd - self.breathe_spd) * k
        self.breathe_amp += (bamp - self.breathe_amp) * k
        self.jitter += (jit - self.jitter) * k
        self.bright += (br - self.bright) * k

    def update(self, dt, state, mic_level=0.0, tokens_per_sec=0.0):
        self._ease_toward(state, tokens_per_sec, dt)
        self.ay += self.spin * dt
        self.ax += self.spin * 0.35 * dt
        self.t += self.breathe_spd * dt
        for i in range(len(self.ring_a)):
            self.ring_a[i] += (0.3 + 0.2 * i) * dt
        self._mic = max(0.0, min(1.0, mic_level))

    def draw(self, surface, center, state):
        cx, cy = center
        # live radius: base breathe + mic-driven expansion during listen/speak
        breathe = 1.0 + self.breathe_amp * math.sin(self.t)
        mic_boost = 1.0 + 0.35 * self._mic if state in (
            state_bus.LISTENING, state_bus.SPEAKING) else 1.0
        radius = self.base_radius * breathe * mic_boost

        self._draw_back_grid(surface, center, radius)

        cosy, siny = math.cos(self.ay), math.sin(self.ay)
        cosx, sinx = math.cos(self.ax), math.sin(self.ax)
        jit = self.jitter
        for idx, (x, y, z) in enumerate(self.points):
            x1 = x * cosy + z * siny
            z1 = -x * siny + z * cosy
            y1 = y * cosx - z1 * sinx
            z2 = y * sinx + z1 * cosx
            depth = (z2 + 1.6) / 2.6
            px = cx + x1 * radius
            py = cy + y1 * radius
            if jit > 0.2:
                j = jit * (0.5 + 0.5 * math.sin(self.t * 2.0 + self.phase[idx]))
                px += (self.phase[idx] - math.pi) / math.pi * j
                py += math.sin(self.phase[idx] * 3.0) * j
            shade = max(0.0, min(1.0, depth * self.bright))
            col = (int(0 * shade), int(255 * shade), int(255 * shade))
            size = max(1, int(2.4 * depth))
            pygame.draw.circle(surface, col, (int(px), int(py)), size)

        self._draw_rings(surface, center, radius)
        self._draw_core_glow(surface, center, radius)

    def _draw_back_grid(self, surface, center, radius):
        cx, cy = center
        for rr in range(1, 5):
            pygame.draw.circle(surface, theme.GRID, (cx, cy), int(radius * rr / 3), 1)

    def _draw_rings(self, surface, center, radius):
        cx, cy = center
        for i, a in enumerate(self.ring_a):
            rr = radius * (1.25 + 0.18 * i)
            rect = pygame.Rect(0, 0, int(rr * 2), int(rr * 2 * (0.32 + 0.12 * i)))
            rect.center = (cx, cy)
            ring = pygame.Surface((rect.w + 4, rect.h + 4), pygame.SRCALPHA)
            pygame.draw.ellipse(ring, (0, 180, 200, 90), (2, 2, rect.w, rect.h), 1)
            rot = pygame.transform.rotate(ring, math.degrees(a) * (1 if i % 2 else -1))
            surface.blit(rot, rot.get_rect(center=(cx, cy)))

    def _draw_core_glow(self, surface, center, radius):
        cx, cy = center
        gr = int(radius * 0.55)
        glow = pygame.Surface((gr * 2, gr * 2), pygame.SRCALPHA)
        pygame.draw.circle(glow, (0, 255, 255, int(45 * self.bright)), (gr, gr), gr)
        surface.blit(glow, (cx - gr, cy - gr))
