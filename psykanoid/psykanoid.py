"""Psykanoid - kompetitives Breakout im Neon-Arcade-Stil.

Steuerung:
    Spieler 1: A / D bewegen, W startet den Ball
    Spieler 2: Pfeil links / rechts bewegen, O startet den Ball
    Singleplayer: Leertaste startet den Ball ebenfalls
    P / ESC: Pause, F11 oder Alt+Enter: Vollbild, M: Ton an/aus
"""

from __future__ import annotations

import math
import random
import sys
import warnings
from array import array
from collections import OrderedDict, deque
from functools import lru_cache

import pygame

VERSION = "1.2.0"

# ============================================================================
# KONSTANTEN
# ============================================================================
SCREEN_WIDTH = 1024
SCREEN_HEIGHT = 768
FPS = 60
IDLE_FPS = 30
FIXED_STEP = 1.0 / FPS

# Spielmodus (Module-Level fuer Paddle-Klassen-Zugriff, wird von Game synchron gehalten)
GAME_MODE = "2PLAYER"

# Farben (2000er Neon-Stil)
BG_COLOR = (10, 10, 20)
WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
COLOR_P1 = (0, 255, 240)
COLOR_P2 = (255, 60, 120)
COLOR_GOOD = (65, 245, 135)
COLOR_GOLD = (255, 214, 90)
UI_FONT = "segoeui,dejavusans,arial"

BRICK_COLORS = [
    (255, 50, 80),
    (255, 120, 40),
    (255, 220, 0),
    (80, 255, 120),
    (0, 255, 200),
    (80, 120, 255),
    (180, 60, 255),
    (255, 80, 200),
]

TOP_BAR_HEIGHT = 62
BOTTOM_BAR_HEIGHT = 34

PADDLE_WIDTH = 120
PADDLE_HEIGHT = 15
PADDLE_SPEED = 8
PADDLE_CORNER_RADIUS = 8
PADDLE_Y = SCREEN_HEIGHT - BOTTOM_BAR_HEIGHT - 44

BALL_RADIUS = 8
BASE_BALL_SPEED = 7

GRID_ROWS = 6
GRID_COLS = 10
BRICK_WIDTH = 80
BRICK_HEIGHT = 25
BRICK_PADDING = 8
BRICK_OFFSET_TOP = 88
BRICK_BORDER_RADIUS = 5

MAX_LIVES = 3
MISS_PENALTY = 50
BRICK_SCORE = 100
BRICK_HIT_SCORE = 20
COMBO_STEP_BONUS = 25
COMBO_BONUS_CAP = 8
LEVEL_CLEAR_BONUS = 500
LEVEL_BANNER_FRAMES = 120
LEVEL_DROP_FRAMES = 42
MAX_PARTICLES = 240
MAX_POPUPS = 24
GAME_OVER_INPUT_LOCK_MS = 700
FX_RANDOM = random.Random()

# Level-Layouts: "." leer, "1" normal, "2" verstaerkt, "3" gepanzert,
# "r" normal mit 30 % Chance auf Verstaerkung. Alle Steine sind zerstoerbar.
LEVEL_PATTERNS = (
    (
        "Neon-Wand",
        (
            "rrrrrrrrrr",
            "rrrrrrrrrr",
            "rrrrrrrrrr",
            "rrrrrrrrrr",
            "rrrrrrrrrr",
            "rrrrrrrrrr",
        ),
    ),
    (
        "Pyramide",
        (
            "....22....",
            "...1111...",
            "..112211..",
            ".11111111.",
            "1121111211",
            "2222222222",
        ),
    ),
    (
        "Invader",
        (
            "..1....1..",
            "...1..1...",
            "..222222..",
            ".22.33.22.",
            "2222222222",
            "2.222222.2",
            "2.1....1.2",
        ),
    ),
    (
        "Diamant",
        (
            "....11....",
            "...1221...",
            "..123321..",
            ".12333321.",
            "..123321..",
            "...1221...",
            "....11....",
        ),
    ),
    (
        "Säulen",
        (
            "2.2.22.2.2",
            "1.1.11.1.1",
            "1.1.11.1.1",
            "3.1.33.1.3",
            "1.1.11.1.1",
            "2222222222",
        ),
    ),
    (
        "Schachbrett",
        (
            "2.2.2.2.2.",
            ".1.1.1.1.1",
            "3.2.3.2.3.",
            ".1.1.1.1.1",
            "2.2.2.2.2.",
            ".3.1.1.3.1",
        ),
    ),
)


# ============================================================================
# FARB-, ZEICHEN- UND KOLLISIONSHILFEN
# ============================================================================
def lighten(color, amount):
    """Hellt eine RGB-Farbe auf."""
    return tuple(min(255, c + amount) for c in color[:3])


def darken(color, amount):
    """Dunkelt eine RGB-Farbe ab."""
    return tuple(max(0, c - amount) for c in color[:3])


def mix(color_a, color_b, factor):
    """Lineare Interpolation zwischen zwei RGB-Farben."""
    factor = max(0.0, min(1.0, factor))
    return tuple(int(color_a[i] + (color_b[i] - color_a[i]) * factor) for i in range(3))


def scale_color(color, factor):
    """Skaliert eine Farbe fuer additive Lichtflaechen."""
    return tuple(max(0, min(255, int(c * factor))) for c in color[:3])


def _quantize(value, steps=16):
    """Rundet Effektstaerken, damit gecachte Sprites wiederverwendet werden."""
    return round(max(0.0, min(1.0, value)) * steps) / steps


@lru_cache(maxsize=160)
def _circle_sprite(radius, color, alpha=255):
    """Gecachter Kreis fuer Trails, Partikel und Herzen."""
    radius = max(1, int(radius))
    rgba = (*color[:3], max(0, min(255, int(alpha))))
    surface = pygame.Surface((radius * 2 + 2, radius * 2 + 2), pygame.SRCALPHA)
    pygame.draw.circle(surface, rgba, (radius + 1, radius + 1), radius)
    return surface


@lru_cache(maxsize=160)
def _glow_sprite(radius, color, strength=1.0):
    """Weicher, radialer Lichtfleck fuer ``BLEND_RGB_ADD``.

    Die Flaeche hat keinen Alphakanal: Schwarz addiert nichts, die Farbe
    faellt quadratisch zum Rand ab und ergibt so echtes Neon-Licht.
    """
    radius = max(2, int(radius))
    surface = pygame.Surface((radius * 2 + 1, radius * 2 + 1))
    surface.fill(BLACK)
    for r in range(radius, 0, -1):
        falloff = 1.0 - r / radius
        pygame.draw.circle(
            surface,
            scale_color(color, strength * falloff * falloff),
            (radius, radius),
            r,
        )
    return surface


def add_glow(target, x, y, radius, color, strength=1.0):
    """Blittet einen additiven Glow zentriert auf ``(x, y)``."""
    sprite = _glow_sprite(int(radius), tuple(color[:3]), _quantize(strength))
    target.blit(
        sprite,
        (int(x) - sprite.get_width() // 2, int(y) - sprite.get_height() // 2),
        special_flags=pygame.BLEND_RGB_ADD,
    )


@lru_cache(maxsize=64)
def _rect_glow_sprite(width, height, color, spread=14, strength=0.55, radius=8):
    """Additiver Glow um ein abgerundetes Rechteck."""
    surface = pygame.Surface((width + spread * 2, height + spread * 2))
    surface.fill(BLACK)
    base = pygame.Rect(spread, spread, width, height)
    for step in range(spread, 0, -1):
        falloff = 1.0 - step / spread
        pygame.draw.rect(
            surface,
            scale_color(color, strength * falloff * falloff),
            base.inflate(step * 2, step * 2),
            border_radius=radius + step,
        )
    pygame.draw.rect(surface, scale_color(color, strength), base, border_radius=radius)
    return surface


def add_rect_glow(target, rect, color, spread=14, strength=0.55, radius=8):
    sprite = _rect_glow_sprite(
        rect.width, rect.height, tuple(color[:3]), spread, _quantize(strength), radius
    )
    target.blit(
        sprite,
        (rect.x - spread, rect.y - spread),
        special_flags=pygame.BLEND_RGB_ADD,
    )


@lru_cache(maxsize=192)
def _ring_sprite(radius, color, intensity):
    """Additiver Shockwave-Ring (weich durch drei Linienstaerken)."""
    radius = max(3, int(radius))
    surface = pygame.Surface((radius * 2 + 8, radius * 2 + 8))
    surface.fill(BLACK)
    center = (radius + 4, radius + 4)
    pygame.draw.circle(surface, scale_color(color, intensity * 0.25), center, radius, 6)
    pygame.draw.circle(surface, scale_color(color, intensity * 0.55), center, radius, 3)
    pygame.draw.circle(surface, scale_color(color, intensity), center, radius, 1)
    return surface


def rounded_gradient(width, height, top, bottom, radius):
    """Vertikaler Farbverlauf mit abgerundeten Ecken als Alpha-Flaeche."""
    surface = pygame.Surface((width, height), pygame.SRCALPHA)
    for y in range(height):
        color = mix(top, bottom, y / max(1, height - 1))
        pygame.draw.line(surface, (*color, 255), (0, y), (width - 1, y))
    mask = pygame.Surface((width, height), pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(), border_radius=radius)
    surface.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    return surface


def blend_rect(surface, rgba, rect, radius=0, width=0):
    """Zeichnet ein halbtransparentes Rechteck *geblendet* statt ersetzend.

    ``pygame.draw`` ueberschreibt auf Alpha-Flaechen den Alphawert; fuer Glanz
    und Schatten in Sprites wird deshalb ueber eine Zwischenflaeche geblittet.
    """
    rect = pygame.Rect(rect)
    layer = pygame.Surface(rect.size, pygame.SRCALPHA)
    pygame.draw.rect(layer, rgba, layer.get_rect(), width, border_radius=radius)
    surface.blit(layer, rect.topleft)


def blend_line(surface, rgba, start, end, width=1):
    layer = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    pygame.draw.line(layer, rgba, start, end, width)
    surface.blit(layer, (0, 0))


@lru_cache(maxsize=8)
def _paddle_sprite(color):
    """Rendert ein komplettes Paddle mit Verlauf, Kern und Endkappen."""
    pad = 4
    surface = pygame.Surface(
        (PADDLE_WIDTH + pad * 2, PADDLE_HEIGHT + pad * 2 + 4), pygame.SRCALPHA
    )
    body = pygame.Rect(pad, pad, PADDLE_WIDTH, PADDLE_HEIGHT)

    blend_rect(surface, (0, 0, 0, 110), body.move(0, 4), PADDLE_CORNER_RADIUS)
    surface.blit(
        rounded_gradient(
            PADDLE_WIDTH,
            PADDLE_HEIGHT,
            lighten(color, 150),
            darken(color, 60),
            PADDLE_CORNER_RADIUS,
        ),
        body.topleft,
    )

    # Dunkle Endkappen mit kleinen Positionslichtern.
    for cap_x in (body.left, body.right - 20):
        cap = pygame.Rect(cap_x, body.top, 20, PADDLE_HEIGHT)
        blend_rect(surface, (*darken(color, 110), 170), cap, PADDLE_CORNER_RADIUS)
        pygame.draw.circle(surface, (*lighten(color, 150), 255), cap.center, 2)

    # Heller Energiekern in der Mitte.
    core = pygame.Rect(0, 0, PADDLE_WIDTH - 52, 3)
    core.center = (body.centerx, body.centery + 1)
    blend_rect(surface, (255, 255, 255, 235), core, 2)
    blend_line(
        surface,
        (255, 255, 255, 150),
        (body.left + 10, body.top + 2),
        (body.right - 10, body.top + 2),
    )
    pygame.draw.rect(
        surface, (*lighten(color, 90), 255), body, 1, border_radius=PADDLE_CORNER_RADIUS
    )
    return surface


@lru_cache(maxsize=8)
def _ball_sprite(color):
    """Ball mit weissglühendem Kern und farbigem Rand."""
    size = BALL_RADIUS * 2 + 2
    surface = pygame.Surface((size, size), pygame.SRCALPHA)
    center = (BALL_RADIUS + 1, BALL_RADIUS + 1)
    for r in range(BALL_RADIUS, 0, -1):
        blend = (1.0 - r / BALL_RADIUS) ** 1.4
        pygame.draw.circle(surface, (*mix(color, WHITE, blend), 255), center, r)
    pygame.draw.circle(surface, (255, 255, 255, 255), (center[0] - 2, center[1] - 2), 2)
    return surface


@lru_cache(maxsize=96)
def _brick_sprite(color, max_hits, damage):
    """Gecachte Grundgrafik eines Steins je Farbe, Staerke und Schaden."""
    surface = pygame.Surface((BRICK_WIDTH + 4, BRICK_HEIGHT + 5), pygame.SRCALPHA)
    rect = pygame.Rect(0, 0, BRICK_WIDTH, BRICK_HEIGHT)
    tint = darken(color, 38 * damage)

    blend_rect(surface, (0, 0, 0, 105), rect.move(3, 4), BRICK_BORDER_RADIUS)
    if max_hits >= 3:
        top, bottom = mix(tint, (230, 234, 245), 0.4), darken(tint, 110)
    else:
        top, bottom = lighten(tint, 80), darken(tint, 60)
    surface.blit(
        rounded_gradient(BRICK_WIDTH, BRICK_HEIGHT, top, bottom, BRICK_BORDER_RADIUS),
        (0, 0),
    )

    # Weicher Glanz in der oberen Haelfte, harte Glanzkante und Schattenkante.
    blend_rect(
        surface,
        (255, 255, 255, 46),
        (3, 2, BRICK_WIDTH - 6, BRICK_HEIGHT // 2 - 2),
        4,
    )
    blend_line(surface, (255, 255, 255, 170), (6, 2), (BRICK_WIDTH - 7, 2))
    blend_line(
        surface,
        (*darken(tint, 140), 170),
        (6, BRICK_HEIGHT - 2),
        (BRICK_WIDTH - 7, BRICK_HEIGHT - 2),
    )

    if max_hits == 2:
        # Verstaerkt: silberner Innenrahmen mit Nieten.
        frame = rect.inflate(-8, -8)
        blend_rect(surface, (235, 240, 252, 190), frame, 3, 1)
        for rivet in (
            (frame.left + 5, frame.centery),
            (frame.right - 6, frame.centery),
        ):
            pygame.draw.circle(surface, (*darken(tint, 110), 255), rivet, 3)
            pygame.draw.circle(surface, (242, 246, 255, 255), rivet, 2)
    elif max_hits >= 3:
        # Gepanzert: diagonale Stahlriffelung und goldener Rand.
        clip = pygame.Surface((BRICK_WIDTH, BRICK_HEIGHT), pygame.SRCALPHA)
        for x in range(-BRICK_HEIGHT, BRICK_WIDTH, 9):
            pygame.draw.line(
                clip, (255, 255, 255, 40), (x, BRICK_HEIGHT), (x + BRICK_HEIGHT, 0), 3
            )
        mask = pygame.Surface((BRICK_WIDTH, BRICK_HEIGHT), pygame.SRCALPHA)
        pygame.draw.rect(
            mask,
            (255, 255, 255, 255),
            mask.get_rect(),
            border_radius=BRICK_BORDER_RADIUS,
        )
        clip.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        surface.blit(clip, (0, 0))
        pygame.draw.rect(
            surface, (*COLOR_GOLD, 255), rect.inflate(-4, -4), 1, border_radius=4
        )

    pygame.draw.rect(
        surface,
        (*lighten(tint, 100), 255),
        rect,
        1,
        border_radius=BRICK_BORDER_RADIUS,
    )
    return surface


def draw_heart(surface, cx, cy, size, color, filled=True):
    """Zeichnet ein kleines Herz ohne abhaengigen Emoji-Font."""
    r = max(2, size // 3)
    points = [
        (cx - 2 * r + 1, cy + r // 2),
        (cx + 2 * r - 1, cy + r // 2),
        (cx, cy + int(2.4 * r)),
    ]
    width = 0 if filled else 1
    pygame.draw.circle(surface, color, (cx - r, cy), r, width)
    pygame.draw.circle(surface, color, (cx + r, cy), r, width)
    pygame.draw.polygon(surface, color, points, width)
    if filled:
        pygame.draw.circle(surface, lighten(color, 120), (cx - r - 1, cy - 1), 1)


def circle_rect_collision(x, y, radius, rect):
    """Liefert Normalenvektor und Eindringtiefe fuer Kreis-gegen-Rechteck.

    Anders als ein Bounding-Box-Test erzeugt dies keine falschen Treffer an
    Rechteck-Ecken. Der Normalenvektor zeigt vom Rechteck zum Ball.
    """
    closest_x = max(rect.left, min(x, rect.right))
    closest_y = max(rect.top, min(y, rect.bottom))
    dx = x - closest_x
    dy = y - closest_y
    distance_sq = dx * dx + dy * dy

    if distance_sq > radius * radius:
        return None
    if distance_sq > 1e-9:
        distance = math.sqrt(distance_sq)
        return dx / distance, dy / distance, radius - distance

    # Ballmittelpunkt liegt im Rechteck: zur naechsten Kante herausschieben.
    candidates = (
        (abs(x - rect.left), -1.0, 0.0),
        (abs(rect.right - x), 1.0, 0.0),
        (abs(y - rect.top), 0.0, -1.0),
        (abs(rect.bottom - y), 0.0, 1.0),
    )
    edge_distance, nx, ny = min(candidates, key=lambda item: item[0])
    return nx, ny, radius + edge_distance


# ============================================================================
# HINTERGRUND
# ============================================================================
HORIZON_Y = 330
VANISH_X = SCREEN_WIDTH // 2


def create_background_surface():
    """Erstellt Verlauf, Nebel, Sterne und das statische Gitter einmalig."""
    background = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT))
    top = (5, 5, 18)
    mid = (20, 10, 44)
    bottom = (8, 6, 22)
    for y in range(SCREEN_HEIGHT):
        t = y / (SCREEN_HEIGHT - 1)
        color = mix(top, mid, t * 2) if t < 0.5 else mix(mid, bottom, t * 2 - 1)
        pygame.draw.line(background, color, (0, y), (SCREEN_WIDTH, y))

    # Nebel in niedriger Aufloesung zeichnen und weich hochskalieren.
    nebula = pygame.Surface((128, 96))
    nebula.fill(BLACK)
    for x, y, radius, color, strength in (
        (22, 70, 46, COLOR_P1, 0.22),
        (108, 72, 46, COLOR_P2, 0.24),
        (64, 34, 38, (120, 60, 255), 0.26),
        (92, 18, 22, (255, 120, 220), 0.12),
        (30, 20, 20, (60, 140, 255), 0.14),
    ):
        add_glow(nebula, x, y, radius, color, strength)
    background.blit(
        pygame.transform.smoothscale(nebula, (SCREEN_WIDTH, SCREEN_HEIGHT)),
        (0, 0),
        special_flags=pygame.BLEND_RGB_ADD,
    )

    rng = random.Random(2000)
    for _ in range(170):
        x = rng.randrange(SCREEN_WIDTH)
        y = rng.randrange(HORIZON_Y + 40)
        brightness = rng.randint(35, 130)
        pygame.draw.circle(
            background,
            (brightness, brightness, min(255, brightness + 40)),
            (x, y),
            1,
        )

    # Horizont-Leuchten und statische Fluchtlinien des Neon-Bodens.
    horizon = pygame.Surface((SCREEN_WIDTH, 60))
    horizon.fill(BLACK)
    for offset in range(30):
        falloff = (1 - offset / 30) ** 2
        color = scale_color((255, 70, 190), 0.35 * falloff)
        pygame.draw.line(horizon, color, (0, 30 - offset), (SCREEN_WIDTH, 30 - offset))
        pygame.draw.line(horizon, color, (0, 30 + offset), (SCREEN_WIDTH, 30 + offset))
    background.blit(horizon, (0, HORIZON_Y - 30), special_flags=pygame.BLEND_RGB_ADD)
    pygame.draw.line(
        background, (255, 110, 210), (0, HORIZON_Y), (SCREEN_WIDTH, HORIZON_Y), 1
    )
    for index in range(-12, 13):
        bottom_x = VANISH_X + index * 110
        pygame.draw.aaline(
            background,
            (70, 34, 110) if index % 3 else (96, 44, 140),
            (VANISH_X + index * 9, HORIZON_Y),
            (bottom_x, SCREEN_HEIGHT),
        )
    return background


def create_vignette_surface():
    """Weiche Randabdunklung, einmal niedrig aufgeloest berechnet."""
    small_w, small_h = 64, 48
    small = pygame.Surface((small_w, small_h), pygame.SRCALPHA)
    for y in range(small_h):
        for x in range(small_w):
            dx = (x + 0.5) / small_w * 2 - 1
            dy = (y + 0.5) / small_h * 2 - 1
            distance = min(1.0, math.hypot(dx * 0.92, dy))
            alpha = int(130 * max(0.0, distance - 0.6) / 0.4)
            small.set_at((x, y), (0, 0, 8, min(130, alpha)))
    return pygame.transform.smoothscale(small, (SCREEN_WIDTH, SCREEN_HEIGHT))


def create_twinkle_stars():
    rng = random.Random(77)
    return [
        (
            rng.randrange(SCREEN_WIDTH),
            rng.randrange(HORIZON_Y - 10),
            rng.uniform(0, math.tau),
            rng.uniform(1.2, 3.4),
            rng.choice((COLOR_P1, COLOR_P2, (200, 210, 255), (255, 230, 170))),
        )
        for _ in range(26)
    ]


def draw_neon_floor(surface, tick):
    """Animierte Querlinien des Synthwave-Bodens (Fluchtlinien sind statisch)."""
    depth = SCREEN_HEIGHT - HORIZON_Y
    scroll = (tick * 0.35) % 1.0
    for index in range(12):
        z = (index + scroll) / 12
        y = HORIZON_Y + int(depth * z * z)
        if y <= HORIZON_Y + 1:
            continue
        glow = 0.25 + 0.75 * z
        color = scale_color((150, 60, 210), glow)
        pygame.draw.line(surface, color, (0, y), (SCREEN_WIDTH, y), 1)


def draw_twinkle_stars(surface, stars, tick):
    for x, y, phase, speed, color in stars:
        shine = 0.5 + 0.5 * math.sin(tick * speed + phase)
        if shine > 0.55:
            add_glow(surface, x, y, 6, color, 0.2 + 0.6 * (shine - 0.55) / 0.45)
            surface.set_at((x, y), lighten(color, 80))


# ============================================================================
# PARTIKEL, TEXTE UND SOUND
# ============================================================================
class Particle:
    """Leichtgewichtiges Effektpartikel: additive Funken oder Stein-Splitter."""

    def __init__(self, x, y, color, kind="spark", speed=3.0):
        self.x = float(x)
        self.y = float(y)
        angle = FX_RANDOM.uniform(0, math.tau)
        velocity = FX_RANDOM.uniform(0.4, 1.0) * speed
        self.dx = math.cos(angle) * velocity
        self.dy = math.sin(angle) * velocity
        self.life = 1.0
        self.decay = FX_RANDOM.uniform(0.02, 0.05)
        self.size = FX_RANDOM.randint(2, 5)
        self.color = color
        self.kind = kind
        self.angle = FX_RANDOM.uniform(0, math.tau)
        self.spin = FX_RANDOM.uniform(-0.3, 0.3)
        if kind == "shard":
            self.dy -= FX_RANDOM.uniform(0.5, 2.0)
            self.decay *= 0.7
            self.size = FX_RANDOM.randint(3, 7)

    def update(self):
        self.x += self.dx
        self.y += self.dy
        if self.kind == "shard":
            self.dy += 0.18
            self.angle += self.spin
        else:
            self.dx *= 0.96
            self.dy = self.dy * 0.96 + 0.06
        self.life -= self.decay

    def draw(self, screen):
        if self.life <= 0:
            return
        if self.kind == "shard":
            radius = self.size * (0.4 + 0.6 * self.life)
            points = [
                (
                    self.x + math.cos(self.angle + offset) * radius * stretch,
                    self.y + math.sin(self.angle + offset) * radius * stretch,
                )
                for offset, stretch in ((0.0, 1.0), (2.3, 0.7), (3.9, 0.9))
            ]
            shade = mix(darken(self.color, 60), self.color, self.life)
            pygame.draw.polygon(screen, shade, points)
            return
        radius = max(2, int(self.size * 1.8 * self.life))
        add_glow(screen, self.x, self.y, radius + 3, self.color, 0.9 * self.life)
        if self.life > 0.35 and screen.get_rect().collidepoint(self.x, self.y):
            screen.set_at((int(self.x), int(self.y)), lighten(self.color, 140))


class Shockwave:
    """Expandierender additiver Ring beim Zerstoeren eines Steins."""

    def __init__(self, x, y, color, max_radius=46, frames=22):
        self.x = x
        self.y = y
        self.color = color
        self.max_radius = max_radius
        self.frames = frames
        self.age = 0

    @property
    def alive(self):
        return self.age < self.frames

    def update(self):
        self.age += 1

    def draw(self, screen):
        progress = self.age / self.frames
        radius = int(6 + (self.max_radius - 6) * (1 - (1 - progress) ** 2))
        radius -= radius % 2
        sprite = _ring_sprite(radius, self.color, _quantize(1 - progress, 8))
        screen.blit(
            sprite,
            (self.x - sprite.get_width() // 2, self.y - sprite.get_height() // 2),
            special_flags=pygame.BLEND_RGB_ADD,
        )


class FloatingText:
    """Aufsteigende Punkte- und Combo-Anzeige."""

    def __init__(self, surface, x, y, frames=48):
        self.surface = surface
        self.x = x
        self.y = float(y)
        self.frames = frames
        self.age = 0

    @property
    def alive(self):
        return self.age < self.frames

    def update(self):
        self.age += 1
        self.y -= 0.9 * (1 - self.age / self.frames) + 0.2

    def draw(self, screen):
        remaining = 1 - self.age / self.frames
        alpha = int(255 * min(1.0, remaining * 2.2))
        self.surface.set_alpha(alpha)
        screen.blit(
            self.surface, self.surface.get_rect(center=(int(self.x), int(self.y)))
        )


class SoundManager:
    """Synthetische, gecachte SFX ohne NumPy oder externe Dateien."""

    BRICK_NOTES = (523, 587, 659, 784, 880, 1047, 1175, 1319)

    def __init__(self):
        self.sounds = {}
        self.muted = False
        try:
            current = pygame.mixer.get_init()
            if current is None or current[1:] != (-16, 1):
                if current is not None:
                    pygame.mixer.quit()
                pygame.mixer.init(
                    frequency=44100,
                    size=-16,
                    channels=1,
                    buffer=512,
                )
            pygame.mixer.set_num_channels(16)
            self._load_synth_sounds()
        except (pygame.error, TypeError, ValueError):
            self.sounds = {}

    @staticmethod
    def _synth(
        freq,
        duration,
        volume=0.1,
        slide=0.0,
        harmonics=((1, 1.0),),
        noise=0.0,
        decay=3.0,
    ):
        """Erzeugt einen kurzen Ton mit Tonhoehen-Slide, Obertoenen und Rauschen."""
        sample_rate = pygame.mixer.get_init()[0]
        frame_count = max(1, int(sample_rate * duration))
        attack = max(1, int(sample_rate * 0.003))
        release = max(1, min(frame_count // 3, int(sample_rate * 0.012)))
        rng = random.Random(int(freq * 7919 + duration * 1000))
        norm = sum(abs(amplitude) for _, amplitude in harmonics) or 1.0
        samples = array("h")
        phase = 0.0
        for index in range(frame_count):
            progress = index / frame_count
            envelope = min(1.0, index / attack) * math.exp(-decay * progress)
            if index >= frame_count - release:
                envelope *= max(0.0, (frame_count - index - 1) / release)
            phase += math.tau * freq * (1.0 + slide * progress) / sample_rate
            value = (
                sum(amplitude * math.sin(phase * h) for h, amplitude in harmonics)
                / norm
            )
            if noise:
                value = value * (1.0 - noise) + rng.uniform(-1.0, 1.0) * noise
            samples.append(int(32767 * volume * envelope * value))
        return samples

    @classmethod
    def _make_sound(cls, *parts):
        samples = array("h")
        for part in parts:
            samples.extend(cls._synth(*part[0], **part[1]))
        return pygame.mixer.Sound(buffer=samples)

    @classmethod
    def _make_beep(cls, freq, duration, volume=0.1, **kwargs):
        return pygame.mixer.Sound(buffer=cls._synth(freq, duration, volume, **kwargs))

    def _load_synth_sounds(self):
        warm = ((1, 0.75), (2, 0.2), (3, 0.05))
        self.sounds = {
            "paddle_hit": self._make_beep(
                330, 0.08, 0.13, slide=0.35, harmonics=warm, decay=4.0
            ),
            "wall_hit": self._make_beep(
                196, 0.05, 0.08, harmonics=((1, 0.8), (3, 0.2)), decay=5.0
            ),
            "brick_break": self._make_beep(
                180, 0.14, 0.12, slide=-0.5, noise=0.45, decay=5.5
            ),
            "life_lost": self._make_beep(
                330, 0.38, 0.17, slide=-0.65, harmonics=warm, decay=2.2
            ),
            "game_over": self._make_sound(
                ((262, 0.16, 0.18), {"harmonics": warm, "decay": 1.5}),
                ((196, 0.16, 0.18), {"harmonics": warm, "decay": 1.5}),
                ((131, 0.42, 0.2), {"harmonics": warm, "slide": -0.2, "decay": 2.5}),
            ),
            "level_up": self._make_sound(
                ((523, 0.08, 0.13), {"harmonics": warm, "decay": 1.2}),
                ((659, 0.08, 0.13), {"harmonics": warm, "decay": 1.2}),
                ((784, 0.08, 0.13), {"harmonics": warm, "decay": 1.2}),
                ((1047, 0.22, 0.14), {"harmonics": warm, "decay": 3.0}),
            ),
        }
        for index, note in enumerate(self.BRICK_NOTES):
            self.sounds[f"brick_hit_{index}"] = self._make_beep(
                note, 0.07, 0.09, harmonics=((1, 0.7), (2, 0.3)), decay=4.5
            )
        self.sounds["brick_hit"] = self.sounds["brick_hit_0"]

    def toggle_mute(self):
        self.muted = not self.muted
        if self.muted and pygame.mixer.get_init():
            pygame.mixer.stop()
        return self.muted

    def play(self, name):
        if not self.muted and name in self.sounds:
            self.sounds[name].play()


# ============================================================================
# SPIEL-OBJEKTE
# ============================================================================
class Paddle:
    def __init__(self, x, color, player_num):
        self.rect = pygame.Rect(x, PADDLE_Y, PADDLE_WIDTH, PADDLE_HEIGHT)
        self.color = color
        self.player_num = player_num
        self.speed = PADDLE_SPEED
        self.flash = 0

    def hide(self):
        """Nimmt das Paddle aus dem Spiel."""
        self.rect.size = (0, 0)

    @property
    def visible(self):
        return self.rect.width > 0

    def move(self, keys):
        delta = 0
        if self.player_num == 1:
            delta -= self.speed if keys[pygame.K_a] else 0
            delta += self.speed if keys[pygame.K_d] else 0
        elif GAME_MODE == "2PLAYER":
            delta -= self.speed if keys[pygame.K_LEFT] else 0
            delta += self.speed if keys[pygame.K_RIGHT] else 0

        self.rect.x += delta
        self.rect.left = max(0, self.rect.left)
        self.rect.right = min(SCREEN_WIDTH, self.rect.right)

    def draw(self, screen, tick=0.0):
        pulse = 0.5 + 0.5 * math.sin(tick * 3.2 + self.player_num)
        add_rect_glow(
            screen,
            self.rect,
            self.color,
            spread=16,
            strength=0.3 + 0.1 * pulse + 0.05 * self.flash,
            radius=PADDLE_CORNER_RADIUS,
        )
        # Lichtreflex auf dem Neon-Boden unter dem Paddle.
        add_glow(
            screen,
            self.rect.centerx,
            self.rect.bottom + 16,
            58,
            self.color,
            0.16 + 0.04 * pulse,
        )
        screen.blit(_paddle_sprite(self.color), (self.rect.x - 4, self.rect.y - 4))
        if self.flash > 0:
            add_rect_glow(
                screen,
                self.rect,
                WHITE,
                spread=10,
                strength=0.07 * self.flash,
                radius=PADDLE_CORNER_RADIUS,
            )
            self.flash -= 1


class Ball:
    def __init__(self, x, y, color, player_num):
        self.color = color
        self.player_num = player_num  # letzter Treffer / Score-Zuordnung
        self.life_owner = player_num  # unveraenderlicher Besitzer des Lebens
        self.radius = BALL_RADIUS
        self.trail = deque(maxlen=12)
        self.active = True
        self.base_speed = BASE_BALL_SPEED
        self.combo = 0
        self.reset(x, y)

    def reset(self, x, y):
        self.x = float(x)
        self.y = float(y)
        self.prev_y = self.y
        self.trail.clear()
        self.launched = False
        self.combo = 0
        self._launch_angle = random.uniform(math.pi / 4, 3 * math.pi / 4)
        self.dx = 0.0
        self.dy = 0.0

    def launch(self):
        """Startet den Ball nur auf einen frischen Tastendruck."""
        if self.active and not self.launched:
            self.launched = True
            self.dx = self.base_speed * math.cos(self._launch_angle)
            self.dy = -self.base_speed * abs(math.sin(self._launch_angle))

    def stick_to(self, paddle):
        """Setzt den Ball auf das Paddle seines festen Lebensbesitzers."""
        self.reset(paddle.rect.centerx, paddle.rect.top - self.radius)
        self.color = paddle.color
        self.player_num = paddle.player_num

    def update(self, paddle=None):
        """Haelt einen wartenden Ball auf dem Paddle; sonst nur Trail-Punkt."""
        if not self.launched and paddle:
            self.x = float(paddle.rect.centerx)
            self.y = float(paddle.rect.top - self.radius)
            return
        self.trail.append((self.x, self.y))

    def advance(self, fraction=1.0):
        """Bewegt den Ball um einen Teil seines Frame-Schritts."""
        self.prev_y = self.y
        self.x += self.dx * fraction
        self.y += self.dy * fraction

    def substeps(self):
        """Teilschritte, damit ein Frame nie weiter als einen halben Radius springt."""
        speed = math.hypot(self.dx, self.dy)
        return max(1, math.ceil(speed / (self.radius * 0.5)))

    def get_rect(self):
        return pygame.Rect(
            int(self.x - self.radius),
            int(self.y - self.radius),
            self.radius * 2,
            self.radius * 2,
        )

    def draw(self, screen):
        trail_count = max(1, self.trail.maxlen)
        for index, (trail_x, trail_y) in enumerate(self.trail, start=1):
            ratio = index / trail_count
            add_glow(
                screen,
                trail_x,
                trail_y,
                max(3, int(self.radius * 1.6 * ratio)),
                self.color,
                0.55 * ratio,
            )

        add_glow(screen, self.x, self.y, 30, self.color, 0.55)
        add_glow(screen, self.x, self.y, 14, lighten(self.color, 80), 0.6)
        screen.blit(
            _ball_sprite(self.color),
            (int(self.x) - BALL_RADIUS - 1, int(self.y) - BALL_RADIUS - 1),
        )


class Brick:
    def __init__(self, x, y, color, max_hits=None):
        self.rect = pygame.Rect(x, y, BRICK_WIDTH, BRICK_HEIGHT)
        self.base_color = color
        if max_hits is None:
            max_hits = 2 if random.random() < 0.3 else 1
        self.max_hits = max(1, int(max_hits))
        self.hits = 0
        self.flash = 0
        self.drop_delay = 0

        rng = random.Random(x * 31 + y * 17)
        center = (BRICK_WIDTH // 2 + rng.randint(-14, 14), BRICK_HEIGHT // 2)
        self._cracks = []
        for _ in range(4):
            mid = (
                (center[0] + rng.randint(8, BRICK_WIDTH - 8)) // 2,
                rng.randint(4, BRICK_HEIGHT - 4),
            )
            endpoint = (
                rng.randint(6, BRICK_WIDTH - 6),
                rng.choice((2, BRICK_HEIGHT - 2, rng.randint(3, BRICK_HEIGHT - 3))),
            )
            self._cracks.append((center, mid, endpoint))

    def hit(self):
        self.hits += 1
        self.flash = 9
        return self.hits >= self.max_hits

    def draw(self, screen, offset_y=0):
        damage = min(self.hits, self.max_hits - 1)
        x, y = self.rect.x, self.rect.y + offset_y
        add_rect_glow(
            screen,
            pygame.Rect(x, y, BRICK_WIDTH, BRICK_HEIGHT),
            self.base_color,
            spread=10,
            strength=0.2 if damage == 0 else 0.12,
            radius=BRICK_BORDER_RADIUS,
        )
        screen.blit(_brick_sprite(self.base_color, self.max_hits, damage), (x, y))

        if damage:
            crack_color = darken(self.base_color, 150)
            light_color = lighten(self.base_color, 60)
            for crack in self._cracks[: 2 + damage]:
                points = [(x + px, y + py) for px, py in crack]
                pygame.draw.lines(screen, crack_color, False, points, 2)
                pygame.draw.lines(
                    screen,
                    light_color,
                    False,
                    [(px + 1, py + 1) for px, py in points],
                    1,
                )

        if self.flash > 0:
            add_rect_glow(
                screen,
                pygame.Rect(x, y, BRICK_WIDTH, BRICK_HEIGHT),
                WHITE,
                spread=6,
                strength=self.flash / 12,
                radius=BRICK_BORDER_RADIUS,
            )
            self.flash -= 1


def build_level_bricks(level):
    """Erzeugt die Steine eines Levels aus den ASCII-Layouts."""
    cycle, index = divmod(level - 1, len(LEVEL_PATTERNS))
    _, rows = LEVEL_PATTERNS[index]
    upgrade_chance = min(0.45, 0.15 * cycle)
    total_width = GRID_COLS * BRICK_WIDTH + (GRID_COLS - 1) * BRICK_PADDING
    start_x = (SCREEN_WIDTH - total_width) // 2
    bricks = []
    for row, line in enumerate(rows):
        for col, cell in enumerate(line[:GRID_COLS]):
            if cell == ".":
                continue
            if cell == "r":
                max_hits = None
            else:
                max_hits = int(cell)
                if cycle and max_hits < 3 and random.random() < upgrade_chance:
                    max_hits += 1
            x = start_x + col * (BRICK_WIDTH + BRICK_PADDING)
            y = BRICK_OFFSET_TOP + row * (BRICK_HEIGHT + BRICK_PADDING)
            brick = Brick(x, y, BRICK_COLORS[row % len(BRICK_COLORS)], max_hits)
            brick.drop_delay = row * 3 + abs(col - GRID_COLS / 2) * 1.2
            bricks.append(brick)
    return bricks


def level_name(level):
    return LEVEL_PATTERNS[(level - 1) % len(LEVEL_PATTERNS)][0]


# ============================================================================
# HAUPTSPIEL
# ============================================================================
class Game:
    def __init__(self):
        pygame.mixer.pre_init(44100, -16, 1, 512)
        pygame.init()

        self.fullscreen = False
        self.screen = self._open_display(fullscreen=False)
        pygame.display.set_caption(f"Psykanoid - Breakout v{VERSION}")
        self._set_icon()
        self.clock = pygame.time.Clock()

        self.fonts = {
            "title": pygame.font.SysFont(UI_FONT, 84, bold=True),
            "large": pygame.font.SysFont(UI_FONT, 48, bold=True),
            "medium": pygame.font.SysFont(UI_FONT, 28, bold=True),
            "small": pygame.font.SysFont(UI_FONT, 19),
            "small_bold": pygame.font.SysFont(UI_FONT, 19, bold=True),
            "tiny": pygame.font.SysFont(UI_FONT, 15, bold=True),
        }
        self._text_cache = OrderedDict()

        self.sound_manager = SoundManager()
        self.running = True
        self.state = "MENU"  # MENU, PLAYING, PAUSED, GAME_OVER
        self.game_mode = "2PLAYER"
        self.level = 1
        self.level_flash_frames = 0
        self.level_drop_frames = 0
        self.shake_frames = 0
        self.shake_strength = 0.0
        self.damage_flash = {1: 0, 2: 0}
        self.frame = 0
        self.game_over_ticks = -GAME_OVER_INPUT_LOCK_MS

        self.particles = []
        self.shockwaves = []
        self.popups = []
        self.bg_surface = create_background_surface()
        self.vignette = create_vignette_surface()
        self.stars = create_twinkle_stars()
        self.world = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT)).convert()
        self._top_bar = self._build_top_bar()
        self._bottom_bar = pygame.Surface(
            (SCREEN_WIDTH, BOTTOM_BAR_HEIGHT), pygame.SRCALPHA
        )
        self._bottom_bar.fill((3, 5, 16, 200))
        pygame.draw.line(
            self._bottom_bar, (70, 82, 125, 150), (0, 0), (SCREEN_WIDTH, 0)
        )
        self._dim_overlay = pygame.Surface(
            (SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA
        )
        self._dim_overlay.fill((2, 3, 12, 190))
        self._panel_cache = {}

        self.scores = {1: 0, 2: 0}
        self.lives = {1: MAX_LIVES, 2: MAX_LIVES}
        self.stats = self._fresh_stats()
        self.session_best = {"SINGLEPLAYER": 0, "2PLAYER": 0}
        self.paddles = []
        self.balls = []
        self.bricks = []
        self.level_brick_total = 1

        self._sync_mode()

    # ------------------------------------------------------------------
    # Display, Text und Layout
    # ------------------------------------------------------------------
    def _open_display(self, fullscreen):
        scaled_flags = pygame.SCALED | (
            pygame.FULLSCREEN if fullscreen else pygame.RESIZABLE
        )
        fallback_flags = pygame.FULLSCREEN if fullscreen else 0
        attempts = (
            (0,)
            if pygame.display.get_driver() == "dummy"
            else (scaled_flags, fallback_flags, 0)
        )
        for flags in attempts:
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    return pygame.display.set_mode(
                        (SCREEN_WIDTH, SCREEN_HEIGHT),
                        flags,
                        vsync=1 if flags & pygame.SCALED else 0,
                    )
            except (pygame.error, TypeError):
                continue
        raise RuntimeError("Pygame konnte kein Anzeigefenster erstellen.")

    def _toggle_fullscreen(self):
        requested = not self.fullscreen
        try:
            self.screen = self._open_display(requested)
            self.fullscreen = bool(self.screen.get_flags() & pygame.FULLSCREEN)
            pygame.display.set_caption(f"Psykanoid - Breakout v{VERSION}")
            self._set_icon()
        except RuntimeError:
            self.fullscreen = False
            self.screen = self._open_display(False)

    @staticmethod
    def _set_icon():
        icon = pygame.Surface((32, 32), pygame.SRCALPHA)
        for index, color in enumerate(BRICK_COLORS[:3]):
            pygame.draw.rect(icon, color, (3 + index * 9, 4, 8, 5), border_radius=2)
        pygame.draw.circle(icon, (*COLOR_P1, 70), (16, 16), 7)
        pygame.draw.circle(icon, WHITE, (16, 16), 3)
        pygame.draw.rect(icon, COLOR_P2, (6, 25, 20, 4), border_radius=2)
        pygame.display.set_icon(icon)

    @staticmethod
    def _build_top_bar():
        bar = pygame.Surface((SCREEN_WIDTH, TOP_BAR_HEIGHT), pygame.SRCALPHA)
        for y in range(TOP_BAR_HEIGHT):
            alpha = int(225 - 50 * y / TOP_BAR_HEIGHT)
            pygame.draw.line(bar, (4, 6, 18, alpha), (0, y), (SCREEN_WIDTH, y))
        for x in range(SCREEN_WIDTH):
            color = mix(COLOR_P1, COLOR_P2, x / (SCREEN_WIDTH - 1))
            bar.set_at((x, TOP_BAR_HEIGHT - 1), (*color, 200))
            bar.set_at((x, TOP_BAR_HEIGHT - 2), (*color, 60))
        return bar

    def _text(self, font_name, text, color):
        key = (font_name, str(text), tuple(color))
        cached = self._text_cache.get(key)
        if cached is not None:
            self._text_cache.move_to_end(key)
            return cached
        rendered = self.fonts[font_name].render(str(text), True, color)
        self._text_cache[key] = rendered
        if len(self._text_cache) > 320:
            self._text_cache.popitem(last=False)
        return rendered

    def _glass_panel(self, width, height, border, radius=22):
        """Gecachtes, halbtransparentes Panel mit Verlauf und Leuchtkante."""
        key = (width, height, tuple(border), radius)
        panel = self._panel_cache.get(key)
        if panel is None:
            panel = pygame.Surface((width, height), pygame.SRCALPHA)
            for y in range(height):
                alpha = int(236 - 40 * y / height)
                color = mix((22, 26, 52), (10, 12, 28), y / height)
                pygame.draw.line(panel, (*color, alpha), (0, y), (width, y))
            mask = pygame.Surface((width, height), pygame.SRCALPHA)
            pygame.draw.rect(
                mask, (255, 255, 255, 255), mask.get_rect(), border_radius=radius
            )
            panel.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            pygame.draw.rect(
                panel, (*border, 255), panel.get_rect(), 2, border_radius=radius
            )
            pygame.draw.line(
                panel,
                (255, 255, 255, 40),
                (radius, 3),
                (width - radius, 3),
                1,
            )
            if len(self._panel_cache) > 12:
                self._panel_cache.clear()
            self._panel_cache[key] = panel
        return panel

    def _draw_panel(self, target, rect, border, radius=22, glow=0.35):
        add_rect_glow(target, rect, border, spread=18, strength=glow, radius=radius)
        target.blit(self._glass_panel(rect.width, rect.height, border, radius), rect)

    @staticmethod
    def _mode_card_rects():
        return (
            ("SINGLEPLAYER", pygame.Rect(96, 290, 395, 114)),
            ("2PLAYER", pygame.Rect(533, 290, 395, 114)),
        )

    @staticmethod
    def _menu_start_rect():
        return pygame.Rect(322, 446, 380, 78)

    @staticmethod
    def _pause_button_rects():
        return (
            pygame.Rect(332, 390, 360, 54),
            pygame.Rect(332, 456, 360, 54),
            pygame.Rect(332, 522, 360, 54),
        )

    @staticmethod
    def _game_over_button_rects():
        return (
            pygame.Rect(332, 535, 360, 54),
            pygame.Rect(332, 601, 360, 54),
        )

    # ------------------------------------------------------------------
    # Setup
    # ------------------------------------------------------------------
    def _sync_mode(self):
        global GAME_MODE
        GAME_MODE = self.game_mode

    @staticmethod
    def _fresh_stats():
        return {
            player: {"bricks": 0, "best_combo": 0, "misses": 0} for player in (1, 2)
        }

    def _start_run(self):
        """Startet einen vollstaendig sauberen Durchlauf."""
        self._sync_mode()
        self.level = 1
        self.level_flash_frames = 0
        self.shake_frames = 0
        self.damage_flash = {1: 0, 2: 0}
        self.scores = {1: 0, 2: 0}
        self.lives = {1: MAX_LIVES, 2: MAX_LIVES}
        self.stats = self._fresh_stats()
        if self.game_mode == "SINGLEPLAYER":
            self.lives[2] = 0
        self._build_level()
        self.state = "PLAYING"

    def _next_level(self):
        self.level += 1
        self.level_flash_frames = LEVEL_BANNER_FRAMES
        self.sound_manager.play("level_up")
        for player in (1, 2):
            if self.lives[player] > 0:
                self.scores[player] += LEVEL_CLEAR_BONUS
        self._build_level()

    def _build_level(self):
        self.particles = []
        self.shockwaves = []
        self.popups = []
        self.level_drop_frames = LEVEL_DROP_FRAMES
        self.paddles = [
            Paddle(SCREEN_WIDTH * 0.25 - PADDLE_WIDTH / 2, COLOR_P1, 1),
            Paddle(SCREEN_WIDTH * 0.75 - PADDLE_WIDTH / 2, COLOR_P2, 2),
        ]
        if self.game_mode == "SINGLEPLAYER":
            self.paddles[0].rect.centerx = SCREEN_WIDTH // 2

        speed = BASE_BALL_SPEED + min(4, self.level - 1) * 0.5
        self.balls = []
        for paddle in self.paddles:
            ball = Ball(
                paddle.rect.centerx,
                paddle.rect.top - BALL_RADIUS,
                paddle.color,
                paddle.player_num,
            )
            ball.base_speed = speed
            self.balls.append(ball)

        for index, player in enumerate((1, 2)):
            if self.lives[player] <= 0:
                self.paddles[index].hide()
                self.balls[index].active = False

        self.bricks = build_level_bricks(self.level)
        self.level_brick_total = max(1, len(self.bricks))

    def _paddle_for(self, player_num):
        return next(
            (
                paddle
                for paddle in self.paddles
                if paddle.player_num == player_num and paddle.visible
            ),
            None,
        )

    def _launch_player_ball(self, player_num):
        for ball in self.balls:
            if ball.life_owner == player_num and ball.active and not ball.launched:
                ball.launch()
                return

    # ------------------------------------------------------------------
    # Effekte
    # ------------------------------------------------------------------
    def _shake(self, frames, strength):
        if strength >= self.shake_strength or self.shake_frames <= 0:
            self.shake_strength = strength
        self.shake_frames = max(self.shake_frames, frames)

    def _emit(self, x, y, color, count, kind="spark", speed=3.0):
        available = max(0, MAX_PARTICLES - len(self.particles))
        for _ in range(min(count, available)):
            self.particles.append(Particle(x, y, color, kind, speed))

    def _popup(self, text, x, y, color, font="small_bold", frames=48):
        if len(self.popups) >= MAX_POPUPS:
            self.popups.pop(0)
        surface = self.fonts[font].render(text, True, color)
        self.popups.append(FloatingText(surface, x, y, frames))

    def _update_effects(self):
        for particle in self.particles:
            particle.update()
        self.particles = [particle for particle in self.particles if particle.life > 0]
        for wave in self.shockwaves:
            wave.update()
        self.shockwaves = [wave for wave in self.shockwaves if wave.alive]
        for popup in self.popups:
            popup.update()
        self.popups = [popup for popup in self.popups if popup.alive]
        if self.shake_frames > 0:
            self.shake_frames -= 1
        for player in (1, 2):
            if self.damage_flash[player] > 0:
                self.damage_flash[player] -= 1
        if self.level_drop_frames > 0:
            self.level_drop_frames -= 1

    # ------------------------------------------------------------------
    # Events und Update
    # ------------------------------------------------------------------
    def _handle_events(self):
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
                continue

            if event.type == getattr(pygame, "WINDOWFOCUSLOST", -1):
                if self.state == "PLAYING":
                    self.state = "PAUSED"
                continue

            if event.type == pygame.MOUSEMOTION and self.state == "MENU":
                for mode, rect in self._mode_card_rects():
                    if rect.collidepoint(event.pos):
                        self.game_mode = mode
                        break

            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self.state == "MENU":
                    for mode, rect in self._mode_card_rects():
                        if rect.collidepoint(event.pos):
                            self.game_mode = mode
                            break
                    if self._menu_start_rect().collidepoint(event.pos):
                        self._start_run()
                elif self.state == "PAUSED":
                    for index, rect in enumerate(self._pause_button_rects()):
                        if rect.collidepoint(event.pos):
                            if index == 0:
                                self.state = "PLAYING"
                            elif index == 1:
                                self._start_run()
                            else:
                                self.state = "MENU"
                            break
                elif self.state == "GAME_OVER":
                    for index, rect in enumerate(self._game_over_button_rects()):
                        if rect.collidepoint(event.pos):
                            if index == 0:
                                self._start_run()
                            else:
                                self.state = "MENU"
                            break

            if event.type != pygame.KEYDOWN:
                continue

            if event.key == pygame.K_F11 or (
                event.key in (pygame.K_RETURN, pygame.K_KP_ENTER)
                and event.mod & pygame.KMOD_ALT
            ):
                self._toggle_fullscreen()
                continue
            if event.key == pygame.K_m:
                self.sound_manager.toggle_mute()
                continue

            if self.state == "MENU":
                if event.key == pygame.K_ESCAPE:
                    self.running = False
                elif event.key in (pygame.K_h, pygame.K_1, pygame.K_KP1):
                    self.game_mode = "SINGLEPLAYER"
                elif event.key in (pygame.K_n, pygame.K_2, pygame.K_KP2):
                    self.game_mode = "2PLAYER"
                elif event.key in (
                    pygame.K_LEFT,
                    pygame.K_RIGHT,
                    pygame.K_UP,
                    pygame.K_DOWN,
                ):
                    self.game_mode = (
                        "2PLAYER"
                        if self.game_mode == "SINGLEPLAYER"
                        else "SINGLEPLAYER"
                    )
                elif event.key in (
                    pygame.K_SPACE,
                    pygame.K_RETURN,
                    pygame.K_KP_ENTER,
                ):
                    self._start_run()

            elif self.state == "PLAYING":
                if event.key in (pygame.K_ESCAPE, pygame.K_p):
                    self.state = "PAUSED"
                elif event.key == pygame.K_w:
                    self._launch_player_ball(1)
                elif event.key == pygame.K_o and self.game_mode == "2PLAYER":
                    self._launch_player_ball(2)
                elif event.key == pygame.K_SPACE and self.game_mode == "SINGLEPLAYER":
                    self._launch_player_ball(1)

            elif self.state == "PAUSED":
                if event.key in (pygame.K_ESCAPE, pygame.K_p):
                    self.state = "PLAYING"
                elif event.key == pygame.K_r:
                    self._start_run()
                elif event.key in (pygame.K_q, pygame.K_BACKSPACE):
                    self.state = "MENU"

            elif self.state == "GAME_OVER":
                # Kurze Sperre: wer beim letzten Fehlball noch Leertaste
                # haemmert, soll die Auswertung trotzdem sehen.
                locked = (
                    pygame.time.get_ticks() - self.game_over_ticks
                    < GAME_OVER_INPUT_LOCK_MS
                )
                if (
                    event.key
                    in (
                        pygame.K_SPACE,
                        pygame.K_RETURN,
                        pygame.K_KP_ENTER,
                    )
                    and not locked
                ):
                    self._start_run()
                elif event.key == pygame.K_ESCAPE:
                    self.state = "MENU"

    def _update_playing(self):
        keys = pygame.key.get_pressed()
        for paddle in self.paddles:
            if paddle.visible:
                paddle.move(keys)

        for ball in self.balls:
            if ball.active:
                ball.update(self._paddle_for(ball.life_owner))

        # Substeps verhindern Tunneling durch Stein-Ecken bei hohem Tempo.
        moving = [ball for ball in self.balls if ball.active and ball.launched]
        steps = max((ball.substeps() for ball in moving), default=1)
        for _ in range(steps):
            for ball in moving:
                if ball.active and ball.launched:
                    ball.advance(1.0 / steps)
            self._handle_collisions()
            if self.state != "PLAYING":
                break
        self._update_effects()

        if self.level_flash_frames > 0:
            self.level_flash_frames -= 1

        if not self.bricks and self.state == "PLAYING":
            self._next_level()

    def _ensure_playable_ball(self):
        """Defensives Invariant: ein lebender Spieler bekommt immer seinen Ball."""
        if any(ball.active for ball in self.balls):
            return
        for player in (1, 2):
            if self.lives[player] <= 0:
                continue
            paddle = self._paddle_for(player)
            if paddle:
                ball = next(
                    (
                        candidate
                        for candidate in self.balls
                        if candidate.life_owner == player
                    ),
                    None,
                )
                if ball:
                    ball.active = True
                    ball.stick_to(paddle)
                return

    def _lose_life(self, ball):
        """Belastet immer den festen Ballbesitzer, nicht den letzten Treffer."""
        player = ball.life_owner
        if self.lives[player] <= 0:
            ball.active = False
            self._check_game_over()
            return

        self.sound_manager.play("life_lost")
        self.lives[player] = max(0, self.lives[player] - 1)
        self.scores[player] = max(0, self.scores[player] - MISS_PENALTY)
        self.stats[player]["misses"] += 1
        self.damage_flash[player] = 30
        self._shake(18, 7.0)
        impact_x = max(20, min(SCREEN_WIDTH - 20, ball.x))
        self._emit(impact_x, SCREEN_HEIGHT - 40, ball.color, 26, speed=6.0)
        self.shockwaves.append(
            Shockwave(int(impact_x), SCREEN_HEIGHT - 40, (255, 70, 90), 90, 30)
        )
        self._popup(
            f"-{MISS_PENALTY}",
            impact_x,
            SCREEN_HEIGHT - 80,
            (255, 110, 120),
            "medium",
        )

        if self.lives[player] > 0:
            paddle = self._paddle_for(player)
            if paddle:
                ball.stick_to(paddle)
                return

        ball.active = False
        paddle = self._paddle_for(player)
        if paddle:
            paddle.hide()

        # Ein ausgeschiedener letzter Treffer darf keinen fremden Ball besitzen.
        for other in self.balls:
            if other.active and other.player_num == player:
                owner_paddle = self._paddle_for(other.life_owner)
                if owner_paddle:
                    other.color = owner_paddle.color
                    other.player_num = other.life_owner

        self._check_game_over()
        if self.state == "PLAYING":
            self._ensure_playable_ball()

    def _check_game_over(self):
        if self.game_mode == "SINGLEPLAYER":
            game_over = self.lives[1] <= 0
        else:
            game_over = self.lives[1] <= 0 and self.lives[2] <= 0
        if game_over and self.state != "GAME_OVER":
            self.sound_manager.play("game_over")
            self.state = "GAME_OVER"
            self.game_over_ticks = pygame.time.get_ticks()
            best = max(self.scores.values())
            if best > self.session_best[self.game_mode]:
                self.session_best[self.game_mode] = best

    def _handle_collisions(self):
        for ball in self.balls:
            if not ball.active or not ball.launched:
                continue

            if ball.x - ball.radius <= 0:
                ball.x = float(ball.radius)
                ball.dx = abs(ball.dx)
                self.sound_manager.play("wall_hit")
                self._emit(0, ball.y, ball.color, 4, speed=2.5)
            elif ball.x + ball.radius >= SCREEN_WIDTH:
                ball.x = float(SCREEN_WIDTH - ball.radius)
                ball.dx = -abs(ball.dx)
                self.sound_manager.play("wall_hit")
                self._emit(SCREEN_WIDTH, ball.y, ball.color, 4, speed=2.5)

            if ball.y - ball.radius <= TOP_BAR_HEIGHT:
                ball.y = float(TOP_BAR_HEIGHT + ball.radius)
                ball.dy = abs(ball.dy)
                self.sound_manager.play("wall_hit")
                self._emit(ball.x, TOP_BAR_HEIGHT, ball.color, 4, speed=2.5)

            if ball.y - ball.radius > SCREEN_HEIGHT:
                self._lose_life(ball)
                continue

            for paddle in self.paddles:
                collision = (
                    circle_rect_collision(ball.x, ball.y, ball.radius, paddle.rect)
                    if paddle.visible and ball.dy > 0
                    else None
                )
                if collision is None:
                    continue

                normal_x, normal_y, penetration = collision
                came_from_above = ball.prev_y + ball.radius <= paddle.rect.top + 1
                if normal_y > -0.35 and not came_from_above:
                    # Seiten- oder Unterkontakt: nur seitlich abprallen, der Ball
                    # darf nicht mehr auf das Paddle "gerettet" werden.
                    if normal_x and ball.dx * normal_x < 0:
                        ball.dx = -ball.dx
                    ball.x += normal_x * (penetration + 0.01)
                    continue

                self.sound_manager.play("paddle_hit")
                ball.color = paddle.color
                ball.player_num = paddle.player_num
                ball.combo = 0
                paddle.flash = 10

                hit_point = (ball.x - paddle.rect.centerx) / (PADDLE_WIDTH / 2)
                hit_point = max(-1.0, min(1.0, hit_point))
                if abs(hit_point) < 0.12:
                    # Ein perfekter Mittentreffer darf keinen endlosen
                    # senkrechten Korridor erzeugen.
                    if ball.dx > 0:
                        hit_point = 0.12
                    elif ball.dx < 0:
                        hit_point = -0.12
                    else:
                        hit_point = 0.12 if ball.life_owner == 1 else -0.12
                bounce_angle = hit_point * (math.pi / 3)
                speed = min(math.hypot(ball.dx, ball.dy) + 0.2, ball.base_speed * 1.5)
                ball.dx = speed * math.sin(bounce_angle)
                ball.dy = -speed * math.cos(bounce_angle)
                ball.y = float(paddle.rect.top - ball.radius)
                self._emit(ball.x, paddle.rect.top, paddle.color, 8, speed=3.5)
                break

            for brick in self.bricks[:]:
                collision = circle_rect_collision(
                    ball.x,
                    ball.y,
                    ball.radius,
                    brick.rect,
                )
                if collision is None:
                    continue

                normal_x, normal_y, penetration = collision
                velocity_dot = ball.dx * normal_x + ball.dy * normal_y
                if velocity_dot >= 0:
                    continue

                ball.x += normal_x * (penetration + 0.01)
                ball.y += normal_y * (penetration + 0.01)
                ball.dx -= 2 * velocity_dot * normal_x
                ball.dy -= 2 * velocity_dot * normal_y
                self._prevent_flat_angle(ball)

                if brick.hit():
                    self._destroy_brick(brick, ball)
                else:
                    self.sound_manager.play("brick_hit_0")
                    self.scores[ball.player_num] += BRICK_HIT_SCORE
                    self._emit(
                        ball.x - normal_x * ball.radius,
                        ball.y - normal_y * ball.radius,
                        lighten(brick.base_color, 60),
                        6,
                        speed=2.5,
                    )
                break

    @staticmethod
    def _prevent_flat_angle(ball):
        """Verhindert fast waagerechte Baelle, die ewig zwischen Waenden pendeln."""
        speed = math.hypot(ball.dx, ball.dy)
        min_vertical = speed * 0.22
        if speed > 0 and abs(ball.dy) < min_vertical:
            direction = 1.0 if ball.dy >= 0 else -1.0
            ball.dy = direction * min_vertical
            horizontal = math.sqrt(max(0.0, speed * speed - min_vertical**2))
            ball.dx = math.copysign(horizontal, ball.dx or 1.0)

    def _destroy_brick(self, brick, ball):
        self.bricks.remove(brick)
        ball.combo += 1
        player = ball.player_num
        bonus = COMBO_STEP_BONUS * min(ball.combo - 1, COMBO_BONUS_CAP)
        points = BRICK_SCORE + bonus
        self.scores[player] += points
        stats = self.stats[player]
        stats["bricks"] += 1
        stats["best_combo"] = max(stats["best_combo"], ball.combo)

        self.sound_manager.play(
            f"brick_hit_{min(ball.combo - 1, len(SoundManager.BRICK_NOTES) - 1)}"
        )
        self.sound_manager.play("brick_break")
        cx, cy = brick.rect.center
        self._emit(cx, cy, brick.base_color, 8, "shard", speed=4.0)
        self._emit(cx, cy, lighten(brick.base_color, 40), 10, speed=4.5)
        self.shockwaves.append(Shockwave(cx, cy, brick.base_color))
        self._shake(6, 2.0 + min(ball.combo, 6) * 0.35)

        popup_color = COLOR_GOLD if ball.combo >= 3 else lighten(ball.color, 60)
        self._popup(f"+{points}", cx, cy - 4, popup_color)
        if ball.combo >= 3:
            self._popup(
                f"COMBO x{ball.combo}", cx, cy - 26, COLOR_GOLD, "tiny", frames=40
            )

    # ------------------------------------------------------------------
    # Zeichnen
    # ------------------------------------------------------------------
    def _draw_backdrop(self, surface, tick):
        surface.blit(self.bg_surface, (0, 0))
        draw_neon_floor(surface, tick)
        draw_twinkle_stars(surface, self.stars, tick)
        # Vignette nur auf den Hintergrund: Spielobjekte bleiben voll leuchtend.
        surface.blit(self.vignette, (0, 0))

    def _draw_menu(self):
        tick = pygame.time.get_ticks() / 1000
        pulse = 0.5 + 0.5 * math.sin(tick * 2.2)
        mouse_pos = pygame.mouse.get_pos()
        screen = self.screen
        self._draw_backdrop(screen, tick)

        # Dekorative, langsam schwebende Steinreihe ueber dem Titel.
        for index, color in enumerate(BRICK_COLORS):
            x = 172 + index * 88
            y = 36 + int(4 * math.sin(tick * 1.6 + index * 0.7))
            brick_rect = pygame.Rect(x, y, BRICK_WIDTH, BRICK_HEIGHT)
            add_rect_glow(screen, brick_rect, color, spread=10, strength=0.22)
            screen.blit(_brick_sprite(color, 1, 0), (x, y))

        title_center = (SCREEN_WIDTH // 2, 138)
        add_rect_glow(
            screen,
            pygame.Rect(SCREEN_WIDTH // 2 - 250, 106, 500, 64),
            (120, 70, 255),
            spread=40,
            strength=0.18 + 0.1 * pulse,
            radius=30,
        )
        offset = 2 + int(2 * pulse)
        for color, dx in ((COLOR_P2, offset), (COLOR_P1, -offset)):
            ghost = self._text("title", "PSYKANOID", color)
            ghost.set_alpha(190)
            screen.blit(
                ghost, ghost.get_rect(center=(title_center[0] + dx, title_center[1]))
            )
            ghost.set_alpha(None)
        title = self._text("title", "PSYKANOID", WHITE)
        screen.blit(title, title.get_rect(center=title_center))

        subtitle = self._text(
            "small",
            "Breakout neu geladen: Solo-Run oder lokales Neon-Duell",
            (190, 198, 228),
        )
        screen.blit(subtitle, subtitle.get_rect(center=(SCREEN_WIDTH // 2, 200)))
        badge_text = self._text("tiny", f"NEON ARCADE  ·  v{VERSION}", (150, 190, 215))
        badge = badge_text.get_rect(center=(SCREEN_WIDTH // 2, 228)).inflate(26, 10)
        pygame.draw.rect(screen, (15, 22, 42), badge, border_radius=12)
        pygame.draw.rect(screen, (72, 105, 145), badge, 1, border_radius=12)
        screen.blit(badge_text, badge_text.get_rect(center=badge.center))

        panel = pygame.Rect(65, 248, 894, 420)
        self._draw_panel(screen, panel, (80, 94, 160), glow=0.12)

        heading = self._text("tiny", "SPIELMODUS WÄHLEN", (150, 162, 205))
        screen.blit(heading, heading.get_rect(center=(SCREEN_WIDTH // 2, 272)))

        cards = (
            (
                "SINGLEPLAYER",
                "SOLO RUN",
                "Ein Paddle · A/D · Start W oder Leertaste",
                "1",
                COLOR_P1,
            ),
            (
                "2PLAYER",
                "NEON DUELL",
                "Zwei Paddles · zwei Bälle · Punkteklau",
                "2",
                COLOR_P2,
            ),
        )
        for (mode, rect), (_, name, description, key, color) in zip(
            self._mode_card_rects(), cards, strict=True
        ):
            selected = self.game_mode == mode
            hovered = rect.collidepoint(mouse_pos)
            if selected:
                add_rect_glow(
                    screen,
                    rect,
                    color,
                    spread=22,
                    strength=0.28 + 0.14 * pulse,
                    radius=16,
                )
            top_fill = darken(color, 170) if selected else (24, 28, 52)
            if hovered and not selected:
                top_fill = (32, 37, 66)
            screen.blit(
                rounded_gradient(rect.width, rect.height, top_fill, (10, 12, 26), 16),
                rect,
            )
            border = color if selected or hovered else (72, 80, 118)
            pygame.draw.rect(
                screen,
                border,
                rect,
                3 if selected else 2,
                border_radius=16,
            )

            key_rect = pygame.Rect(rect.x + 18, rect.y + 23, 54, 68)
            pygame.draw.rect(screen, (6, 9, 20), key_rect, border_radius=11)
            pygame.draw.rect(screen, color, key_rect, 2, border_radius=11)
            key_text = self._text("medium", key, color)
            screen.blit(key_text, key_text.get_rect(center=key_rect.center))

            name_text = self._text(
                "medium", name, WHITE if selected else (220, 224, 240)
            )
            desc_text = self._text("tiny", description, (165, 174, 205))
            screen.blit(name_text, (rect.x + 92, rect.y + 24))
            screen.blit(desc_text, (rect.x + 92, rect.y + 67))

            if selected:
                check = self._text("tiny", "● BEREIT", color)
                screen.blit(check, (rect.right - check.get_width() - 18, rect.y + 16))

        start_rect = self._menu_start_rect()
        start_hover = start_rect.collidepoint(mouse_pos)
        add_rect_glow(
            screen,
            start_rect,
            COLOR_GOOD,
            spread=22,
            strength=0.22 + 0.2 * pulse + (0.1 if start_hover else 0),
            radius=17,
        )
        screen.blit(
            rounded_gradient(
                start_rect.width,
                start_rect.height,
                (40, 140, 95) if start_hover else (28, 105, 72),
                (10, 44, 32),
                17,
            ),
            start_rect,
        )
        pygame.draw.rect(
            screen,
            lighten(COLOR_GOOD, int(10 + 30 * pulse)),
            start_rect,
            3,
            border_radius=17,
        )
        start_text = self._text("medium", "SPIEL STARTEN", WHITE)
        start_hint = self._text(
            "tiny", "ENTER  /  LEERTASTE  /  KLICK", (175, 250, 208)
        )
        screen.blit(
            start_text,
            start_text.get_rect(center=(start_rect.centerx, start_rect.centery - 10)),
        )
        screen.blit(
            start_hint,
            start_hint.get_rect(center=(start_rect.centerx, start_rect.centery + 21)),
        )

        tips = (
            ("← → / 1 2", "Modus"),
            ("F11", "Vollbild"),
            ("M", "Ton aus" if not self.sound_manager.muted else "Ton an"),
            ("ESC", "Beenden"),
        )
        tip_surfaces = [
            (
                self._text("tiny", key, (220, 226, 246)),
                self._text("tiny", label, (120, 132, 170)),
            )
            for key, label in tips
        ]
        widths = [
            max(key.get_width(), label.get_width()) + 32 for key, label in tip_surfaces
        ]
        total_width = sum(widths) + 18 * (len(widths) - 1)
        x = (SCREEN_WIDTH - total_width) // 2
        for (key_text, label_text), width in zip(tip_surfaces, widths, strict=True):
            tip_rect = pygame.Rect(x, 570, width, 65)
            pygame.draw.rect(screen, (12, 16, 32), tip_rect, border_radius=12)
            pygame.draw.rect(screen, (56, 66, 101), tip_rect, 1, border_radius=12)
            screen.blit(
                key_text, key_text.get_rect(center=(tip_rect.centerx, tip_rect.y + 20))
            )
            screen.blit(
                label_text,
                label_text.get_rect(center=(tip_rect.centerx, tip_rect.y + 44)),
            )
            x += width + 18

        best = max(self.session_best.values())
        footer_text = (
            f"Bester Run dieser Sitzung: {best} Punkte"
            if best
            else "Keine Assets, kein Tracking, keine Ladezeit — nur Pygame."
        )
        footer = self._text("tiny", footer_text, (96, 112, 150))
        screen.blit(footer, footer.get_rect(center=(SCREEN_WIDTH // 2, 712)))

    def _draw_lives(self, x, y, player, color, align_right=False):
        heart_size = 12
        gap = heart_size * 2 + 4
        for index in range(MAX_LIVES):
            heart_x = x - index * gap if align_right else x + index * gap
            filled = index < self.lives[player]
            if filled:
                add_glow(self.screen, heart_x, y + 4, 14, color, 0.35)
            heart_color = color if filled else (58, 62, 88)
            draw_heart(self.screen, heart_x, y, heart_size, heart_color, filled=filled)

    def _draw_ui(self):
        screen = self.screen
        screen.blit(self._top_bar, (0, 0))
        screen.blit(self._bottom_bar, (0, SCREEN_HEIGHT - BOTTOM_BAR_HEIGHT))

        score_1 = self._text("medium", f"{self.scores[1]:06d}", COLOR_P1)
        label_1 = self._text("tiny", "SPIELER 1", darken(COLOR_P1, 80))
        screen.blit(label_1, (22, 8))
        screen.blit(score_1, (20, 20))
        self._draw_lives(170, 32, 1, COLOR_P1)

        if self.game_mode == "2PLAYER":
            score_2 = self._text("medium", f"{self.scores[2]:06d}", COLOR_P2)
            label_2 = self._text("tiny", "SPIELER 2", darken(COLOR_P2, 80))
            screen.blit(label_2, (SCREEN_WIDTH - label_2.get_width() - 22, 8))
            screen.blit(score_2, (SCREEN_WIDTH - score_2.get_width() - 20, 20))
            self._draw_lives(SCREEN_WIDTH - 170, 32, 2, COLOR_P2, align_right=True)
        else:
            best = self._text(
                "tiny",
                f"BEST {max(self.session_best['SINGLEPLAYER'], self.scores[1]):06d}",
                (120, 132, 170),
            )
            screen.blit(best, (SCREEN_WIDTH - best.get_width() - 22, 24))

        level_text = self._text(
            "small_bold",
            f"LEVEL {self.level}  ·  {level_name(self.level).upper()}",
            (235, 237, 248),
        )
        screen.blit(level_text, level_text.get_rect(center=(SCREEN_WIDTH // 2, 18)))
        progress = 1 - len(self.bricks) / self.level_brick_total
        bar = pygame.Rect(SCREEN_WIDTH // 2 - 120, 36, 240, 8)
        pygame.draw.rect(screen, (22, 26, 48), bar, border_radius=4)
        if progress > 0:
            fill = pygame.Rect(bar.x, bar.y, max(8, int(bar.width * progress)), 8)
            pygame.draw.rect(
                screen, mix(COLOR_P1, COLOR_P2, progress), fill, border_radius=4
            )
            add_glow(screen, fill.right - 3, fill.centery, 12, WHITE, 0.25)
        pygame.draw.rect(screen, (70, 80, 120), bar, 1, border_radius=4)
        bricks_text = self._text("tiny", f"{len(self.bricks)} STEINE", (120, 132, 170))
        screen.blit(bricks_text, bricks_text.get_rect(center=(SCREEN_WIDTH // 2, 53)))

        if self.game_mode == "SINGLEPLAYER":
            controls = (
                "A / D bewegen   ·   W oder LEER starten   ·   P Pause   ·   M Ton"
            )
        else:
            controls = "P1 A/D + W   ·   P2 Pfeile + O   ·   P/ESC Pause   ·   M Ton"
        control_text = self._text("tiny", controls, (120, 132, 170))
        screen.blit(
            control_text,
            control_text.get_rect(
                center=(SCREEN_WIDTH // 2, SCREEN_HEIGHT - BOTTOM_BAR_HEIGHT // 2)
            ),
        )

    def _draw_world(self, surface, tick):
        self._draw_backdrop(surface, tick)

        if self.game_mode == "2PLAYER":
            for y in range(TOP_BAR_HEIGHT + 12, PADDLE_Y - 20, 34):
                pygame.draw.line(
                    surface,
                    (46, 50, 84),
                    (SCREEN_WIDTH // 2, y),
                    (SCREEN_WIDTH // 2, y + 12),
                    2,
                )

        # Rote Gefahrenzone fuer Fehlbaelle, flackert nach Lebensverlust auf.
        for player, paddle_x in ((1, SCREEN_WIDTH * 0.25), (2, SCREEN_WIDTH * 0.75)):
            if self.damage_flash[player] > 0:
                center_x = (
                    SCREEN_WIDTH // 2 if self.game_mode == "SINGLEPLAYER" else paddle_x
                )
                add_glow(
                    surface,
                    center_x,
                    SCREEN_HEIGHT,
                    260,
                    (255, 40, 70),
                    0.6 * self.damage_flash[player] / 30,
                )

        drop = self.level_drop_frames
        for brick in self.bricks:
            offset_y = 0
            if drop > 0:
                local = max(0.0, (LEVEL_DROP_FRAMES - drop) - brick.drop_delay)
                progress = min(1.0, local / 18)
                eased = 1 - (1 - progress) ** 3
                offset_y = -int((1 - eased) * (brick.rect.bottom + 20))
            brick.draw(surface, offset_y)

        for particle in self.particles:
            particle.draw(surface)
        for wave in self.shockwaves:
            wave.draw(surface)
        for paddle in self.paddles:
            if paddle.visible:
                paddle.draw(surface, tick)
        for ball in self.balls:
            if ball.active:
                ball.draw(surface)
        for popup in self.popups:
            popup.draw(surface)

    def _draw_launch_prompts(self):
        for ball in self.balls:
            if not ball.active or ball.launched:
                continue
            if ball.life_owner == 1 and self.game_mode == "SINGLEPLAYER":
                key_name = "W / LEER"
            else:
                key_name = "W" if ball.life_owner == 1 else "O"
            prompt = self._text("tiny", f"{key_name}  ·  BALL STARTEN", WHITE)
            bob = int(3 * math.sin(pygame.time.get_ticks() / 180))
            prompt_rect = prompt.get_rect(center=(int(ball.x), int(ball.y - 38 + bob)))
            panel = prompt_rect.inflate(18, 8)
            panel.clamp_ip(self.screen.get_rect())
            prompt_rect.center = panel.center
            pygame.draw.rect(self.screen, (8, 11, 25), panel, border_radius=9)
            pygame.draw.rect(self.screen, ball.color, panel, 1, border_radius=9)
            self.screen.blit(prompt, prompt_rect)

    def _draw_scene(self):
        tick = pygame.time.get_ticks() / 1000
        self._draw_world(self.world, tick)

        offset = (0, 0)
        if self.shake_frames > 0 and self.state == "PLAYING":
            strength = self.shake_strength * min(1.0, self.shake_frames / 8)
            offset = (
                round(FX_RANDOM.uniform(-strength, strength)),
                round(FX_RANDOM.uniform(-strength, strength)),
            )
        if offset != (0, 0):
            self.screen.fill(BG_COLOR)
        self.screen.blit(self.world, offset)

        self._draw_launch_prompts()
        self._draw_ui()

        if self.level_flash_frames > 0:
            self._draw_level_banner()

    def _draw_level_banner(self):
        progress = 1 - self.level_flash_frames / LEVEL_BANNER_FRAMES
        alpha = min(1.0, progress * 6, self.level_flash_frames / 30)
        center_y = SCREEN_HEIGHT // 2 + 30
        band = pygame.Rect(0, center_y - 52, SCREEN_WIDTH, 104)
        add_rect_glow(
            self.screen,
            band.inflate(-SCREEN_WIDTH // 3, -40),
            (140, 80, 255),
            spread=50,
            strength=0.35 * alpha,
            radius=40,
        )
        title = self._text("large", f"LEVEL {self.level}", WHITE)
        subtitle = self._text(
            "small_bold",
            f"{level_name(self.level).upper()}  ·  +{LEVEL_CLEAR_BONUS} BONUS",
            COLOR_GOLD,
        )
        slide = int((1 - min(1.0, progress * 5)) * 60)
        for surface, y in ((title, center_y - 12), (subtitle, center_y + 30)):
            surface.set_alpha(int(255 * alpha))
            self.screen.blit(
                surface, surface.get_rect(center=(SCREEN_WIDTH // 2 - slide, y))
            )
            surface.set_alpha(255)

    def _draw_action_button(self, rect, text, key, color, hovered=False):
        if hovered:
            add_rect_glow(self.screen, rect, color, spread=14, strength=0.3, radius=13)
        self.screen.blit(
            rounded_gradient(
                rect.width,
                rect.height,
                (44, 50, 78) if hovered else (30, 34, 58),
                (14, 16, 32),
                13,
            ),
            rect,
        )
        pygame.draw.rect(
            self.screen, color, rect, 3 if hovered else 2, border_radius=13
        )
        key_rect = pygame.Rect(rect.x + 12, rect.y + 9, 66, rect.height - 18)
        pygame.draw.rect(self.screen, (7, 10, 21), key_rect, border_radius=9)
        pygame.draw.rect(self.screen, color, key_rect, 1, border_radius=9)
        key_text = self._text("tiny", key, color)
        label = self._text("small_bold", text, WHITE)
        self.screen.blit(key_text, key_text.get_rect(center=key_rect.center))
        self.screen.blit(label, label.get_rect(midleft=(rect.x + 98, rect.centery)))

    def _draw_pause(self):
        self.screen.blit(self._dim_overlay, (0, 0))
        panel = pygame.Rect(282, 195, 460, 420)
        self._draw_panel(self.screen, panel, COLOR_P1)
        title = self._text("large", "PAUSE", WHITE)
        subtitle = self._text("small", "Der Run wartet auf dich.", (165, 178, 213))
        self.screen.blit(title, title.get_rect(center=(panel.centerx, 262)))
        self.screen.blit(subtitle, subtitle.get_rect(center=(panel.centerx, 318)))

        mouse_pos = pygame.mouse.get_pos()
        buttons = (
            ("WEITERSPIELEN", "ESC / P", COLOR_GOOD),
            ("RUN NEU STARTEN", "R", (255, 215, 80)),
            ("ZUM HAUPTMENÜ", "Q", COLOR_P2),
        )
        for rect, (label, key, color) in zip(
            self._pause_button_rects(), buttons, strict=True
        ):
            self._draw_action_button(
                rect, label, key, color, rect.collidepoint(mouse_pos)
            )

    def _draw_stat_column(self, x, player, color):
        stats = self.stats[player]
        rows = (
            ("Punkte", f"{self.scores[player]}"),
            ("Steine", f"{stats['bricks']}"),
            ("Beste Combo", f"x{stats['best_combo']}"),
            ("Fehlbälle", f"{stats['misses']}"),
        )
        header = self._text("small_bold", f"SPIELER {player}", color)
        self.screen.blit(header, header.get_rect(midtop=(x, 330)))
        for index, (label, value) in enumerate(rows):
            y = 364 + index * 30
            label_text = self._text("small", label, (140, 150, 188))
            value_text = self._text("small_bold", value, (232, 236, 250))
            self.screen.blit(label_text, (x - 100, y))
            self.screen.blit(value_text, (x + 100 - value_text.get_width(), y))

    def _draw_game_over(self):
        self.screen.blit(self._dim_overlay, (0, 0))
        panel = pygame.Rect(232, 150, 560, 530)

        if self.game_mode == "SINGLEPLAYER":
            title = "RUN BEENDET"
            title_color = COLOR_P1
            result = f"Level {self.level} erreicht"
        elif self.scores[1] > self.scores[2]:
            title, title_color = "SPIELER 1 GEWINNT", COLOR_P1
            result = f"{self.scores[1]} : {self.scores[2]}  ·  Level {self.level}"
        elif self.scores[2] > self.scores[1]:
            title, title_color = "SPIELER 2 GEWINNT", COLOR_P2
            result = f"{self.scores[1]} : {self.scores[2]}  ·  Level {self.level}"
        else:
            title, title_color = "UNENTSCHIEDEN", WHITE
            result = f"{self.scores[1]} : {self.scores[2]}  ·  Level {self.level}"

        self._draw_panel(self.screen, panel, title_color, glow=0.3)
        title_text = self._text("large", title, title_color)
        result_text = self._text("small_bold", result, (220, 224, 242))
        self.screen.blit(title_text, title_text.get_rect(center=(panel.centerx, 215)))
        self.screen.blit(result_text, result_text.get_rect(center=(panel.centerx, 270)))
        pygame.draw.line(
            self.screen, (60, 70, 110), (panel.x + 40, 302), (panel.right - 40, 302)
        )

        if self.game_mode == "SINGLEPLAYER":
            self._draw_stat_column(panel.centerx, 1, COLOR_P1)
        else:
            self._draw_stat_column(panel.centerx - 130, 1, COLOR_P1)
            self._draw_stat_column(panel.centerx + 130, 2, COLOR_P2)

        best = self.session_best[self.game_mode]
        best_text = self._text(
            "tiny", f"SITZUNGSREKORD {best}", COLOR_GOLD if best else (120, 130, 170)
        )
        self.screen.blit(best_text, best_text.get_rect(center=(panel.centerx, 505)))

        mouse_pos = pygame.mouse.get_pos()
        buttons = (
            ("NOCH EIN RUN", "ENTER", COLOR_GOOD),
            ("ZUM HAUPTMENÜ", "ESC", COLOR_P2),
        )
        for rect, (label, key, color) in zip(
            self._game_over_button_rects(), buttons, strict=True
        ):
            self._draw_action_button(
                rect, label, key, color, rect.collidepoint(mouse_pos)
            )

    def _draw(self):
        self.frame += 1
        if self.state == "MENU":
            self._draw_menu()
        else:
            self._draw_scene()
            if self.state == "PAUSED":
                self._draw_pause()
            elif self.state == "GAME_OVER":
                self._draw_game_over()
        pygame.display.flip()

    # ------------------------------------------------------------------
    # Hauptschleife
    # ------------------------------------------------------------------
    def run(self):
        accumulator = 0.0
        while self.running:
            target_fps = FPS if self.state == "PLAYING" else IDLE_FPS
            elapsed = min(0.1, self.clock.tick(target_fps) / 1000.0)
            self._handle_events()

            if self.state == "PLAYING":
                accumulator += elapsed
                steps = 0
                while (
                    accumulator >= FIXED_STEP and steps < 6 and self.state == "PLAYING"
                ):
                    self._update_playing()
                    accumulator -= FIXED_STEP
                    steps += 1
            else:
                accumulator = 0.0

            self._draw()
        return 0


def main():
    try:
        return Game().run()
    finally:
        pygame.quit()


if __name__ == "__main__":
    sys.exit(main())
