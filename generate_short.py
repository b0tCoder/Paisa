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
RING_GAP_DEGREES = [42.0, 38.0, 34.0, 31.0, 29.0]
RING_ANGULAR_SPEEDS = [1.08, -0.94, 0.82, -0.72, 0.64]

NEON_PALETTE: List[Tuple[int, int, int]] = [
    (0, 245, 255),
    (255, 45, 180),
    (95, 255, 120),
    (255, 200, 35),
    (165, 90, 255),
    (255, 95, 65),
    (55, 155, 255),
]

RING_COLORS: List[Tuple[int, int, int]] = [
    (0, 240, 255),
    (120, 110, 255),
    (255, 60, 200),
    (255, 165, 40),
    (80, 255, 145),
]

NOTE_MAP: Dict[str, int] = {
    "C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4,
    "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8, "A": 9,
    "A#": 10, "Bb": 10, "B": 11,
}


def note_to_freq(note_name: str) -> float:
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


@dataclass
class AudioEvent:
    time_sec: float
    kind: str
    freq: float = 440.0
    pan: float = 0.0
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


def synthesize_note(freq: float, velocity: float = 1.0, sr: int = SAMPLE_RATE) -> np.ndarray:
    duration = float(np.clip(1.65 - (freq - 220.0) / 1400.0, 0.85, 1.75))
    n = int(sr * duration)
    t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float64)

    attack_len = max(1, int(sr * 0.0045))
    env = np.exp(-t * (2.6 + freq / 480.0)) * 0.72 + np.exp(-t * 11.5) * 0.28
    env[:attack_len] *= np.linspace(0.0, 1.0, attack_len)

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

    hammer = np.sin(2.0 * np.pi * (freq * 2.5) * t) * np.exp(-t * 85.0) * 0.14
    return (signal * env + hammer) * (0.34 * velocity)


def synthesize_bass_boom(sr: int = SAMPLE_RATE) -> np.ndarray:
    duration = 0.85
    n = int(sr * duration)
    t = np.linspace(0.0, duration, n, endpoint=False, dtype=np.float64)

    f_start, f_end, k = 145.0, 36.0, 7.5
    phase = 2.0 * np.pi * (f_end * t + ((f_start - f_end) / k) * (1.0 - np.exp(-k * t)))

    sub = np.sin(phase) * np.exp(-t * 4.2)
    punch = np.sin(2.0 * np.pi * 240.0 * t) * np.exp(-t * 42.0) * 0.45
    rng = np.random.default_rng(42)
    noise = rng.standard_normal(n)
    shimmer = np.diff(noise, prepend=0.0) * np.exp(-t * 14.0) * 0.08

    attack = max(1, int(sr * 0.003))
    env = np.ones(n, dtype=np.float64)
    env[:attack] = np.linspace(0.0, 1.0, attack)

    return (np.tanh((sub * 1.35 + punch) * 1.2) * 0.62 + shimmer) * env


def render_stereo_wav(
    events: List[AudioEvent],
    total_duration: float,
    wav_path: Path,
    sr: int = SAMPLE_RATE,
) -> None:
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
            clip, pan = boom_wave, 0.0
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

        angle = (pan + 1.0) * (math.pi / 4.0)
        left[start_idx:end_idx] += clip[:seg_len] * math.cos(angle)
        right[start_idx:end_idx] += clip[:seg_len] * math.sin(angle)

    taps = [
        (int(sr * 0.043), 0.16, 0.11),
        (int(sr * 0.089), 0.10, 0.14),
        (int(sr * 0.147), 0.07, 0.05),
    ]
    rev_l, rev_r = left.copy(), right.copy()
    for delay, g_l, g_r in taps:
        if delay < total_samples:
            rev_l[delay:] += right[:-delay] * g_l
            rev_r[delay:] += left[:-delay] * g_r

    stereo = np.stack([rev_l, rev_r], axis=1)
    peak = float(np.max(np.abs(stereo))) if stereo.size else 0.0
    if peak > 1e-6:
        stereo = np.tanh(stereo / max(peak * 0.78, 0.85))
        stereo /= max(float(np.max(np.abs(stereo))), 1e-6)
        stereo *= 0.89

    fade_len = min(int(sr * 0.025), total_samples)
    if fade_len > 1:
        stereo[-fade_len:] *= np.linspace(1.0, 0.0, fade_len)[:, None]

    pcm = np.clip(stereo * 32767.0, -32768, 32767).astype(np.int16)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())


def build_ring(
    space: pymunk.Space,
    index: int,
    radius: float,
    gap_deg: float,
    angular_velocity: float,
    initial_angle: float,
    color: Tuple[int, int, int],
) -> Ring:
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
        rings.append(
            build_ring(
                space=space,
                index=idx,
                radius=RING_RADII[idx],
                gap_deg=RING_GAP_DEGREES[idx],
                angular_velocity=ang_vel,
                initial_angle=init_angle,
                color=RING_COLORS[idx],
            )
        )

    return space, ball_body, ball_shape, rings


def attach_collision_callback(space: pymunk.Space, callback) -> None:
    if hasattr(space, "on_collision"):
        space.on_collision(COLLISION_BALL, COLLISION_RING, post_solve=callback)
    else:
        handler = space.add_collision_handler(COLLISION_BALL, COLLISION_RING)
        handler.post_solve = callback


def find_engaging_seed(base_seed: int, max_trials: int = 36) -> Tuple[int, float]:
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
        all_escaped_t: Optional[float] = None

        for _ in range(max_steps):
            space.step(dt)
            sim_t += dt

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
                    break

        if all_escaped_t is not None and 27.5 <= all_escaped_t <= 41.5:
            score = 1000.0 - abs(all_escaped_t - 34.5) * 10.0 + min(hits, 140)
            dur = min(MAX_DURATION, max(MIN_DURATION, all_escaped_t + OUTRO_AFTER_ESCAPE))
        else:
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


def make_radial_glow(radius: int, color: Tuple[int, int, int], alpha_peak: int = 180) -> pygame.Surface:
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
    bg = pygame.Surface((WIDTH, HEIGHT))
    y = np.linspace(0, HEIGHT - 1, HEIGHT)[:, None]
    x = np.linspace(0, WIDTH - 1, WIDTH)[None, :]
    dx = (x - CENTER_X) / (WIDTH * 0.85)
    dy = (y - CENTER_Y) / (HEIGHT * 0.60)
    glow = np.clip(1.0 - np.sqrt(dx * dx + dy * dy), 0.0, 1.0) ** 2.0

    arr = pygame.surfarray.pixels3d(bg)
    arr[:, :, 0] = np.clip(7 + glow * 16, 0, 255).astype(np.uint8).T
    arr[:, :, 1] = np.clip(9 + glow * 14, 0, 255).astype(np.uint8).T
    arr[:, :, 2] = np.clip(20 + glow * 34, 0, 255).astype(np.uint8).T
    del arr
    return bg


def draw_eyes_emoji(surface: pygame.Surface, cx: int, cy: int, scale: float = 1.0) -> None:
    eye_w = int(26 * scale)
    eye_h = int(38 * scale)
    gap = int(16 * scale)
    for sign in (-1, 1):
        ex = cx + sign * gap
        rect = pygame.Rect(ex - eye_w // 2, cy - eye_h // 2, eye_w, eye_h)
        pygame.draw.ellipse(surface, (255, 255, 255), rect)
        pygame.draw.ellipse(surface, (35, 40, 60), rect, max(2, int(2.5 * scale)))
        pr = max(4, int(8 * scale))
        px = ex - int(3 * scale)
        py = cy + int(4 * scale)
        pygame.draw.circle(surface, (20, 22, 35), (px, py), pr)
        pygame.draw.circle(surface, (255, 255, 255), (px - int(2 * scale), py - int(3 * scale)), max(2, int(2.5 * scale)))


def load_bold_font(size: int) -> pygame.font.Font:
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
    line1 = "Will it escape all 5 rings"
    line2 = "before the song ends?"

    card = pygame.Surface((WIDTH - 96, 210), pygame.SRCALPHA)
    pygame.draw.rect(card, (10, 14, 28, 165), card.get_rect(), border_radius=32)
    pygame.draw.rect(card, (255, 255, 255, 36), card.get_rect(), width=2, border_radius=32)
    surface.blit(card, (48, 145))

    for text, y, add_eyes in ((line1, 185, False), (line2, 258, True)):
        shadow = font_big.render(text, True, (0, 0, 0))
        fg = font_big.render(text, True, (250, 252, 255))
        total_w = fg.get_width() + (76 if add_eyes else 0)
        x = (WIDTH - total_w) // 2
        surface.blit(shadow, (x + 4, y + 4))
        surface.blit(fg, (x, y))
        if add_eyes:
            draw_eyes_emoji(surface, x + fg.get_width() + 42, y + fg.get_height() // 2 + 2, scale=1.05)

    pill_y, pill_w, pill_h, pill_gap = HEIGHT - 230, 64, 14, 18
    start_x = (WIDTH - (5 * pill_w + 4 * pill_gap)) // 2
    for i in range(5):
        rect = pygame.Rect(start_x + i * (pill_w + pill_gap), pill_y, pill_w, pill_h)
        pygame.draw.rect(surface, RING_COLORS[i] if i < rings_escaped else (45, 55, 82), rect, border_radius=7)

    label = font_sub.render(f"♪  {melody_name}  •  {rings_escaped}/5 Rings Escaped", True, (195, 210, 240))
    surface.blit(label, ((WIDTH - label.get_width()) // 2, pill_y + 34))

    bar_w, bar_h = 620, 8
    bar_x, bar_y = (WIDTH - bar_w) // 2, pill_y + 92
    pygame.draw.rect(surface, (35, 42, 65), (bar_x, bar_y, bar_w, bar_h), border_radius=4)
    fill_w = max(8, int(bar_w * np.clip(progress, 0.0, 1.0)))
    pygame.draw.rect(surface, (0, 235, 255), (bar_x, bar_y, fill_w, bar_h), border_radius=4)


def draw_ring_neon(surface: pygame.Surface, ring: Ring, ox: float, oy: float) -> None:
    if not ring.alive:
        return

    base_angle = ring.body.angle
    start_a = base_angle + ring.gap_rad / 2.0
    end_a = base_angle + 2.0 * math.pi - ring.gap_rad / 2.0

    steps = 96
    pts = [
        (
            int(CENTER_X + ox + ring.radius * math.cos(start_a + (end_a - start_a) * (i / steps))),
            int(CENTER_Y + oy + ring.radius * math.sin(start_a + (end_a - start_a) * (i / steps))),
        )
        for i in range(steps + 1)
    ]

    flash = ring.flash
    r = min(255, int(ring.color[0] + (255 - ring.color[0]) * flash))
    g = min(255, int(ring.color[1] + (255 - ring.color[1]) * flash))
    b
    
