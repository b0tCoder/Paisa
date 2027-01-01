```python
#!/usr/bin/env python3
"""
60fps Satisfying Physics & Musical Loop YouTube Shorts Generator (1080x1920).

Simulates a glowing neon ball bouncing inside 5 concentric rotating rings with
small gaps using headless pygame + pymunk, synthesizes a frame-exact stereo
piano/bell melody + bass-boom shatter SFX in numpy/wave, and muxes into
output.mp4 (30-45s) via ffmpeg.
"""

from __future__ import annotations

import os

# Must be configured before importing pygame for headless Linux / CI runners.
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

import json
import math
import random
import subprocess
import sys
import tempfile
import wave
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pygame
import pymunk

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
WIDTH = 1080
HEIGHT = 1920
FPS = 60
SUBSTEPS = 8

MIN_DURATION = 30.0
MAX_DURATION = 45.0
OUTRO_AFTER_ESCAPE = 3.2

SAMPLE_RATE = 44100
OUTPUT_MP4 = Path(os.environ.get("OUTPUT_PATH", "output.mp4"))
META_JSON = Path(os.environ.get("META_PATH", "video_meta.json"))

HOOK_TEXT = "Will it escape all 5 rings before the song ends? 👀"

CENTER_X = WIDTH / 2.0
CENTER_Y = HEIGHT / 2.0 + 70.0

BALL_RADIUS = 19.0
GRAVITY = 1480.0
MIN_BALL_SPEED = 480.0
MAX_BALL_SPEED = 1140.0
SPEED_BOOST_ON_HIT = 1.016
HIT_COOLDOWN_SEC = 0.048

COLLISION_BALL = 1
COLLISION_RING = 2

RING_RADII = [145.0, 220.0, 295.0, 370.0, 445.0]
RING_THICKNESS = 10.0
RING_SEGMENTS = 72
# Gap angles (degrees) tuned so the ball bounces rhythmically before escaping.
RING_GAP_DEGREES = [42.0, 38.0, 34.0, 31.0, 29.0]
RING_ANGULAR_SPEEDS = [1.08, -0.94, 0.82, -0.72, 0.64]

NEON_PALETTE: List[Tuple[int, int, int]] = [
    (0, 245, 255),    # Electric Cyan
    (255, 45, 180),   # Hot Magenta
    (95, 255, 120),   # Neon Lime
    (255, 200, 35),   # Solar Gold
    (165, 90, 255),   # Electric Violet
    (255, 95, 65),    # Neon Coral
    (55, 155, 255),   # Laser Blue
]

RING_COLORS: List[Tuple[int, int, int]] = [
    (0, 240, 255),
    (120, 110, 255),
    (255, 60, 200),
    (255, 165, 40),
    (80, 255, 145),
]

# ---------------------------------------------------------------------------
# Recognizable Public-Domain Melodies (MIDI note numbers)
# ---------------------------------------------------------------------------
NOTE_MAP: Dict[str, int] = {
    "C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4,
    "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8, "A": 9,
    "A#": 10, "Bb": 10, "B": 11,
}


def note_to_freq(note_name: str) -> float:
    """Convert scientific pitch notation (e.g. 'E5', 'D#5') to Hz."""
    if len(note_name) >= 2 and note_name[1] in ("#", "b"):
        pitch, octave = note_name[:2], int(note_name[2:])
    else:
        pitch, octave = note_name[0], int(note_name[1:])
    midi = (octave + 1) * 12 + NOTE_MAP[pitch]
    return 440.0 * (2.0 ** ((midi - 69) / 12.0))


MELODIES: List[Tuple[str, List[str]]] = [
    (
        "Für Elise",
        [
            "E5", "D#5", "E5", "D#5", "E5", "B4", "D5", "C5", "A4",
            "C4", "E4", "A4", "B4", "E4", "G#4", "B4", "C5",
            "E4", "E5", "D#5", "E5", "D#5", "E5", "B4", "D5", "C5", "A4",
            "C4", "E4", "A4", "B4", "E4", "C5", "B4", "A4",
            "B4", "C5", "D5", "E5", "G4", "F5", "E5", "D5",
            "F4", "E5", "D5", "C5", "E4", "D5", "C5", "B4",
        ],
    ),
    (
        "Canon in D",
        [
            "F#5", "E5", "D5", "C#5", "B4", "A4", "B4", "C#5",
            "D5", "F#5", "A5", "G5", "F#5", "D5", "F#5", "E5",
            "D5", "B4", "D5", "A5", "G5", "B5", "A5", "G5",
            "F#5", "D5", "E5", "C#5", "D5", "F#5", "A5", "A4",
            "B4", "G4", "A4", "F#4", "D4", "D5", "D5", "C#5",
        ],
    ),
    (
        "Turkish March",
        [
            "B4", "A4", "G#4", "A4", "C5", "D5", "C5", "B4", "C5", "E5",
            "F5", "E5", "D#5", "E5", "B5", "A5", "G#5", "A5", "B5", "A5",
            "G#5", "A5", "C6", "A5", "C6", "G5", "A5", "B5", "A5", "G5",
            "A5", "B5", "A5", "G5", "F#5", "E5",
        ],
    ),
    (
        "Carol of the Bells",
        [
            "Bb4", "A4", "Bb4", "G4", "Bb4", "A4", "Bb4", "G4",
            "Bb4", "A4", "Bb4", "G4", "Bb4", "A4", "Bb4", "G4",
            "D5", "C5", "D5", "Bb4", "D5", "C5", "D5", "Bb4",
            "G5", "G5", "G5", "F5", "Eb5", "D5", "D5", "D5", "C5", "Bb4",
            "C5", "C5", "C5", "D5", "C5", "Bb4", "A4", "Bb4", "G4",
        ],
    ),
    (
        "Ode to Joy",
        [
            "E5", "E5", "F5", "G5", "G5", "F5", "E5", "D5",
            "C5", "C5", "D5", "E5", "E5", "D5", "D5",
            "E5", "E5", "F5", "G5", "G5", "F5", "E5", "D5",
            "C5", "C5", "D5", "E5", "D5", "C5", "C5",
            "D5", "D5", "E5", "C5", "D5", "E5", "F5", "E5", "C5",
            "D5", "E5", "F5", "E5", "D5", "C5", "D5", "G4",
        ],
    ),
]


# ---------------------------------------------------------------------------
# Data Structures
# ---------------------------------------------------------------------------
@dataclass
class AudioEvent:
    time_sec: float
    kind: str  # "note", "boom", "finale"
    freq: float = 440.0
    pan: float = 0.0  # -1.0 (left) to +1.0 (right)
    velocity: float = 1.0


@dataclass
class Particle:
    x: float
    y: float
    vx: float
    vy: float
    color: Tuple[int, int, int]
    radius: float
    life: float
    max_life: float
    gravity_scale: float = 0.35


@dataclass
class Shockwave:
    radius: float
    max_radius: float
    color: Tuple[int, int, int]
    life: float
    max_life: float


@dataclass
class Ring:
    index: int
    radius: float
    gap_rad: float
    angular_velocity: float
    color: Tuple[int, int, int]
    body: pymunk.Body
    shapes: List[pymunk.Segment] = field(default_factory=list)
    alive: bool = True
    flash: float = 0.0


# ---------------------------------------------------------------------------
# Audio Synthesizer (Warm Piano/Bell + Sub-Bass Boom + Stereo Reverb)
# ---------------------------------------------------------------------------
def synthesize_note(freq: float, velocity: float = 1.0, sr: int = SAMPLE_RATE) -> np.ndarray:
    """Synthesize a warm, shimmering electric-piano / celesta bell tone."""
    duration = float(np.clip(1.65 - (freq - 220.0) / 1400.0, 0.85, 1.75))
    n = int(sr * duration)
    t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float64)

    # Smooth percussive attack + warm two-stage exponential decay
    attack_len = max(1, int(sr * 0.0045))
    env = np.exp(-t * (2.6 + freq / 480.0)) * 0.72 + np.exp(-t * 11.5) * 0.28
    env[:attack_len] *= np.linspace(0.0, 1.0, attack_len)

    # Harmonic partials with subtle bell shimmer & slight upper detuning
    partials = [
        (1.000, 1.00, 1.0),
        (2.000, 0.42, 1.5),
        (3.002, 0.20, 2.3),
        (4.005, 0.10, 3.4),
        (5.012, 0.05, 4.8),
        (6.020, 0.025, 6.2),
    ]
    signal = np.zeros(n, dtype=np.float64)
    for mult, amp, decay_mult in partials:
        if freq * mult < sr * 0.45:
            p_env = np.exp(-t * (2.2 * decay_mult))
            signal += amp * p_env * np.sin(2.0 * np.pi * (freq * mult) * t)

    # Soft hammer transient for tactile crispness
    hammer = np.sin(2.0 * np.pi * (freq * 2.5) * t) * np.exp(-t * 85.0) * 0.14
    signal = (signal * env + hammer) * (0.34 * velocity)
    return signal


def synthesize_bass_boom(sr: int = SAMPLE_RATE) -> np.ndarray:
    """Synthesize a deep, satisfying sub-bass drop + glass shimmer for ring shatter."""
    duration = 0.85
    n = int(sr * duration)
    t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float64)

    # Pitch drop from 145 Hz down to 36 Hz
    f_start, f_end = 145.0, 36.0
    k = 7.5
    phase = 2.0 * np.pi * (f_end * t + ((f_start - f_end) / k) * (1.0 - np.exp(-k * t)))

    sub = np.sin(phase) * np.exp(-t * 4.2)
    punch = np.sin(2.0 * np.pi * 240.0 * t) * np.exp(-t * 42.0) * 0.45
    # Subtle crystalline shatter shimmer
    rng = np.random.default_rng(42)
    noise = rng.standard_normal(n)
    # Simple high-frequency tint via first difference
    shimmer = np.diff(noise, prepend=0.0) * np.exp(-t * 14.0) * 0.08

    attack = max(1, int(sr * 0.003))
    env = np.ones(n, dtype=np.float64)
    env[:attack] = np.linspace(0.0, 1.0, attack)

    boom = np.tanh((sub * 1.35 + punch) * 1.2) * 0.62 + shimmer
    return boom * env


def render_stereo_wav(
    events: List[AudioEvent],
    total_duration: float,
    wav_path: Path,
    sr: int = SAMPLE_RATE,
) -> None:
    """Mix all scheduled audio events into a frame-exact stereo 16-bit WAV file."""
    total_samples = int(round(total_duration * sr))
    left = np.zeros(total_samples, dtype=np.float64)
    right = np.zeros(total_samples, dtype=np.float64)

    note_cache: Dict[Tuple[float, float], np.ndarray] = {}
    boom_wave = synthesize_bass_boom(sr)

    for ev in events:
        start_idx = int(round(ev.time_sec * sr))
        if start_idx < 0 or start_idx >= total_samples:
            continue

        if ev.kind == "boom":
            clip = boom_wave
            pan = 0.0
        else:
            key = (round(ev.freq, 2), round(ev.velocity, 2))
            clip = note_cache.get(key)
            if clip is None:
                clip = synthesize_note(ev.freq, ev.velocity, sr)
                note_cache[key] = clip
            pan = float(np.clip(ev.pan, -0.75, 0.75))

        end_idx = min(total_samples, start_idx + len(clip))
        seg_len = end_idx - start_idx
        if seg_len <= 0:
            continue

        # Constant-power stereo panning
        angle = (pan + 1.0) * (math.pi / 4.0)
        gain_l = math.cos(angle)
        gain_r = math.sin(angle)
        left[start_idx:end_idx] += clip[:seg_len] * gain_l
        right[start_idx:end_idx] += clip[:seg_len] * gain_r

    # Subtle multi-tap stereo reverb for lush spaciousness
    taps = [
        (int(sr * 0.043), 0.16, 0.11),
        (int(sr * 0.089), 0.10, 0.14),
        (int(sr * 0.147), 0.07, 0.05),
    ]
    rev_l = left.copy()
    rev_r = right.copy()
    for delay, g_l, g_r in taps:
        if delay < total_samples:
            rev_l[delay:] += right[:-delay] * g_l
            rev_r[delay:] += left[:-delay] * g_r

    # Soft mastering limiter (tanh) + normalize to -1 dBFS
    stereo = np.stack([rev_l, rev_r], axis=1)
    peak = float(np.max(np.abs(stereo))) if stereo.size else 0.0
    if peak > 1e-6:
        stereo = np.tanh(stereo / max(peak * 0.78, 0.85))
        stereo /= max(float(np.max(np.abs(stereo))), 1e-6)
        stereo *= 0.89

    # Short 25ms fade-out at end to avoid clicks
    fade_len = min(int(sr * 0.025), total_samples)
    if fade_len > 1:
        fade = np.linspace(1.0, 0.0, fade_len)[:, None]
        stereo[-fade_len:] *= fade

    pcm = np.clip(stereo * 32767.0, -32768, 32767).astype(np.int16)

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


# ---------------------------------------------------------------------------
# Physics World Builder
# ---------------------------------------------------------------------------
def build_ring(
    space: pymunk.Space,
    index: int,
    radius: float,
    gap_deg: float,
    angular_velocity: float,
    initial_angle: float,
    color: Tuple[int, int, int],
) -> Ring:
    """Create a kinematic rotating ring with a single gap."""
    body = pymunk.Body(body_type=pymunk.Body.KINEMATIC)
    body.position = (CENTER_X, CENTER_Y)
    body.angle = initial_angle
    body.angular_velocity = angular_velocity

    gap_rad = math.radians(gap_deg)
    start_a = gap_rad / 2.0
    end_a = 2.0 * math.pi - gap_rad / 2.0
    step = (end_a - start_a) / RING_SEGMENTS

    shapes: List[pymunk.Segment] = []
    for i in range(RING_SEGMENTS):
        a0 = start_a + i * step
        a1 = start_a + (i + 1) * step
        p0 = (radius * math.cos(a0), radius * math.sin(a0))
        p1 = (radius * math.cos(a1), radius * math.sin(a1))
        seg = pymunk.Segment(body, p0, p1, RING_THICKNESS / 2.0)
        seg.elasticity = 1.0
        seg.friction = 0.0
        seg.collision_type = COLLISION_RING
        seg.ring_index = index  # type: ignore[attr-defined]
        shapes.append(seg)

    space.add(body, *shapes)
    return Ring(
        index=index,
        radius=radius,
        gap_rad=gap_rad,
        angular_velocity=angular_velocity,
        color=color,
        body=body,
        shapes=shapes,
    )


def create_simulation(seed: int):
    """Initialize a fresh pymunk space, ball, and 5 concentric rings."""
    rng = random.Random(seed)
    space = pymunk.Space()
    space.gravity = (0.0, GRAVITY)
    space.damping = 1.0

    moment = pymunk.moment_for_circle(1.0, 0.0, BALL_RADIUS)
    ball_body = pymunk.Body(1.0, moment)
    ball_body.position = (
        CENTER_X + rng.uniform(-24.0, 24.0),
        CENTER_Y - rng.uniform(18.0, 42.0),
    )
    launch_angle = rng.uniform(-0.75, 0.75)
    launch_speed = rng.uniform(500.0, 600.0)
    ball_body.velocity = (
        math.sin(launch_angle) * launch_speed,
        -math.cos(launch_angle) * launch_speed * 0.45,
    )

    ball_shape = pymunk.Circle(ball_body, BALL_RADIUS)
    ball_shape.elasticity = 1.0
    ball_shape.friction = 0.0
    ball_shape.collision_type = COLLISION_BALL
    space.add(ball_body, ball_shape)

    rings: List[Ring] = []
    for idx in range(5):
        init_angle = rng.uniform(0.0, 2.0 * math.pi)
        ang_vel = RING_ANGULAR_SPEEDS[idx] * rng.uniform(0.92, 1.08)
        ring = build_ring(
            space=space,
            index=idx,
            radius=RING_RADII[idx],
            gap_deg=RING_GAP_DEGREES[idx],
            angular_velocity=ang_vel,
            initial_angle=init_angle,
            color=RING_COLORS[idx],
        )
        rings.append(ring)

    return space, ball_body, ball_shape, rings


def attach_collision_callback(space: pymunk.Space, callback) -> None:
    """Attach post_solve collision handler (compatible with pymunk 6.x and 7.x)."""
    if hasattr(space, "on_collision"):
        space.on_collision(COLLISION_BALL, COLLISION_RING, post_solve=callback)
    else:
        handler = space.add_collision_handler(COLLISION_BALL, COLLISION_RING)
        handler.post_solve = callback


def find_engaging_seed(base_seed: int, max_trials: int = 36) -> Tuple[int, float]:
    """
    Fast headless physics pre-scan (no rendering) to select a seed whose
    pacing lands naturally in the 30-45s sweet spot with exciting ring escapes.
    """
    best_seed = base_seed
    best_score = -1e9
    best_duration = 36.0
    dt = 1.0 / (FPS * SUBSTEPS)

    for offset in range(max_trials):
        cand_seed = base_seed + offset * 7919
        space, ball_body, _, rings = create_simulation(cand_seed)
        last_hit = -1.0
        hits = 0
        escape_times: List[float] = []
        sim_t = 0.0

        def on_hit(arbiter, _space, _data=None):
            nonlocal last_hit, hits
            if sim_t - last_hit < HIT_COOLDOWN_SEC:
                return
            last_hit = sim_t
            hits += 1
            vx, vy = ball_body.velocity
            spd = math.hypot(vx, vy)
            new_spd = max(MIN_BALL_SPEED, min(MAX_BALL_SPEED, spd * SPEED_BOOST_ON_HIT))
            if spd > 1e-3:
                scale = new_spd / spd
                ball_body.velocity = (vx * scale, vy * scale)

        attach_collision_callback(space, on_hit)

        max_steps = int(MAX_DURATION * FPS * SUBSTEPS)
        final_dur = 38.0
        all_escaped_t: Optional[float] = None

        for _ in range(max_steps):
            space.step(dt)
            sim_t += dt

            # Keep ball energetic
            vx, vy = ball_body.velocity
            spd = math.hypot(vx, vy)
            if spd < MIN_BALL_SPEED * 0.72 and spd > 1e-3:
                s = (MIN_BALL_SPEED * 0.85) / spd
                ball_body.velocity = (vx * s, vy * s)

            dist = math.hypot(ball_body.position.x - CENTER_X, ball_body.position.y - CENTER_Y)
            for r in rings:
                if r.alive and dist > r.radius + BALL_RADIUS * 0.55:
                    r.alive = False
                    space.remove(r.body, *r.shapes)
                    escape_times.append(sim_t)

            if len(escape_times) == 5 and all_escaped_t is None:
                all_escaped_t = sim_t
                if all_escaped_t + OUTRO_AFTER_ESCAPE >= MIN_DURATION:
                    final_dur = min(MAX_DURATION, all_escaped_t + OUTRO_AFTER_ESCAPE)
                    break

        # Score candidate: strongly prefer all 5 escapes landing between 28s and 41s
        if all_escaped_t is not None and 27.5 <= all_escaped_t <= 41.5:
            score = 1000.0 - abs(all_escaped_t - 34.5) * 10.0 + min(hits, 140)
            dur = min(MAX_DURATION, max(MIN_DURATION, all_escaped_t + OUTRO_AFTER_ESCAPE))
        else:
            # Partial escape (3-4 rings) still builds suspense over 36-40s
            score = len(escape_times) * 120.0 + min(hits, 120) * 1.2
            if all_escaped_t is not None and all_escaped_t < 27.5:
                score -= (27.5 - all_escaped_t) * 25.0
            dur = 37.0

        if score > best_score:
            best_score = score
            best_seed = cand_seed
            best_duration = dur
            if score >= 1050.0:
                break

    return best_seed, float(np.clip(best_duration, MIN_DURATION, MAX_DURATION))


# ---------------------------------------------------------------------------
# Visual Helpers (Glow Textures, Vector Eyes Emoji, Background, HUD)
# ---------------------------------------------------------------------------
def make_radial_glow(radius: int, color: Tuple[int, int, int], alpha_peak: int = 180) -> pygame.Surface:
    """Create a smooth radial glow surface for additive blending."""
    size = radius * 2
    surf = pygame.Surface((size, size), pygame.SRCALPHA)
    yy, xx = np.ogrid[-radius:radius, -radius:radius]
    dist = np.sqrt(xx * xx + yy * yy) / float(radius)
    falloff = np.clip(1.0 - dist, 0.0, 1.0) ** 2.4
    alpha = (falloff * alpha_peak).astype(np.uint8)

    rgb = np.empty((size, size, 3), dtype=np.uint8)
    rgb[:, :, 0] = color[0]
    rgb[:, :, 1] = color[1]
    rgb[:, :, 2] = color[2]

    arr_rgb = pygame.surfarray.pixels3d(surf)
    arr_alpha = pygame.surfarray.pixels_alpha(surf)
    arr_rgb[:] = rgb.transpose(1, 0, 2)
    arr_alpha[:] = alpha.T
    del arr_rgb, arr_alpha
    return surf


def make_background_surface() -> pygame.Surface:
    """Pre-render a rich deep-space radial gradient background."""
    bg = pygame.Surface((WIDTH, HEIGHT))
    y = np.linspace(0, HEIGHT - 1, HEIGHT)[:, None]
    x = np.linspace(0, WIDTH - 1, WIDTH)[None, :]
    dx = (x - CENTER_X) / (WIDTH * 0.85)
    dy = (y - CENTER_Y) / (HEIGHT * 0.60)
    dist = np.sqrt(dx * dx + dy * dy)
    glow = np.clip(1.0 - dist, 0.0, 1.0) ** 2.0

    r = np.clip(7 + glow * 16, 0, 255).astype(np.uint8)
    g = np.clip(9 + glow * 14, 0, 255).astype(np.uint8)
    b = np.clip(20 + glow * 34, 0, 255).astype(np.uint8)

    arr = pygame.surfarray.pixels3d(bg)
    arr[:, :, 0] = r.T
    arr[:, :, 1] = g.T
    arr[:, :, 2] = b.T
    del arr
    return bg


def draw_eyes_emoji(surface: pygame.Surface, cx: int, cy: int, scale: float = 1.0) -> None:
    """Draw a crisp vector '👀' emoji so headless Linux never renders tofu boxes."""
    eye_w = int(26 * scale)
    eye_h = int(38 * scale)
    gap = int(16 * scale)
    for sign in (-1, 1):
        ex = cx + sign * gap
        rect = pygame.Rect(ex - eye_w // 2, cy - eye_h // 2, eye_w, eye_h)
        pygame.draw.ellipse(surface, (255, 255, 255), rect)
        pygame.draw.ellipse(surface, (35, 40, 60), rect, max(2, int(2.5 * scale)))
        # Pupil looking slightly down-left toward the rings
        pr = max(4, int(8 * scale))
        px = ex - int(3 * scale)
        py = cy + int(4 * scale)
        pygame.draw.circle(surface, (20, 22, 35), (px, py), pr)
        # Gloss highlight
        pygame.draw.circle(surface, (255, 255, 255), (px - int(2 * scale), py - int(3 * scale)), max(2, int(2.5 * scale)))


def load_bold_font(size: int) -> pygame.font.Font:
    """Load a bold sans-serif font available on Linux/macOS/Windows."""
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/freefont/FreeSansBold.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            return pygame.font.Font(path, size)
    return pygame.font.SysFont("dejavusans,arial,helvetica", size, bold=True)


def render_hook_overlay(
    surface: pygame.Surface,
    font_big: pygame.font.Font,
    font_sub: pygame.font.Font,
    rings_escaped: int,
    melody_name: str,
    progress: float,
) -> None:
    """Draw the bold top hook text and sleek bottom progress bar."""
    line1 = "Will it escape all 5 rings"
    line2 = "before the song ends?"

    # Subtle dark translucent header card for instant legibility
    card = pygame.Surface((WIDTH - 96, 210), pygame.SRCALPHA)
    pygame.draw.rect(card, (10, 14, 28, 165), card.get_rect(), border_radius=32)
    pygame.draw.rect(card, (255, 255, 255, 36), card.get_rect(), width=2, border_radius=32)
    surface.blit(card, (48, 145))

    y1 = 185
    y2 = 258
    for text, y, add_eyes in ((line1, y1, False), (line2, y2, True)):
        shadow = font_big.render(text, True, (0, 0, 0))
        fg = font_big.render(text, True, (250, 252, 255))
        total_w = fg.get_width() + (76 if add_eyes else 0)
        x = (WIDTH - total_w) // 2
        surface.blit(shadow, (x + 4, y + 4))
        surface.blit(fg, (x, y))
        if add_eyes:
            draw_eyes_emoji(surface, x + fg.get_width() + 42, y + fg.get_height() // 2 + 2, scale=1.05)

    # Bottom HUD: Ring escape pills + melody label + song progress bar
    pill_y = HEIGHT - 230
    pill_w, pill_h, pill_gap = 64, 14, 18
    total_pills_w = 5 * pill_w + 4 * pill_gap
    start_x = (WIDTH - total_pills_w) // 2
    for i in range(5):
        rect = pygame.Rect(start_x + i * (pill_w + pill_gap), pill_y, pill_w, pill_h)
        if i < rings_escaped:
            pygame.draw.rect(surface, RING_COLORS[i], rect, border_radius=7)
        else:
            pygame.draw.rect(surface, (45, 55, 82), rect, border_radius=7)

    label = font_sub.render(f"♪  {melody_name}  •  {rings_escaped}/5 Rings Escaped", True, (195, 210, 240))
    surface.blit(label, ((WIDTH - label.get_width()) // 2, pill_y + 34))

    bar_w, bar_h = 620, 8
    bar_x = (WIDTH - bar_w) // 2
    bar_y = pill_y + 92
    pygame.draw.rect(surface, (35, 42, 65), (bar_x, bar_y, bar_w, bar_h), border_radius=4)
    fill_w = max(8, int(bar_w * np.clip(progress, 0.0, 1.0)))
    pygame.draw.rect(surface, (0, 235, 255), (bar_x, bar_y, fill_w, bar_h), border_radius=4)


def draw_ring_neon(
    surface: pygame.Surface,
    ring: Ring,
    ox: float,
    oy: float,
) -> None:
    """Draw a glowing neon ring arc with crisp outer bloom and bright core."""
    if not ring.alive:
        return

    base_angle = ring.body.angle
    start_a = base_angle + ring.gap_rad / 2.0
    end_a = base_angle + 2.0 * math.pi - ring.gap_rad / 2.0

    pts: List[Tuple[int, int]] = []
    steps = 96
    for i in range(steps + 1):
        a = start_a + (end_a - start_a) * (i / steps)
        px = int(CENTER_X + ox + ring.radius * math.cos(a))
        py = int(CENTER_Y + oy + ring.radius * math.sin(a))
        pts.append((px, py))

    # Brighten slightly during hit flash
    flash = ring.flash
    r = min(255, int(ring.color[0] + (255 - ring.color[0]) * flash))
    g = min(255, int(ring.color[1] + (255 - ring.color[1]) * flash))
    b = min(255, int(ring.color[2] + (255 - ring.color[2]) * flash))

    outer_glow = (max(0, r // 3), max(0, g // 3), max(0, b // 3))
    mid_glow = (max(0, int(r * 0.65)), max(0, int(g * 0.65)), max(0, int(b * 0.65)))
    core = (min(255, r + 60), min(255, g + 60), min(255, b + 60))

    pygame.draw.lines(surface, outer_glow, False, pts, int(RING_THICKNESS + 14))
    pygame.draw.lines(surface, mid_glow, False, pts, int(RING_THICKNESS + 5))
    pygame.draw.lines(surface, (r, g, b), False, pts, int(RING_THICKNESS))
    pygame.draw.lines(surface, core, False, pts, 3)

    # Rounded neon end-caps at the gap edges
    for cap in (pts[0], pts[-1]):
        pygame.draw.circle(surface, (r, g, b), cap, int(RING_THICKNESS // 2 + 1))
        pygame.draw.circle(surface, (255, 255, 255), cap, 3)


def surface_to_rgb_bytes(surface: pygame.Surface) -> bytes:
    """Extract raw RGB24 bytes (compatible with pygame 2.x and pygame-ce)."""
    if hasattr(pygame.image, "tobytes"):
        return pygame.image.tobytes(surface, "RGB")
    return pygame.image.tostring(surface, "RGB")


# ---------------------------------------------------------------------------
# Main Render Pipeline
# ---------------------------------------------------------------------------
def generate_video(seed: Optional[int] = None, melody_index: Optional[int] = None) -> Dict[str, object]:
    pygame.init()
    pygame.font.init()

    now_utc = datetime.now(timezone.utc)
    day_ordinal = now_utc.timetuple().tm_yday
    if seed is None:
        seed = int(now_utc.strftime("%Y%m%d"))
    if melody_index is None:
        melody_index = day_ordinal % len(MELODIES)

    melody_name, melody_notes = MELODIES[melody_index % len(MELODIES)]
    melody_freqs = [note_to_freq(n) for n in melody_notes]

    chosen_seed, target_duration = find_engaging_seed(seed)
    total_frames = int(round(target_duration * FPS))
    exact_duration = total_frames / float(FPS)

    print(
        f"[generate_short] Melody: {melody_name} | Seed: {chosen_seed} | "
        f"Duration: {exact_duration:.2f}s ({total_frames} frames @ {FPS}fps)"
    )

    space, ball_body, _, rings = create_simulation(chosen_seed)
    fx_rng = random.Random(chosen_seed + 1337)

    screen = pygame.Surface((WIDTH, HEIGHT))
    bg_surface = make_background_surface()
    font_big = load_bold_font(58)
    font_sub = load_bold_font(30)

    # Pre-cache radial glow sprites for each neon color
    ball_glows = [make_radial_glow(68, c, alpha_peak=195) for c in NEON_PALETTE]
    spark_glow_map = {c: make_radial_glow(14, c, alpha_peak=175) for c in set(NEON_PALETTE + RING_COLORS)}

    color_idx = 0
    note_idx = 0
    last_hit_time = -1.0
    sim_time = 0.0
    shake_mag = 0.0
    rings_escaped = 0
    finale_played = False

    audio_events: List[AudioEvent] = []
    particles: List[Particle] = []
    shockwaves: List[Shockwave] = []
    trail: List[Tuple[float, float, Tuple[int, int, int]]] = []

    def spawn_hit_sparks(px: float, py: float, nx: float, ny: float, color: Tuple[int, int, int]) -> None:
        base_ang = math.atan2(ny, nx)
        for _ in range(22):
            ang = base_ang + fx_rng.uniform(-1.35, 1.35)
            spd = fx_rng.uniform(160.0, 560.0)
            life = fx_rng.uniform(0.28, 0.58)
            particles.append(
                Particle(
                    x=px,
                    y=py,
                    vx=math.cos(ang) * spd,
                    vy=math.sin(ang) * spd,
                    color=color,
                    radius=fx_rng.uniform(2.5, 5.5),
                    life=life,
                    max_life=life,
                    gravity_scale=0.32,
                )
            )

    def shatter_ring(ring: Ring) -> None:
        start_a = ring.body.angle + ring.gap_rad / 2.0
        end_a = ring.body.angle + 2.0 * math.pi - ring.gap_rad / 2.0
        count = 155
        for i in range(count):
            a = start_a + (end_a - start_a) * (i / count)
            px = CENTER_X + ring.radius * math.cos(a)
            py = CENTER_Y + ring.radius * math.sin(a)
            radial_spd = fx_rng.uniform(120.0, 480.0)
            tang_spd = ring.angular_velocity * ring.radius * 0.45
            vx = math.cos(a) * radial_spd - math.sin(a) * tang_spd + fx_rng.uniform(-70, 70)
            vy = math.sin(a) * radial_spd + math.cos(a) * tang_spd + fx_rng.uniform(-70, 70)
            life = fx_rng.uniform(0.55, 1.15)
            particles.append(
                Particle(
                    x=px,
                    y=py,
                    vx=vx,
                    vy=vy,
                    color=ring.color,
                    radius=fx_rng.uniform(3.0, 6.5),
                    life=life,
                    max_life=life,
                    gravity_scale=0.22,
                )
            )
        shockwaves.append(
            Shockwave(
                radius=ring.radius,
                max_radius=ring.radius + 170.0,
                color=ring.color,
                life=0.42,
                max_life=0.42,
            )
        )

    def on_ball_hit_ring(arbiter, _space, _data=None) -> None:
        nonlocal last_hit_time, color_idx, note_idx, shake_mag
        if sim_time - last_hit_time < HIT_COOLDOWN_SEC:
            return
        last_hit_time = sim_time

        # Cycle neon color & boost ball speed slightly
        color_idx = (color_idx + 1) % len(NEON_PALETTE)
        current_color = NEON_PALETTE[color_idx]

        vx, vy = ball_body.velocity
        spd = math.hypot(vx, vy)
        new_spd = max(MIN_BALL_SPEED, min(MAX_BALL_SPEED, spd * SPEED_BOOST_ON_HIT))
        if spd > 1e-3:
            scale = new_spd / spd
            ball_body.velocity = (vx * scale, vy * scale)

        # Contact point & normal for sparks
        pts = arbiter.contact_point_set.points
        if pts:
            cx, cy = pts[0].point_a.x, pts[0].point_a.y
        else:
            cx, cy = ball_body.position.x, ball_body.position.y
        n_vec = arbiter.contact_point_set.normal
        spawn_hit_sparks(cx, cy, -n_vec.x, -n_vec.y, current_color)

        # Flash the ring that was hit
        for s in arbiter.shapes:
            r_idx = getattr(s, "ring_index", None)
            if r_idx is not None and 0 <= r_idx < len(rings):
                rings[r_idx].flash = 1.0

        # Subtle camera shake
        shake_mag = max(shake_mag, 7.5)

        # Schedule next sequential musical note at exact physics timestamp
        freq = melody_freqs[note_idx % len(melody_freqs)]
        note_idx += 1
        pan = (cx - CENTER_X) / (WIDTH * 0.45)
        vel = float(np.clip(0.78 + (new_spd - MIN_BALL_SPEED) / (MAX_BALL_SPEED * 2.2), 0.75, 1.05))
        audio_events.append(AudioEvent(time_sec=sim_time, kind="note", freq=freq, pan=pan, velocity=vel))

    attach_collision_callback(space, on_ball_hit_ring)

    with tempfile.TemporaryDirectory(prefix="physics_short_") as tmpdir:
        tmp_video = Path(tmpdir) / "video_only.mp4"
        tmp_audio = Path(tmpdir) / "audio.wav"

        ffmpeg_video_cmd = [
            "ffmpeg",
            "-y",
            "-loglevel", "error",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24",
            "-s", f"{WIDTH}x{HEIGHT}",
            "-r", str(FPS),
            "-i", "-",
            "-c:v", "libx264",
            "-preset", "medium",
            "-crf", "18",
            "-pix_fmt", "yuv420p",
            str(tmp_video),
        ]

        proc = subprocess.Popen(ffmpeg_video_cmd, stdin=subprocess.PIPE)
        assert proc.stdin is not None

        sub_dt = 1.0 / (FPS * SUBSTEPS)
        frame_dt = 1.0 / FPS

        try:
            for frame_idx in range(total_frames):
                # Step physics with substeps for rock-solid collision fidelity
                for _ in range(SUBSTEPS):
                    space.step(sub_dt)
                    sim_time += sub_dt

                    vx, vy = ball_body.velocity
                    spd = math.hypot(vx, vy)
                    if spd < MIN_BALL_SPEED * 0.72 and spd > 1e-3:
                        s = (MIN_BALL_SPEED * 0.85) / spd
                        ball_body.velocity = (vx * s, vy * s)

                    # Soft outer bounce if ball has escaped all 5 rings
                    bx, by = ball_body.position.x, ball_body.position.y
                    if rings_escaped == 5:
                        margin = 60.0
                        if bx < margin:
                            ball_body.position = (margin, by)
                            ball_body.velocity = (abs(ball_body.velocity.x), ball_body.velocity.y)
                        elif bx > WIDTH - margin:
                            ball_body.position = (WIDTH - margin, by)
                            ball_body.velocity = (-abs(ball_body.velocity.x), ball_body.velocity.y)
                        if by < 390.0:
                            ball_body.position = (ball_body.position.x, 390.0)
                            ball_body.velocity = (ball_body.velocity.x, abs(ball_body.velocity.y))
                        elif by > HEIGHT - 280.0:
                            ball_body.position = (ball_body.position.x, HEIGHT - 280.0)
                            ball_body.velocity = (ball_body.velocity.x, -abs(ball_body.velocity.y))

                    # Check if ball passed through any alive ring's gap
                    dist = math.hypot(ball_body.position.x - CENTER_X, ball_body.position.y - CENTER_Y)
                    for r in rings:
                        if r.alive and dist > r.radius + BALL_RADIUS * 0.55:
                            r.alive = False
                            space.remove(r.body, *r.shapes)
                            rings_escaped += 1
                            shake_mag = max(shake_mag, 18.0)
                            shatter_ring(r)
                            audio_events.append(AudioEvent(time_sec=sim_time, kind="boom"))

                            if rings_escaped == 5 and not finale_played:
                                finale_played = True
                                # Triumphant bright chord arpeggio on full escape
                                for j, f_note in enumerate(("C5", "E5", "G5", "C6")):
                                    audio_events.append(
                                        AudioEvent(
                                            time_sec=sim_time + 0.08 * j,
                                            kind="note",
                                            freq=note_to_freq(f_note),
                                            pan=(j - 1.5) * 0.35,
                                            velocity=0.95,
                                        )
                                    )

                # Update visual FX
                shake_mag *= 0.84
                ox = fx_rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.25 else 0.0
                oy = fx_rng.uniform(-shake_mag, shake_mag) if shake_mag > 0.25 else 0.0

                for r in rings:
                    if r.flash > 0.0:
                        r.flash = max(0.0, r.flash - frame_dt * 6.5)

                alive_particles: List[Particle] = []
                for p in particles:
                    p.life -= frame_dt
                    if p.life > 0.0:
                        p.vy += GRAVITY * p.gravity_scale * frame_dt
                        p.vx *= 0.985
                        p.vy *= 0.985
                        p.x += p.vx * frame_dt
                        p.y += p.vy * frame_dt
                        alive_particles.append(p)
                particles = alive_particles

                alive_waves: List[Shockwave] = []
                for sw in shockwaves:
                    sw.life -= frame_dt
                    if sw.life > 0.0:
                        t_norm = 1.0 - (sw.life / sw.max_life)
                        sw.radius = sw.radius + (sw.max_radius - sw.radius) * min(1.0, frame_dt * 8.0)
                        alive_waves.append(sw)
                shockwaves = alive_waves

                ball_color = NEON_PALETTE[color_idx]
                trail.append((ball_body.position.x, ball_body.position.y, ball_color))
                if len(trail) > 22:
                    trail.pop(0)

                # --- Render Frame ---
                screen.blit(bg_surface, (0, 0))

                # Shockwaves
                for sw in shockwaves:
                    alpha = int(200 * (sw.life / sw.max_life))
                    if alpha > 5:
                        sw_surf = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
                        pygame.draw.circle(
                            sw_surf,
                            (*sw.color, alpha),
                            (int(CENTER_X + ox), int(CENTER_Y + oy)),
                            int(sw.radius),
                            max(2, int(7 * (sw.life / sw.max_life))),
                        )
                        screen.blit(sw_surf, (0, 0))

                # Rings
                for r in rings:
                    draw_ring_neon(screen, r, ox, oy)

                # Particles (additive glow)
                for p in particles:
                    ratio = p.life / p.max_life
                    px = int(p.x + ox)
                    py = int(p.y + oy)
                    if -20 <= px <= WIDTH + 20 and -20 <= py <= HEIGHT + 20:
                        c = (
                            int(p.color[0] * ratio),
                            int(p.color[1] * ratio),
                            int(p.color[2] * ratio),
                        )
                        rad = max(1, int(p.radius * ratio))
                        pygame.draw.circle(screen, c, (px, py), rad)
                        if ratio > 0.35:
                            glow_src = spark_glow_map.get(p.color)
                            if glow_src is not None:
                                screen.blit(
                                    glow_src,
                                    (px - glow_src.get_width() // 2, py - glow_src.get_height() // 2),
                                    special_flags=pygame.BLEND_ADD,
                                )

                # Ball motion trail
                n_trail = len(trail)
                for idx_t, (tx, ty, tc) in enumerate(trail):
                    frac = (idx_t + 1) / max(1, n_trail)
                    rad = max(2, int(BALL_RADIUS * 0.85 * frac))
                    col = (int(tc[0] * frac * 0.55), int(tc[1] * frac * 0.55), int(tc[2] * frac * 0.55))
                    pygame.draw.circle(screen, col, (int(tx + ox), int(ty + oy)), rad)

                # Glowing neon ball
                bx_i = int(ball_body.position.x + ox)
                by_i = int(ball_body.position.y + oy)
                glow_img = ball_glows[color_idx]
                screen.blit(
                    glow_img,
                    (bx_i - glow_img.get_width() // 2, by_i - glow_img.get_height() // 2),
                    special_flags=pygame.BLEND_ADD,
                )
                pygame.draw.circle(screen, ball_color, (bx_i, by_i), int(BALL_RADIUS))
                pygame.draw.circle(screen, (255, 255, 255), (bx_i, by_i), int(BALL_RADIUS * 0.55))

                # Bold top hook text & HUD
                render_hook_overlay(
                    surface=screen,
                    font_big=font_big,
                    font_sub=font_sub,
                    rings_escaped=rings_escaped,
                    melody_name=melody_name,
                    progress=(frame_idx + 1) / float(total_frames),
                )

                proc.stdin.write(surface_to_rgb_bytes(screen))
        finally:
            proc.stdin.close()
            ret = proc.wait()
            if ret != 0:
                raise RuntimeError(f"ffmpeg video encoding failed with exit code {ret}")

        # Synthesize exact-length stereo audio WAV
        print(f"[generate_short] Synthesizing stereo audio ({len(audio_events)} events)...")
        render_stereo_wav(audio_events, exact_duration, tmp_audio, SAMPLE_RATE)

        # Mux video + audio into final output.mp4
        OUTPUT_MP4.parent.mkdir(parents=True, exist_ok=True)
        mux_cmd = [
            "ffmpeg",
            "-y",
            "-loglevel", "error",
            "-i", str(tmp_video),
            "-i", str(tmp_audio),
            "-c:v", "copy",
            "-c:a", "aac",
            "-b:a", "192k",
            "-shortest",
            "-movflags", "+faststart",
            str(OUTPUT_MP4),
        ]
        subprocess.run(mux_cmd, check=True)

    pygame.quit()

    meta = {
        "output_path": str(OUTPUT_MP4),
        "melody": melody_name,
        "duration_sec": round(exact_duration, 2),
        "rings_escaped": rings_escaped,
        "notes_played": note_idx,
        "seed": chosen_seed,
        "hook": HOOK_TEXT,
    }
    META_JSON.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(f"[generate_short] Done -> {OUTPUT_MP4} ({meta['duration_sec']}s, {rings_escaped}/5 rings escaped)")
    return meta


if __name__ == "__main__":
    cli_seed = int(sys.argv[1]) if len(sys.argv) > 1 else None
    generate_video(seed=cli_seed)
```
