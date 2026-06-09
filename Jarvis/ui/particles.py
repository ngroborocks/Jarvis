"""
The cyan particle sphere — the centerpiece of the overlay.

N points are fixed on a unit sphere (even Fibonacci distribution), rotated each
frame, projected to 2D, and drawn as glowing cyan dots. The sphere's radius
"breathes" and its rotation speed changes with Jarvis's state:

  idle       slow drift, gentle breathe
  listening  faster spin, quicker/larger pulse (it's paying attention)
  thinking   fast jittery spin (working)
  speaking   pulse reacts in time, brightest

Pure math + pygame draws; no numpy required (keeps the overlay's dependency to
just pygame). ~600 points renders comfortably at 60fps.
"""

import math

from ui import state_bus

# State -> (rotation speed rad/s, breathe speed, breathe amplitude, brightness 0-1)
_TUNE = {
    state_bus.IDLE:      (0.25, 1.2, 0.04, 0.55),
    state_bus.LISTENING: (0.60, 3.0, 0.10, 0.85),
    state_bus.THINKING:  (1.30, 5.0, 0.07, 0.80),
    state_bus.SPEAKING:  (0.80, 6.5, 0.14, 1.00),
}

CYAN = (0, 255, 255)


def _fibonacci_sphere(n: int):
    """Return n roughly-even (x, y, z) unit vectors on a sphere."""
    pts = []
    golden = math.pi * (3.0 - math.sqrt(5.0))      # golden angle
    for i in range(n):
        y = 1.0 - (i / float(n - 1)) * 2.0          # y from 1 to -1
        r = math.sqrt(max(0.0, 1.0 - y * y))
        theta = golden * i
        pts.append((math.cos(theta) * r, y, math.sin(theta) * r))
    return pts


class ParticleSphere:
    def __init__(self, count: int = 600, radius: int = 170):
        self.points = _fibonacci_sphere(count)
        self.base_radius = radius
        self.ay = 0.0                                # accumulated yaw
        self.ax = 0.0                                # accumulated pitch
        self.t = 0.0                                 # time accumulator for breathe

    def update(self, dt: float, state: str) -> None:
        spin, breathe_spd, _amp, _b = _TUNE.get(state, _TUNE[state_bus.IDLE])
        self.ay += spin * dt
        self.ax += spin * 0.35 * dt                  # slight pitch for depth
        self.t += breathe_spd * dt

    def draw(self, surface, center, state: str) -> None:
        import pygame

        _spin, _bspd, amp, bright = _TUNE.get(state, _TUNE[state_bus.IDLE])
        breathe = 1.0 + amp * math.sin(self.t)
        radius = self.base_radius * breathe
        cx, cy = center

        cosy, siny = math.cos(self.ay), math.sin(self.ay)
        cosx, sinx = math.cos(self.ax), math.sin(self.ax)

        for (x, y, z) in self.points:
            # rotate around Y then X
            x1 = x * cosy + z * siny
            z1 = -x * siny + z * cosy
            y1 = y * cosx - z1 * sinx
            z2 = y * sinx + z1 * cosx

            # simple perspective: closer points (z2 -> +1) are bigger/brighter
            depth = (z2 + 1.6) / 2.6                  # ~0.23..1.0
            px = cx + x1 * radius
            py = cy + y1 * radius

            shade = max(0.0, min(1.0, depth * bright))
            col = (int(CYAN[0] * shade), int(CYAN[1] * shade), int(CYAN[2] * shade))
            size = max(1, int(2.6 * depth))
            pygame.draw.circle(surface, col, (int(px), int(py)), size)

        # faint core glow so the sphere reads as a solid orb, not just dots
        glow_r = int(radius * 0.5)
        glow = pygame.Surface((glow_r * 2, glow_r * 2), pygame.SRCALPHA)
        alpha = int(40 * bright)
        pygame.draw.circle(glow, (0, 255, 255, alpha), (glow_r, glow_r), glow_r)
        surface.blit(glow, (cx - glow_r, cy - glow_r))
