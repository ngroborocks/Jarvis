"""
The holographic core — centerpiece of the HUD (Phase 5 v3, "neutron star" pass).

Three nested systems, all driven by live state + two real continuous signals
(mic_level 0..1 and tokens_per_sec):

  NUCLEUS   dense white-hot center: layered additive bloom + a tight cluster of
            bright particles, pulsing with the breathe cycle.
  SHELLS    two counter-rotating Fibonacci particle shells (outer cyan, inner
            hotter and faster) — the "sphere floating in air".
  ORBITS    three tilted elliptical electron rings, each with a glowing dot
            traveling along it (atom look). Ring tilt precesses slowly.

  idle       calm drift, gentle breathe.
  listening  pulse/expand with REAL mic_level (louder = bigger).
  thinking   turbulent — per-point jitter, fast spin, orbits accelerate.
  speaking   pulse with REAL TTS amplitude (arrives as mic_level).

Rotation also scales with real tokens_per_sec during thinking/speaking, so a
fast answer visibly spins faster. All parameters ease (~0.25s) between states.
Imported only by the overlay process, so pygame at module top is fine.
"""

import math
import random

import pygame

from ui import state_bus
from ui import theme

# Per-state targets: (spin rad/s, breathe speed, breathe amp, jitter px, brightness)
_TARGET = {
    state_bus.IDLE:      (0.45, 1.2, 0.040, 0.0, 0.60),
    state_bus.LISTENING: (0.95, 3.0, 0.110, 0.0, 0.90),
    state_bus.THINKING:  (2.00, 5.0, 0.060, 7.0, 0.95),
    state_bus.SPEAKING:  (1.40, 6.0, 0.130, 1.5, 1.00),
}
_EASE = 7.0          # higher = snappier easing toward the target (~0.25s settle)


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
        # outer shell gets ~70% of the particle budget, inner shell ~25%,
        # nucleus cluster ~5%
        n_outer = max(60, int(count * 0.70))
        n_inner = max(30, int(count * 0.25))
        n_core = max(16, int(count * 0.05))
        self.outer = _fibonacci_sphere(n_outer)
        self.inner = _fibonacci_sphere(n_inner)
        # nucleus: random points inside a small ball (denser toward center)
        self.core = []
        for _ in range(n_core):
            v = (random.gauss(0, 0.45), random.gauss(0, 0.45), random.gauss(0, 0.45))
            m = max(1e-6, math.hypot(*v))
            r = min(1.0, abs(random.gauss(0, 0.5)))
            self.core.append((v[0] / m * r, v[1] / m * r, v[2] / m * r))
        self.phase = [random.random() * math.tau for _ in range(n_outer)]
        self.base_radius = radius
        self.ay = self.ax = 0.0
        self.t = 0.0
        # electron orbit rings: (tilt offset, eccentricity, dot phase)
        self.orbits = [(0.0, 0.36, 0.0), (math.tau / 3, 0.30, 2.1),
                       (2 * math.tau / 3, 0.42, 4.2)]
        self.orbit_a = 0.0                 # shared orbital sweep angle
        self.precess = 0.0                 # slow tilt precession
        # eased live parameters
        self.spin = self.breathe_spd = self.breathe_amp = self.jitter = 0.0
        self.bright = 0.6
        self._mic = 0.0

    def _ease_toward(self, state, tokens_per_sec, dt):
        spin, bspd, bamp, jit, br = _TARGET.get(state, _TARGET[state_bus.IDLE])
        # token throughput speeds up the spin during active states
        if state in (state_bus.THINKING, state_bus.SPEAKING) and tokens_per_sec:
            spin += min(tokens_per_sec / 30.0, 2.0)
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
        self.orbit_a += (1.6 + self.spin * 1.2) * dt     # electrons outrun the shell
        self.precess += 0.18 * dt
        self._mic = max(0.0, min(1.0, mic_level))

    # ------------------------------------------------------------------ draw --
    def draw(self, surface, center, state):
        cx, cy = center
        breathe = 1.0 + self.breathe_amp * math.sin(self.t)
        mic_boost = 1.0 + 0.35 * self._mic if state in (
            state_bus.LISTENING, state_bus.SPEAKING) else 1.0
        radius = self.base_radius * breathe * mic_boost

        self._draw_back_grid(surface, center, radius)
        self._draw_halo(surface, center, radius)         # under the particles
        self._draw_membrane(surface, center, radius)     # cell-wall rim
        self._draw_shell(surface, center, self.outer, radius,
                         self.ay, self.ax, hot=False)
        self._draw_shell(surface, center, self.inner, radius * 0.55,
                         -self.ay * 1.5, -self.ax * 1.2, hot=True)
        self._draw_nucleus(surface, center, radius)
        self._draw_orbits(surface, center, radius)

    def _draw_shell(self, surface, center, points, radius, ay, ax, hot):
        cx, cy = center
        cosy, siny = math.cos(ay), math.sin(ay)
        cosx, sinx = math.cos(ax), math.sin(ax)
        jit = self.jitter
        n_phase = len(self.phase)
        for idx, (x, y, z) in enumerate(points):
            x1 = x * cosy + z * siny
            z1 = -x * siny + z * cosy
            y1 = y * cosx - z1 * sinx
            z2 = y * sinx + z1 * cosx
            depth = (z2 + 1.6) / 2.6
            px = cx + x1 * radius
            py = cy + y1 * radius
            if jit > 0.2:
                ph = self.phase[idx % n_phase]
                j = jit * (0.5 + 0.5 * math.sin(self.t * 2.0 + ph))
                px += (ph - math.pi) / math.pi * j
                py += math.sin(ph * 3.0) * j
            shade = max(0.0, min(1.0, depth * self.bright))
            if hot:
                # inner shell runs hotter: white-cyan throughout
                col = (int(150 * shade), int(255 * shade), int(255 * shade))
            elif depth > 0.80:
                blend = (depth - 0.80) / 0.20
                col = (int(170 * blend * shade), int(255 * shade), int(255 * shade))
            else:
                col = (0, int(235 * shade), int(255 * shade))
            size = max(1, int(2.4 * depth))
            pygame.draw.circle(surface, col, (int(px), int(py)), size)

    # Scaled-glow cache: smoothscale from the master is high quality but costs
    # ~1-2ms — doing it 4x per frame was choppiness root cause #2; 2px radius
    # buckets make the scale run once per size. Masters are built ONCE PER
    # COLOR at full alpha (review finding: keying 512px masters by eased alpha
    # buckets rebuilt ~15ms gradients mid-animation and leaked tens of MB);
    # brightness is applied at cache time by multiplying RGB on the small copy.
    _scaled_cache: dict = {}

    @classmethod
    def _blit_glow(cls, surface, center, radius, color, alpha):
        r = max(4, int(radius) // 2 * 2)
        a = max(8, min(255, int(alpha) // 8 * 8))
        key = (r, color, a)
        s = cls._scaled_cache.get(key)
        if s is None:
            if len(cls._scaled_cache) > 128:
                cls._scaled_cache.clear()
            base = theme.glow_sprite(320, color, 255)    # one master per color
            s = pygame.transform.smoothscale(base, (r * 2, r * 2))
            if a < 250:
                s = s.copy()
                s.fill((a, a, a, 255), special_flags=pygame.BLEND_RGBA_MULT)
            cls._scaled_cache[key] = s
        surface.blit(s, (center[0] - r, center[1] - r),
                     special_flags=pygame.BLEND_ADD)

    def _draw_nucleus(self, surface, center, radius):
        cx, cy = center
        # tight white-hot core bloom (two smooth-scaled additive halos)
        self._blit_glow(surface, center, radius * 0.30, (190, 255, 255),
                        130 * self.bright)
        self._blit_glow(surface, center, radius * 0.12, (255, 255, 255),
                        170 * self.bright)
        # nucleus particle cluster, shimmering
        nr = radius * 0.22
        for i, (x, y, z) in enumerate(self.core):
            tw = 0.6 + 0.4 * math.sin(self.t * 3.0 + i * 1.7)
            v = int(255 * min(1.0, self.bright * tw))
            px = cx + x * nr
            py = cy + y * nr
            pygame.draw.circle(surface, (v, v, v), (int(px), int(py)), 1)

    def _draw_orbits(self, surface, center, radius):
        """Three tilted elliptical electron paths with a traveling glow dot each.
        Dots and paths computed analytically — no per-frame surface rotation."""
        cx, cy = center
        for k, (tilt0, ecc, dot_phase) in enumerate(self.orbits):
            tilt = tilt0 + self.precess * (1 if k % 2 else -1)
            a = radius * (1.30 + 0.14 * k)               # semi-major
            b = a * ecc                                   # semi-minor (tilted disc)
            ct, st_ = math.cos(tilt), math.sin(tilt)
            # path: polyline around the ellipse, alpha-faded
            pts = []
            for i in range(49):
                t = math.tau * i / 48
                ex, ey = a * math.cos(t), b * math.sin(t)
                pts.append((cx + ex * ct - ey * st_, cy + ex * st_ + ey * ct))
            pygame.draw.aalines(surface, (0, 110, 130), True, pts)
            # electron dot + short comet trail
            base = self.orbit_a * (1.0 + 0.21 * k) + dot_phase
            for j in range(5):                            # j=0 head, then trail
                t = base - j * 0.10
                ex, ey = a * math.cos(t), b * math.sin(t)
                dx = cx + ex * ct - ey * st_
                dy = cy + ex * st_ + ey * ct
                if j == 0:
                    g = theme.glow_sprite(10, (170, 255, 255), 120)
                    surface.blit(g, (int(dx) - 10, int(dy) - 10),
                                 special_flags=pygame.BLEND_ADD)
                    pygame.draw.circle(surface, (235, 255, 255),
                                       (int(dx), int(dy)), 3)
                else:
                    v = max(40, 160 - j * 35)
                    pygame.draw.circle(surface, (0, v, int(v * 1.15)),
                                       (int(dx), int(dy)), max(1, 3 - j))

    def _draw_halo(self, surface, center, radius):
        """Wide soft cyan corona behind everything (smooth-scaled)."""
        self._blit_glow(surface, center, radius * 1.05, (0, 235, 255),
                        55 * self.bright)

    def _draw_membrane(self, surface, center, radius):
        """Thin bright rim at the sphere boundary — the 'cell wall'. Two
        antialiased circles + a faint outer echo, pulsing gently."""
        cx, cy = center
        pulse = 0.75 + 0.25 * math.sin(self.t * 0.9)
        r = int(radius)
        s = pygame.Surface((r * 2 + 8, r * 2 + 8), pygame.SRCALPHA)
        c = (0, 240, 255)
        pygame.draw.circle(s, (*c, int(90 * self.bright * pulse)),
                           (r + 4, r + 4), r, 2)
        pygame.draw.circle(s, (*c, int(30 * self.bright * pulse)),
                           (r + 4, r + 4), min(r + 3, r * 2), 1)
        surface.blit(s, (cx - r - 4, cy - r - 4),
                     special_flags=pygame.BLEND_ADD)

    def _draw_back_grid(self, surface, center, radius):
        cx, cy = center
        for rr in range(1, 4):
            pygame.draw.circle(surface, theme.GRID, (cx, cy), int(radius * rr / 3), 1)
