from __future__ import annotations

import math
import random
import threading
import warnings
from collections import OrderedDict, deque
from functools import lru_cache
from itertools import pairwise
from typing import TypedDict

import pygame

VERSION = "1.2.0"
UI_FONT = "segoeui,dejavusans,arial"
Color = tuple[int, int, int]


def lighten(color, amount):
    """Hellt eine RGB-Farbe auf (fuer Highlights ohne Alpha-Tricks)."""
    return tuple(min(255, c + amount) for c in color[:3])


def darken(color, amount):
    """Dunkelt eine RGB-Farbe ab."""
    return tuple(max(0, c - amount) for c in color[:3])


@lru_cache(maxsize=256)
def cached_circle_sprite(radius, color, alpha=255):
    """Gecachter Kreis fuer Glows, Trails und Partikel."""
    radius = max(1, int(radius))
    sprite = pygame.Surface((radius * 2 + 2, radius * 2 + 2), pygame.SRCALPHA)
    pygame.draw.circle(
        sprite,
        (*color[:3], max(0, min(255, int(alpha)))),
        (radius + 1, radius + 1),
        radius,
    )
    return sprite


@lru_cache(maxsize=96)
def cached_ring_sprite(radius, color, alpha=255, width=2):
    """Gecachter transparenter Ring."""
    radius = max(1, int(radius))
    sprite = pygame.Surface((radius * 2 + 4, radius * 2 + 4), pygame.SRCALPHA)
    pygame.draw.circle(
        sprite,
        (*color[:3], max(0, min(255, int(alpha)))),
        (radius + 2, radius + 2),
        radius,
        max(1, int(width)),
    )
    return sprite


@lru_cache(maxsize=64)
def cached_panel_sprite(width, height, border_color, fill, radius=14):
    """Gecachte Glasflaeche fuer HUD- und Menue-Panels."""
    sprite = pygame.Surface((int(width), int(height)), pygame.SRCALPHA)
    rect = sprite.get_rect()
    pygame.draw.rect(sprite, fill, rect, border_radius=radius)
    pygame.draw.rect(sprite, (*border_color[:3], 205), rect, 2, border_radius=radius)
    if width > 24:
        pygame.draw.line(sprite, (255, 255, 255, 32), (12, 3), (width - 12, 3), 1)
    return sprite


@lru_cache(maxsize=32)
def cached_fill_sprite(width, height, fill, radius=0):
    """Gecachte einfarbige Alpha-Flaeche fuer Overlays und Panel-Glows."""
    sprite = pygame.Surface((int(width), int(height)), pygame.SRCALPHA)
    if radius:
        pygame.draw.rect(sprite, fill, sprite.get_rect(), border_radius=int(radius))
    else:
        sprite.fill(fill)
    return sprite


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


@lru_cache(maxsize=256)
def _glow_sprite(radius, color, strength=1.0):
    """Weicher radialer Lichtfleck fuer ``BLEND_RGB_ADD`` (Schwarz addiert nichts)."""
    radius = max(2, int(radius))
    sprite = pygame.Surface((radius * 2 + 1, radius * 2 + 1))
    sprite.fill((0, 0, 0))
    for r in range(radius, 0, -1):
        falloff = 1.0 - r / radius
        pygame.draw.circle(
            sprite,
            scale_color(color, strength * falloff * falloff),
            (radius, radius),
            r,
        )
    return sprite


def add_glow(target, x, y, radius, color, strength=1.0):
    """Additives Licht zentriert auf ``(x, y)``."""
    radius = max(2, int(radius))
    radius -= radius % 2
    sprite = _glow_sprite(radius, tuple(color[:3]), _quantize(strength))
    target.blit(
        sprite,
        (int(x) - radius, int(y) - radius),
        special_flags=pygame.BLEND_RGB_ADD,
    )


@lru_cache(maxsize=160)
def _soft_blob(radius, color, alpha):
    """Weicher Alpha-Kreis (Rauch, Schatten, Brandflecken)."""
    radius = max(2, int(radius))
    sprite = pygame.Surface((radius * 2 + 1, radius * 2 + 1), pygame.SRCALPHA)
    for r in range(radius, 0, -1):
        falloff = (1.0 - r / radius) ** 0.8
        pygame.draw.circle(
            sprite,
            (*color[:3], int(alpha * falloff)),
            (radius, radius),
            r,
        )
    return sprite


def blit_soft_blob(target, x, y, radius, color, alpha):
    radius = max(2, int(radius))
    radius -= radius % 2
    sprite = _soft_blob(radius, tuple(color[:3]), int(alpha) // 8 * 8)
    target.blit(sprite, (int(x) - radius, int(y) - radius))


def rounded_gradient(width, height, top, bottom, radius=0, alpha=255):
    """Vertikaler Farbverlauf mit abgerundeten Ecken als Alpha-Flaeche."""
    width, height = max(1, int(width)), max(1, int(height))
    surface = pygame.Surface((width, height), pygame.SRCALPHA)
    for y in range(height):
        color = mix(top, bottom, y / max(1, height - 1))
        pygame.draw.line(surface, (*color, alpha), (0, y), (width - 1, y))
    if radius:
        mask = pygame.Surface((width, height), pygame.SRCALPHA)
        pygame.draw.rect(
            mask, (255, 255, 255, 255), mask.get_rect(), border_radius=radius
        )
        surface.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    return surface


def silhouette(surface, rgba=(0, 0, 0, 110)):
    """Einfarbige Kopie mit identischer Form (fuer Schatten und Treffer-Blitze)."""
    shadow = surface.copy()
    shadow.fill((0, 0, 0), special_flags=pygame.BLEND_RGB_MULT)
    shadow.fill(rgba[:3], special_flags=pygame.BLEND_RGB_ADD)
    shadow.fill((255, 255, 255, rgba[3]), special_flags=pygame.BLEND_RGBA_MULT)
    return shadow


# ============================================================================
# PANZER-GRAFIK: vorgerenderte, rotierte Sprites statt Rechtecken
# ============================================================================
TANK_ART_SCALE = 2
TANK_CANVAS = 136
TANK_ANGLE_STEP = 5
TREAD_FRAMES = 4

# (Wannenlaenge, Breite inkl. Ketten, Kettenbreite) in 2x-Pixeln.
TANK_DIMENSIONS = {
    "player": (78, 66, 17),
    "scout": (72, 56, 13),
    "gunner": (78, 66, 17),
    "brute": (86, 76, 19),
}


def _tank_paint(color):
    """Lackfarbe: Spielerfarben leicht entsaettigt, damit Metall glaubwuerdig wirkt."""
    return mix(color, (92, 96, 104), 0.2)


def _draw_tread(surface, rect, frame):
    """Kette mit Glieder-Animation (Phase = frame)."""
    pygame.draw.rect(surface, (22, 24, 28), rect.inflate(2, 2), border_radius=6)
    pygame.draw.rect(surface, (48, 51, 58), rect, border_radius=6)
    pygame.draw.line(
        surface,
        (86, 90, 100),
        (rect.left + 4, rect.top + 2),
        (rect.right - 5, rect.top + 2),
        2,
    )
    step = 8
    offset = frame * step // TREAD_FRAMES
    for x in range(rect.left + 3 - step + offset, rect.right - 2, step):
        if x < rect.left + 3:
            continue
        pygame.draw.line(
            surface, (28, 30, 35), (x, rect.top + 3), (x, rect.bottom - 3), 3
        )
        pygame.draw.line(
            surface,
            (70, 74, 82),
            (x + 2, rect.top + 4),
            (x + 2, rect.bottom - 4),
            1,
        )
    pygame.draw.rect(surface, (18, 19, 22), rect, 1, border_radius=6)


def _build_hull(style, color, frame):
    size = TANK_CANVAS
    surface = pygame.Surface((size, size), pygame.SRCALPHA)
    cx = cy = size // 2
    length, width, tread = TANK_DIMENSIONS[style]
    paint = _tank_paint(color)
    left = cx - length // 2
    top = cy - width // 2

    upper = pygame.Rect(left, top, length, tread)
    lower = pygame.Rect(left, top + width - tread, length, tread)
    _draw_tread(surface, upper, frame)
    _draw_tread(surface, lower, frame)

    body = pygame.Rect(left + 5, top + tread - 5, length - 10, width - 2 * tread + 10)
    if style == "scout":
        body = pygame.Rect(left + 3, top + tread - 3, length - 6, width - 2 * tread + 6)
    surface.blit(
        rounded_gradient(
            body.width, body.height, lighten(paint, 55), darken(paint, 55), 9
        ),
        body.topleft,
    )

    # Keilfoermige Frontpanzerung (Richtung +x) mit Lichtkante.
    front = [
        (body.right - 16, body.top + 3),
        (body.right - 2, body.top + 10),
        (body.right - 2, body.bottom - 10),
        (body.right - 16, body.bottom - 3),
    ]
    pygame.draw.polygon(surface, lighten(paint, 30), front)
    pygame.draw.line(
        surface,
        lighten(paint, 95),
        (body.right - 3, body.top + 11),
        (body.right - 3, body.bottom - 11),
        2,
    )

    # Motorabdeckung mit Lueftungsgitter am Heck.
    grille = pygame.Rect(body.left + 5, body.top + 9, 14, body.height - 18)
    pygame.draw.rect(surface, darken(paint, 85), grille, border_radius=3)
    for gy in range(grille.top + 4, grille.bottom - 2, 5):
        pygame.draw.line(
            surface,
            darken(paint, 125),
            (grille.left + 3, gy),
            (grille.right - 3, gy),
            2,
        )

    # Panzerplatten-Fugen.
    pygame.draw.line(
        surface,
        darken(paint, 70),
        (body.left + 24, body.top + 4),
        (body.left + 24, body.bottom - 4),
        1,
    )
    pygame.draw.line(
        surface,
        darken(paint, 70),
        (body.right - 18, body.top + 4),
        (body.right - 18, body.bottom - 4),
        1,
    )

    if style == "player":
        # Rennstreifen in Teamfarbe.
        stripe = pygame.Rect(body.left + 22, cy - 4, body.width - 38, 8)
        pygame.draw.rect(surface, lighten(color, 60), stripe, border_radius=3)
        pygame.draw.rect(surface, darken(color, 60), stripe, 1, border_radius=3)
    elif style == "brute":
        # Schwere Seitenschuerzen mit Nieten ueber den Ketten.
        for skirt in (
            pygame.Rect(left + 10, top - 1, length - 22, 10),
            pygame.Rect(left + 10, top + width - 9, length - 22, 10),
        ):
            surface.blit(
                rounded_gradient(
                    skirt.width,
                    skirt.height,
                    lighten(paint, 25),
                    darken(paint, 70),
                    3,
                ),
                skirt.topleft,
            )
            pygame.draw.rect(surface, darken(paint, 110), skirt, 1, border_radius=3)
            for rx in range(skirt.left + 6, skirt.right - 3, 12):
                pygame.draw.circle(surface, lighten(paint, 80), (rx, skirt.centery), 2)
        # Rammsporn an der Front.
        pygame.draw.polygon(
            surface,
            (70, 72, 78),
            [
                (body.right - 2, cy - 14),
                (body.right + 7, cy),
                (body.right - 2, cy + 14),
            ],
        )
    elif style == "scout":
        # Leichte Seitenleisten fuer die schlanke Silhouette.
        for y in (body.top + 5, body.bottom - 7):
            pygame.draw.line(
                surface,
                lighten(paint, 70),
                (body.left + 26, y),
                (body.right - 20, y),
                2,
            )
    else:
        for rx, ry in (
            (body.left + 30, body.top + 6),
            (body.left + 30, body.bottom - 7),
            (body.right - 24, body.top + 6),
            (body.right - 24, body.bottom - 7),
        ):
            pygame.draw.circle(surface, lighten(paint, 70), (rx, ry), 2)

    # Scheinwerfer vorne.
    for ly in (body.top + 6, body.bottom - 7):
        pygame.draw.circle(surface, (255, 244, 200), (body.right - 6, ly), 3)
    pygame.draw.rect(surface, darken(paint, 120), body, 2, border_radius=9)
    return surface


def _build_turret(style, color):
    size = TANK_CANVAS
    surface = pygame.Surface((size, size), pygame.SRCALPHA)
    cx = cy = size // 2
    paint = _tank_paint(color)
    barrel_dark = (58, 62, 70)
    barrel_light = (150, 156, 168)

    def barrel(y_offset, thickness, length):
        rect = pygame.Rect(cx + 8, cy + y_offset - thickness // 2, length, thickness)
        surface.blit(
            rounded_gradient(
                rect.width, rect.height, barrel_light, barrel_dark, thickness // 2
            ),
            rect.topleft,
        )
        pygame.draw.rect(surface, (28, 30, 34), rect, 1, border_radius=thickness // 2)
        brake = pygame.Rect(rect.right - 10, rect.centery - thickness // 2 - 3, 11, 0)
        brake.height = thickness + 6
        pygame.draw.rect(surface, (44, 47, 54), brake, border_radius=3)
        pygame.draw.rect(surface, (20, 21, 24), brake, 1, border_radius=3)
        pygame.draw.line(
            surface,
            (120, 126, 138),
            (brake.left + 2, brake.top + 2),
            (brake.right - 3, brake.top + 2),
            1,
        )

    if style == "brute":
        barrel(-9, 10, 54)
        barrel(9, 10, 54)
        turret = pygame.Rect(0, 0, 52, 46)
    elif style == "scout":
        barrel(0, 7, 58)
        turret = pygame.Rect(0, 0, 32, 32)
    elif style == "gunner":
        barrel(0, 11, 54)
        turret = pygame.Rect(0, 0, 40, 40)
    else:
        barrel(0, 11, 56)
        turret = pygame.Rect(0, 0, 42, 38)
    turret.center = (cx - 4, cy)

    radius = turret.height // 2 if style in ("scout", "gunner") else 12
    surface.blit(
        rounded_gradient(
            turret.width,
            turret.height,
            lighten(paint, 70),
            darken(paint, 45),
            radius,
        ),
        turret.topleft,
    )
    pygame.draw.rect(surface, darken(paint, 120), turret, 2, border_radius=radius)
    # Luke und Glanzpunkt.
    hatch = (turret.centerx - 6, turret.centery - 5)
    pygame.draw.circle(surface, darken(paint, 60), hatch, 7)
    pygame.draw.circle(surface, lighten(paint, 40), hatch, 7, 2)
    pygame.draw.circle(surface, (255, 255, 255), (hatch[0] - 2, hatch[1] - 2), 2)
    if style == "player":
        pygame.draw.line(
            surface,
            (30, 32, 36),
            (turret.left + 8, turret.bottom - 6),
            (turret.left - 10, turret.bottom + 8),
            2,
        )
        pygame.draw.circle(surface, lighten(color, 80), (turret.right - 8, cy), 3)
    elif style == "brute":
        for rx, ry in (
            (turret.left + 6, turret.top + 6),
            (turret.right - 7, turret.top + 6),
            (turret.left + 6, turret.bottom - 7),
            (turret.right - 7, turret.bottom - 7),
        ):
            pygame.draw.circle(surface, lighten(paint, 70), (rx, ry), 2)
    return surface


@lru_cache(maxsize=32)
def _tank_base_sprites(style, color):
    hulls = tuple(_build_hull(style, color, frame) for frame in range(TREAD_FRAMES))
    turret = _build_turret(style, color)
    return (
        hulls,
        turret,
        silhouette(hulls[0], (0, 0, 0, 120)),
        silhouette(turret, (0, 0, 0, 105)),
    )


@lru_cache(maxsize=1400)
def _rotated_tank_part(part, style, color, frame, angle):
    hulls, turret, hull_shadow, turret_shadow = _tank_base_sprites(style, color)
    source = {
        "hull": hulls[frame],
        "turret": turret,
        "hull_shadow": hull_shadow,
        "turret_shadow": turret_shadow,
    }[part]
    return pygame.transform.rotozoom(source, -angle, 1 / TANK_ART_SCALE)


def _snap_angle(angle):
    return int(round(angle / TANK_ANGLE_STEP) * TANK_ANGLE_STEP) % 360


def turn_towards(current, target, max_step):
    """Dreht einen Winkel auf dem kuerzesten Weg um hoechstens ``max_step``."""
    delta = (target - current + 180) % 360 - 180
    if abs(delta) <= max_step:
        return target % 360
    return (current + math.copysign(max_step, delta)) % 360


def draw_tank_sprite(
    surface, style, color, center, hull_angle, turret_angle, tread_frame=0
):
    """Zeichnet Schatten, Wanne und Turm eines Panzers."""
    cx, cy = int(center[0]), int(center[1])
    hull_q = _snap_angle(hull_angle)
    turret_q = _snap_angle(turret_angle)
    color = tuple(color[:3])
    for part, angle, frame, dx, dy in (
        ("hull_shadow", hull_q, 0, 4, 6),
        ("hull", hull_q, tread_frame % TREAD_FRAMES, 0, 0),
        ("turret_shadow", turret_q, 0, 3, 5),
        ("turret", turret_q, 0, 0, 0),
    ):
        sprite = _rotated_tank_part(part, style, color, frame, angle)
        surface.blit(
            sprite,
            (
                cx + dx - sprite.get_width() // 2,
                cy + dy - sprite.get_height() // 2,
            ),
        )


class TankVisual:
    """Rein visueller Zustand eines Panzers (Wannenwinkel, Kettenphase)."""

    def __init__(self, hull_angle=-90.0) -> None:
        self.hull_angle = hull_angle % 360
        self.turret_angle = hull_angle % 360
        self.last_center = None
        self.tread_distance = 0.0
        self.hit_flash = 0

    def track(self, center, turret_target, hull_target=None):
        """Aktualisiert Winkel aus der tatsaechlichen Bewegung."""
        moved = 0.0
        if self.last_center is not None:
            dx = center[0] - self.last_center[0]
            dy = center[1] - self.last_center[1]
            moved = math.hypot(dx, dy)
            if moved > 0.35 and hull_target is None:
                hull_target = math.degrees(math.atan2(dy, dx))
        self.last_center = center
        if hull_target is not None:
            self.hull_angle = turn_towards(self.hull_angle, hull_target, 14)
        self.turret_angle = turn_towards(self.turret_angle, turret_target, 18)
        self.tread_distance += moved
        if self.hit_flash > 0:
            self.hit_flash -= 1
        return moved

    @property
    def tread_frame(self):
        return int(self.tread_distance / 2.2) % TREAD_FRAMES


def draw_status_bar(surface, center_x, top, ratio, color, width=34, segments=0):
    """Kompakte Lebensleiste mit dunklem Rahmen und optionalen Segmenten."""
    ratio = max(0.0, min(1.0, ratio))
    back = pygame.Rect(0, 0, width + 4, 8)
    back.midtop = (int(center_x), int(top))
    pygame.draw.rect(surface, (8, 10, 16), back, border_radius=4)
    inner = back.inflate(-4, -4)
    if ratio > 0:
        fill = pygame.Rect(inner.x, inner.y, max(2, int(inner.width * ratio)), 4)
        pygame.draw.rect(surface, color, fill, border_radius=2)
        pygame.draw.line(
            surface, lighten(color, 90), fill.topleft, (fill.right - 1, fill.top)
        )
    if segments > 1:
        for index in range(1, segments):
            x = inner.x + inner.width * index // segments
            pygame.draw.line(surface, (8, 10, 16), (x, inner.top), (x, inner.bottom))


def normalized_touch_to_logical(
    x: float,
    y: float,
    logical_size: tuple[int, int],
    window_size: tuple[int, int],
) -> tuple[int, int]:
    """Rechnet Touchpunkte durch den zentrierten SDL-Letterbox-Viewport."""
    logical_width, logical_height = logical_size
    window_width, window_height = window_size
    scale = min(window_width / logical_width, window_height / logical_height)
    if scale <= 0:
        return (-1, -1)
    offset_x = (window_width - logical_width * scale) / 2
    offset_y = (window_height - logical_height * scale) / 2
    return (
        round((x * window_width - offset_x) / scale),
        round((y * window_height - offset_y) / scale),
    )


def move_rect_with_collisions(rect, dx, dy, walls, remainder, blockers=()):
    """Bewegt ein Rect mit Subpixel-Rest und achsengetrennter Kollision."""
    total_x = remainder.x + float(dx)
    step_x = math.trunc(total_x)
    remainder.x = total_x - step_x
    if step_x:
        old_x = rect.x
        rect.x += step_x
        collided = False
        for wall in walls:
            if rect.colliderect(wall.rect):
                collided = True
                if step_x > 0:
                    rect.right = wall.rect.left
                else:
                    rect.left = wall.rect.right
        if any(rect.colliderect(obj.rect) for obj in blockers):
            rect.x = old_x
            collided = True
        if rect.left < 0:
            rect.left = 0
            collided = True
        elif rect.right > Config.WIDTH:
            rect.right = Config.WIDTH
            collided = True
        if collided:
            remainder.x = 0.0

    total_y = remainder.y + float(dy)
    step_y = math.trunc(total_y)
    remainder.y = total_y - step_y
    if step_y:
        old_y = rect.y
        rect.y += step_y
        collided = False
        for wall in walls:
            if rect.colliderect(wall.rect):
                collided = True
                if step_y > 0:
                    rect.bottom = wall.rect.top
                else:
                    rect.top = wall.rect.bottom
        if any(rect.colliderect(obj.rect) for obj in blockers):
            rect.y = old_y
            collided = True
        if rect.top < 0:
            rect.top = 0
            collided = True
        elif rect.bottom > Config.HEIGHT:
            rect.bottom = Config.HEIGHT
            collided = True
        if collided:
            remainder.y = 0.0


class MapConfig(TypedDict, total=False):
    name: str
    desc: str
    type: str
    color: Color
    steel_ratio: float
    brick_ratio: float


MissionEnemy = tuple[int, int, str, str]


class MissionConfig(TypedDict):
    title: str
    difficulty: str
    intro: str
    victory: str
    enemies: list[MissionEnemy]


# ============================================================================
# KONFIGURATION
# ============================================================================
class Config:
    # Spielfeld
    WIDTH = 1600
    HEIGHT = 1200
    GRID_SIZE = 50
    FPS = 60
    IDLE_FPS = 30

    # Farben
    COLOR_BLACK = (0, 0, 0)
    COLOR_WHITE = (255, 255, 255)
    COLOR_P1 = (255, 255, 0)  # Yellow
    COLOR_P2 = (0, 255, 0)  # Green
    COLOR_ENEMY = (255, 0, 0)  # Red
    COLOR_BRICK = (139, 69, 19)
    COLOR_STEEL = (169, 169, 169)
    COLOR_EAGLE = (255, 215, 0)
    COLOR_TEXT = (255, 255, 255)
    COLOR_PARTICLE = (255, 165, 0)

    # Erweiterte Farben für bessere Optik
    COLOR_P1_GLOW = (255, 255, 100)
    COLOR_P2_GLOW = (100, 255, 100)
    COLOR_ENEMY_BRIGHT = (255, 80, 80)
    COLOR_BRICK_LIGHT = (180, 100, 50)
    COLOR_STEEL_HIGHLIGHT = (200, 200, 210)
    COLOR_FIRE = [
        (255, 80, 0),
        (255, 160, 0),
        (255, 220, 0),
        (255, 255, 50),
        (255, 60, 0),
    ]
    COLOR_SMOKE = [(80, 80, 80), (100, 100, 100), (120, 120, 120), (60, 60, 60)]
    COLOR_SPARK = [(255, 255, 200), (255, 200, 100), (255, 255, 255)]

    # Gameplay
    PLAYER_SPEED = 4
    BULLET_SPEED = 7
    ENEMY_SPEED = 2
    ENEMY_HP = 2
    MAX_LIVES = 3
    ENEMY_SPAWN_INTERVAL = 60  # Frames (1 Sekunde)
    TOTAL_WAVES = 10

    # Score
    START_SCORE = 0
    ENEMY_SCORE = 100
    BRICK_SCORE = 10
    STEEL_SCORE = 50
    WAVE_SCORE = 500

    # Map Settings
    MAPS: dict[str, MapConfig] = {
        "classic": {
            "name": "Classic",
            "desc": "Symmetrische Stadt",
            "type": "curated",
            "color": (255, 220, 60),
        },
        "industrial": {
            "name": "Industrial",
            "desc": "Breite Stahl-Lanes",
            "steel_ratio": 0.42,
            "color": (80, 220, 255),
        },
        "desert": {
            "name": "Desert Ruins",
            "desc": "Ruinen & Flanken",
            "brick_ratio": 0.72,
            "color": (255, 178, 82),
        },
        "arena": {
            "name": "Neon Arena",
            "desc": "Offene Neon-Arena",
            "color": (205, 150, 255),
        },
        "crossfire": {
            "name": "Crossfire",
            "desc": "Vier Basen, heiße Mitte",
            "color": (255, 95, 95),
        },
        "islands": {
            "name": "Islands",
            "desc": "Inseln & Brücken",
            "color": (90, 255, 170),
        },
        "depot": {
            "name": "Neon Depot",
            "desc": "Container & Gassen",
            "color": (70, 240, 255),
        },
        "citadel": {
            "name": "Citadel",
            "desc": "Festung & Tore",
            "color": (255, 130, 110),
        },
        "mission_1": {
            "name": "Mission 1: Tor",
            "desc": "Tutorial: Pythaner-Tor",
            "color": (120, 255, 160),
        },
        "mission_2": {
            "name": "Mission 2: Rostpass",
            "desc": "Quest: Konvoi sichern",
            "color": (255, 195, 80),
        },
        "mission_3": {
            "name": "Mission 3: Ferrum-Brücke",
            "desc": "Finale: Rust-Angriff stoppen",
            "color": (255, 105, 105),
        },
    }
    MAP_ORDER: list[str] = [
        "classic",
        "industrial",
        "desert",
        "arena",
        "crossfire",
        "islands",
        "depot",
        "citadel",
    ]
    MISSION_ORDER: list[str] = ["mission_1", "mission_2", "mission_3"]
    FFA_TOTAL_TANKS = 8

    MISSION_DATA: dict[str, MissionConfig] = {
        "mission_1": {
            "title": "Die letzte Hoffnung",
            "difficulty": "super leicht",
            "intro": "Kommandant: Die Rusts greifen das Pythaner-Tor an! Ihr seid unsere letzte Hoffnung. Ziele: Bewegen, zielen, zwei Vorposten ausschalten.",
            "victory": "Kommandant: Hervorragend, Pythy-Wan! Das Tor steht.",
            "enemies": [
                (1350, 210, "scout", "Leicht"),
                (1260, 850, "scout", "Leicht"),
            ],
        },
        "mission_2": {
            "title": "Der Rostpass",
            "difficulty": "leicht",
            "intro": "Kommandant: Die Rusts versperren den Rostpass. Pythy-Wan, räumt die Barrikaden und schützt unseren kleinen Konvoi.",
            "victory": "Kommandant: Saubere Arbeit! Der Rostpass ist frei.",
            "enemies": [
                (1280, 220, "scout", "Leicht"),
                (1370, 520, "gunner", "Leicht"),
                (1180, 870, "gunner", "Mittel"),
                (740, 190, "scout", "Leicht"),
            ],
        },
        "mission_3": {
            "title": "Ferrum-Brücke",
            "difficulty": "mittel",
            "intro": "Kommandant: Letzte Meldung: Ein Rust-Trupp rollt zur Ferrum-Brücke. Pythy-Wan, haltet sie auf, bevor sie Pythania erreichen!",
            "victory": "Kommandant: Fantastisch! Die Rusts ziehen sich zurück.",
            "enemies": [
                (1310, 220, "scout", "Mittel"),
                (1380, 430, "gunner", "Mittel"),
                (1180, 760, "gunner", "Mittel"),
                (920, 930, "brute", "Mittel"),
                (540, 220, "scout", "Mittel"),
                (410, 780, "brute", "Schwer"),
            ],
        },
    }

    # Wave Settings (TOTAL_WAVES ist oben bei Gameplay definiert)
    BOSS_WAVE = 10  # Boss-Welle am Ende
    TIME_LIMIT = 300  # Sekunden (5 Minuten) für Horde/Missionen
    FFA_TIME_LIMIT = 600  # Sekunden (10 Minuten) für längere Deathmatches
    EAGLE_MAX_HEALTH = 5
    EAGLE_HIT_INVULNERABILITY_FRAMES = 45
    EAGLE_WAVE_REPAIR = 1

    # AI Settings
    AI_REACTION_FRAMES = 15
    AI_SHOOT_ACCURACY = 0.85
    PARTICLE_COUNT_MULTIPLIER = 1
    MAX_PARTICLES = 260
    MAX_BULLETS = 180
    MAX_EFFECTS = 90
    MAX_POPUPS = 24
    MAX_DECALS = 720
    END_SCREEN_INPUT_LOCK_MS = 650
    SPAWN_FREEZE_FRAMES = 30
    SPAWN_PROTECTION_FRAMES = 150
    TEXT_CACHE_MAX = 512
    AMBIENT_VOLUME = 0.08

    # Enemy Types
    SCOUT_SPEED = 3
    SCOUT_HP = 1
    SCOUT_SPAWN_CHANCE = 0.3

    GUNNER_SPEED = 2
    GUNNER_HP = 2
    GUNNER_SPAWN_CHANCE = 0.5

    BRUTE_SPEED = 1
    BRUTE_HP = 4
    BRUTE_SPAWN_CHANCE = 0.2

    # Powerups
    POWERUP_SPAWN_CHANCE = 0.1
    SHIELD_MAX_CHARGES = 3
    DOUBLE_SHOOT_DURATION = 15  # Sekunden
    REPAIR_AMOUNT = 2  # Health-Punkte (max. Config.MAX_LIVES * 2)

    # Sound Settings (Hochwertige synthetisierte Sounds)
    SOUND_SAMPLE_RATE = 48000
    MUSIC_VOLUME = 0.25  # Standard Lautstärke Musik (0.0 - 1.0)
    SFX_VOLUME = 0.6  # Standard Lautstärke SFX (0.0 - 1.0)
    MAX_SOUNDS = 24  # Gleichzeitige Wiedergabe-Kanaele, nicht Stereo-Kanaele


# ============================================================================
# ENUMS
# ============================================================================
class GameState:
    MENU = "MENU"
    MAIN_MENU = "MAIN_MENU"
    LEVEL_SELECT = "LEVEL_SELECT"
    PLAYING = "PLAYING"
    PAUSED = "PAUSED"
    GAME_OVER = "GAME_OVER"
    VICTORY = "VICTORY"


class GameMode:
    FFA = "FFA"
    HORDE = "HORDE"
    MISSIONS = "MISSIONS"


class Difficulty:
    EASY = "Leicht"
    MEDIUM = "Mittel"
    HARD = "Schwer"
    MIXED = "Mixed"
    ORDER = [EASY, MEDIUM, HARD, MIXED]
    AI_POOL = [EASY, MEDIUM, HARD]
    LABELS = {
        EASY: "Leicht",
        MEDIUM: "Mittel",
        HARD: "Schwer",
        MIXED: "Mixed",
    }


class WallType:
    BRICK = "brick"
    STEEL = "steel"


class EnemyState:
    PATROL = "patrol"
    CHASE = "chase"
    ATTACK = "attack"
    RETREAT = "retreat"


# ============================================================================
# BACKGROUND RENDERER
# ============================================================================
class BackgroundRenderer:
    """Map-spezifischer, gecachter Pixel-Art-Boden mit subtiler Atmosphäre."""

    THEMES = {
        "classic": {
            "base": (18, 20, 30),
            "tile": (29, 32, 45),
            "line": (52, 57, 80),
            "accent": (255, 220, 60),
        },
        "industrial": {
            "base": (14, 19, 23),
            "tile": (25, 31, 36),
            "line": (54, 65, 72),
            "accent": (80, 220, 255),
        },
        "desert": {
            "base": (48, 38, 24),
            "tile": (72, 58, 36),
            "line": (112, 86, 48),
            "accent": (255, 178, 82),
        },
        "arena": {
            "base": (13, 16, 32),
            "tile": (25, 28, 48),
            "line": (67, 58, 105),
            "accent": (205, 150, 255),
        },
        "crossfire": {
            "base": (30, 17, 24),
            "tile": (45, 27, 36),
            "line": (90, 47, 58),
            "accent": (255, 95, 95),
        },
        "islands": {
            "base": (12, 33, 30),
            "tile": (22, 48, 42),
            "line": (48, 92, 76),
            "accent": (90, 255, 170),
        },
        "depot": {
            "base": (10, 19, 28),
            "tile": (20, 37, 48),
            "line": (52, 80, 96),
            "accent": (70, 240, 255),
        },
        "citadel": {
            "base": (35, 25, 28),
            "tile": (54, 42, 46),
            "line": (92, 65, 66),
            "accent": (255, 130, 110),
        },
        "mission_1": {
            "base": (16, 28, 24),
            "tile": (28, 48, 38),
            "line": (62, 94, 72),
            "accent": (120, 255, 160),
        },
        "mission_2": {
            "base": (48, 34, 22),
            "tile": (70, 48, 30),
            "line": (112, 82, 48),
            "accent": (255, 195, 80),
        },
        "mission_3": {
            "base": (35, 24, 30),
            "tile": (52, 38, 42),
            "line": (94, 63, 68),
            "accent": (255, 105, 105),
        },
    }

    def __init__(self, grid_size=50) -> None:
        self.grid_size = grid_size

    @staticmethod
    def _shift_color(color, amount):
        return tuple(max(0, min(255, component + amount)) for component in color)

    def _theme(self, map_type):
        return self.THEMES.get(map_type, self.THEMES["classic"])

    def _build_static_surface(self, map_type, surface=None):
        """Rendert den statischen Boden direkt in eine optionale Zielflaeche."""
        theme = self._theme(map_type)
        surf = (
            surface
            if surface is not None
            else pygame.Surface((Config.WIDTH, Config.HEIGHT))
        )
        surf.fill(self._shift_color(theme["base"], -4))
        tile = theme["tile"]
        gs = self.grid_size
        rng = random.Random(sum(ord(ch) for ch in map_type) * 7919)

        # Bodenplatten mit Fase, feiner Koernung und seltenen Details.
        for y in range(0, Config.HEIGHT, gs):
            for x in range(0, Config.WIDTH, gs):
                shade = rng.randint(-5, 4) + 5
                face = self._shift_color(tile, shade)
                rect = pygame.Rect(x + 1, y + 1, gs - 2, gs - 2)
                pygame.draw.rect(surf, face, rect)
                pygame.draw.line(
                    surf,
                    self._shift_color(face, 9),
                    rect.topleft,
                    (rect.right - 1, rect.top),
                )
                pygame.draw.line(
                    surf,
                    self._shift_color(face, 5),
                    rect.topleft,
                    (rect.left, rect.bottom - 1),
                )
                pygame.draw.line(
                    surf,
                    self._shift_color(face, -9),
                    (rect.left, rect.bottom - 1),
                    (rect.right - 1, rect.bottom - 1),
                )
                pygame.draw.line(
                    surf,
                    self._shift_color(face, -6),
                    (rect.right - 1, rect.top),
                    (rect.right - 1, rect.bottom - 1),
                )
                for _ in range(4):
                    surf.set_at(
                        (x + rng.randrange(4, gs - 4), y + rng.randrange(4, gs - 4)),
                        self._shift_color(face, rng.choice((-10, -6, 8))),
                    )
                roll = rng.random()
                if roll < 0.07:
                    for bx, by in ((6, 6), (gs - 7, 6), (6, gs - 7), (gs - 7, gs - 7)):
                        pygame.draw.circle(
                            surf, self._shift_color(face, -14), (x + bx, y + by), 2
                        )
                        surf.set_at(
                            (x + bx - 1, y + by - 1), self._shift_color(face, 16)
                        )
                elif roll < 0.1:
                    start = (x + rng.randrange(8, gs - 8), y + rng.randrange(8, gs - 8))
                    mid = (start[0] + rng.randint(-9, 9), start[1] + rng.randint(5, 12))
                    end = (mid[0] + rng.randint(-8, 8), mid[1] + rng.randint(4, 10))
                    pygame.draw.lines(
                        surf, self._shift_color(face, -16), False, (start, mid, end)
                    )
                elif roll < 0.12:
                    drain = pygame.Rect(0, 0, 18, 12)
                    drain.center = (x + gs // 2, y + gs // 2)
                    pygame.draw.rect(
                        surf, self._shift_color(face, -18), drain, border_radius=3
                    )
                    for dx in range(drain.left + 3, drain.right - 2, 4):
                        pygame.draw.line(
                            surf,
                            self._shift_color(face, -30),
                            (dx, drain.top + 2),
                            (dx, drain.bottom - 3),
                        )

        self._draw_static_decor(surf, map_type, theme)

        # Weiche Lichtinseln statt harter Kreise: niedrig aufgeloest gezeichnet
        # und hochskaliert, dadurch ohne Stufen.
        accent = theme["accent"]
        light = pygame.Surface((160, 120))
        light.fill((0, 0, 0))
        for fx, fy, radius, color, strength in (
            (0.5, 0.52, 46, accent, 0.13),
            (0.2, 0.28, 28, accent, 0.07),
            (0.8, 0.28, 28, accent, 0.07),
            (0.22, 0.78, 26, (120, 160, 255), 0.05),
            (0.78, 0.78, 26, (120, 160, 255), 0.05),
            (0.5, 0.93, 24, (255, 210, 110), 0.12),
        ):
            add_glow(light, fx * 160, fy * 120, radius, color, strength)
        surf.blit(
            pygame.transform.smoothscale(light, (Config.WIDTH, Config.HEIGHT)),
            (0, 0),
            special_flags=pygame.BLEND_RGB_ADD,
        )
        surf.blit(_world_vignette(), (0, 0))
        return surf

    def _draw_static_decor(self, surf, map_type, theme) -> None:
        accent = theme["accent"]

        # Fine grit / scratches: deterministic, cache-only, gives every floor a material feel.
        for i in range(180):
            x = (i * 97 + len(map_type) * 41) % Config.WIDTH
            y = (i * 53 + len(map_type) * 79) % Config.HEIGHT
            color = self._shift_color(theme["line"], -10 if i % 2 else 18)
            if i % 4 == 0:
                pygame.draw.line(surf, color, (x, y), (min(Config.WIDTH, x + 12), y), 1)
            else:
                pygame.draw.circle(surf, color, (x, y), 1)

        cx, cy = Config.WIDTH // 2, Config.HEIGHT // 2
        if map_type in ("arena", "crossfire"):
            for radius in (170, 250, 330):
                pygame.draw.circle(
                    surf, self._shift_color(accent, -50), (cx, cy), radius, 2
                )
            pygame.draw.line(
                surf, self._shift_color(accent, -35), (0, cy), (Config.WIDTH, cy), 3
            )
            pygame.draw.line(
                surf, self._shift_color(accent, -35), (cx, 0), (cx, Config.HEIGHT), 3
            )
        elif map_type in ("industrial", "depot"):
            for x in range(145, Config.WIDTH, 360):
                plate = pygame.Rect(x, 150, 120, 34)
                pygame.draw.rect(surf, (26, 31, 36), plate, border_radius=4)
                # Warnstreifen nur innerhalb der Platte zeichnen.
                surf.set_clip(plate.inflate(-4, -4))
                for stripe in range(-40, 130, 22):
                    pygame.draw.line(
                        surf,
                        (220, 176, 60),
                        (x + stripe, 184),
                        (x + stripe + 32, 150),
                        8,
                    )
                surf.set_clip(None)
                pygame.draw.rect(
                    surf,
                    self._shift_color(accent, -20),
                    plate,
                    2,
                    border_radius=4,
                )
            for y in range(270, Config.HEIGHT - 150, 260):
                pygame.draw.line(
                    surf,
                    self._shift_color(accent, -60),
                    (120, y),
                    (Config.WIDTH - 120, y),
                    2,
                )
        elif map_type in ("desert", "mission_2"):
            for i in range(26):
                x = (i * 173 + 90) % Config.WIDTH
                y = (i * 119 + 160) % Config.HEIGHT
                pygame.draw.arc(
                    surf,
                    self._shift_color(accent, -55),
                    (x - 70, y - 22, 140, 44),
                    0,
                    math.pi,
                    2,
                )
            for i in range(18):
                x = (i * 211 + 130) % Config.WIDTH
                y = (i * 157 + 220) % Config.HEIGHT
                pygame.draw.line(
                    surf,
                    self._shift_color(theme["line"], -30),
                    (x, y),
                    (x + 36, y + 18),
                    2,
                )
                pygame.draw.line(
                    surf,
                    self._shift_color(theme["line"], -30),
                    (x + 20, y + 10),
                    (x + 5, y + 34),
                    1,
                )
        elif map_type == "islands":
            for x, y, w, h in [
                (185, 160, 210, 92),
                (1060, 190, 250, 110),
                (315, 770, 250, 104),
                (1000, 805, 230, 98),
            ]:
                pygame.draw.ellipse(surf, (18, 66, 70), (x, y, w, h))
                pygame.draw.ellipse(
                    surf,
                    self._shift_color(accent, -70),
                    (x + 8, y + 8, w - 16, h - 16),
                    2,
                )
        elif map_type == "citadel":
            for x in range(150, Config.WIDTH, 250):
                pygame.draw.line(surf, (86, 58, 62), (x, 120), (x + 75, 205), 2)
                pygame.draw.line(surf, (86, 58, 62), (x + 45, 760), (x - 15, 860), 2)
            for rect in [(690, 95, 220, 36), (690, Config.HEIGHT - 132, 220, 36)]:
                pygame.draw.rect(
                    surf, self._shift_color(accent, -40), rect, border_radius=6
                )
                pygame.draw.rect(surf, (55, 35, 38), rect, 2, border_radius=6)

    def draw(self, surface, map_type="classic") -> None:
        """Rendert den Boden; GameManager cached ihn zusammen mit den Waenden."""
        self._build_static_surface(map_type, surface)


class EagleState:
    PROTECTED = "protected"
    HIT = "hit"


# ============================================================================
# BASE CLASSES
# ============================================================================
class GameObject:
    def __init__(self, x, y, width, height, color) -> None:
        self.rect = pygame.Rect(x, y, width, height)
        self.color = color

    def draw(self, surface) -> None:
        pygame.draw.rect(surface, self.color, self.rect)


class Entity(GameObject):
    def __init__(self, x, y, width, height, color) -> None:
        super().__init__(x, y, width, height, color)
        self.direction = pygame.Vector2(0, 0)
        self.velocity = pygame.Vector2(0, 0)
        self._movement_remainder = pygame.Vector2(0, 0)

    def move(self, dx, dy, walls, screen_shake=0) -> None:
        # Screen-Shake gehoert ausschliesslich ins Rendering und darf keine
        # Weltkoordinaten veraendern.
        move_rect_with_collisions(
            self.rect,
            dx,
            dy,
            walls,
            self._movement_remainder,
        )


# ============================================================================
# GAME OBJECTS
# ============================================================================
WALL_FACE_HEIGHT = 11

# Materialfarben (Ziegel, Stahl) je Karte.
WALL_PALETTES = {
    "classic": ((162, 80, 46), (150, 157, 170)),
    "industrial": ((128, 112, 96), (118, 138, 152)),
    "desert": ((198, 158, 98), (170, 160, 142)),
    "arena": ((100, 72, 146), (124, 124, 164)),
    "crossfire": ((156, 62, 60), (150, 140, 152)),
    "islands": ((96, 128, 90), (128, 150, 146)),
    "depot": ((58, 112, 132), (120, 140, 160)),
    "citadel": ((152, 104, 88), (150, 140, 142)),
    "mission_1": ((128, 142, 88), (140, 150, 152)),
    "mission_2": ((192, 142, 82), (166, 156, 142)),
    "mission_3": ((154, 72, 66), (146, 140, 152)),
}


def wall_palette(map_type):
    return WALL_PALETTES.get(map_type, WALL_PALETTES["classic"])


@lru_cache(maxsize=1)
def _world_vignette():
    """Weiche Randabdunklung fuer das Spielfeld (einmalig berechnet)."""
    small_w, small_h = 80, 60
    small = pygame.Surface((small_w, small_h), pygame.SRCALPHA)
    for y in range(small_h):
        for x in range(small_w):
            dx = (x + 0.5) / small_w * 2 - 1
            dy = (y + 0.5) / small_h * 2 - 1
            distance = min(1.0, math.hypot(dx * 0.85, dy))
            alpha = int(150 * max(0.0, distance - 0.5) / 0.5)
            small.set_at((x, y), (0, 0, 6, alpha))
    return pygame.transform.smoothscale(small, (Config.WIDTH, Config.HEIGHT))


BRICK_ROWS = (0, 12, 25, 37, 50)


@lru_cache(maxsize=64)
def _brick_texture(color, variant, front=False):
    """Ziegeloberseite (50x50) oder dunklere Frontflaeche, nahtlos kachelbar."""
    size = Config.GRID_SIZE
    height = WALL_FACE_HEIGHT if front else size
    surface = pygame.Surface((size, height))
    mortar = darken(color, 95 if not front else 110)
    surface.fill(mortar)
    rng = random.Random(variant * 977 + sum(color))
    rows = ((0, height),) if front else tuple(pairwise(BRICK_ROWS))
    for row_index, (top, bottom) in enumerate(rows):
        offset = 0 if (row_index + variant) % 2 == 0 else size // 4
        for left in range(-size // 2 + offset, size, size // 2):
            rect = pygame.Rect(left + 1, top + 1, size // 2 - 2, bottom - top - 2)
            clipped = rect.clip(surface.get_rect())
            if clipped.width <= 0:
                continue
            shade = rng.randint(-16, 14)
            base = lighten(color, shade) if shade > 0 else darken(color, -shade)
            if front:
                base = darken(base, 48)
            pygame.draw.rect(surface, base, clipped)
            pygame.draw.line(
                surface,
                lighten(base, 34),
                (clipped.left, clipped.top),
                (clipped.right - 1, clipped.top),
            )
            pygame.draw.line(
                surface,
                darken(base, 34),
                (clipped.left, clipped.bottom - 1),
                (clipped.right - 1, clipped.bottom - 1),
            )
            for _ in range(2):
                surface.set_at(
                    (
                        rng.randrange(clipped.left, clipped.right),
                        rng.randrange(clipped.top, clipped.bottom),
                    ),
                    darken(base, 22),
                )
    return surface


@lru_cache(maxsize=16)
def _steel_texture(color, front=False):
    """Gebuerstete Stahlplatte mit Nieten bzw. geriffelte Frontflaeche."""
    size = Config.GRID_SIZE
    if front:
        surface = pygame.Surface((size, WALL_FACE_HEIGHT))
        surface.blit(
            rounded_gradient(
                size, WALL_FACE_HEIGHT, darken(color, 55), darken(color, 100)
            ),
            (0, 0),
        )
        for x in range(3, size, 6):
            pygame.draw.line(
                surface, darken(color, 115), (x, 1), (x, WALL_FACE_HEIGHT - 2)
            )
            pygame.draw.line(
                surface, darken(color, 35), (x + 1, 1), (x + 1, WALL_FACE_HEIGHT - 2)
            )
        return surface

    surface = pygame.Surface((size, size))
    for y in range(size):
        pygame.draw.line(
            surface,
            mix(lighten(color, 30), darken(color, 26), y / size),
            (0, y),
            (size, y),
        )
    rng = random.Random(sum(color))
    for _ in range(26):
        y = rng.randrange(size)
        x = rng.randrange(size - 12)
        pygame.draw.line(
            surface,
            lighten(color, rng.randint(8, 22)),
            (x, y),
            (x + rng.randint(6, 14), y),
        )
    # Diagonaler Glanzstreifen.
    sheen = pygame.Surface((size, size), pygame.SRCALPHA)
    pygame.draw.polygon(
        sheen,
        (255, 255, 255, 26),
        [(8, size), (22, size), (size, 22), (size, 8)],
    )
    surface.blit(sheen, (0, 0))
    inset = pygame.Rect(4, 4, size - 8, size - 8)
    pygame.draw.rect(surface, darken(color, 40), inset, 1, border_radius=3)
    pygame.draw.line(
        surface,
        lighten(color, 40),
        (inset.left + 1, inset.bottom),
        (inset.right, inset.bottom),
    )
    for rx, ry in ((8, 8), (size - 9, 8), (8, size - 9), (size - 9, size - 9)):
        pygame.draw.circle(surface, darken(color, 60), (rx + 1, ry + 1), 3)
        pygame.draw.circle(surface, lighten(color, 34), (rx, ry), 3)
        surface.set_at((rx - 1, ry - 1), (255, 255, 255))
    return surface


@lru_cache(maxsize=4)
def _wall_shadow_sprite():
    size = Config.GRID_SIZE
    sprite = pygame.Surface((size + 8, size + 8), pygame.SRCALPHA)
    for step in range(4, 0, -1):
        pygame.draw.rect(
            sprite,
            (0, 0, 0, 30 + (4 - step) * 18),
            pygame.Rect(4 - step, 4 - step, size + step * 2, size + step * 2),
            border_radius=step + 2,
        )
    return sprite


def render_walls(target, walls, map_type):
    """Zeichnet Waende mit Schattenwurf, Oberseite und Frontflaeche.

    Kanten und Frontflaechen entstehen nur dort, wo keine Nachbarwand anliegt.
    Dadurch verschmelzen Wandgruppen zu zusammenhaengenden Bloecken.
    """
    gs = Config.GRID_SIZE
    brick_color, steel_color = wall_palette(map_type)
    cells = {}
    extra = []
    for wall in walls:
        if (
            wall.rect.width == gs
            and wall.rect.height == gs
            and not (wall.rect.x % gs or wall.rect.y % gs)
        ):
            cells[(wall.rect.x // gs, wall.rect.y // gs)] = wall
        else:
            extra.append(wall)

    shadow = _wall_shadow_sprite()
    for (gx, gy), wall in cells.items():
        if (gx, gy + 1) not in cells or (gx + 1, gy) not in cells:
            target.blit(shadow, (wall.rect.x + 5, wall.rect.y + 8))

    face = WALL_FACE_HEIGHT
    for (gx, gy), wall in cells.items():
        x, y = wall.rect.topleft
        steel = wall.wall_type == WallType.STEEL
        south_open = (gx, gy + 1) not in cells
        top_height = gs - face if south_open else gs
        if steel:
            top = _steel_texture(steel_color)
            color = steel_color
        else:
            variant = (gx * 7 + gy * 13) % 4
            top = _brick_texture(brick_color, variant)
            color = brick_color
        target.blit(top, (x, y), (0, 0, gs, top_height))
        if south_open:
            front = (
                _steel_texture(steel_color, front=True)
                if steel
                else _brick_texture(brick_color, (gx * 7 + gy * 13) % 4, front=True)
            )
            target.blit(front, (x, y + top_height))
            pygame.draw.line(
                target,
                lighten(color, 55),
                (x, y + top_height - 1),
                (x + gs - 1, y + top_height - 1),
            )
            pygame.draw.line(
                target, darken(color, 140), (x, y + gs - 1), (x + gs - 1, y + gs - 1)
            )
        if (gx, gy - 1) not in cells:
            pygame.draw.line(target, lighten(color, 70), (x, y), (x + gs - 1, y), 2)
        if (gx - 1, gy) not in cells:
            pygame.draw.line(
                target, lighten(color, 30), (x, y), (x, y + top_height - 1)
            )
            if south_open:
                pygame.draw.line(
                    target, darken(color, 90), (x, y + top_height), (x, y + gs - 1)
                )
        if (gx + 1, gy) not in cells:
            pygame.draw.line(
                target, darken(color, 110), (x + gs - 1, y), (x + gs - 1, y + gs - 1), 2
            )

    for wall in extra:
        wall.draw(target)


class Wall(GameObject):
    """Wand-Objekt; das Aussehen entsteht gesammelt in :func:`render_walls`."""

    TEXTURE_SIZE = 50  # Muss mit Config.GRID_SIZE übereinstimmen

    def __init__(self, x, y, width, height, wall_type) -> None:
        if wall_type == WallType.BRICK:
            color = Config.COLOR_BRICK
            destructible = True
        else:
            color = Config.COLOR_STEEL
            destructible = False
        super().__init__(x, y, width, height, color)
        self.wall_type = wall_type
        self.destructible = destructible

    def draw(self, surface, map_type="classic") -> None:
        """Einzelne Wand ohne Nachbarschaftsinformation (Fallback)."""
        brick_color, steel_color = wall_palette(map_type)
        if self.wall_type == WallType.BRICK:
            texture = _brick_texture(brick_color, 0)
        else:
            texture = _steel_texture(steel_color)
        if self.rect.size != texture.get_size():
            texture = pygame.transform.scale(texture, self.rect.size)
        surface.blit(texture, self.rect.topleft)
        pygame.draw.rect(surface, (30, 30, 36), self.rect, 1)


# ============================================================================
# DECALS: Kettenspuren, Brandflecken und Truemmer bleiben auf dem Boden
# ============================================================================
@lru_cache(maxsize=80)
def _track_sprite(angle):
    base = pygame.Surface((30, 30), pygame.SRCALPHA)
    for side in (-1, 1):
        for step in (-5, 1):
            pygame.draw.rect(
                base, (0, 0, 0, 52), pygame.Rect(15 + step, 15 + side * 12 - 2, 4, 5)
            )
    return pygame.transform.rotate(base, -angle)


@lru_cache(maxsize=16)
def _scorch_sprite(radius, variant):
    rng = random.Random(radius * 31 + variant)
    size = radius * 2 + 1
    sprite = pygame.Surface((size, size), pygame.SRCALPHA)
    sprite.blit(_soft_blob(radius, (8, 6, 6), 150), (0, 0))
    for _ in range(12):
        angle = rng.uniform(0, math.tau)
        length = rng.uniform(radius * 0.6, radius * 0.98)
        pygame.draw.line(
            sprite,
            (10, 8, 8, 70),
            (radius, radius),
            (radius + math.cos(angle) * length, radius + math.sin(angle) * length),
            2,
        )
    return sprite


@lru_cache(maxsize=32)
def _rubble_sprite(color, variant):
    rng = random.Random(variant * 131 + sum(color))
    sprite = pygame.Surface((56, 56), pygame.SRCALPHA)
    sprite.blit(_soft_blob(26, (20, 16, 14), 90), (2, 2))
    for _ in range(14):
        cx, cy = rng.randint(10, 46), rng.randint(10, 46)
        radius = rng.randint(2, 5)
        points = [
            (
                cx + math.cos(a) * radius * rng.uniform(0.6, 1.2),
                cy + math.sin(a) * radius * rng.uniform(0.6, 1.2),
            )
            for a in (0, 1.9, 3.6, 5.0)
        ]
        shade = darken(color, rng.randint(10, 60))
        pygame.draw.polygon(sprite, (*shade, 235), points)
        pygame.draw.line(sprite, (*lighten(shade, 40), 235), points[0], points[1])
    return sprite


class Bullet(GameObject):
    def __init__(
        self, x, y, direction, color, owner, trail_length=10, team_id=None, source=None
    ) -> None:
        super().__init__(x, y, 8, 8, color)
        self.position = pygame.Vector2(self.rect.topleft)
        self.direction = pygame.Vector2(direction)
        if self.direction.length_squared() > 0:
            self.direction.normalize_ip()
        self.owner = owner
        self.team_id = team_id
        self.source = source
        self.trail = deque(maxlen=trail_length)
        self.trail_length = trail_length

    def update(self, walls):
        self.position += self.direction * Config.BULLET_SPEED
        self.rect.topleft = (round(self.position.x), round(self.position.y))
        self.trail.append(self.rect.center)

        if (
            self.rect.right < 0
            or self.rect.left > Config.WIDTH
            or self.rect.bottom < 0
            or self.rect.top > Config.HEIGHT
        ):
            return "out_of_bounds"

        for wall in walls:
            if self.rect.colliderect(wall.rect):
                if wall.destructible:
                    return wall
                return "hit_wall"
        return None

    def draw_with_trail(self, surface) -> None:
        """Leuchtendes Projektil mit additiver, ausduennender Leuchtspur."""
        cx, cy = self.rect.center
        trail = list(self.trail)
        count = max(1, len(trail))
        for index in range(len(trail) - 1, -1, -2):
            ratio = (index + 1) / count
            trail_x, trail_y = trail[index]
            add_glow(surface, trail_x, trail_y, 3 + 5 * ratio, self.color, 0.55 * ratio)
        add_glow(surface, cx, cy, 16, self.color, 0.8)
        add_glow(surface, cx, cy, 7, (255, 255, 255), 0.55)
        pygame.draw.circle(surface, lighten(self.color, 150), (cx, cy), 3)


@lru_cache(maxsize=8)
def _powerup_badge(color, powerup_type):
    """Muenzartiges Powerup-Abzeichen mit Verlauf und Vektor-Icon."""
    size = 34
    sprite = pygame.Surface((size, size), pygame.SRCALPHA)
    center = size // 2
    for r in range(15, 0, -1):
        blend = (1.0 - r / 15) ** 1.3
        pygame.draw.circle(
            sprite,
            (*mix(darken(color, 70), lighten(color, 90), blend), 255),
            (center, center - 1),
            r,
        )
    pygame.draw.circle(sprite, (*darken(color, 120), 255), (center, center), 16, 2)
    pygame.draw.circle(sprite, (*lighten(color, 110), 255), (center, center - 1), 14, 1)
    icon = (18, 22, 32)
    cx, cy = center, center
    if powerup_type == Powerup.SHIELD:
        points = [
            (cx - 7, cy - 7),
            (cx + 7, cy - 7),
            (cx + 7, cy + 1),
            (cx, cy + 8),
            (cx - 7, cy + 1),
        ]
        pygame.draw.polygon(sprite, icon, points)
        pygame.draw.line(sprite, color, (cx, cy - 4), (cx, cy + 4), 2)
    elif powerup_type == Powerup.DOUBLE_SHOT:
        for offset in (-4, 4):
            pygame.draw.polygon(
                sprite,
                icon,
                [
                    (cx + offset - 3, cy + 7),
                    (cx + offset - 3, cy - 3),
                    (cx + offset, cy - 8),
                    (cx + offset + 3, cy - 3),
                    (cx + offset + 3, cy + 7),
                ],
            )
    else:
        pygame.draw.rect(sprite, icon, (cx - 3, cy - 8, 6, 16), border_radius=1)
        pygame.draw.rect(sprite, icon, (cx - 8, cy - 3, 16, 6), border_radius=1)
    return sprite


class Powerup(GameObject):
    """Powerup-Objekt mit verbessertem Design"""

    SHIELD = "shield"
    DOUBLE_SHOT = "double_shot"
    REPAIR = "repair"

    def __init__(self, x, y, powerup_type) -> None:
        super().__init__(x, y, 20, 20, (255, 255, 0))
        self.powerup_type = powerup_type
        self.pulse = 0.0
        self.hitbox = self.rect.inflate(30, 30)

        # Typ-spezifische Farben (Icons werden als Vektorformen gezeichnet)
        if powerup_type == Powerup.SHIELD:
            self.color = (0, 255, 255)  # Cyan
        elif powerup_type == Powerup.DOUBLE_SHOT:
            self.color = (255, 215, 0)  # Gold
        else:  # REPAIR
            self.color = (255, 165, 0)  # Orange

    def update(self) -> None:
        """Update Powerup"""
        self.pulse += 0.1

    def draw(self, surface) -> None:
        """Schwebendes Abzeichen mit Schatten, Lichtkegel und rotierendem Ring."""
        cx, cy = self.rect.center
        tick = pygame.time.get_ticks() / 1000
        phase = tick * 3 + self.rect.x * 0.013
        bob = math.sin(phase) * 3
        pulse = 0.5 + 0.5 * math.sin(phase * 1.3)
        blit_soft_blob(surface, cx + 2, cy + 11, 13 - int(bob), (0, 0, 0), 120)
        y = cy - 4 + bob
        add_glow(surface, cx, y, 34, self.color, 0.28 + 0.14 * pulse)
        for index in range(6):
            angle = tick * 1.8 + index * math.tau / 6
            start = (cx + math.cos(angle) * 21, y + math.sin(angle) * 21)
            end = (
                cx + math.cos(angle + 0.55) * 21,
                y + math.sin(angle + 0.55) * 21,
            )
            pygame.draw.line(surface, lighten(self.color, 60), start, end, 2)
        badge = _powerup_badge(tuple(self.color), self.powerup_type)
        surface.blit(badge, badge.get_rect(center=(cx, int(y))))


class Eagle(GameObject):
    def __init__(self, x, y) -> None:
        super().__init__(x, y, 20, 20, Config.COLOR_EAGLE)
        self.state = EagleState.PROTECTED
        self.max_health = Config.EAGLE_MAX_HEALTH
        self.health = self.max_health
        self.hit_cooldown = 0
        self.hit_flash_frames = 0

    def update(self) -> None:
        """Reduziert Treffer-Feedback und kurze Unverwundbarkeit nach einem Einschlag."""
        if self.hit_cooldown > 0:
            self.hit_cooldown -= 1
        if self.hit_flash_frames > 0:
            self.hit_flash_frames -= 1

    def take_damage(self, amount=1):
        """Beschädigt die Basis; gibt 'blocked', 'damaged' oder 'destroyed' zurück."""
        if self.state == EagleState.HIT:
            return "destroyed"
        if self.hit_cooldown > 0:
            return "blocked"

        self.health = max(0, self.health - amount)
        self.hit_flash_frames = Config.EAGLE_HIT_INVULNERABILITY_FRAMES
        if self.health <= 0:
            self.state = EagleState.HIT
            self.hit_cooldown = 0
            return "destroyed"

        self.hit_cooldown = Config.EAGLE_HIT_INVULNERABILITY_FRAMES
        return "damaged"

    def repair(self, amount) -> None:
        """Repariert die Basis zwischen Horde-Wellen, aber nicht nach Zerstörung."""
        if self.state != EagleState.PROTECTED:
            return
        self.health = min(self.max_health, self.health + amount)

    def draw_adler(self, surface) -> None:
        """Kommandoposten: Plattform, goldenes Adler-Emblem und Schutzkuppel."""
        tick = pygame.time.get_ticks() / 1000
        cx, cy = self.rect.center
        pad = _eagle_pad()
        surface.blit(pad, pad.get_rect(center=(cx, cy + 3)))

        if self.state == EagleState.HIT:
            emblem = _eagle_emblem((96, 90, 80))
            surface.blit(emblem, emblem.get_rect(center=(cx, cy)))
            flicker = 0.5 + 0.5 * math.sin(tick * 17) * math.sin(tick * 5.3)
            add_glow(surface, cx - 6, cy - 4, 26, (255, 110, 30), 0.25 + 0.2 * flicker)
            blit_soft_blob(surface, cx + 4, cy - 12, 22, (30, 30, 34), 150)
            return

        ratio = self.health / max(1, self.max_health)
        critical = ratio <= 0.4
        base_color = Config.COLOR_EAGLE if not critical else (255, 120, 70)
        pulse = 0.5 + 0.5 * math.sin(tick * (5 if critical else 2))
        add_glow(surface, cx, cy, 58, base_color, 0.18 + 0.12 * pulse)

        emblem = _eagle_emblem(base_color)
        surface.blit(emblem, emblem.get_rect(center=(cx, cy)))

        # Schutzkuppel: Staerke zeigt den Zustand der Basis.
        dome_radius = 36 + int(2 * math.sin(tick * 2.4))
        ring = _additive_ring(
            dome_radius, base_color, _quantize(0.35 + 0.45 * ratio, 8)
        )
        surface.blit(
            ring,
            ring.get_rect(center=(cx, cy)),
            special_flags=pygame.BLEND_RGB_ADD,
        )
        for index in range(self.max_health):
            angle = -math.pi / 2 + (index - (self.max_health - 1) / 2) * 0.32
            px = cx + math.cos(angle) * 46
            py = cy + math.sin(angle) * 46 + 4
            filled = index < self.health
            color = base_color if filled else (60, 56, 50)
            points = [(px, py - 4), (px + 4, py), (px, py + 4), (px - 4, py)]
            pygame.draw.polygon(surface, color, points)
            if filled:
                add_glow(surface, px, py, 8, base_color, 0.4)

        if self.hit_flash_frames > 0:
            flash_ratio = self.hit_flash_frames / max(
                1, Config.EAGLE_HIT_INVULNERABILITY_FRAMES
            )
            add_glow(surface, cx, cy, 64, (255, 60, 40), 0.6 * flash_ratio)


class Particle(GameObject):
    """Partikel-Effekt mit echten Subpixel-Koordinaten und Sprite-Cache."""

    def __init__(
        self, x, y, color, vx, vy, life, size=2, particle_type="normal"
    ) -> None:
        super().__init__(x, y, size * 2, size * 2, color)
        self.position = pygame.Vector2(self.rect.topleft)
        self.vx = vx
        self.vy = vy
        self.life = life
        self.max_life = life
        self.size = float(size)
        self.particle_type = particle_type
        self.angle = (x * 13.7 + y * 7.3) % math.tau
        self.spin = ((x + y) % 7 - 3) * 0.05

    def update(self) -> None:
        self.position.x += self.vx
        self.position.y += self.vy
        self.rect.topleft = (round(self.position.x), round(self.position.y))
        self.life -= 1

        if self.particle_type == "fire":
            self.vy -= 0.06
            self.vx *= 0.94
            self.vy *= 0.94
        elif self.particle_type == "smoke":
            self.vy -= 0.04
            self.vx *= 0.97
            self.vy *= 0.97
            self.size = max(1, self.size + 0.12)
        elif self.particle_type == "spark":
            self.vx *= 0.92
            self.vy *= 0.92
        elif self.particle_type == "debris":
            self.vx *= 0.9
            self.vy *= 0.9
            self.angle += self.spin
        else:
            self.vx *= 0.97
            self.vy *= 0.97

        if (
            self.rect.x < -20
            or self.rect.x > Config.WIDTH + 20
            or self.rect.y < -20
            or self.rect.y > Config.HEIGHT + 20
        ):
            self.life = 0

    def draw(self, surface) -> None:
        life_ratio = max(0.0, min(1.0, self.life / max(1, self.max_life)))
        bucket = round(life_ratio * 8) / 8
        center_x, center_y = self.rect.center

        if self.particle_type == "fire":
            radius = self.size * (1.2 + 2.2 * bucket)
            color = mix((255, 70, 20), (255, 236, 160), bucket)
            add_glow(surface, center_x, center_y, radius * 2.4, color, 0.9 * bucket)
        elif self.particle_type == "smoke":
            radius = self.size * (1.6 + (1 - bucket) * 2.2)
            shade = int(40 + 26 * bucket)
            blit_soft_blob(
                surface,
                center_x,
                center_y,
                radius,
                (shade, shade, shade + 4),
                150 * min(1.0, bucket * 1.6),
            )
        elif self.particle_type == "spark":
            tail = (center_x - self.vx * 2.5, center_y - self.vy * 2.5)
            color = mix((255, 150, 60), (255, 250, 220), bucket)
            pygame.draw.line(surface, color, tail, (center_x, center_y), 2)
            add_glow(surface, center_x, center_y, 7, color, 0.6 * bucket)
        elif self.particle_type == "debris":
            radius = self.size
            points = [
                (
                    center_x + math.cos(self.angle + offset) * radius * stretch,
                    center_y + math.sin(self.angle + offset) * radius * stretch,
                )
                for offset, stretch in ((0.0, 1.0), (2.1, 0.8), (3.8, 1.1))
            ]
            pygame.draw.polygon(surface, self.color, points)
            pygame.draw.line(surface, lighten(self.color, 50), points[0], points[1])
        else:
            radius = max(1, int(self.size * bucket))
            dot = cached_circle_sprite(radius, self.color, max(16, int(255 * bucket)))
            surface.blit(dot, (center_x - radius - 1, center_y - radius - 1))


@lru_cache(maxsize=160)
def _additive_ring(radius, color, intensity):
    """Weicher additiver Ring fuer Druckwellen und Schutzkuppeln."""
    radius = max(4, int(radius))
    sprite = pygame.Surface((radius * 2 + 12, radius * 2 + 12))
    sprite.fill((0, 0, 0))
    center = (radius + 6, radius + 6)
    for width, factor in ((9, 0.18), (5, 0.4), (3, 0.7), (1, 1.0)):
        pygame.draw.circle(
            sprite, scale_color(color, intensity * factor), center, radius, width
        )
    return sprite


class Effect:
    """Kurzlebiger additiver Lichteffekt (Blitz, Druckwelle, Muendungsfeuer)."""

    __slots__ = ("angle", "color", "kind", "life", "max_life", "radius", "x", "y")

    def __init__(self, kind, x, y, radius, color, life, angle=0.0) -> None:
        self.kind = kind
        self.x = x
        self.y = y
        self.radius = radius
        self.color = color
        self.life = life
        self.max_life = life
        self.angle = angle

    def update(self) -> None:
        self.life -= 1

    def draw(self, surface) -> None:
        ratio = max(0.0, self.life / max(1, self.max_life))
        if self.kind == "ring":
            progress = 1.0 - ratio
            radius = int(8 + self.radius * (1 - (1 - progress) ** 2))
            radius -= radius % 3
            ring = _additive_ring(radius, self.color, _quantize(ratio, 8))
            surface.blit(
                ring,
                ring.get_rect(center=(int(self.x), int(self.y))),
                special_flags=pygame.BLEND_RGB_ADD,
            )
        elif self.kind == "muzzle":
            cos_a = math.cos(math.radians(self.angle))
            sin_a = math.sin(math.radians(self.angle))
            add_glow(surface, self.x, self.y, 8 + 18 * ratio, self.color, ratio)
            if ratio > 0.4:
                length = 10 + 12 * ratio
                tip = (self.x + cos_a * length, self.y + sin_a * length)
                side = (-sin_a * 5 * ratio, cos_a * 5 * ratio)
                pygame.draw.polygon(
                    surface,
                    (255, 244, 200),
                    [
                        (self.x + side[0], self.y + side[1]),
                        tip,
                        (self.x - side[0], self.y - side[1]),
                    ],
                )
        else:
            add_glow(
                surface,
                self.x,
                self.y,
                self.radius * (0.55 + 0.45 * ratio),
                self.color,
                ratio,
            )


class FloatingText:
    """Aufsteigende Weltanzeige, z. B. Punkte oder Powerup-Namen."""

    __slots__ = ("age", "frames", "surface", "x", "y")

    def __init__(self, surface, x, y, frames=55) -> None:
        self.surface = surface
        self.x = x
        self.y = float(y)
        self.frames = frames
        self.age = 0

    def update(self) -> None:
        self.age += 1
        self.y -= 0.8 * (1 - self.age / self.frames) + 0.15

    def draw(self, surface) -> None:
        remaining = 1 - self.age / self.frames
        self.surface.set_alpha(int(255 * min(1.0, remaining * 2.5)))
        surface.blit(
            self.surface, self.surface.get_rect(center=(int(self.x), int(self.y)))
        )


@lru_cache(maxsize=1)
def _eagle_pad():
    """Achteckige Betonplattform mit Warnring fuer die Adlerbasis."""
    size = 96
    sprite = pygame.Surface((size, size), pygame.SRCALPHA)
    c = size // 2

    def octagon(radius):
        return [
            (
                c + math.cos(math.pi / 8 + index * math.pi / 4) * radius,
                c + math.sin(math.pi / 8 + index * math.pi / 4) * radius,
            )
            for index in range(8)
        ]

    pygame.draw.polygon(sprite, (0, 0, 0, 90), [(x + 3, y + 5) for x, y in octagon(46)])
    pygame.draw.polygon(sprite, (70, 72, 80, 255), octagon(46))
    pygame.draw.polygon(sprite, (26, 26, 30, 255), octagon(46), 2)
    # Gelb-schwarzer Warnring.
    ring = pygame.Surface((size, size), pygame.SRCALPHA)
    pygame.draw.polygon(ring, (236, 190, 40, 255), octagon(40))
    for index in range(16):
        angle = index * math.tau / 16
        pygame.draw.line(
            ring,
            (30, 28, 26, 255),
            (c + math.cos(angle) * 30, c + math.sin(angle) * 30),
            (c + math.cos(angle + 0.25) * 44, c + math.sin(angle + 0.25) * 44),
            5,
        )
    pygame.draw.polygon(ring, (0, 0, 0, 0), octagon(31))
    sprite.blit(ring, (0, 0))
    pygame.draw.polygon(sprite, (96, 98, 108, 255), octagon(31))
    pygame.draw.polygon(sprite, (120, 122, 132, 255), octagon(31), 2)
    pygame.draw.polygon(sprite, (40, 40, 46, 255), octagon(40), 1)
    for index in range(8):
        angle = math.pi / 8 + index * math.pi / 4
        pygame.draw.circle(
            sprite,
            (150, 152, 160, 255),
            (int(c + math.cos(angle) * 43), int(c + math.sin(angle) * 43)),
            2,
        )
    return sprite


@lru_cache(maxsize=4)
def _eagle_emblem(color):
    """Stilisierter Adler mit Schwingen und Federzeichnung."""
    size = 60
    sprite = pygame.Surface((size, size), pygame.SRCALPHA)
    c = size // 2
    dark = darken(color, 110)
    light = lighten(color, 90)
    for side in (-1, 1):
        wing = [
            (c + side * 4, c - 2),
            (c + side * 26, c - 14),
            (c + side * 25, c - 6),
            (c + side * 20, c - 4),
            (c + side * 23, c + 2),
            (c + side * 16, c + 3),
            (c + side * 18, c + 9),
            (c + side * 5, c + 7),
        ]
        pygame.draw.polygon(sprite, color, wing)
        pygame.draw.polygon(sprite, dark, wing, 2)
        for feather in range(3):
            fx = c + side * (10 + feather * 5)
            pygame.draw.line(
                sprite, light, (fx, c - 6 + feather), (fx + side * 3, c + 4), 1
            )
    body = pygame.Rect(0, 0, 12, 24)
    body.center = (c, c + 2)
    pygame.draw.ellipse(sprite, color, body)
    pygame.draw.ellipse(sprite, dark, body, 2)
    pygame.draw.circle(sprite, light, (c, c - 10), 6)
    pygame.draw.circle(sprite, dark, (c, c - 10), 6, 2)
    pygame.draw.polygon(
        sprite, (255, 170, 40), [(c + 3, c - 11), (c + 9, c - 9), (c + 3, c - 7)]
    )
    pygame.draw.circle(sprite, (20, 20, 20), (c + 1, c - 11), 1)
    pygame.draw.polygon(sprite, dark, [(c - 5, c + 13), (c, c + 20), (c + 5, c + 13)])
    return sprite


@lru_cache(maxsize=96)
def _cached_gradient(width, height, top, bottom, radius=0, alpha=255):
    """Gecachter Verlauf fuer Buttons, Panels und Titel."""
    return rounded_gradient(width, height, top, bottom, radius, alpha)


@lru_cache(maxsize=4)
def _eagle_icon(color):
    return pygame.transform.smoothscale(_eagle_emblem(color), (40, 40))


@lru_cache(maxsize=1)
def _danger_vignette():
    """Roter Randschleier fuer kritische Panzerung."""
    small_w, small_h = 80, 60
    small = pygame.Surface((small_w, small_h), pygame.SRCALPHA)
    for y in range(small_h):
        for x in range(small_w):
            edge = min(
                x + 0.5, small_w - x - 0.5, (y + 0.5) * 1.33, (small_h - y - 0.5) * 1.33
            )
            alpha = int(200 * max(0.0, 1 - edge / 9) ** 1.6)
            small.set_at((x, y), (255, 30, 40, alpha))
    return pygame.transform.smoothscale(small, (Config.WIDTH, Config.HEIGHT))


# ============================================================================
# SOUND MANAGER (Hochwertige synthetisierte Sounds)
# ============================================================================
class SoundManager:
    """Modernes Audio-System mit hochwertigen synthetisierten Sounds

    Alle Sounds werden in Echtzeit synthetisiert mit:
    - Mehrschichtigen Klangquellen für natürliche Tiefe
    - ADSR-Envelopes für weiche Übergänge
    - Frequenzmodulation für realistische Texturen
    - Echtem interleavtem 16-Bit-Stereoformat
    """

    CACHE_MAX = 96

    def __init__(self, frequency=None, channels=None, buffer=None) -> None:
        freq = frequency or Config.SOUND_SAMPLE_RATE
        playback_channels = channels or Config.MAX_SOUNDS
        audio_buffer = buffer or 1024
        self._rng = random.Random()
        self._sound_available = False
        try:
            desired_format = (freq, -16, 2)
            if pygame.mixer.get_init() != desired_format:
                if pygame.mixer.get_init() is not None:
                    pygame.mixer.quit()
                pygame.mixer.init(
                    frequency=freq,
                    size=-16,
                    channels=2,
                    buffer=audio_buffer,
                )
            pygame.mixer.set_num_channels(playback_channels)
            self._sound_available = True
        except pygame.error:
            self._sound_available = False

        # Instanzcache verhindert, dass Sounds alte Mixer-Neustarts ueberleben.
        # Musik- und Gameplay-Thread greifen beide darauf zu.
        self._sound_cache = OrderedDict()
        self._cache_lock = threading.Lock()
        self._music_playing = False
        self._music_thread: threading.Thread | None = None
        self._music_stop_event = threading.Event()
        self._music_volume = Config.MUSIC_VOLUME
        self._sfx_volume = Config.SFX_VOLUME
        self._pre_mute_volumes = (self._music_volume, self._sfx_volume)
        self._muted = False
        self._duck_timer = 0
        self._music_duck_factor = 1.0

        # Vier Varianten pro Effekt halten Klang und Cache bewusst kompakt.
        self._shoot_variations = 4
        self._brick_variations = 4
        self._steel_variations = 4
        self._tank_variations = 4
        self._current_shoot = 0
        self._current_brick = 0
        self._current_steel = 0
        self._current_tank = 0

    def set_music_volume(self, volume: float) -> None:
        """Setzt die Musiklautstaerke, ohne globale Defaults zu veraendern."""
        self._music_volume = max(0.0, min(1.0, volume))
        if self._music_volume > 0:
            self._muted = False

    def set_sfx_volume(self, volume: float) -> None:
        """Setzt die SFX-Lautstaerke, ohne globale Defaults zu veraendern."""
        self._sfx_volume = max(0.0, min(1.0, volume))
        if self._sfx_volume > 0:
            self._muted = False

    def toggle_mute(self) -> bool:
        """Schaltet stumm und stellt exakt die vorherigen Werte wieder her."""
        if not self._muted:
            self._pre_mute_volumes = (self._music_volume, self._sfx_volume)
            self._music_volume = 0.0
            self._sfx_volume = 0.0
            self._muted = True
        else:
            music, sfx = self._pre_mute_volumes
            if music <= 0 and sfx <= 0:
                music, sfx = Config.MUSIC_VOLUME, Config.SFX_VOLUME
            self._music_volume = music
            self._sfx_volume = sfx
            self._muted = False
        return self._muted

    def get_music_volume(self) -> float:
        return self._music_volume

    def get_sfx_volume(self) -> float:
        return self._sfx_volume

    def _effective_music_volume(self) -> float:
        return self._music_volume * self._music_duck_factor

    def _get_sfx_volume(self, base_volume: float = 0.3) -> float:
        """Syntheselautstaerke eines Effekts - bewusst ohne Nutzerlautstaerke.

        Die Nutzereinstellung wirkt erst beim Abspielen ueber die Kanal-
        lautstaerke. So bleibt der Sound-Cache bei jeder Reglerbewegung gueltig
        und es muss nichts im Hauptthread neu synthetisiert werden.
        """
        return min(1.0, base_volume * 2.2)

    def _play(self, sound, music: bool = False):
        """Spielt einen gecachten Sound mit aktueller Nutzerlautstaerke ab."""
        gain = self._effective_music_volume() if music else self._sfx_volume
        if gain <= 0.001:
            return None
        channel = sound.play()
        if channel is not None:
            channel.set_volume(min(1.0, gain))
        return channel

    def _make_key(self, *args) -> str:
        """Erstellt einen Cache-Schlüssel aus Argumenten"""
        return "|".join(str(a) for a in args)

    def _cache_get(self, key):
        """Liest einen Sound atomar und aktualisiert seine LRU-Position."""
        with self._cache_lock:
            cached = self._sound_cache.get(key)
            if cached is not None:
                self._sound_cache.move_to_end(key)
            return cached

    def _cache_get_or_create(self, key, factory):
        """Holt oder erstellt einen threadsicheren LRU-gecachten Sound."""
        cached = self._cache_get(key)
        if cached is not None:
            return cached
        missing = object()

        # Synthese ist teuer und blockiert den jeweils anderen Audio-Aufrufer
        # nicht. Ein zweiter Check löst gleichzeitige Misses atomar auf.
        sound = factory()
        with self._cache_lock:
            cached = self._sound_cache.get(key, missing)
            if cached is not missing:
                self._sound_cache.move_to_end(key)
                return cached
            self._sound_cache[key] = sound
            if len(self._sound_cache) > self.CACHE_MAX:
                self._sound_cache.popitem(last=False)
            return sound

    def _synthesize_wave(
        self,
        wave_type: str,
        frequency: float,
        duration_ms: float,
        volume: float,
        fade_out: float = 0.15,
        harmonics=None,
        vibrato: float = 0.0,
        tremolo: float = 0.0,
    ):
        """Hochwertige Sound-Synthese mit Overtones und Modulation

        Args:
            wave_type: 'sine', 'triangle', 'sawtooth', 'square', 'square_soft'
            frequency: Grundfrequenz in Hz
            duration_ms: Dauer in Millisekunden
            volume: Lautstärke (0.0-1.0)
            fade_out: Ausklingzeit in Sekunden
            harmonics: Liste von (multiplikator, gewicht) für Overtones
            vibrato: Vibrato-Tiefe in Hz
            tremolo: Tremolo-Tiefe (0.0-1.0)
        """
        # Synthese ist teuer (Python-Loop pro Sample) - identische Sounds cachen.
        cache_key = self._make_key(
            "wave",
            wave_type,
            frequency,
            duration_ms,
            round(volume, 3),
            fade_out,
            harmonics,
            vibrato,
            tremolo,
        )
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached

        sample_rate = pygame.mixer.get_init()[0]
        num_samples = int(sample_rate * duration_ms / 1000)
        if num_samples < 1:
            num_samples = 1

        # ADSR-Envelope
        attack_ms = max(3, duration_ms * 0.01)
        attack_samples = int(sample_rate * attack_ms / 1000)
        decay_samples = int(sample_rate * (duration_ms * 0.1) / 1000)
        release_samples = max(1, min(int(sample_rate * fade_out), num_samples // 4))

        output = bytearray(num_samples * 4)

        for i in range(num_samples):
            # Envelope
            if i < attack_samples:
                env = i / attack_samples
            elif i < attack_samples + decay_samples:
                env = 1.0 - (i - attack_samples) / decay_samples * 0.2
            elif i > num_samples - release_samples:
                env = (num_samples - i) / release_samples
            else:
                env = 0.8

            # Tremolo
            if tremolo > 0:
                env *= 1.0 - tremolo * 0.5 * (
                    1 + math.sin(2 * math.pi * 5 * i / sample_rate)
                )

            time = i / sample_rate

            # Hauptwelle mit Vibrato
            if vibrato > 0:
                phase = 2 * math.pi * frequency * time + (vibrato / 4) * math.sin(
                    2 * math.pi * 4 * time
                )
            else:
                phase = 2 * math.pi * frequency * time

            # Grundwelle
            if wave_type == "sine":
                val = math.sin(phase)
            elif wave_type == "triangle":
                val = 2.0 * abs(2.0 * ((frequency * time) % 1.0) - 1.0) - 1.0
                val = math.tanh(val * 0.7)  # Weichzeichnen
            elif wave_type == "sawtooth":
                raw = 2.0 * ((frequency * time) % 1.0) - 1.0
                val = math.tanh(raw * 0.4)
            elif wave_type == "square":
                val = 1.0 if math.sin(phase) > 0 else -1.0
                val = math.tanh(val * 0.3)
            elif wave_type == "square_soft":
                duty = 0.25 + 0.1 * math.sin(phase * 0.5)
                val = 1.0 if (phase % (2 * math.pi)) / (2 * math.pi) < duty else -1.0
                val = math.tanh(val * 0.35)
            else:
                val = math.sin(phase)

            # Overtones hinzufügen
            if harmonics:
                for mult, weight in harmonics:
                    harmonic_phase = 2 * math.pi * frequency * mult * time
                    if wave_type == "sine":
                        harmonic_val = math.sin(harmonic_phase)
                    elif wave_type == "triangle":
                        harmonic_val = (
                            2.0 * abs(2.0 * ((frequency * mult * time) % 1.0) - 1.0)
                            - 1.0
                        )
                        harmonic_val = math.tanh(harmonic_val * 0.5)
                    else:
                        harmonic_val = math.sin(harmonic_phase)
                    val += harmonic_val * weight

            val = math.tanh(val * 0.8)  # Soft-Clipping für warme Klänge
            sample = int(32767 * volume * env * val)
            sample = max(-32767, min(32767, sample))

            # Signiertes 16-Bit-Sample korrekt als L/R-Frame duplizieren.
            idx = i * 4
            low = sample & 0xFF
            high = (sample >> 8) & 0xFF
            output[idx] = low
            output[idx + 1] = high
            output[idx + 2] = low
            output[idx + 3] = high

        return self._cache_get_or_create(
            cache_key, lambda: pygame.mixer.Sound(bytes(output))
        )

    def _synthesize_noise(
        self,
        duration_ms: float,
        volume: float,
        lowpass: float = 200,
        noise_type: str = "white",
        highpass: float = 100,
        sweep: float = 0,
    ):
        """Hochwertiges Rauschen mit Filtern und Frequenz-Sweep

        Args:
            noise_type: 'white', 'pink', 'brown'
            lowpass: Tiefpass-Frequenz
            highpass: Hochpass-Frequenz
            sweep: Frequenz-Sweep am Ende (0 = kein Sweep)
        """
        # Auch Rauschen cachen: die 8 Varianten pro Effekt bleiben abwechslungsreich genug.
        cache_key = self._make_key(
            "noise", duration_ms, round(volume, 3), lowpass, noise_type, highpass, sweep
        )
        cached = self._cache_get(cache_key)
        if cached is not None:
            return cached

        sample_rate = pygame.mixer.get_init()[0]
        num_samples = int(sample_rate * duration_ms / 1000)
        if num_samples < 1:
            num_samples = 1

        brown_state = 0.0
        previous_input = 0.0
        highpass_state = 0.0
        lowpass_state = 0.0
        highpass_hz = max(1.0, float(highpass))
        highpass_rc = 1.0 / (2 * math.pi * highpass_hz)
        highpass_alpha = highpass_rc / (highpass_rc + 1.0 / sample_rate)
        base_lowpass_hz = max(1.0, float(lowpass))
        base_lowpass_alpha = 1.0 - math.exp(
            -2 * math.pi * base_lowpass_hz / sample_rate
        )

        output = bytearray(num_samples * 4)

        for i in range(num_samples):
            time = i / sample_rate

            # ADSR-Envelope
            attack_s = int(sample_rate * 0.002)
            release_s = int(sample_rate * duration_ms / 3000)

            if i < attack_s:
                env = i / attack_s
            elif i > num_samples - release_s:
                env = (num_samples - i) / release_s
            else:
                env = 1.0

            # Noise-Quelle
            if noise_type == "white":
                noise = self._rng.uniform(-1, 1)
            elif noise_type == "pink":
                # Pink Rauschen: gleichmäßige Energie pro Oktave
                noise = (
                    self._rng.uniform(-1, 1)
                    + self._rng.uniform(-1, 1)
                    + self._rng.uniform(-1, 1)
                ) / 3
                noise = math.tanh(noise * 0.8)
            elif noise_type == "brown":
                # Brownsches Rauschen: integrierter Zufallsverlauf mit Soft-Clip.
                brown_state = brown_state * 0.98 + self._rng.uniform(-1, 1) * 0.15
                noise = math.tanh(brown_state)
            else:
                noise = self._rng.uniform(-1, 1)

            # Frequenz-Sweep ohne kumulatives Kollabieren des Filterwerts.
            lowpass_alpha = base_lowpass_alpha
            if sweep > 0:
                current_lowpass_hz = base_lowpass_hz * max(
                    0.01,
                    1.0 - (i / num_samples) * sweep,
                )
                lowpass_alpha = 1.0 - math.exp(
                    -2 * math.pi * current_lowpass_hz / sample_rate
                )

            # Stabile Einpol-Hoch- und Tiefpassfilter.
            highpass_state = highpass_alpha * (highpass_state + noise - previous_input)
            previous_input = noise
            lowpass_state += lowpass_alpha * (highpass_state - lowpass_state)
            filtered = lowpass_state

            # Sub-Bass-Schicht für Tiefe
            bass_freq = 35 + 15 * math.sin(time * 2)
            bass = math.sin(2 * math.pi * bass_freq * time) * 0.25
            bass = math.tanh(bass)

            # Kombination
            combined = (filtered * 0.6 + bass * 0.4) * volume * env
            combined = math.tanh(combined)

            sample = int(32767 * combined)
            idx = i * 4
            low = sample & 0xFF
            high = (sample >> 8) & 0xFF
            output[idx] = low
            output[idx + 1] = high
            output[idx + 2] = low
            output[idx + 3] = high

        return self._cache_get_or_create(
            cache_key, lambda: pygame.mixer.Sound(bytes(output))
        )

    def play_shoot(self) -> None:
        """Hochwertiger Schuss-Sound mit mehreren Schichten"""
        if not self._sound_available:
            return
        var = self._current_shoot % self._shoot_variations
        self._current_shoot += 1
        vol = self._get_sfx_volume(0.25)

        if var == 0:
            # Klassischer Schuss: Knall + kurzer Ton
            s1 = self._synthesize_wave("square_soft", 180, 80, vol * 0.5, fade_out=0.05)
            s2 = self._synthesize_noise(40, vol * 0.4, lowpass=1500, noise_type="white")
            self._play(s1)
            self._play(s2)

        elif var == 1:
            # Tiefer Schuss: Bass-Druck + Knacken
            s1 = self._synthesize_wave(
                "triangle", 120, 100, vol * 0.4, harmonics=[(2, 0.3)]
            )
            s2 = self._synthesize_noise(
                50, vol * 0.35, lowpass=2000, noise_type="white"
            )
            self._play(s1)
            self._play(s2)

        elif var == 2:
            # Schneller Schuss: hochfrequent, kurz
            s1 = self._synthesize_wave(
                "sawtooth", 400, 45, vol * 0.35, harmonics=[(3, 0.2)]
            )
            s2 = self._synthesize_noise(30, vol * 0.3, lowpass=3000, noise_type="white")
            self._play(s1)
            self._play(s2)

        elif var == 3:
            # Gedämpfter Schuss: weich, tief
            s1 = self._synthesize_wave(
                "triangle", 150, 90, vol * 0.4, harmonics=[(1.5, 0.2)]
            )
            s2 = self._synthesize_noise(60, vol * 0.3, lowpass=800, noise_type="pink")
            self._play(s1)
            self._play(s2)

        elif var == 4:
            # Scharfer Schuss: hochfrequenter Knall
            s1 = self._synthesize_wave(
                "square_soft", 250, 60, vol * 0.45, harmonics=[(2, 0.25), (4, 0.1)]
            )
            s2 = self._synthesize_noise(35, vol * 0.4, lowpass=2500, noise_type="white")
            self._play(s1)
            self._play(s2)

        elif var == 5:
            # Schwerer Schuss: viel Bass
            s1 = self._synthesize_wave(
                "triangle", 100, 120, vol * 0.45, harmonics=[(2, 0.3)]
            )
            s2 = self._synthesize_noise(
                70, vol * 0.35, lowpass=1200, noise_type="brown"
            )
            self._play(s1)
            self._play(s2)

        elif var == 6:
            # Präzisionsschuss: klar, hoch
            s1 = self._synthesize_wave("sine", 500, 50, vol * 0.3, vibrato=5)
            s2 = self._synthesize_noise(
                40, vol * 0.35, lowpass=2000, noise_type="white"
            )
            self._play(s1)
            self._play(s2)

        else:
            # Standard-Mix
            s1 = self._synthesize_wave(
                "square_soft", 200, 70, vol * 0.4, harmonics=[(2.5, 0.15)]
            )
            s2 = self._synthesize_noise(
                55, vol * 0.35, lowpass=1800, noise_type="white"
            )
            s3 = self._synthesize_wave("triangle", 80, 80, vol * 0.25)
            self._play(s1)
            self._play(s2)
            self._play(s3)

        self._duck_music(0.08)

    def play_brick_destroy(self) -> None:
        """Zerstörung einer Ziegelwand - realistisches Zerbröckeln"""
        if not self._sound_available:
            return
        var = self._current_brick % self._brick_variations
        self._current_brick += 1
        vol = self._get_sfx_volume(0.3)

        if var == 0:
            # Staubiges Zerfallen
            s1 = self._synthesize_noise(
                150, vol * 0.4, lowpass=600, highpass=100, noise_type="pink"
            )
            s2 = self._synthesize_wave("triangle", 120, 80, vol * 0.2)
            self._play(s1)
            self._play(s2)

        elif var == 1:
            # Knackiges Brechen
            s1 = self._synthesize_noise(80, vol * 0.5, lowpass=1500, noise_type="white")
            s2 = self._synthesize_wave("square_soft", 200, 60, vol * 0.25)
            self._play(s1)
            self._play(s2)

        elif var == 2:
            # Mehrfaches Zerbröckeln
            s1 = self._synthesize_noise(120, vol * 0.4, lowpass=800, noise_type="brown")
            s2 = self._synthesize_wave(
                "triangle", 150, 100, vol * 0.2, harmonics=[(2, 0.2)]
            )
            self._play(s1)
            self._play(s2)

        elif var == 3:
            # Hartes Aufprallen
            s1 = self._synthesize_wave(
                "triangle", 250, 70, vol * 0.35, harmonics=[(3, 0.15)]
            )
            s2 = self._synthesize_noise(90, vol * 0.35, lowpass=1000, noise_type="pink")
            self._play(s1)
            self._play(s2)

        elif var == 4:
            # Langsames Verfallen
            s1 = self._synthesize_noise(
                200, vol * 0.35, lowpass=500, highpass=80, noise_type="brown"
            )
            s2 = self._synthesize_wave("sine", 100, 120, vol * 0.2)
            self._play(s1)
            self._play(s2)

        elif var == 5:
            # Kurz und knackig
            s1 = self._synthesize_noise(60, vol * 0.5, lowpass=2000, noise_type="white")
            self._play(s1)

        elif var == 6:
            # Staubwolke
            s1 = self._synthesize_noise(180, vol * 0.3, lowpass=400, noise_type="pink")
            s2 = self._synthesize_wave("triangle", 80, 90, vol * 0.2)
            self._play(s1)
            self._play(s2)

        else:
            # Mix aus allem
            s1 = self._synthesize_noise(130, vol * 0.4, lowpass=700, noise_type="pink")
            s2 = self._synthesize_wave("square_soft", 180, 70, vol * 0.2)
            s3 = self._synthesize_noise(
                50, vol * 0.25, lowpass=1500, noise_type="white"
            )
            self._play(s1)
            self._play(s2)
            self._play(s3)

    def play_steel_destroy(self) -> None:
        """Zerstörung einer Stahlwand - metallisches Klirren"""
        if not self._sound_available:
            return
        var = self._current_steel % self._steel_variations
        self._current_steel += 1
        vol = self._get_sfx_volume(0.35)

        if var == 0:
            # Hohes metallisches Klingeln
            s1 = self._synthesize_wave("sine", 800, 200, vol * 0.3, vibrato=15)
            s2 = self._synthesize_wave("sine", 1200, 150, vol * 0.2, vibrato=20)
            s3 = self._synthesize_noise(
                100, vol * 0.25, lowpass=2000, noise_type="white"
            )
            self._play(s1)
            self._play(s2)
            self._play(s3)

        elif var == 1:
            # Tiefes metallisches Surren
            s1 = self._synthesize_wave(
                "triangle", 150, 180, vol * 0.35, harmonics=[(2, 0.3), (3, 0.15)]
            )
            s2 = self._synthesize_noise(
                120, vol * 0.25, lowpass=800, noise_type="white"
            )
            self._play(s1)
            self._play(s2)

        elif var == 2:
            # Kurzes metallisches Klicken
            s1 = self._synthesize_wave("square_soft", 600, 40, vol * 0.4)
            s2 = self._synthesize_noise(30, vol * 0.3, lowpass=3000, noise_type="white")
            self._play(s1)
            self._play(s2)

        elif var == 3:
            # Metallischer Einschlag
            s1 = self._synthesize_wave(
                "triangle", 200, 120, vol * 0.35, harmonics=[(2.5, 0.2)]
            )
            s2 = self._synthesize_noise(80, vol * 0.3, lowpass=1200, noise_type="white")
            self._play(s1)
            self._play(s2)

        elif var == 4:
            # Mehrere metallische Resonanzen
            s1 = self._synthesize_wave("sine", 500, 250, vol * 0.25, vibrato=10)
            s2 = self._synthesize_wave("sine", 750, 200, vol * 0.2, vibrato=12)
            s3 = self._synthesize_wave("sine", 1000, 180, vol * 0.15, vibrato=8)
            self._play(s1)
            self._play(s2)
            self._play(s3)

        elif var == 5:
            # Gedämpftes Metall
            s1 = self._synthesize_wave("triangle", 180, 150, vol * 0.3)
            s2 = self._synthesize_noise(100, vol * 0.25, lowpass=600, noise_type="pink")
            self._play(s1)
            self._play(s2)

        elif var == 6:
            # Scharfes Klirren
            s1 = self._synthesize_wave(
                "square_soft", 400, 80, vol * 0.35, harmonics=[(3, 0.2)]
            )
            s2 = self._synthesize_noise(60, vol * 0.3, lowpass=2500, noise_type="white")
            self._play(s1)
            self._play(s2)

        else:
            # Komplexer Metall-Sound
            s1 = self._synthesize_wave(
                "triangle", 220, 160, vol * 0.3, harmonics=[(2, 0.25), (4, 0.1)]
            )
            s2 = self._synthesize_noise(
                110, vol * 0.25, lowpass=1000, noise_type="white"
            )
            s3 = self._synthesize_wave("sine", 660, 140, vol * 0.2, vibrato=10)
            self._play(s1)
            self._play(s2)
            self._play(s3)

    def play_tank_explosion(self) -> None:
        """Tiefe Panzer-Explosion mit mehreren Schichten"""
        if not self._sound_available:
            return
        var = self._current_tank % self._tank_variations
        self._current_tank += 1
        vol = self._get_sfx_volume(0.4)

        if var == 0:
            # Klassische Explosion: Bass-Druck + Rauschen
            s1 = self._synthesize_wave(
                "triangle", 35, 350, vol * 0.5, harmonics=[(2, 0.2)]
            )
            s2 = self._synthesize_noise(
                300, vol * 0.4, lowpass=150, highpass=30, noise_type="brown"
            )
            s3 = self._synthesize_wave("sine", 60, 200, vol * 0.3)
            self._play(s1)
            self._play(s2)
            self._play(s3)

        elif var == 1:
            # Mehrfach-Explosion
            s1 = self._synthesize_noise(150, vol * 0.4, lowpass=200, noise_type="brown")
            s2 = self._synthesize_wave("triangle", 40, 250, vol * 0.35)
            s3 = self._synthesize_wave("sine", 55, 180, vol * 0.25)
            self._play(s1)
            self._play(s2)
            self._play(s3)

        elif var == 2:
            # Wuchtige Explosion
            s1 = self._synthesize_noise(
                400, vol * 0.35, lowpass=120, noise_type="brown"
            )
            s2 = self._synthesize_wave(
                "triangle", 30, 300, vol * 0.4, harmonics=[(3, 0.15)]
            )
            s3 = self._synthesize_wave("sine", 45, 250, vol * 0.25)
            self._play(s1)
            self._play(s2)
            self._play(s3)

        elif var == 3:
            # Kurze, scharfe Explosion
            s1 = self._synthesize_noise(120, vol * 0.45, lowpass=300, noise_type="pink")
            s2 = self._synthesize_wave("triangle", 50, 150, vol * 0.35)
            self._play(s1)
            self._play(s2)

        elif var == 4:
            # Tiefe, bedrohliche Explosion
            s1 = self._synthesize_wave(
                "triangle", 25, 400, vol * 0.45, harmonics=[(2, 0.25)]
            )
            s2 = self._synthesize_noise(
                350, vol * 0.35, lowpass=100, noise_type="brown"
            )
            s3 = self._synthesize_wave("sine", 40, 300, vol * 0.3)
            self._play(s1)
            self._play(s2)
            self._play(s3)

        elif var == 5:
            # Feuerwerk-Explosion
            s1 = self._synthesize_noise(200, vol * 0.4, lowpass=250, noise_type="white")
            s2 = self._synthesize_wave("triangle", 45, 200, vol * 0.3)
            s3 = self._synthesize_wave("sine", 70, 150, vol * 0.2)
            self._play(s1)
            self._play(s2)
            self._play(s3)

        elif var == 6:
            # Zerfetzende Explosion
            s1 = self._synthesize_noise(
                280, vol * 0.35, lowpass=180, noise_type="brown"
            )
            s2 = self._synthesize_wave(
                "triangle", 38, 280, vol * 0.35, harmonics=[(2.5, 0.2)]
            )
            self._play(s1)
            self._play(s2)

        elif var == 7:
            # Knallhart
            s1 = self._synthesize_noise(100, vol * 0.5, lowpass=400, noise_type="white")
            s2 = self._synthesize_wave("triangle", 55, 180, vol * 0.3)
            s3 = self._synthesize_wave("sine", 80, 120, vol * 0.2)
            self._play(s1)
            self._play(s2)
            self._play(s3)

        elif var == 8:
            # Langsame, imposante Explosion
            s1 = self._synthesize_noise(450, vol * 0.3, lowpass=80, noise_type="brown")
            s2 = self._synthesize_wave(
                "triangle", 28, 350, vol * 0.4, harmonics=[(2, 0.2)]
            )
            s3 = self._synthesize_wave("sine", 35, 300, vol * 0.25)
            self._play(s1)
            self._play(s2)
            self._play(s3)

        else:
            # Standard-Explosion (Mix)
            s1 = self._synthesize_noise(
                300, vol * 0.35, lowpass=140, noise_type="brown"
            )
            s2 = self._synthesize_wave(
                "triangle", 38, 250, vol * 0.35, harmonics=[(2, 0.2)]
            )
            s3 = self._synthesize_wave("sine", 50, 200, vol * 0.25)
            self._play(s1)
            self._play(s2)
            self._play(s3)

        self._duck_music(0.06)

    def play_ambient(self) -> None:
        """Atmosphärische Hintergrundgeräusche (Wind, distante Explosionen)"""
        if not self._sound_available:
            return
        vol = Config.AMBIENT_VOLUME
        wind = self._synthesize_noise(
            2000, vol * 0.5, lowpass=200, noise_type="brown", highpass=30
        )
        self._play(wind)
        if self._rng.random() < 0.3:
            distant = self._synthesize_noise(
                500, vol * 0.3, lowpass=80, noise_type="brown"
            )
            self._play(distant)

    def play_impact_heavy(self) -> None:
        """Schwerer Einschlag (Player-Treffer)"""
        if not self._sound_available:
            return
        vol = self._get_sfx_volume(0.3)
        s1 = self._synthesize_wave("triangle", 80, 100, vol * 0.4, harmonics=[(2, 0.3)])
        s2 = self._synthesize_noise(80, vol * 0.35, lowpass=800, noise_type="white")
        s3 = self._synthesize_wave("square_soft", 150, 60, vol * 0.2)
        self._play(s1)
        self._play(s2)
        self._play(s3)

    def play_impact_light(self) -> None:
        """Leichter Einschlag (Bullet auf Panzer)"""
        if not self._sound_available:
            return
        vol = self._get_sfx_volume(0.2)
        s1 = self._synthesize_wave("triangle", 200, 40, vol * 0.3, harmonics=[(3, 0.2)])
        s2 = self._synthesize_noise(30, vol * 0.25, lowpass=1500, noise_type="white")
        self._play(s1)
        self._play(s2)

    def play_bullet_hit(self) -> None:
        """Kleiner Einschlag-Sound"""
        if not self._sound_available:
            return
        vol = self._get_sfx_volume(0.15)
        s1 = self._synthesize_wave("triangle", 300, 30, vol * 0.3, harmonics=[(2, 0.2)])
        s2 = self._synthesize_noise(25, vol * 0.25, lowpass=2000, noise_type="white")
        self._play(s1)
        self._play(s2)

    def play_powerup(self) -> None:
        """Freudige Powerup-Melodie mit mehreren Stimmen"""
        if not self._sound_available:
            return
        vol = self._get_sfx_volume(0.2)

        # Aufsteigende Arpeggio-Melodie (non-blocking: alle Sounds sofort abspielen)
        notes = [523, 659, 784, 1046, 1318]
        for freq in notes:
            s = self._synthesize_wave(
                "sine", freq, 150, vol * 0.4, harmonics=[(2, 0.15)], tremolo=0.1
            )
            self._play(s)
        # Nachklingen
        s = self._synthesize_wave("sine", 1318, 300, vol * 0.3, fade_out=0.2)
        self._play(s)

    def play_music(self) -> None:
        """Atmosphärische Hintergrundmusik mit mehreren Schichten"""
        if (
            not self._sound_available
            or self._music_playing
            or (self._music_thread is not None and self._music_thread.is_alive())
        ):
            return
        self._music_playing = True
        self._music_stop_event.clear()

        # Verbesserte Melodie mit mehr Harmonik
        # C-Dur Pentatonik mit Variationen
        melody_patterns = [
            # Pattern 1: Aufsteigend
            [523, 587, 659, 0, 784, 659, 587, 523],
            # Pattern 2: Absteigend
            [523, 440, 392, 0, 440, 523, 587, 523],
            # Pattern 3: Sprung hoch
            [392, 523, 659, 784, 659, 523, 440, 392],
            # Pattern 4: Auflösung
            [523, 659, 784, 1046, 784, 659, 523, 392],
        ]

        bass_patterns = [
            [262, 0, 262, 0, 330, 0, 262, 0],
            [262, 0, 330, 0, 392, 0, 330, 0],
            [392, 0, 392, 0, 330, 0, 262, 0],
            [262, 0, 330, 0, 392, 0, 523, 0],
        ]

        arp_patterns = [
            [262, 330, 392, 523, 392, 330, 262, 0],
            [262, 392, 523, 392, 330, 262, 330, 0],
            [392, 523, 659, 523, 392, 330, 262, 0],
            [262, 330, 392, 523, 659, 523, 392, 262],
        ]

        note_len = 120  # ms pro Note

        def play_note(freq, duration, volume, wave="triangle", harmonics=None) -> None:
            if freq <= 0 or volume <= 0:
                return
            try:
                # _synthesize_wave besitzt bereits den einzigen LRU-Cache.
                harmonics = harmonics or [(2, 0.1)]
                sound = self._synthesize_wave(
                    wave,
                    freq,
                    duration,
                    volume,
                    harmonics=harmonics,
                )
                self._play(sound, music=True)
            except Exception:
                pass

        def music_loop() -> None:
            try:
                pattern_idx = 0
                while self._music_playing:
                    pattern = melody_patterns[pattern_idx % len(melody_patterns)]
                    bass = bass_patterns[pattern_idx % len(bass_patterns)]
                    arp = arp_patterns[pattern_idx % len(arp_patterns)]

                    for i in range(0, len(pattern), 2):
                        if not self._music_playing:
                            break

                        # Melodie (warm, triangle mit Overtones)
                        for j in range(2):
                            idx = i + j
                            if idx < len(pattern):
                                play_note(
                                    pattern[idx],
                                    note_len,
                                    0.1,
                                    "triangle",
                                    [(2, 0.15), (3, 0.05)],
                                )

                        # Bass (tief, sine)
                        for j in range(2):
                            idx = i + j
                            if idx < len(bass):
                                play_note(
                                    bass[idx],
                                    note_len * 2,
                                    0.12,
                                    "sine",
                                )

                        # Arpeggio (hell, sine mit Vibrato)
                        for j in range(2):
                            idx = i + j
                            if idx < len(arp):
                                play_note(
                                    arp[idx],
                                    note_len // 2,
                                    0.05,
                                    "sine",
                                    [(2, 0.1)],
                                )

                        # Interruptibles Warten beendet den Thread beim Menuewechsel sofort.
                        if self._music_stop_event.wait(note_len * 2 / 1000):
                            break

                    pattern_idx += 1
            except (pygame.error, RuntimeError):
                pass
            finally:
                self._music_playing = False

        self._music_thread = threading.Thread(target=music_loop, daemon=True)
        self._music_thread.start()

    def stop_music(self) -> None:
        """Stoppt die Hintergrundmusik sanft"""
        self._music_playing = False
        self._music_stop_event.set()
        if self._music_thread and self._music_thread.is_alive():
            self._music_thread.join(timeout=0.5)
        if self._music_thread and not self._music_thread.is_alive():
            self._music_thread = None

    def play_win(self) -> None:
        """Triumph-Melodie - aufsteigend und feierlich"""
        if not self._sound_available:
            return
        vol = self._get_sfx_volume(0.25)
        # C-Dur Akkord-Arpeggio aufsteigend (non-blocking)
        notes = [
            (523, 120),
            (659, 120),
            (784, 120),
            (1046, 200),
            (1318, 200),
            (1568, 300),
            (2093, 500),
        ]
        for freq, dur in notes:
            s = self._synthesize_wave(
                "sine", freq, dur, vol * 0.4, harmonics=[(2, 0.2)], tremolo=0.05
            )
            self._play(s)
        # Abschluss-Akkord
        for freq in [523, 659, 784, 1046]:
            s = self._synthesize_wave("sine", freq, 600, vol * 0.2, fade_out=0.4)
            self._play(s)

    def play_lose(self) -> None:
        """Traurige Melodie - absteigend und langsam (non-blocking)"""
        if not self._sound_available:
            return
        vol = self._get_sfx_volume(0.18)
        notes = [
            (392, 300),
            (349, 300),
            (330, 350),
            (294, 400),
            (262, 450),
            (220, 500),
            (196, 700),
        ]
        for freq, dur in notes:
            s = self._synthesize_wave(
                "triangle", freq, dur, vol * 0.35, harmonics=[(2, 0.1)], tremolo=0.08
            )
            self._play(s)

    def play_enemy_spawn(self) -> None:
        """Feindliches Aufploppen-Signal (non-blocking)"""
        if not self._sound_available:
            return
        vol = self._get_sfx_volume(0.15)
        s1 = self._synthesize_wave("square_soft", 150, 100, vol * 0.3)
        s2 = self._synthesize_wave("square_soft", 120, 120, vol * 0.25)
        self._play(s1)
        self._play(s2)

    def play_eagle_alert(self) -> None:
        """Eagle-Unterwegs-Warnung (non-blocking)"""
        if not self._sound_available:
            return
        vol = self._get_sfx_volume(0.2)
        alert = self._synthesize_wave("square_soft", 440, 120, vol * 0.6)
        self._play(alert)

    def _duck_music(self, _volume: float) -> None:
        """Senkt nur die effektive Musik, nie die Nutzereinstellung."""
        self._music_duck_factor = 0.35
        self._duck_timer = int(0.4 * Config.FPS)

    def _update_music_ducking(self) -> None:
        if self._duck_timer > 0:
            self._duck_timer -= 1
            if self._duck_timer <= 0:
                self._music_duck_factor = 1.0


# ============================================================================
# PLAYER CLASS
# ============================================================================
class Player:
    def __init__(
        self, player_id, x, y, color, controls, team_id=None, display_name=None
    ) -> None:
        self.player_id = player_id
        self.rect = pygame.Rect(x, y, Config.GRID_SIZE - 10, Config.GRID_SIZE - 10)
        self.color = color
        self.controls = controls
        self.team_id = team_id or f"player{player_id}"
        self.display_name = display_name or f"Spieler {player_id}"
        self.lives = Config.MAX_LIVES
        self.health = Config.MAX_LIVES * 2
        self.score = Config.START_SCORE
        self.direction = pygame.Vector2(0, 0)
        self.last_direction = pygame.Vector2(0, -1)
        self.shoot_cooldown = 0
        self.respawn_timer = 0
        self.spawn_protection = 0
        self.invulnerable = False
        self.shield_charges = 0
        self.double_shot_timer = 0
        self.double_shot_active = False
        # Kanone und erster Schuss zeigen beide nach oben (last_direction).
        self.rotation_angle = -90
        self.visual = TankVisual(-90)
        self._movement_remainder = pygame.Vector2(0, 0)

    @property
    def alive(self) -> bool:
        return self.lives > 0

    def handle_input(self, keys):
        dx, dy = 0, 0
        if keys[self.controls["up"]]:
            dy -= 1
        if keys[self.controls["down"]]:
            dy += 1
        if keys[self.controls["left"]]:
            dx -= 1
        if keys[self.controls["right"]]:
            dx += 1

        self.direction = pygame.Vector2(dx, dy)
        if self.direction.length() > 0:
            self.direction.normalize_ip()
            self.last_direction = pygame.Vector2(self.direction.x, self.direction.y)
            angle = math.degrees(math.atan2(self.direction.y, self.direction.x))
            self.rotation_angle = angle

        return self.direction * Config.PLAYER_SPEED

    def _bullet_origin(self, direction):
        aim = pygame.Vector2(direction)
        if aim.length() > 0:
            aim.normalize_ip()
        center = pygame.Vector2(self.rect.center) + aim * (self.rect.width / 2 + 6)
        return round(center.x - 4), round(center.y - 4)

    def shoot(self):
        # Cooldown laeuft in update() jeden Frame ab - nicht nur bei gedrueckter Taste.
        if not self.alive or self.respawn_timer > 0 or self.shoot_cooldown > 0:
            return None

        direction = (
            self.direction if self.direction.length() > 0 else self.last_direction
        )
        owner = f"player{self.player_id}"

        # Double Shot: zwei leicht gespreizte Schüsse mit eigenem Cooldown.
        # Vorher konnte Double Shot jeden Frame zwei identische Kugeln erzeugen.
        if self.double_shot_active:
            self.shoot_cooldown = 14
            bullets = []
            for angle in (-8, 8):
                shot_dir = direction.rotate(angle)
                if shot_dir.length() > 0:
                    shot_dir.normalize_ip()
                spawn_x, spawn_y = self._bullet_origin(shot_dir)
                bullets.append(
                    Bullet(
                        spawn_x,
                        spawn_y,
                        shot_dir,
                        self.color,
                        owner,
                        team_id=self.team_id,
                        source=self,
                    )
                )
            return bullets

        self.shoot_cooldown = 30
        spawn_x, spawn_y = self._bullet_origin(direction)
        return Bullet(
            spawn_x,
            spawn_y,
            direction,
            self.color,
            owner,
            team_id=self.team_id,
            source=self,
        )

    def draw_tank(self, surface) -> None:
        """Zeichnet den Panzer als rotiertes Sprite mit Team-Glow und Statuseffekten."""
        cx, cy = self.rect.center
        tick = pygame.time.get_ticks() / 1000
        visual = self.visual
        visual.track((cx, cy), self.rotation_angle, self.rotation_angle)

        pulse = 0.5 + 0.5 * math.sin(tick * 3 + self.player_id)
        add_glow(surface, cx, cy + 3, 46, self.color, 0.16 + 0.08 * pulse)

        blink = self.invulnerable and int(tick * 12) % 2 == 0
        if not blink:
            draw_tank_sprite(
                surface,
                "player",
                self.color,
                (cx, cy),
                visual.hull_angle,
                visual.turret_angle,
                visual.tread_frame,
            )
        if visual.hit_flash > 0:
            add_glow(surface, cx, cy, 34, (255, 255, 255), visual.hit_flash / 10)

        aim_rad = math.radians(visual.turret_angle)
        muzzle = (cx + math.cos(aim_rad) * 30, cy + math.sin(aim_rad) * 30)
        if self.double_shot_active:
            add_glow(surface, *muzzle, 12, (255, 200, 60), 0.5 + 0.3 * pulse)

        if self.invulnerable:
            ring = cached_ring_sprite(31 + int(2 * pulse), (255, 255, 255), 112, 2)
            surface.blit(ring, ring.get_rect(center=(cx, cy)))

        if self.shield_charges > 0:
            # Rotierende Hex-Schildblase, eine Kerbe pro verbleibender Ladung.
            radius = 33
            points = [
                (
                    cx + math.cos(tick * 1.4 + index * math.pi / 3) * radius,
                    cy + math.sin(tick * 1.4 + index * math.pi / 3) * radius,
                )
                for index in range(6)
            ]
            add_glow(surface, cx, cy, 40, (40, 220, 255), 0.18 + 0.08 * pulse)
            pygame.draw.polygon(surface, (120, 240, 255), points, 2)
            for index in range(self.shield_charges):
                px, py = points[index * 2 % 6]
                pygame.draw.circle(surface, (220, 252, 255), (int(px), int(py)), 3)

        # Dezentes Ziel-Retikel in Schussrichtung.
        if self.health > 0:
            ax = int(cx + math.cos(aim_rad) * 58)
            ay = int(cy + math.sin(aim_rad) * 58)
            reticle = cached_ring_sprite(8, self.color, 112, 2)
            surface.blit(reticle, reticle.get_rect(center=(ax, ay)))
            for step in (38, 46):
                pygame.draw.circle(
                    surface,
                    self.color,
                    (
                        int(cx + math.cos(aim_rad) * step),
                        int(cy + math.sin(aim_rad) * step),
                    ),
                    1,
                )

    def take_damage(self, amount=1) -> bool:
        """Nimmt Schaden, wenn unverwundbar oder Shield aktiv, ignoriert Schaden"""
        if self.invulnerable:
            return False

        # Shield: 1-2 Treffer absorbieren
        if self.shield_charges > 0:
            self.shield_charges -= 1
            return False

        self.health -= amount
        return True

    def update(self, walls) -> None:
        """Update Player"""
        if not self.alive:
            return

        # Schuss-Cooldown jeden Frame reduzieren (auch ohne gedrueckte Feuertaste)
        if self.shoot_cooldown > 0:
            self.shoot_cooldown -= 1

        # Respawn: kurz eingefroren, danach mit Bewegungsfreiheit geschuetzt.
        if self.respawn_timer > 0:
            self.respawn_timer -= 1
            self.invulnerable = True
        elif self.spawn_protection > 0:
            self.spawn_protection -= 1
            self.invulnerable = True
        elif self.invulnerable:
            self.invulnerable = False

        # Double Shot Timer
        if self.double_shot_timer > 0:
            self.double_shot_timer -= 1
            if self.double_shot_timer == 0:
                self.double_shot_active = False

    def move(self, dx, dy, walls, shake=0, blockers=()) -> None:
        """Bewegt den Spieler subpixelgenau und blockiert andere Panzer."""
        if not self.alive:
            return
        move_rect_with_collisions(
            self.rect,
            dx,
            dy,
            walls,
            self._movement_remainder,
            blockers,
        )

    def draw_health_bar(self, surface) -> None:
        """Segmentierte Lebensleiste ueber dem Panzer."""
        ratio = max(0.0, self.health / (Config.MAX_LIVES * 2))
        if self.invulnerable:
            color = (255, 235, 120)
        elif ratio > 0.5:
            color = (90, 235, 120)
        elif ratio > 0.25:
            color = (255, 200, 70)
        else:
            color = (255, 80, 80)
        draw_status_bar(
            surface,
            self.rect.centerx,
            self.rect.top - 13,
            ratio,
            color,
            segments=Config.MAX_LIVES * 2,
        )

    def draw(self, surface) -> None:
        self.draw_tank(surface)
        self.draw_health_bar(surface)


# ============================================================================
# ENEMY TYPES
# ============================================================================
class EnemyType:
    SCOUT = "scout"
    GUNNER = "gunner"
    BRUTE = "brute"


# ============================================================================
# ENEMY CLASS mit verbessierter KI
# ============================================================================
class EnemyAI:
    def __init__(self, enemy) -> None:
        self.enemy = enemy
        self.state = EnemyState.PATROL
        self.target = None
        self.patrol_points: list[tuple[int, int]] = []
        self.current_patrol_index = 0
        self.state_change_cooldown = 0  # Verhindert zu häufige State-Wechsel
        self.stuck_timer = 0  # Erkennt wenn Enemy steckenbleibt
        self.last_pos = (0, 0)

    def update(self, players, walls, eagle_pos):
        """Aktualisiert die KI basierend auf Zustand und gibt ggf. eine Kugel zurück."""
        self.state_change_cooldown = max(0, self.state_change_cooldown - 1)
        self._update_state(players, eagle_pos)
        return self._execute_state(players, walls)

    def _update_state(self, players, eagle_pos) -> None:
        """Bestimmt den aktuellen Zustand mit Hysterese (keine flackernden Wechsel)"""
        if not players:
            if self.state != EnemyState.PATROL:
                self.state = EnemyState.PATROL
                self.patrol_points = []
            return

        # Priorität 1: Flucht wenn Eagle zerstört
        if (
            self.enemy.game is not None
            and self.enemy.game.eagle
            and self.enemy.game.eagle.state == EagleState.HIT
        ):
            if self.state != EnemyState.RETREAT:
                self.state = EnemyState.RETREAT
                self.target = None
            return

        # Finde nächsten Spieler für Distanz-Berechnung
        closest_player = None
        closest_distance = float("inf")
        for player in players:
            distance = math.hypot(
                self.enemy.rect.centerx - player.rect.centerx,
                self.enemy.rect.centery - player.rect.centery,
            )
            if distance < closest_distance:
                closest_distance = distance
                closest_player = player

        # State-Übergänge mit Hysterese (mindestens 10 Frames warten)
        if self.state_change_cooldown == 0:
            if closest_player:
                if closest_distance < self.enemy.attack_range:
                    if self.state != EnemyState.ATTACK:
                        self.state = EnemyState.ATTACK
                        self.target = closest_player
                        self.state_change_cooldown = self.enemy.reaction_frames
                elif closest_distance < self.enemy.chase_range:
                    if self.state != EnemyState.CHASE:
                        self.state = EnemyState.CHASE
                        self.target = closest_player
                        self.state_change_cooldown = self.enemy.reaction_frames
                elif self.state in (EnemyState.CHASE, EnemyState.ATTACK):
                    self.state = EnemyState.PATROL
                    self.target = None
                    self.state_change_cooldown = 15
            else:
                if self.state != EnemyState.PATROL:
                    self.state = EnemyState.PATROL
                    self.target = None
                    self.state_change_cooldown = 15

    def _execute_state(self, players, walls):
        """Führt den aktuellen Zustand aus und gibt ggf. eine Kugel zurück."""
        if self.state == EnemyState.PATROL:
            self._patrol(walls)
        elif self.state == EnemyState.CHASE:
            self._chase(players, walls)
        elif self.state == EnemyState.ATTACK:
            return self._attack(players, walls)
        elif self.state == EnemyState.RETREAT:
            self._retreat(walls)
        return None

    def _patrol(self, walls) -> None:
        """Patrouille ueber freie Wegpunkte; haengt der Panzer, neue Route."""
        enemy = self.enemy
        if not self.patrol_points or self.current_patrol_index >= len(
            self.patrol_points
        ):
            self.patrol_points = self._build_patrol_route(walls)
            self.current_patrol_index = 0
            self.stuck_timer = 0

        target = self.patrol_points[self.current_patrol_index]
        before = enemy.rect.center
        enemy.move_toward(target, walls)
        if enemy.rect.center == before:
            self.stuck_timer += 1
        else:
            self.stuck_timer = 0

        if self.stuck_timer > 30:
            # Blockiert (Wand, anderer Panzer): Route verwerfen statt ewig warten.
            self.patrol_points = []
            self.stuck_timer = 0
            return

        distance = math.hypot(
            enemy.rect.centerx - target[0], enemy.rect.centery - target[1]
        )
        if distance < 30:
            self.current_patrol_index += 1
            if self.current_patrol_index >= len(self.patrol_points):
                self.patrol_points = []

    def _build_patrol_route(self, walls):
        """3-5 erreichbare Wegpunkte; in Verteidigungsmodi Richtung Adlerbasis."""
        enemy = self.enemy
        cx, cy = enemy.rect.center
        heading = None
        game = enemy.game
        if (
            game is not None
            and game.eagle is not None
            and game.eagle.state == EagleState.PROTECTED
        ):
            goal = game.eagle.rect.center
            heading = math.atan2(goal[1] - cy, goal[0] - cx)
        size = Config.GRID_SIZE - 10
        probe = pygame.Rect(0, 0, size, size)
        points = []
        for _ in range(random.randint(3, 5)):
            tx, ty = cx, cy
            for _attempt in range(8):
                if heading is not None:
                    angle = heading + random.uniform(-1.1, 1.1)
                else:
                    angle = random.uniform(0, 2 * math.pi)
                radius = random.randint(80, 200)
                tx = cx + int(math.cos(angle) * radius)
                ty = cy + int(math.sin(angle) * radius)
                tx = max(Config.GRID_SIZE, min(Config.WIDTH - Config.GRID_SIZE, tx))
                ty = max(Config.GRID_SIZE, min(Config.HEIGHT - Config.GRID_SIZE, ty))
                probe.center = (tx, ty)
                if not any(probe.colliderect(wall.rect) for wall in walls):
                    break
            points.append((tx, ty))
            if heading is not None:
                cx, cy = tx, ty
        return points

    def _chase(self, players, walls) -> None:
        """Intelligente Jagd-Logik mit Wand-Vermeidung"""
        if not self.target or self.target not in players:
            self.state = EnemyState.PATROL
            self.patrol_points = []
            return

        target_pos = self.target.rect.center
        old_pos = (self.enemy.rect.centerx, self.enemy.rect.centery)

        # Berechne Zielrichtung
        dx = target_pos[0] - old_pos[0]
        dy = target_pos[1] - old_pos[1]
        distance = math.hypot(dx, dy)

        if distance > 0:
            dx /= distance
            dy /= distance

        # Versuche beide Achsen separat (besser als move_toward)
        move_speed = self.enemy.speed * self.enemy.chase_speed_multiplier
        self.enemy.move(dx * move_speed, 0, walls, 0)
        self.enemy.move(0, dy * move_speed, walls, 0)

        # Update rotation_angle für Kanone
        self.enemy.rotation_angle = math.degrees(math.atan2(dy, dx))

        # Steckenbleiben-Erkennung
        new_pos = (self.enemy.rect.centerx, self.enemy.rect.centery)
        if old_pos == new_pos:
            self.stuck_timer += 1
            if self.stuck_timer > 20:  # ~0.3 Sekunden stecken
                # Ausweich-Manöver: seitlich bewegen
                side_angle = math.atan2(dy, dx) + random.choice(
                    [math.pi / 2, -math.pi / 2]
                )
                self.enemy.move(
                    math.cos(side_angle) * self.enemy.speed,
                    math.sin(side_angle) * self.enemy.speed,
                    walls,
                    0,
                )
                self.stuck_timer = 0
        else:
            self.stuck_timer = 0

    def _attack(self, players, walls):
        """Dynamische Angriffs-Logik: Distanz halten, flankieren und kontrolliert schießen."""
        if not self.target or self.target not in players:
            self.state = EnemyState.PATROL
            self.target = None
            return None

        target_pos = self.target.rect.center
        enemy_pos = self.enemy.rect.center
        distance = math.hypot(
            enemy_pos[0] - target_pos[0], enemy_pos[1] - target_pos[1]
        )

        aim = pygame.Vector2(target_pos[0] - enemy_pos[0], target_pos[1] - enemy_pos[1])
        if aim.length() > 0:
            aim.normalize_ip()
            self.enemy.rotation_angle = math.degrees(math.atan2(aim.y, aim.x))

        if distance > self.enemy.attack_range + 150:
            self.state = EnemyState.CHASE
            return None

        if distance < self.enemy.keep_distance:
            # Zu nah - zurückweichen, damit Gegner nicht ineinander kleben.
            diff = pygame.Vector2(
                enemy_pos[0] - target_pos[0], enemy_pos[1] - target_pos[1]
            )
            if diff.length() == 0:
                diff = pygame.Vector2(random.uniform(-1, 1), random.uniform(-1, 1))
            if diff.length() > 0:
                diff.normalize_ip()
                self.enemy.move(
                    diff.x * self.enemy.speed, diff.y * self.enemy.speed, walls, 0
                )
        else:
            # Distanz halten und nicht jedes Frame die Seite wechseln.
            if self.enemy.change_direction_timer <= 0:
                self.enemy.flank_side = random.choice([-1, 1])
                self.enemy.change_direction_timer = random.randint(30, 80)
            self.enemy.change_direction_timer -= 1

            flank_dir = pygame.Vector2(
                target_pos[0] - enemy_pos[0], target_pos[1] - enemy_pos[1]
            ).rotate(90 * getattr(self.enemy, "flank_side", 1))
            if flank_dir.length() > 0:
                flank_dir.normalize_ip()
                self.enemy.move(
                    flank_dir.x * self.enemy.speed * 0.55,
                    flank_dir.y * self.enemy.speed * 0.55,
                    walls,
                    0,
                )

        # Schießen mit Cooldown, Sichtlinie und kleiner Ungenauigkeit statt Laser-Tracking.
        self.enemy.shoot_timer += 1
        can_shoot = self.enemy.shoot_timer >= self.enemy.shoot_cooldown
        if can_shoot and self._has_line_of_sight(enemy_pos, target_pos, walls):
            self.enemy.shoot_timer = 0
            return self.enemy.shoot_at(target_pos, accuracy=self.enemy.ai_accuracy)
        return None

    def _has_line_of_sight(self, start, end, walls) -> bool:
        """Grobe Sichtlinienprüfung, damit KI nicht stumpf durch Wände zielt."""
        sx, sy = start
        ex, ey = end
        distance = max(1, math.hypot(ex - sx, ey - sy))
        steps = max(4, int(distance // (Config.GRID_SIZE // 2)))
        blocking_walls = [w for w in walls if w.wall_type == WallType.STEEL]
        for i in range(1, steps):
            t = i / steps
            px = sx + (ex - sx) * t
            py = sy + (ey - sy) * t
            for wall in blocking_walls:
                if wall.rect.collidepoint(px, py):
                    return False
        return True

    def _retreat(self, walls) -> None:
        """Flucht-Logik"""
        # Bewege dich weg von der Mitte (wo der Eagle ist)
        center_x, center_y = Config.WIDTH // 2, Config.HEIGHT // 2
        enemy_x, enemy_y = self.enemy.rect.centerx, self.enemy.rect.centery

        # Berechne Richtung weg vom Zentrum
        dx = enemy_x - center_x
        dy = enemy_y - center_y
        distance = math.hypot(dx, dy)

        if distance > 0:
            dx /= distance
            dy /= distance

        # Bewege dich in diese Richtung
        self.enemy.move(dx * self.enemy.speed, dy * self.enemy.speed, walls, 0)


class Enemy:
    def __init__(
        self,
        x,
        y,
        enemy_type=EnemyType.GUNNER,
        ai_difficulty=Difficulty.MEDIUM,
        team_id="rust",
    ) -> None:
        self.rect = pygame.Rect(x, y, Config.GRID_SIZE - 10, Config.GRID_SIZE - 10)
        self.color = Config.COLOR_ENEMY
        self.enemy_type = enemy_type
        self.ai_difficulty = ai_difficulty
        self.team_id = team_id
        self.direction = pygame.Vector2(0, 0)
        self.last_direction = pygame.Vector2(random.choice([-1, 1]), 0)
        self.shoot_cooldown = 0
        self.change_direction_timer = 0
        self.flank_side = random.choice([-1, 1])
        self.shoot_timer = random.randint(0, 40)
        self.respawn_timer = 0
        self.rotation_angle = 0
        self.game: GameManager | None = None  # Reference to game manager
        self.speed: float = 0.0
        self._movement_remainder = pygame.Vector2(0, 0)

        # Typ-spezifische Eigenschaften
        if enemy_type == EnemyType.SCOUT:
            self.speed = Config.SCOUT_SPEED
            self.health = Config.SCOUT_HP
            self.shoot_cooldown = 45  # Seltener schießen
            self.color = (245, 150, 45)  # Bernstein
            self.score = Config.ENEMY_SCORE // 2
        elif enemy_type == EnemyType.GUNNER:
            self.speed = Config.GUNNER_SPEED
            self.health = Config.GUNNER_HP
            self.shoot_cooldown = 90  # Mittel schießen
            self.color = (225, 58, 48)  # Rostrot
            self.score = Config.ENEMY_SCORE
        else:  # BRUTE
            self.speed = Config.BRUTE_SPEED
            self.health = Config.BRUTE_HP
            self.shoot_cooldown = 180  # Sehr selten schießen
            self.color = (170, 74, 44)  # Schwerer Rost
            self.score = Config.ENEMY_SCORE * 2

        self.max_health = self.health
        self.ai_accuracy = Config.AI_SHOOT_ACCURACY
        self.chase_range = 350
        self.attack_range = 120
        self.keep_distance = 115
        self.reaction_frames = Config.AI_REACTION_FRAMES
        self.chase_speed_multiplier = 0.6
        self._apply_ai_difficulty(ai_difficulty)
        self.ai = EnemyAI(self)  # KI-Controller

    def _apply_ai_difficulty(self, difficulty) -> None:
        """Skaliert Verhalten pro Panzer, damit Leicht/Mittel/Schwer/Mixed echte KI-Varianten sind."""
        if difficulty == Difficulty.EASY:
            self.speed *= 0.78
            self.shoot_cooldown = int(self.shoot_cooldown * 1.55)
            self.ai_accuracy = 0.58
            self.chase_range = 270
            self.attack_range = 105
            self.keep_distance = 95
            self.reaction_frames = 24
            # Etwas weniger aushalten: Scout bleibt bei 1, Gunner 2->1, Brute 4->3.
            self.health = max(1, self.health - 1)
            self.max_health = self.health
        elif difficulty == Difficulty.HARD:
            self.speed *= 1.18
            self.shoot_cooldown = max(25, int(self.shoot_cooldown * 0.65))
            self.health += 1
            self.max_health = self.health
            self.ai_accuracy = 0.94
            self.chase_range = 470
            self.attack_range = 175
            self.keep_distance = 135
            self.reaction_frames = 8
            self.chase_speed_multiplier = 0.82
        else:  # Mittel
            self.ai_accuracy = Config.AI_SHOOT_ACCURACY
            self.chase_range = 350
            self.attack_range = 125
            self.keep_distance = 115
            self.reaction_frames = Config.AI_REACTION_FRAMES

    def move_toward(self, target_pos, walls) -> None:
        """Bewegt den Enemy in Richtung eines Ziels"""
        dx = target_pos[0] - self.rect.centerx
        dy = target_pos[1] - self.rect.centery
        distance = math.hypot(dx, dy)

        if distance > 0:
            dx /= distance
            dy /= distance

        # Normalisiere und bewege
        move_speed = self.speed * 0.5  # Langsamere Bewegung für bessere Steuerung
        self.move(dx * move_speed, dy * move_speed, walls, 0)

    def shoot_at(self, target_pos, accuracy=1.0):
        """Schießt in Richtung eines Ziels; accuracy < 1 erzeugt leichte Streuung."""
        dx = target_pos[0] - self.rect.centerx
        dy = target_pos[1] - self.rect.centery
        distance = math.hypot(dx, dy)

        if distance > 0:
            dx /= distance
            dy /= distance

        direction = pygame.Vector2(dx, dy)
        if direction.length() == 0:
            direction = pygame.Vector2(self.last_direction)
        if accuracy < 1.0:
            miss_angle = random.uniform(-1, 1) * (1.0 - accuracy) * 35
            direction = direction.rotate(miss_angle)
        if direction.length() > 0:
            direction.normalize_ip()
            self.last_direction = pygame.Vector2(direction)
            self.rotation_angle = math.degrees(math.atan2(direction.y, direction.x))

        center = pygame.Vector2(self.rect.center) + direction * (
            self.rect.width / 2 + 6
        )
        return Bullet(
            round(center.x - 4),
            round(center.y - 4),
            direction,
            self.color,
            "enemy",
            team_id=self.team_id,
            source=self,
        )

    def move(self, dx, dy, walls, shake=0) -> None:
        """Bewegt Gegner subpixelgenau; Screen-Shake bleibt rein visuell."""
        blockers = ()
        if self.game is not None:
            blockers = [player for player in self.game.players if player.alive] + [
                enemy for enemy in self.game.enemies if enemy is not self
            ]
            if self.game.eagle and self.game.eagle.state == EagleState.PROTECTED:
                blockers.append(self.game.eagle)
            blockers = tuple(blockers)
        move_rect_with_collisions(
            self.rect,
            dx,
            dy,
            walls,
            self._movement_remainder,
            blockers,
        )

    def take_damage(self) -> bool:
        """Enemy.take_damage() Methode - reduziert Health und gibt True wenn getötet"""
        self.health -= 1
        if self.health <= 0:
            return True  # Enemy ist getötet
        return False  # Enemy lebt noch

    def update_ai(self, players, walls, eagle_pos):
        """Verbesserte KI mit State-Machine - Schießen wird von AI gesteuert.

        In FFA sucht jeder KI-Panzer gegnerische Teams (Spieler oder KI). In Horde/Missionen
        kämpft die Rust-KI gegen Spieler und notfalls gegen die Basis.
        """
        targets = list(players)
        if self.game is not None and self.game.game_mode == GameMode.FFA:
            targets = self.game._ffa_targets_for(self)
        elif (
            self.game is not None
            and self.game.eagle is not None
            and self.game.eagle.state == EagleState.PROTECTED
        ):
            # In Verteidigungsmodi ist die Basis ein echtes strategisches Ziel.
            # Der Distanzvergleich entscheidet weiter fair zwischen Tank und Adler.
            targets.append(self.game.eagle)

        ai_bullet = self.ai.update(targets, walls, eagle_pos)
        if ai_bullet:
            return ai_bullet

        # Schießen nur wenn AI nicht im ATTACK-Modus (da ATTACK schon schießt)
        if self.ai.state != EnemyState.ATTACK:
            self.shoot_timer += 1
            if self.shoot_timer >= self.shoot_cooldown:
                self.shoot_timer = 0
                if targets:
                    target = min(
                        targets,
                        key=lambda t: math.hypot(
                            self.rect.centerx - t.rect.centerx,
                            self.rect.centery - t.rect.centery,
                        ),
                    )
                    if self.ai._has_line_of_sight(
                        self.rect.center, target.rect.center, walls
                    ):
                        return self.shoot_at(
                            target.rect.center, accuracy=self.ai_accuracy
                        )
                    return None
                if self.ai._has_line_of_sight(self.rect.center, eagle_pos, walls):
                    return self.shoot_at(eagle_pos, accuracy=self.ai_accuracy)
        return None

    def respawn(self, x, y) -> None:
        """Enemy respawnet an neuer Position"""
        self.rect.x = x
        self.rect.y = y
        self._movement_remainder.update(0, 0)
        self.health = self.get_max_health()
        self.shoot_timer = 0

    def get_max_health(self):
        """Gibt maximale Health basierend auf Typ und KI-Schwierigkeit zurück."""
        return self.max_health

    def draw(self, surface) -> None:
        """Zeichnet den Rust-Panzer als rotiertes Sprite mit Bedrohungs-Glow."""
        cx, cy = self.rect.center
        visual = getattr(self, "visual", None)
        if visual is None:
            visual = self.visual = TankVisual(90)
        visual.track((cx, cy), self.rotation_angle)
        add_glow(surface, cx, cy + 3, 40, (255, 60, 40), 0.1)
        draw_tank_sprite(
            surface,
            self.enemy_type,
            self.color,
            (cx, cy),
            visual.hull_angle,
            visual.turret_angle,
            visual.tread_frame,
        )
        if visual.hit_flash > 0:
            add_glow(surface, cx, cy, 34, (255, 255, 255), visual.hit_flash / 10)

    def draw_health_bar(self, surface) -> None:
        ratio = self.health / max(1, self.get_max_health())
        color = (255, 90, 70) if ratio > 0.34 else (255, 60, 150)
        draw_status_bar(
            surface,
            self.rect.centerx,
            self.rect.top - 13,
            ratio,
            color,
            segments=self.get_max_health(),
        )


# ============================================================================
# WAVE MANAGER (Horde Modus)
# ============================================================================
class WaveManager:
    # Vorwarnzeit (in Frames) bevor ein Gegner wirklich erscheint (~0,6 s).
    TELEGRAPH_FRAMES = 36

    def __init__(self) -> None:
        self.current_wave = 0
        self.total_waves = Config.TOTAL_WAVES
        self.spawn_timer = 0
        self.enemies_to_spawn = 0
        self.wave_complete = False
        self.level = 1
        self.is_boss_wave = False
        # Aktive Spawn-Vorwarnungen: {x, y, timer, max_timer, enemy_type, difficulty}
        self.pending_spawns: list[dict] = []

    def _is_spawn_valid(self, x, y, players, enemies, walls, eagle) -> bool:
        """Prüft ob Spawn-Position fair ist"""
        test_rect = pygame.Rect(x, y, Config.GRID_SIZE - 10, Config.GRID_SIZE - 10)
        if any(test_rect.colliderect(wall.rect) for wall in walls):
            return False

        # Mindestens 4 Grid-Zellen Abstand zu Spielern (Mittelpunkt zu Mittelpunkt)
        cx = x + (Config.GRID_SIZE - 10) // 2
        cy = y + (Config.GRID_SIZE - 10) // 2
        for player in players:
            dist = math.hypot(cx - player.rect.centerx, cy - player.rect.centery)
            if dist < Config.GRID_SIZE * 4:
                return False

        # Mindestens 2 Grid-Zellen Abstand zum Eagle
        if eagle:
            dist = math.hypot(x - eagle.rect.centerx, y - eagle.rect.centery)
            if dist < Config.GRID_SIZE * 2:
                return False

        # Mindestens 2 Grid-Zellen Abstand zu anderen Enemy
        for enemy in enemies:
            dist = math.hypot(x - enemy.rect.centerx, y - enemy.rect.centery)
            if dist < Config.GRID_SIZE * 2:
                return False

        return True

    def _select_enemy_type(self) -> str:
        """Wählt Enemy-Typ basierend auf Spawn-Chancen und aktueller Welle"""
        # Skalierung mit Wellennummer: spätere Wellen haben mehr BRUTEs
        wave_bonus = min(self.current_wave * 0.03, 0.3)  # Bis +30% BRUTE-Chance

        brute_chance = min(0.55, Config.BRUTE_SPAWN_CHANCE + wave_bonus)
        scout_chance = max(0.12, Config.SCOUT_SPAWN_CHANCE - wave_bonus * 0.5)
        gunner_chance = max(0.0, 1.0 - scout_chance - brute_chance)

        roll = random.random()
        if roll < scout_chance:
            return EnemyType.SCOUT
        if roll < scout_chance + gunner_chance:
            return EnemyType.GUNNER
        return EnemyType.BRUTE

    def _spawn_interval_frames(self, game):
        """Spawn-Rhythmus pro Schwierigkeit: Easy gibt mehr Atemzug zwischen Gegnern."""
        base = Config.ENEMY_SPAWN_INTERVAL
        diff = getattr(game, "difficulty", None) if game else None
        if diff == Difficulty.EASY:
            return int(base * 1.4)
        if diff == Difficulty.HARD:
            return int(base * 0.75)
        return base

    def _telegraph_frames(self, game):
        """Vorwarnzeit vor dem Erscheinen – Easy gewährt mehr Reaktionszeit."""
        diff = getattr(game, "difficulty", None) if game else None
        if diff == Difficulty.EASY:
            return int(self.TELEGRAPH_FRAMES * 1.4)
        return self.TELEGRAPH_FRAMES

    def _max_concurrent(self, game):
        """Maximal gleich­zeitig lebende + angekündigte Gegner – schützt vor Früh-Wave-Overrun."""
        diff = getattr(game, "difficulty", None) if game else None
        if diff == Difficulty.EASY:
            return 4
        if diff == Difficulty.HARD:
            return 9
        return 6

    def _horde_spawn_candidates(self):
        """Feste Spawn-Säulen oben am Kartenrand (klassische Battle-City-Spawn-Logik)."""
        y = 270
        return [(int(Config.WIDTH * f), y) for f in (0.18, 0.5, 0.82)]

    def _pick_spawn_position(self, players, enemies_list, walls, eagle):
        """Fairer Spawn-Punkt: erst feste Top-Säulen, dann obere Hälfte, dann Grid-Fallback."""
        candidates = self._horde_spawn_candidates()
        random.shuffle(candidates)
        for x, y in candidates:
            if self._is_spawn_valid(x, y, players, enemies_list, walls, eagle):
                return (x, y)
        for _ in range(50):
            x = random.randint(Config.GRID_SIZE, Config.WIDTH - Config.GRID_SIZE)
            y = random.randint(260, Config.HEIGHT // 2)
            if self._is_spawn_valid(x, y, players, enemies_list, walls, eagle):
                return (x, y)
        for y in range(
            260,
            Config.HEIGHT - Config.GRID_SIZE,
            Config.GRID_SIZE,
        ):
            for x in range(
                Config.GRID_SIZE, Config.WIDTH - Config.GRID_SIZE, Config.GRID_SIZE
            ):
                if self._is_spawn_valid(x, y, players, enemies_list, walls, eagle):
                    return (x, y)
        return None

    def spawn_enemy(self, enemies_list, players, walls, eagle, game=None) -> None:
        """Stellt einen Gegner-Spawn in die Warteschlange: erst Vorwarnung, dann das Erscheinen."""
        if self.enemies_to_spawn <= 0:
            return
        pos = self._pick_spawn_position(players, enemies_list, walls, eagle)
        if pos is None:
            return
        x, y = pos
        enemy_type = self._select_enemy_type()
        difficulty = game._resolve_enemy_difficulty() if game else Difficulty.MEDIUM
        telegraph = self._telegraph_frames(game)
        self.pending_spawns.append(
            {
                "x": x,
                "y": y,
                "timer": telegraph,
                "max_timer": telegraph,
                "enemy_type": enemy_type,
                "difficulty": difficulty,
            }
        )

    def update(self, enemies_list, players, walls, eagle, game=None) -> None:
        """Update Wave Manager: Vorwarnungen ablaufen lassen und neue Spawns timen."""
        if self.wave_complete:
            return

        # Laufende Vorwarnungen in echte Gegner umwandeln. Hat sich jemand
        # inzwischen auf den Marker gestellt, wird ein neuer fairer Punkt gesucht.
        remaining_spawns = []
        for pending in self.pending_spawns:
            pending["timer"] -= 1
            if pending["timer"] > 0:
                remaining_spawns.append(pending)
                continue

            spawn_x, spawn_y = pending["x"], pending["y"]
            if not self._is_spawn_valid(
                spawn_x,
                spawn_y,
                players,
                enemies_list,
                walls,
                eagle,
            ):
                replacement = self._pick_spawn_position(
                    players,
                    enemies_list,
                    walls,
                    eagle,
                )
                if replacement is None:
                    pending["timer"] = 15
                    remaining_spawns.append(pending)
                    continue
                pending["x"], pending["y"] = replacement
                pending["timer"] = 15
                pending["max_timer"] = 15
                remaining_spawns.append(pending)
                continue

            enemy = Enemy(
                spawn_x,
                spawn_y,
                pending["enemy_type"],
                ai_difficulty=pending["difficulty"],
                team_id="rust",
            )
            if game:
                enemy.game = game
                game.sound_manager.play_enemy_spawn()
            enemies_list.append(enemy)
            self.enemies_to_spawn = max(0, self.enemies_to_spawn - 1)
        self.pending_spawns = remaining_spawns

        # Neuen Spawn andecken, wenn Timing und Concurrent-Cap es zulassen.
        self.spawn_timer += 1
        if self.spawn_timer >= self._spawn_interval_frames(game):
            self.spawn_timer = 0
            live = len(enemies_list) + len(self.pending_spawns)
            if self.enemies_to_spawn > 0 and live < self._max_concurrent(game):
                self.spawn_enemy(enemies_list, players, walls, eagle, game)

        # Welle fertig, wenn nichts mehr ansteht und niemand mehr lebt.
        if (
            self.enemies_to_spawn == 0
            and not self.pending_spawns
            and len(enemies_list) == 0
        ):
            self.wave_complete = True

    def next_wave(self) -> None:
        """Startet nächste Welle"""
        self.current_wave += 1
        self.wave_complete = False
        self.spawn_timer = 0
        self.pending_spawns = []

        # Boss-Welle am Ende
        if self.current_wave == Config.BOSS_WAVE:
            self.is_boss_wave = True
            self.enemies_to_spawn = 15  # Viele Gegner für Boss-Welle
        else:
            self.is_boss_wave = False
            # Erhöhte Schwierigkeit pro Welle
            base_enemies = 3 + self.current_wave
            self.enemies_to_spawn = base_enemies

        # Level Up nach 10 Wellen
        if self.current_wave % 10 == 0:
            self.level += 1


# ============================================================================
# MAP GENERATOR - Professionelle Labyrinth-Algorithmen
# ============================================================================
class MapTheme:
    """Farbthema für Karten"""

    def __init__(
        self, name, background, ground_color, wall_colors, accent_color
    ) -> None:
        self.name = name
        self.background = background
        self.ground_color = ground_color
        self.wall_colors = wall_colors
        self.accent_color = accent_color


class MapGenerator:
    """Professioneller Karten-Generator mit mehreren Algorithmen

    Unterstützt:
    - Recursive Backtracking (Labyrinth)
    - Cellular Automata (Höhlen)
    - Drunkard's Walk (Organisch)
    - Symmetrische Maps (Klassisch)
    """

    # Vordefinierte Themes
    THEMES = {
        "classic": MapTheme(
            "Classic",
            (25, 25, 35),
            (45, 40, 55),
            [(139, 69, 19), (160, 100, 60), (169, 169, 169)],
            (255, 215, 0),
        ),
        "industrial": MapTheme(
            "Industrial",
            (20, 25, 30),
            (35, 40, 45),
            [(80, 85, 90), (100, 105, 110), (120, 125, 130)],
            (0, 200, 255),
        ),
        "desert": MapTheme(
            "Desert",
            (45, 38, 25),
            (70, 60, 40),
            [(180, 150, 80), (160, 130, 70), (200, 180, 120)],
            (255, 200, 100),
        ),
        "arena": MapTheme(
            "Arena",
            (15, 20, 35),
            (30, 35, 50),
            [(100, 70, 120), (130, 90, 150), (80, 60, 100)],
            (200, 150, 255),
        ),
        "crossfire": MapTheme(
            "Crossfire",
            (30, 17, 24),
            (45, 27, 36),
            [(120, 60, 66), (150, 76, 80), (95, 54, 62)],
            (255, 95, 95),
        ),
        "islands": MapTheme(
            "Islands",
            (12, 33, 30),
            (22, 48, 42),
            [(62, 115, 84), (90, 145, 96), (48, 96, 76)],
            (90, 255, 170),
        ),
        "depot": MapTheme(
            "Neon Depot",
            (10, 19, 28),
            (20, 37, 48),
            [(65, 82, 95), (86, 105, 122), (52, 68, 82)],
            (70, 240, 255),
        ),
        "citadel": MapTheme(
            "Citadel",
            (35, 25, 28),
            (54, 42, 46),
            [(116, 74, 70), (142, 90, 80), (90, 62, 66)],
            (255, 130, 110),
        ),
    }

    def __init__(self, map_type="classic", seed=None) -> None:
        self.map_type = map_type
        self.seed = seed
        # Vorschauen duerfen den globalen Gameplay-Zufall niemals neu seeden.
        self._rng = random.Random(seed) if seed is not None else random
        self.theme = self.THEMES.get(map_type, self.THEMES["classic"])
        self.map_config = Config.MAPS.get(map_type, Config.MAPS["classic"])

    def generate(self):
        """Generiert eine Karte basierend auf Map-Typ."""
        if self.map_type == "classic":
            return self._generate_classic_city()
        if self.map_type == "industrial":
            return self._generate_industrial_factory()
        if self.map_type == "desert":
            return self._generate_desert_ruins()
        if self.map_type == "arena":
            return self._generate_open_arena()
        if self.map_type == "crossfire":
            return self._generate_crossfire()
        if self.map_type == "islands":
            return self._generate_islands()
        if self.map_type == "depot":
            return self._generate_neon_depot()
        if self.map_type == "citadel":
            return self._generate_citadel()
        if self.map_type.startswith("mission_"):
            return self._generate_mission_map()
        return self._generate_classic_city()

    def _clear_rect(self, grid, cx, cy, radius=2) -> None:
        """Räumt einen kleinen Bereich im Grid frei."""
        grid_h = len(grid)
        grid_w = len(grid[0])
        for y in range(max(1, cy - radius), min(grid_h - 1, cy + radius + 1)):
            for x in range(max(1, cx - radius), min(grid_w - 1, cx + radius + 1)):
                grid[y][x] = 0

    def _carve_line(self, grid, start, end, width=1) -> None:
        """Räumt eine horizontale/vertikale Verbindung frei."""
        sx, sy = start
        ex, ey = end
        steps = max(abs(ex - sx), abs(ey - sy), 1)
        for i in range(steps + 1):
            t = i / steps
            x = round(sx + (ex - sx) * t)
            y = round(sy + (ey - sy) * t)
            self._clear_rect(grid, x, y, width)

    def _apply_gameplay_safety(self, grid) -> None:
        """Macht Generator-Maps spielbar: freie Spawns, Eagle-Zone und Hauptwege."""
        grid_h = len(grid)
        grid_w = len(grid[0])
        spawn_points = [
            (2, 2),
            (grid_w - 3, 2),
            (2, grid_h - 3),
            (grid_w - 3, grid_h - 3),
        ]
        eagle = (grid_w // 2, grid_h - 2)
        center = (grid_w // 2, grid_h // 2)

        for point in spawn_points:
            self._clear_rect(grid, point[0], point[1], 2)
            self._carve_line(grid, point, center, width=1)
        self._clear_rect(grid, eagle[0], eagle[1], 3)
        self._carve_line(grid, eagle, center, width=1)

        # Außenrahmen bleibt stabil aus Stahlwänden.
        for x in range(grid_w):
            grid[0][x] = 1
            grid[grid_h - 1][x] = 1
        for y in range(grid_h):
            grid[y][0] = 1
            grid[y][grid_w - 1] = 1

    def _grid_to_walls(self, grid, brick_heavy=False, steel_heavy=False):
        """Konvertiert ein 0/1-Grid in Wall-Objekte."""
        walls = []
        grid_h = len(grid)
        grid_w = len(grid[0])
        for y in range(grid_h):
            for x in range(grid_w):
                if grid[y][x] == 1:
                    wall_type = self._determine_wall_type(
                        x, y, grid_w, grid_h, brick_heavy, steel_heavy
                    )
                    walls.append(
                        Wall(
                            x * Config.GRID_SIZE,
                            y * Config.GRID_SIZE,
                            Config.GRID_SIZE,
                            Config.GRID_SIZE,
                            wall_type,
                        )
                    )
        return walls

    def _tag_grid_to_walls(self, grid, steel_tags=None, brick_tags=None):
        """Konvertiert kuratierte Tag-Grids zu Wänden mit lesbarer Materialverteilung."""
        steel_tags = steel_tags or {
            "steel",
            "border",
            "reactor",
            "machine",
            "gate",
            "tower",
            "container",
        }
        brick_tags = brick_tags or {
            "brick",
            "crate",
            "ruin",
            "sandbag",
            "rock",
            "pillar",
            "barricade",
        }
        walls = []
        grid_h = len(grid)
        grid_w = len(grid[0])
        for y in range(grid_h):
            for x in range(grid_w):
                tag = grid[y][x]
                if not tag:
                    continue
                if tag in steel_tags:
                    wall_type = WallType.STEEL
                elif tag in brick_tags:
                    wall_type = WallType.BRICK
                else:
                    pattern = (x * 19 + y * 23 + len(str(tag)) * 11) % 100
                    wall_type = WallType.STEEL if pattern < 45 else WallType.BRICK
                walls.append(
                    Wall(
                        x * Config.GRID_SIZE,
                        y * Config.GRID_SIZE,
                        Config.GRID_SIZE,
                        Config.GRID_SIZE,
                        wall_type,
                    )
                )
        return walls

    def _add_border(self, grid, tag="border") -> None:
        grid_h = len(grid)
        grid_w = len(grid[0])
        for x in range(grid_w):
            grid[0][x] = tag
            grid[grid_h - 1][x] = tag
        for y in range(grid_h):
            grid[y][0] = tag
            grid[y][grid_w - 1] = tag

    def _add_block(self, grid, sx, sy, w, h, tag) -> None:
        grid_h = len(grid)
        grid_w = len(grid[0])
        for yy in range(sy, sy + h):
            for xx in range(sx, sx + w):
                if 0 < xx < grid_w - 1 and 0 < yy < grid_h - 1:
                    grid[yy][xx] = tag

    def _mirror_points(self, grid, points, tag, mirror_x=True, mirror_y=False) -> None:
        grid_h = len(grid)
        grid_w = len(grid[0])
        for x, y in points:
            candidates = {(x, y)}
            if mirror_x:
                candidates.add((grid_w - 1 - x, y))
            if mirror_y:
                candidates.add((x, grid_h - 1 - y))
            if mirror_x and mirror_y:
                candidates.add((grid_w - 1 - x, grid_h - 1 - y))
            for px, py in candidates:
                if 0 < px < grid_w - 1 and 0 < py < grid_h - 1:
                    grid[py][px] = tag

    def _finish_curated_grid(self, grid, center_clear=1):
        """Freie Spawns, Eagle-Zone und Hauptwege für alle handgebauten Maps."""
        grid_h = len(grid)
        grid_w = len(grid[0])
        center = (grid_w // 2, grid_h // 2)
        spawns = [(2, 2), (grid_w - 3, 2), (2, grid_h - 3), (grid_w - 3, grid_h - 3)]
        for spawn in spawns:
            self._clear_rect(grid, spawn[0], spawn[1], 2)
            self._carve_line(grid, spawn, center, width=0)
        self._clear_rect(grid, center[0], center[1], center_clear)
        eagle = (grid_w // 2, grid_h - 2)
        self._clear_rect(grid, eagle[0], eagle[1], 3)
        self._carve_line(grid, eagle, center, width=0)
        self._add_border(grid)
        return self._tag_grid_to_walls(grid)

    def _generate_recursive_backtracking(self, brick_heavy=False):
        """Labyrinth-Generator mit Recursive Backtracking

        Erzeugt ein vollständiges Labyrinth mit mehreren Lösungswegen.
        """
        grid_w = Config.WIDTH // Config.GRID_SIZE
        grid_h = Config.HEIGHT // Config.GRID_SIZE

        # Grid initialisieren (1 = Wand, 0 = Weg)
        grid = [[1] * grid_w for _ in range(grid_h)]

        # Mehrere Startpunkte für offenere Maps
        start_positions = [
            (1, 1),
            (grid_w - 2, 1),
            (1, grid_h - 2),
            (grid_w - 2, grid_h - 2),
        ]

        for sx, sy in start_positions:
            if 0 < sx < grid_w - 1 and 0 < sy < grid_h - 1:
                grid[sy][sx] = 0
                self._carve_labyrinth(grid, sx, sy, grid_w, grid_h)

        # Zusätzliche Öffnungen für bessere Spielbarkeit
        self._add_openings(grid, num_openings=int(grid_w * grid_h * 0.02))

        self._apply_gameplay_safety(grid)
        return self._grid_to_walls(grid, brick_heavy=brick_heavy)

    def _carve_labyrinth(self, grid, cx, cy, grid_w, grid_h) -> None:
        """Rekursives Backtracking zum Generieren des Labyrinths"""
        grid[cy][cx] = 0
        stack = [(cx, cy)]

        while stack:
            x, y = stack[-1]
            neighbors = []

            for dx, dy in [(0, -2), (0, 2), (-2, 0), (2, 0)]:
                nx, ny = x + dx, y + dy
                if 0 < nx < grid_w - 1 and 0 < ny < grid_h - 1 and grid[ny][nx] == 1:
                    neighbors.append((nx, ny, x + dx // 2, y + dy // 2))

            if neighbors:
                self._rng.shuffle(neighbors)
                nx, ny, wx, wy = neighbors[0]
                grid[ny][nx] = 0
                grid[wy][wx] = 0
                stack.append((nx, ny))
            else:
                stack.pop()

    def _add_openings(self, grid, num_openings=20) -> None:
        """Fügt zusätzliche Öffnungen hinzu für bessere Spielbarkeit"""
        grid_h = len(grid)
        grid_w = len(grid[0])

        for _ in range(num_openings):
            x = self._rng.randint(1, grid_w - 2)
            y = self._rng.randint(1, grid_h - 2)
            # Zähle benachbarte Wege
            path_neighbors = 0
            for dx, dy in [(0, 1), (0, -1), (1, 0), (-1, 0)]:
                if grid[y + dy][x + dx] == 0:
                    path_neighbors += 1
            if path_neighbors >= 2:
                grid[y][x] = 0

    def _generate_classic_city(self):
        """Handgebaute Battle-City: symmetrisch, lesbar und mit zerstörbarer Deckung."""
        grid_w = Config.WIDTH // Config.GRID_SIZE
        grid_h = Config.HEIGHT // Config.GRID_SIZE
        grid = [[0] * grid_w for _ in range(grid_h)]
        self._add_border(grid)

        def add_mirrored(sx, sy, w, h, tag) -> None:
            positions = {
                (sx, sy),
                (grid_w - sx - w, sy),
                (sx, grid_h - sy - h),
                (grid_w - sx - w, grid_h - sy - h),
            }
            for px, py in positions:
                self._add_block(grid, px, py, w, h, tag)

        # Stadtblöcke mit klaren Straßen: Stahl als Anker, Ziegel als zerstörbare Cover.
        for block in [
            (4, 4, 3, 2, "brick"),
            (9, 4, 2, 4, "steel"),
            (14, 3, 1, 4, "brick"),
            (5, 9, 4, 1, "brick"),
            (12, 9, 2, 2, "steel"),
            (18, 8, 3, 1, "brick"),
            (7, 14, 2, 3, "brick"),
            (13, 15, 3, 1, "steel"),
        ]:
            add_mirrored(*block)

        # Markante Mitte: kleine, offene Kreuzung statt Labyrinth.
        cx, cy = grid_w // 2, grid_h // 2
        for x in range(cx - 4, cx + 5):
            if x not in (cx - 1, cx, cx + 1):
                grid[cy - 2][x] = "brick"
                grid[cy + 2][x] = "brick"
        for y in range(cy - 3, cy + 4):
            if y not in (cy - 1, cy, cy + 1):
                grid[y][cx - 4] = "steel"
                grid[y][cx + 4] = "steel"

        # Hauptstraßen und diagonale Spawn-Routen freihalten.
        for lane_y in (3, cy, grid_h - 4):
            self._carve_line(grid, (1, lane_y), (grid_w - 2, lane_y), width=1)
        for lane_x in (3, cx, grid_w - 4):
            self._carve_line(grid, (lane_x, 1), (lane_x, grid_h - 2), width=1)

        return self._finish_curated_grid(grid, center_clear=2)

    def _generate_desert_ruins(self):
        """Sandruinen mit langen Sichtlinien, flankierenden Wegen und viel zerstörbarer Deckung."""
        grid_w = Config.WIDTH // Config.GRID_SIZE
        grid_h = Config.HEIGHT // Config.GRID_SIZE
        grid = [[0] * grid_w for _ in range(grid_h)]
        self._add_border(grid)
        cx, cy = grid_w // 2, grid_h // 2

        def ruin_line(points, tag="ruin") -> None:
            for x, y in points:
                if 0 < x < grid_w - 1 and 0 < y < grid_h - 1:
                    grid[y][x] = tag

        # Zerfallene Mauern statt Zufalls-Labyrinth: erkennbar und taktisch.
        for y in (5, 9, 15, 19):
            ruin_line([(x, y) for x in range(4, 13) if x not in (7, 11)], "ruin")
            ruin_line(
                [(grid_w - 1 - x, y) for x in range(4, 13) if x not in (7, 11)], "ruin"
            )
        for x in (6, 11, grid_w - 7, grid_w - 12):
            ruin_line([(x, y) for y in range(6, 18) if y not in (10, 13)], "ruin")

        # Solide Obelisken als Fixpunkte; Sandbags sind zerstörbar.
        for px, py in [
            (cx - 5, cy - 4),
            (cx + 5, cy - 4),
            (cx - 5, cy + 4),
            (cx + 5, cy + 4),
        ]:
            self._add_block(grid, px, py, 1, 2, "tower")
        for px, py in [(cx - 2, cy - 6), (cx + 1, cy + 5), (5, cy), (grid_w - 8, cy)]:
            self._add_block(grid, px, py, 3, 1, "sandbag")

        # Oasen-/Wadi-Lanes bewusst offen halten.
        for lane_y in (4, cy, grid_h - 5):
            self._carve_line(grid, (1, lane_y), (grid_w - 2, lane_y), width=1)
        for lane_x in (cx - 6, cx, cx + 6):
            self._carve_line(grid, (lane_x, 1), (lane_x, grid_h - 2), width=1)

        return self._finish_curated_grid(grid, center_clear=2)

    def _generate_symmetric(self):
        """Symmetrische Karte für fairen Mehrspieler-Spaß

        Erzeugt eine horizontal symmetrische Karte mit klassischen Elementen.
        """
        grid_w = Config.WIDTH // Config.GRID_SIZE
        grid_h = Config.HEIGHT // Config.GRID_SIZE
        half_w = grid_w // 2

        # Linke Hälfte generieren
        left_grid = [[1] * half_w for _ in range(grid_h)]
        left_grid[1][1] = 0
        self._carve_labyrinth(left_grid, 1, 1, half_w, grid_h)

        # Rechte Hälfte spiegeln
        full_grid = [[0] * grid_w for _ in range(grid_h)]
        for y in range(grid_h):
            for x in range(half_w):
                mirror_x = grid_w - 1 - x
                full_grid[y][x] = left_grid[y][x]
                full_grid[y][mirror_x] = left_grid[y][x]

        # Mitte etwas öffnen
        for y in range(grid_h // 3, 2 * grid_h // 3):
            for x in range(half_w - 2, half_w + 2):
                if 0 <= x < grid_w:
                    full_grid[y][x] = 0

        self._apply_gameplay_safety(full_grid)
        return self._grid_to_walls(full_grid)

    def _generate_industrial_factory(self):
        """Handkuratierte Industrial-Map (Map 2): offen, symmetrisch und taktisch lesbar.

        Die Karte vermeidet zufällige Blockade-Labyrinthe: breite Hauptwege,
        klare Flanken, ein zentraler Reaktorbereich und genug zerstörbare Cover-Crates.
        """
        grid_w = Config.WIDTH // Config.GRID_SIZE
        grid_h = Config.HEIGHT // Config.GRID_SIZE
        grid = [[0] * grid_w for _ in range(grid_h)]

        def set_wall(x, y, tag="machine") -> None:
            if 0 <= x < grid_w and 0 <= y < grid_h:
                grid[y][x] = tag

        def add_block(sx, sy, w, h, tag="machine") -> None:
            for yy in range(sy, sy + h):
                for xx in range(sx, sx + w):
                    if 0 < xx < grid_w - 1 and 0 < yy < grid_h - 1:
                        set_wall(xx, yy, tag)

        def clear_block(cx, cy, radius=2) -> None:
            for yy in range(max(1, cy - radius), min(grid_h - 1, cy + radius + 1)):
                for xx in range(max(1, cx - radius), min(grid_w - 1, cx + radius + 1)):
                    grid[yy][xx] = 0

        # Stabiler Stahlrahmen.
        for x in range(grid_w):
            set_wall(x, 0, "border")
            set_wall(x, grid_h - 1, "border")
        for y in range(grid_h):
            set_wall(0, y, "border")
            set_wall(grid_w - 1, y, "border")

        cx, cy = grid_w // 2, grid_h // 2

        # Symmetrische Maschinenhallen: genug Deckung, aber keine Sackgassen.
        machine_blocks = [
            (4, 4, 4, 2),
            (grid_w - 8, 4, 4, 2),
            (4, 8, 3, 3),
            (grid_w - 7, 8, 3, 3),
            (4, 16, 4, 2),
            (grid_w - 8, 16, 4, 2),
            (9, 6, 2, 4),
            (grid_w - 11, 6, 2, 4),
            (9, 14, 2, 4),
            (grid_w - 11, 14, 2, 4),
        ]
        for block in machine_blocks:
            add_block(*block, tag="machine")

        # Zentraler Reaktor: markante Arena mit vier Ein-/Ausgängen.
        for y in range(cy - 3, cy + 4):
            for x in range(cx - 4, cx + 5):
                edge = abs(x - cx) in (3, 4) or abs(y - cy) == 3
                gate = (x == cx) or (y == cy)
                if edge and not gate:
                    set_wall(x, y, "reactor")

        # Kurze Cover-Pods für Feuerpausen und Flankenwinkel.
        cover_pods = [
            (cx - 8, cy - 5),
            (cx + 7, cy - 5),
            (cx - 8, cy + 4),
            (cx + 7, cy + 4),
            (cx - 3, cy - 6),
            (cx + 3, cy + 5),
        ]
        for px, py in cover_pods:
            add_block(px, py, 2, 1, tag="crate")

        # Hauptwege bewusst breit freihalten: links/rechts, Mitte, obere/untere Traverse.
        for lane_x in (3, cx, grid_w - 4):
            self._carve_line(grid, (lane_x, 1), (lane_x, grid_h - 2), width=1)
        for lane_y in (3, cy, grid_h - 4):
            self._carve_line(grid, (1, lane_y), (grid_w - 2, lane_y), width=1)

        # Spawn-, Eagle- und Center-Sicherheit ohne die komplette Factory wegzuräumen.
        for sx, sy in (
            (2, 2),
            (grid_w - 3, 2),
            (2, grid_h - 3),
            (grid_w - 3, grid_h - 3),
        ):
            clear_block(sx, sy, radius=2)
            self._carve_line(grid, (sx, sy), (cx, cy), width=1)
        clear_block(cx, grid_h - 2, radius=3)
        clear_block(cx, cy, radius=1)
        self._carve_line(grid, (cx, grid_h - 2), (cx, cy), width=1)

        # Außenrahmen nach dem Carving wiederherstellen.
        for x in range(grid_w):
            set_wall(x, 0, "border")
            set_wall(x, grid_h - 1, "border")
        for y in range(grid_h):
            set_wall(0, y, "border")
            set_wall(grid_w - 1, y, "border")

        walls = []
        for y in range(grid_h):
            for x in range(grid_w):
                tag = grid[y][x]
                if not tag:
                    continue
                if tag in ("border", "reactor"):
                    wall_type = WallType.STEEL
                elif tag == "crate":
                    wall_type = WallType.BRICK
                else:
                    # Mehr zerstörbare Elemente als vorher, damit Map 2 nicht zu starr wirkt.
                    pattern = (x * 11 + y * 17) % 100
                    wall_type = WallType.STEEL if pattern < 48 else WallType.BRICK
                walls.append(
                    Wall(
                        x * Config.GRID_SIZE,
                        y * Config.GRID_SIZE,
                        Config.GRID_SIZE,
                        Config.GRID_SIZE,
                        wall_type,
                    )
                )
        return walls

    def _generate_cellular_automata(self, steel_heavy=False):
        """Höhlen-Generator mit Cellular Automata + garantierte Wege

        Erzeugt organische Höhlen mit durchgängigen Korridoren und klaren Spawn-Bereichen.
        """
        grid_w = Config.WIDTH // Config.GRID_SIZE
        grid_h = Config.HEIGHT // Config.GRID_SIZE

        # Initial zufälliges Grid – mehr offene Flächen
        grid = [[1] * grid_w for _ in range(grid_h)]
        for y in range(grid_h):
            for x in range(grid_w):
                grid[y][x] = 0 if self._rng.random() < 0.50 else 1

        # Cellular Automata – nur 3 Iterationen, mildere thresholds
        for _ in range(3):
            new_grid = [row[:] for row in grid]
            for y in range(1, grid_h - 1):
                for x in range(1, grid_w - 1):
                    wall_count = 0
                    for dy in range(-1, 2):
                        for dx in range(-1, 2):
                            if grid[y + dy][x + dx] == 1:
                                wall_count += 1
                    if wall_count >= 5:
                        new_grid[y][x] = 1
                    elif wall_count <= 3:
                        new_grid[y][x] = 0
            grid = new_grid

        # Außenwände sicherstellen
        for x in range(grid_w):
            grid[0][x] = 1
            grid[grid_h - 1][x] = 1
        for y in range(grid_h):
            grid[y][0] = 1
            grid[y][grid_w - 1] = 1

        # Horizontale Hauptkorridore ziehen (garantierte Wege)
        corridor_rows = [grid_h // 4, grid_h // 2, 3 * grid_h // 4]
        for cr in corridor_rows:
            for x in range(1, grid_w - 1):
                grid[cr][x] = 0
            # Vertikale Ausläufer an Korridoren
            for y in range(max(1, cr - 2), min(grid_h - 1, cr + 3)):
                for offset in [0, grid_w // 4, grid_w // 2, 3 * grid_w // 4]:
                    if 0 < offset < grid_w - 1:
                        grid[y][offset] = 0

        # Vertikale Hauptkorridore
        corridor_cols = [grid_w // 4, grid_w // 2, 3 * grid_w // 4]
        for cc in corridor_cols:
            for y in range(1, grid_h - 1):
                grid[y][cc] = 0
            # Horizontale Ausläufer
            for x in range(max(1, cc - 2), min(grid_w - 1, cc + 3)):
                for y_offset in [grid_h // 4, grid_h // 2, 3 * grid_h // 4]:
                    if 0 < y_offset < grid_h - 1:
                        grid[y_offset][x] = 0

        # Spawn-Bereiche komplett freiräumen (oben links, oben rechts, unten links, unten rechts)
        # Plus direkte Verbindungen zu den nächsten Korridoren (keine Gefängnisse!)
        spawn_connections = [
            # (start_x, start_y, end_x, end_y) – gerade Linien
            # Oben links → vertikaler Korridor bei grid_w // 4
            [(1, 1, 1, grid_h // 4), (1, grid_h // 4, grid_w // 4, grid_h // 4)],
            # Oben rechts → vertikaler Korridor bei grid_w // 4 oder 3*grid_w // 4
            [
                (grid_w - 2, 1, grid_w - 2, grid_h // 4),
                (grid_w - 2, grid_h // 4, 3 * grid_w // 4, grid_h // 4),
            ],
            # Unten links → vertikaler Korridor bei grid_w // 4
            [
                (1, grid_h - 2, 1, 3 * grid_h // 4),
                (1, 3 * grid_h // 4, grid_w // 4, 3 * grid_h // 4),
            ],
            # Unten rechts → vertikaler Korridor bei 3*grid_w // 4
            [
                (grid_w - 2, grid_h - 2, grid_w - 2, 3 * grid_h // 4),
                (grid_w - 2, 3 * grid_h // 4, 3 * grid_w // 4, 3 * grid_h // 4),
            ],
        ]
        for connection in spawn_connections:
            for sx2, sy2, ex2, ey2 in connection:
                dx = 1 if ex2 >= sx2 else -1
                dy = 1 if ey2 >= sy2 else -1
                cx, cy = sx2, sy2
                while cx != ex2 + dx or cy != ey2 + dy:
                    if 0 < cx < grid_w - 1 and 0 < cy < grid_h - 1:
                        grid[cy][cx] = 0
                    cx += dx
                    cy += dy

        # Eagle-Bereich freiräumen (unten mitte)
        eagle_x = grid_w // 2
        for y in range(grid_h - 5, grid_h - 1):
            for x in range(eagle_x - 2, eagle_x + 3):
                if 0 <= x < grid_w:
                    grid[y][x] = 0

        self._apply_gameplay_safety(grid)
        return self._grid_to_walls(grid, steel_heavy=steel_heavy)

    def _remove_large_areas(self, grid, max_area=100) -> None:
        """Entfernt Wände um große offene Bereiche zu verkleinern"""
        grid_h = len(grid)
        grid_w = len(grid[0])
        visited = [[False] * grid_w for _ in range(grid_h)]

        for y in range(1, grid_h - 1):
            for x in range(1, grid_w - 1):
                if grid[y][x] == 0 and not visited[y][x]:
                    area = self._flood_fill(grid, visited, x, y, set())
                    if len(area) > max_area:
                        # Wände in der Mitte des Bereichs hinzufügen
                        cx = sum(p[0] for p in area) // len(area)
                        cy = sum(p[1] for p in area) // len(area)
                        grid[cy][cx] = 1

    def _flood_fill(self, grid, visited, x, y, visited_set):
        """Flood Fill um offene Bereiche zu zählen"""
        grid_h = len(grid)
        grid_w = len(grid[0])
        stack = [(x, y)]
        area = set()

        while stack:
            cx, cy = stack.pop()
            if (cx, cy) in visited_set or not (0 <= cx < grid_w and 0 <= cy < grid_h):
                continue
            if grid[cy][cx] == 1:
                continue

            visited_set.add((cx, cy))
            area.add((cx, cy))

            for dx, dy in [(0, 1), (0, -1), (1, 0), (-1, 0)]:
                stack.append((cx + dx, cy + dy))

        return area

    def _generate_open_arena(self):
        """Neon-Arena: sehr offen, aber mit bewusst platzierten Cover-Pods."""
        grid_w = Config.WIDTH // Config.GRID_SIZE
        grid_h = Config.HEIGHT // Config.GRID_SIZE
        grid = [[0] * grid_w for _ in range(grid_h)]
        self._add_border(grid)
        cx, cy = grid_w // 2, grid_h // 2

        # Kleine, robuste Fixpunkte statt zufälliger Blockklumpen.
        for px, py in [
            (cx - 6, cy - 1),
            (cx + 5, cy - 1),
            (cx - 1, cy - 5),
            (cx - 1, cy + 4),
        ]:
            self._add_block(grid, px, py, 2, 2, "steel")
        for px, py in [
            (6, 6),
            (grid_w - 9, 6),
            (6, grid_h - 8),
            (grid_w - 9, grid_h - 8),
        ]:
            self._add_block(grid, px, py, 3, 1, "crate")
            self._add_block(grid, px + 1, py + 2, 1, 2, "crate")

        # Offene Schussachsen: nur die Ränder und Cover-Pods bremsen das Tempo.
        for lane_y in (cy - 4, cy, cy + 4):
            self._carve_line(grid, (1, lane_y), (grid_w - 2, lane_y), width=1)
        for lane_x in (cx - 6, cx, cx + 6):
            self._carve_line(grid, (lane_x, 1), (lane_x, grid_h - 2), width=1)

        return self._finish_curated_grid(grid, center_clear=2)

    def _generate_crossfire(self):
        """Vier Basen, zentrale Hotzone und klare Crossfire-Lanes."""
        grid_w = Config.WIDTH // Config.GRID_SIZE
        grid_h = Config.HEIGHT // Config.GRID_SIZE
        grid = [[0] * grid_w for _ in range(grid_h)]
        self._add_border(grid)
        cx, cy = grid_w // 2, grid_h // 2

        # Vier kleine Basen mit zerstörbaren Fronten und Stahl-Ecken.
        for sx, sy, mx, my in [
            (4, 4, 1, 1),
            (grid_w - 8, 4, -1, 1),
            (4, grid_h - 7, 1, -1),
            (grid_w - 8, grid_h - 7, -1, -1),
        ]:
            self._add_block(grid, sx, sy, 4, 1, "brick")
            self._add_block(grid, sx, sy + 2, 4, 1, "brick")
            self._add_block(grid, sx, sy, 1, 3, "steel")
            self._add_block(grid, sx + 3, sy, 1, 3, "steel")
            self._add_block(grid, sx + 2 * mx, sy + my, 1, 1, "crate")

        # Zentrales Oktagon mit vier Toren.
        for x in range(cx - 5, cx + 6):
            if x not in (cx - 1, cx, cx + 1):
                grid[cy - 3][x] = "steel"
                grid[cy + 3][x] = "steel"
        for y in range(cy - 3, cy + 4):
            if y not in (cy - 1, cy, cy + 1):
                grid[y][cx - 5] = "steel"
                grid[y][cx + 5] = "steel"
        for px, py in [
            (cx - 8, cy - 5),
            (cx + 7, cy - 5),
            (cx - 8, cy + 5),
            (cx + 7, cy + 5),
        ]:
            self._add_block(grid, px, py, 2, 1, "crate")

        # Crossfire-Routen bleiben breit und vorhersehbar.
        for lane_y in (4, cy, grid_h - 5):
            self._carve_line(grid, (1, lane_y), (grid_w - 2, lane_y), width=1)
        for lane_x in (4, cx, grid_w - 5):
            self._carve_line(grid, (lane_x, 1), (lane_x, grid_h - 2), width=1)

        return self._finish_curated_grid(grid, center_clear=2)

    def _generate_islands(self):
        """Deterministische Insel-Map mit Wandinseln und breiten Brückenlinien."""
        grid_w = Config.WIDTH // Config.GRID_SIZE
        grid_h = Config.HEIGHT // Config.GRID_SIZE
        grid = [[0] * grid_w for _ in range(grid_h)]
        self._add_border(grid)

        island_specs = [
            (7, 5, 4, 3, "ruin"),
            (14, 4, 4, 2, "steel"),
            (22, 5, 4, 3, "ruin"),
            (6, 11, 5, 3, "ruin"),
            (21, 11, 5, 3, "ruin"),
            (7, 17, 4, 3, "ruin"),
            (14, 18, 4, 2, "steel"),
            (22, 17, 4, 3, "ruin"),
        ]
        for spec in island_specs:
            self._add_block(grid, *spec)

        # Inseln bekommen klare Öffnungen/Brücken statt random Löchern.
        for y in (grid_h // 4, grid_h // 2, 3 * grid_h // 4):
            self._carve_line(grid, (1, y), (grid_w - 2, y), width=1)
        for x in (grid_w // 4, grid_w // 2, 3 * grid_w // 4):
            self._carve_line(grid, (x, 1), (x, grid_h - 2), width=1)
        for px, py in [
            (10, 8),
            (grid_w - 11, 8),
            (10, grid_h - 9),
            (grid_w - 11, grid_h - 9),
            (5, 9),
            (grid_w - 8, 9),
            (5, grid_h - 10),
            (grid_w - 8, grid_h - 10),
        ]:
            self._add_block(grid, px, py, 2, 1, "crate")

        return self._finish_curated_grid(grid, center_clear=2)

    def _generate_neon_depot(self):
        """Neue Map: Container-Depot mit Gassen, Abkürzungen und zerstörbaren Kisten."""
        grid_w = Config.WIDTH // Config.GRID_SIZE
        grid_h = Config.HEIGHT // Config.GRID_SIZE
        grid = [[0] * grid_w for _ in range(grid_h)]
        self._add_border(grid)
        cx, cy = grid_w // 2, grid_h // 2

        container_rows = [4, 8, 15, 19]
        for y in container_rows:
            for sx in (4, 10, 19, 25):
                self._add_block(grid, sx, y, 4, 1, "container")
                if y in (8, 15):
                    self._add_block(grid, sx + 1, y + 1, 2, 1, "crate")

        # Zentraler Umschlagplatz mit vier offenen Zufahrten.
        for x in range(cx - 4, cx + 5):
            if x not in (cx - 1, cx, cx + 1):
                grid[cy - 3][x] = "container"
                grid[cy + 3][x] = "container"
        for y in range(cy - 3, cy + 4):
            if y not in (cy - 1, cy, cy + 1):
                grid[y][cx - 4] = "crate"
                grid[y][cx + 4] = "crate"

        # Gassen bewusst breit schneiden.
        for lane_y in (3, cy, grid_h - 4):
            self._carve_line(grid, (1, lane_y), (grid_w - 2, lane_y), width=1)
        for lane_x in (6, cx, grid_w - 7):
            self._carve_line(grid, (lane_x, 1), (lane_x, grid_h - 2), width=1)
        self._carve_line(grid, (cx - 5, cy - 3), (cx - 4, cy - 3), width=0)
        self._carve_line(grid, (cx + 4, cy - 3), (cx + 5, cy - 3), width=0)

        return self._finish_curated_grid(grid, center_clear=2)

    def _generate_citadel(self):
        """Neue Map: Festung mit vier Toren, Außenbastionen und zerstörbaren Barrikaden."""
        grid_w = Config.WIDTH // Config.GRID_SIZE
        grid_h = Config.HEIGHT // Config.GRID_SIZE
        grid = [[0] * grid_w for _ in range(grid_h)]
        self._add_border(grid)
        cx, cy = grid_w // 2, grid_h // 2

        # Große Festung, aber alle vier Seiten haben breite Tore.
        for x in range(cx - 8, cx + 9):
            if x not in (cx - 1, cx, cx + 1):
                grid[cy - 5][x] = "steel"
                grid[cy + 5][x] = "steel"
        for y in range(cy - 5, cy + 6):
            if y not in (cy - 1, cy, cy + 1):
                grid[y][cx - 8] = "steel"
                grid[y][cx + 8] = "steel"

        # Innenhof-Deckung und Außenbastionen.
        for px, py in [
            (cx - 3, cy - 2),
            (cx + 2, cy - 2),
            (cx - 3, cy + 2),
            (cx + 2, cy + 2),
        ]:
            self._add_block(grid, px, py, 2, 1, "barricade")
        for px, py in [
            (5, 5),
            (grid_w - 8, 5),
            (5, grid_h - 8),
            (grid_w - 8, grid_h - 8),
        ]:
            self._add_block(grid, px, py, 3, 3, "tower")
            self._clear_rect(grid, px + 1, py + 1, 0)
        for px, py in [
            (8, cy - 1),
            (grid_w - 11, cy - 1),
            (cx - 1, 7),
            (cx - 1, grid_h - 9),
        ]:
            self._add_block(grid, px, py, 3, 1, "brick")

        for lane_y in (4, cy, grid_h - 5):
            self._carve_line(grid, (1, lane_y), (grid_w - 2, lane_y), width=1)
        for lane_x in (4, cx, grid_w - 5):
            self._carve_line(grid, (lane_x, 1), (lane_x, grid_h - 2), width=1)
        for px, py in [
            (9, 6),
            (grid_w - 11, 6),
            (9, grid_h - 7),
            (grid_w - 11, grid_h - 7),
            (6, 9),
            (grid_w - 8, 9),
            (6, grid_h - 10),
            (grid_w - 8, grid_h - 10),
        ]:
            self._add_block(grid, px, py, 2, 1, "brick")

        return self._finish_curated_grid(grid, center_clear=2)

    def _generate_mission_map(self):
        """Handgebaute Tutorial-/Quest-Maps für die drei Missionen."""
        grid_w = Config.WIDTH // Config.GRID_SIZE
        grid_h = Config.HEIGHT // Config.GRID_SIZE
        grid = [[0] * grid_w for _ in range(grid_h)]

        def set_wall(x, y, tag="brick") -> None:
            if 0 <= x < grid_w and 0 <= y < grid_h:
                grid[y][x] = tag

        def add_block(sx, sy, w, h, tag="brick") -> None:
            for yy in range(sy, sy + h):
                for xx in range(sx, sx + w):
                    if 0 < xx < grid_w - 1 and 0 < yy < grid_h - 1:
                        set_wall(xx, yy, tag)

        for x in range(grid_w):
            set_wall(x, 0, "steel")
            set_wall(x, grid_h - 1, "steel")
        for y in range(grid_h):
            set_wall(0, y, "steel")
            set_wall(grid_w - 1, y, "steel")

        cx, cy = grid_w // 2, grid_h // 2
        if self.map_type == "mission_1":
            # Sehr offene erste Karte: nur wenige Deckungen und klare Wege.
            add_block(8, 5, 3, 1, "brick")
            add_block(17, 6, 3, 1, "brick")
            add_block(9, 14, 3, 1, "brick")
            add_block(20, 14, 3, 1, "brick")
            self._clear_rect(grid, 2, grid_h - 3, 3)
            self._clear_rect(grid, grid_w - 4, 3, 2)
        elif self.map_type == "mission_2":
            # Rostpass: S-förmige Deckung, aber breite Tutorial-Korridore.
            for x in range(5, grid_w - 5):
                if x not in (8, 15, 23):
                    set_wall(x, 6, "brick")
                if x not in (6, 16, 25):
                    set_wall(x, 15, "brick")
            add_block(6, 9, 3, 2, "steel")
            add_block(grid_w - 10, 11, 3, 2, "steel")
            self._carve_line(grid, (2, grid_h - 3), (cx, cy), width=1)
            self._carve_line(grid, (cx, cy), (grid_w - 4, 3), width=1)
        else:
            # Ferrum-Brücke: mittlere Herausforderung mit zentraler Brücke und Flanken.
            for y in range(3, grid_h - 3):
                if y not in (6, cy, grid_h - 7):
                    set_wall(cx - 4, y, "steel")
                    set_wall(cx + 4, y, "steel")
            for x in range(cx - 4, cx + 5):
                set_wall(x, cy - 2, "brick")
                set_wall(x, cy + 2, "brick")
            self._clear_rect(grid, cx, cy, 2)
            self._carve_line(grid, (2, grid_h - 3), (cx, cy), width=1)
            self._carve_line(grid, (grid_w - 4, 3), (cx, cy), width=1)
            self._carve_line(grid, (grid_w - 4, grid_h - 4), (cx, cy), width=1)

        # Spieler- und Basisbereiche immer frei halten.
        for point in (
            (2, grid_h - 3),
            (3, grid_h - 4),
            (grid_w - 4, 3),
            (grid_w - 4, grid_h - 4),
            (cx, grid_h - 2),
        ):
            self._clear_rect(grid, point[0], point[1], 2)
        self._clear_rect(grid, cx, cy, 1)

        walls = []
        for y in range(grid_h):
            for x in range(grid_w):
                tag = grid[y][x]
                if not tag:
                    continue
                wall_type = WallType.STEEL if tag == "steel" else WallType.BRICK
                walls.append(
                    Wall(
                        x * Config.GRID_SIZE,
                        y * Config.GRID_SIZE,
                        Config.GRID_SIZE,
                        Config.GRID_SIZE,
                        wall_type,
                    )
                )
        return walls

    def _determine_wall_type(
        self, x, y, grid_w, grid_h, brick_heavy=False, steel_heavy=False
    ):
        """Bestimmt den Wand-Typ mit verbessertem Algorithmus"""
        # Außenwände sind immer Stahl
        if x == 0 or x == grid_w - 1 or y == 0 or y == grid_h - 1:
            return WallType.STEEL

        # Steel-Ratio basierend auf Map-Typ
        if steel_heavy:
            steel_ratio = 0.5
        elif brick_heavy:
            steel_ratio = 0.3
        elif self.map_type == "industrial":
            steel_ratio = self.map_config.get("steel_ratio", 0.5)
        elif self.map_type == "desert":
            steel_ratio = 1 - self.map_config.get("brick_ratio", 0.7)
        else:
            steel_ratio = 0.4

        # Deterministisch basierend auf Position und Map-Typ (ohne Python hash-randomization)
        map_seed = sum(ord(ch) for ch in self.map_type)
        seed = (x * 7 + y * 13 + map_seed) % 100
        return WallType.STEEL if seed < steel_ratio * 100 else WallType.BRICK


# ============================================================================
# GAME MANAGER mit verbessertem UI
# ============================================================================
class GameManager:
    def __init__(self) -> None:
        pygame.mixer.pre_init(Config.SOUND_SAMPLE_RATE, -16, 2, 1024)
        pygame.init()
        self.fullscreen = False
        self.screen = self._open_display(False)
        pygame.display.set_caption(f"PyTank - Tank Battle v{VERSION}")
        self._set_icon()
        self.clock = pygame.time.Clock()
        self.running = True
        self.game_state = GameState.MAIN_MENU

        # Fonts und gerenderte Texte werden wiederverwendet. Vorher wurden im
        # Gameplay ueber 1.000 Font-Objekte pro Sekunde erzeugt.
        self._font_cache = {}
        self._text_cache = OrderedDict()
        self._fit_font_cache = OrderedDict()
        self._menu_background_cache = {}
        self._title_cache: dict[tuple[str, int], pygame.Surface] = {}
        self._ellipsis_cache: OrderedDict = OrderedDict()
        self._hud_regions: list[pygame.Rect] | None = None

        self.sound_manager = SoundManager()
        self.background = BackgroundRenderer()
        # Audio und Partikeleffekte dürfen die Gameplay-Zufallsfolge nicht verändern.
        self._visual_rng = random.Random()

        # Zwischenfläche fürs Spielfeld: ermöglicht echten Screen-Shake beim Blitten
        self.world_surface = pygame.Surface((Config.WIDTH, Config.HEIGHT)).convert()
        self._world_base_surface = pygame.Surface(
            (Config.WIDTH, Config.HEIGHT),
        ).convert()
        self._world_base_dirty = True
        self._hud_layer = pygame.Surface((Config.WIDTH, Config.HEIGHT), pygame.SRCALPHA)
        self._floor_surface: pygame.Surface | None = None
        self._floor_map: str | None = None
        self._decals: deque = deque(maxlen=Config.MAX_DECALS)
        self.effects: list[Effect] = []
        self.popups: list[FloatingText] = []
        self._end_screen_ticks = -Config.END_SCREEN_INPUT_LOCK_MS

        # Game entities
        self.players: list[Player] = []
        self.enemies: list[Enemy] = []
        self.walls: list[Wall] = []
        self.bullets: list[Bullet] = []
        self.particles: list[Particle] = []
        self.powerups: list[Powerup] = []
        self.eagle: Eagle | None = None
        self.wave_manager: WaveManager | None = None

        # Screen shake
        self.screen_shake = 0

        # Score
        self.score = {1: 0, 2: 0}

        # Level selection
        self.selected_map = "classic"
        self._map_preview_cache: dict[tuple[str, int, int], pygame.Surface] = {}

        # Game mode (Singleplayer standard); Co-op ist ein Add-on, kein eigener Modus.
        self.game_mode = GameMode.HORDE
        self.coop_enabled = False
        self.difficulty = Difficulty.MEDIUM
        self.player_name = "Spieler 1"

        # Mission System
        self.mission = "Eagle Protect"
        self.mission_active = True
        self.mission_intro_text = ""
        self.mission_victory_text = ""
        self.mission_intro_frames = 0

        # Time Limit
        self.game_time = 0
        self.time_limit = Config.TIME_LIMIT
        self.time_running = False

        # Powerup spawn timer
        self.powerup_spawn_timer = 0

        # Endscreen sound flags
        self._victory_played = False
        self._lose_played = False

        # Menü-Fokus für Tastatur-, Maus- und Touch-Bedienung
        self.main_menu_index = 1  # Horde als empfohlener Standard
        self.overlay_button_index = 0
        self._player_spawn_preferred: list[tuple[int, int]] = []
        self._player_spawn_avoid: list[tuple[int, int]] = []
        self.stats = {1: self._fresh_stats(), 2: self._fresh_stats()}
        self.announcement: tuple[str, str, tuple[int, int, int]] | None = None
        self.announcement_frames = 0

    @staticmethod
    def _set_icon() -> None:
        icon = pygame.Surface((32, 32), pygame.SRCALPHA)
        pygame.draw.circle(icon, (255, 220, 45, 80), (16, 16), 14)
        pygame.draw.rect(icon, (255, 220, 45), (7, 9, 18, 15), border_radius=4)
        pygame.draw.circle(icon, (55, 61, 80), (16, 16), 5)
        pygame.draw.line(icon, (225, 232, 245), (16, 16), (27, 7), 4)
        pygame.display.set_icon(icon)

    @staticmethod
    def _open_display(fullscreen):
        scaled_flags = pygame.SCALED | (
            pygame.FULLSCREEN if fullscreen else pygame.RESIZABLE
        )
        fallback_flags = pygame.FULLSCREEN if fullscreen else 0
        if pygame.display.get_driver() == "dummy":
            candidate_flags = (0,)
        else:
            candidate_flags = (scaled_flags, fallback_flags, 0)
        for flags in candidate_flags:
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("ignore")
                    return pygame.display.set_mode(
                        (Config.WIDTH, Config.HEIGHT),
                        flags,
                        vsync=1 if flags & pygame.SCALED else 0,
                    )
            except (pygame.error, TypeError):
                continue
        raise RuntimeError("Pygame konnte kein Anzeigefenster erstellen.")

    def _selectable_map_keys(self):
        """Maps abhängig vom Modus: Missionen haben eigene Quest-Karten."""
        return (
            Config.MISSION_ORDER
            if self.game_mode == GameMode.MISSIONS
            else Config.MAP_ORDER
        )

    def _ensure_selected_map_for_mode(self) -> None:
        maps = self._selectable_map_keys()
        if self.selected_map not in maps:
            self.selected_map = maps[0]

    def _mode_label(self) -> str:
        return {
            GameMode.FFA: "Free For All",
            GameMode.HORDE: "Horde",
            GameMode.MISSIONS: "Missionen",
        }.get(self.game_mode, self.game_mode)

    def _coop_label(self) -> str:
        return "Co-op AN" if self.coop_enabled else "Solo"

    def _time_limit_for_mode(self, mode) -> int:
        """Sekunden bis Zeitablauf; 0 bedeutet ohne Limit (Horde)."""
        if mode == GameMode.HORDE:
            return 0
        return Config.FFA_TIME_LIMIT if mode == GameMode.FFA else Config.TIME_LIMIT

    def _cycle_difficulty(self) -> None:
        idx = Difficulty.ORDER.index(self.difficulty)
        self.difficulty = Difficulty.ORDER[(idx + 1) % len(Difficulty.ORDER)]

    def _resolve_enemy_difficulty(self, index=None):
        if self.difficulty == Difficulty.MIXED:
            if index is not None:
                return Difficulty.AI_POOL[index % len(Difficulty.AI_POOL)]
            return random.choice(Difficulty.AI_POOL)
        return self.difficulty

    def _enemy_type_from_string(self, value):
        value = str(value).lower()
        if value == EnemyType.SCOUT:
            return EnemyType.SCOUT
        if value == EnemyType.BRUTE:
            return EnemyType.BRUTE
        return EnemyType.GUNNER

    def reset_game(self, mode=GameMode.FFA, map_type="classic") -> None:
        """Resetet das Spiel"""
        self.players = []
        self.enemies = []
        self.walls = []
        self.bullets = []
        self.particles = []
        self.powerups = []
        self.effects = []
        self.popups = []
        self._decals.clear()
        self.score = {1: 0, 2: 0}
        self.stats = {1: self._fresh_stats(), 2: self._fresh_stats()}
        self.screen_shake = 0
        self.game_mode = mode
        self.selected_map = map_type
        self.game_time = 0
        self.time_limit = self._time_limit_for_mode(mode)
        self.powerup_spawn_timer = 0
        self.mission = "Eagle Protect"
        self.mission_intro_text = ""
        self.mission_victory_text = ""
        self.mission_intro_frames = 0
        self._victory_played = False
        self._lose_played = False
        self._world_base_dirty = True

        self._ensure_selected_map_for_mode()

        # FFA ist echtes Deathmatch ohne Basis; Horde und Missionen behalten den Pythaner-Kommandoposten.
        if mode == GameMode.FFA:
            self.eagle = None
        else:
            self.eagle = Eagle(
                Config.WIDTH // 2 - 10,
                Config.HEIGHT - Config.GRID_SIZE * 3 + 15,
            )
            self.eagle.state = EagleState.PROTECTED

        # Setup wave manager only for Horde; Co-op ist nur zusätzliche Spieleranzahl.
        self.wave_manager = WaveManager() if mode == GameMode.HORDE else None

        # Setup level
        self._setup_level()

    def _find_free_positions(
        self,
        walls,
        count,
        offset=50,
        min_distance=None,
        avoid_points=(),
        avoid_distance=0,
    ):
        """Findet freie, nicht überlappende Positionen ohne deterministische Top-Left-Bias."""
        if avoid_points:
            positions = self._find_free_positions(walls, count, offset, min_distance)
            safe = [
                (x, y)
                for x, y in self._find_free_positions(
                    walls, count * 12, offset, min_distance
                )
                if all(
                    math.hypot(x + 20 - ax, y + 20 - ay) >= avoid_distance
                    for ax, ay in avoid_points
                )
            ]
            return safe[:count] if len(safe) >= count else positions
        positions = []
        min_distance = min_distance or Config.GRID_SIZE * 2
        occupied_rects = [p.rect for p in self.players if p.alive] + [
            e.rect for e in self.enemies
        ]
        if self.eagle:
            occupied_rects.append(
                self.eagle.rect.inflate(Config.GRID_SIZE * 2, Config.GRID_SIZE * 2)
            )

        def is_free(x, y) -> bool:
            test_rect = pygame.Rect(x, y, Config.GRID_SIZE - 10, Config.GRID_SIZE - 10)
            if any(test_rect.colliderect(wall.rect) for wall in walls):
                return False
            if any(test_rect.colliderect(rect) for rect in occupied_rects):
                return False
            return all(
                math.hypot(x - px, y - py) >= min_distance for px, py in positions
            )

        # Erst zufällig versuchen, danach geordnetes Grid als Fallback. Die
        # Startpunkte bleiben ausserhalb der oberen und unteren HUD-Zonen.
        safe_top = max(offset, 260)
        safe_bottom = min(Config.HEIGHT - offset - 40, Config.HEIGHT - 200)
        for _ in range(700):
            x = random.randrange(offset, Config.WIDTH - offset - 40, 10)
            y = random.randrange(safe_top, safe_bottom, 10)
            if is_free(x, y):
                positions.append((x, y))
                if len(positions) >= count:
                    return positions

        for y in range(safe_top, safe_bottom, 10):
            for x in range(offset, Config.WIDTH - offset - 40, 10):
                if is_free(x, y):
                    positions.append((x, y))
                    if len(positions) >= count:
                        return positions
        return positions

    def _setup_level(self) -> None:
        """Setuppt Level mit Wänden, Spielern und Gegnern"""
        # Generate walls (inkl. Außenwände als Stahl via _determine_wall_type)
        map_generator = MapGenerator(self.selected_map)
        self.walls = map_generator.generate()

        # Create players based on Modus; Co-op wird innerhalb jedes Modus als Add-on angewendet.
        if self.game_mode == GameMode.FFA:
            self._setup_ffa_mode()
        elif self.game_mode == GameMode.MISSIONS:
            self._setup_mission_mode()
        else:
            self._setup_horde_mode()

    def _register_enemy(self, enemy) -> None:
        """Fügt Enemy hinzu und setzt Rückreferenz für KI-Kontext."""
        enemy.game = self
        self.enemies.append(enemy)

    def _controls_for_player(self, player_id):
        if player_id == 2:
            return {
                "up": pygame.K_UP,
                "down": pygame.K_DOWN,
                "left": pygame.K_LEFT,
                "right": pygame.K_RIGHT,
                "shoot": pygame.K_RETURN,
            }
        return {
            "up": pygame.K_w,
            "down": pygame.K_s,
            "left": pygame.K_a,
            "right": pygame.K_d,
            "shoot": pygame.K_SPACE,
        }

    def _spawn_players(self, team_id="pythons") -> None:
        player_count = 2 if self.coop_enabled else 1
        positions = []
        size = Config.GRID_SIZE - 10
        for x, y in self._player_spawn_preferred:
            rect = pygame.Rect(x, y, size, size)
            safe = all(
                math.dist(rect.center, point) >= 320
                for point in self._player_spawn_avoid
            )
            if safe and not any(rect.colliderect(wall.rect) for wall in self.walls):
                positions.append((x, y))
        positions = positions[:player_count]
        if len(positions) < player_count:
            positions += self._find_free_positions(
                self.walls,
                player_count - len(positions),
                100,
                avoid_points=self._player_spawn_avoid,
                avoid_distance=320,
            )
        colors = {1: Config.COLOR_P1, 2: Config.COLOR_P2}
        for idx in range(player_count):
            if idx >= len(positions):
                break
            player_id = idx + 1
            x, y = positions[idx]
            self.players.append(
                Player(
                    player_id,
                    x,
                    y,
                    colors[player_id],
                    self._controls_for_player(player_id),
                    team_id=team_id,
                    display_name=f"Spieler {player_id}",
                )
            )

    def _random_enemy_type(self):
        roll = random.random()
        if roll < Config.SCOUT_SPAWN_CHANCE:
            return EnemyType.SCOUT
        if roll < Config.SCOUT_SPAWN_CHANCE + Config.BRUTE_SPAWN_CHANCE:
            return EnemyType.BRUTE
        return EnemyType.GUNNER

    def _ffa_targets_for(self, enemy):
        """Gegnerische Ziele für echtes Free For All: Spieler und KI aus anderen Teams."""
        targets = [
            p for p in self.players if p.team_id != enemy.team_id and p.lives > 0
        ]
        targets.extend(
            e for e in self.enemies if e is not enemy and e.team_id != enemy.team_id
        )
        return targets

    def _setup_ffa_mode(self) -> None:
        """Setup FFA: Solo = jeder Tank gegen jeden; Co-op = feste 2er-Teams bei gleicher Tankanzahl."""
        self.mission = "Free For All"
        self._spawn_players(team_id="pythons" if self.coop_enabled else "player1")

        total_tanks = Config.FFA_TOTAL_TANKS
        num_enemies = max(0, total_tanks - len(self.players))
        mixed_difficulties = []
        if self.difficulty == Difficulty.MIXED:
            mixed_difficulties = (
                Difficulty.AI_POOL * ((num_enemies // len(Difficulty.AI_POOL)) + 1)
            )[:num_enemies]
            random.shuffle(mixed_difficulties)
        player_centers = [player.rect.center for player in self.players]
        for i in range(num_enemies):
            positions = self._find_free_positions(
                self.walls,
                1,
                50,
                avoid_points=player_centers,
                avoid_distance=300,
            )
            if not positions:
                continue
            x, y = positions[0]
            # Spieler sind im Co-op ein Team; KI wird ebenfalls paarweise gruppiert.
            team_id = (
                f"rust_team_{i // 2 + 1}" if self.coop_enabled else f"rust_solo_{i + 1}"
            )
            difficulty = (
                mixed_difficulties[i]
                if mixed_difficulties
                else self._resolve_enemy_difficulty(i)
            )
            enemy = Enemy(
                x,
                y,
                self._random_enemy_type(),
                ai_difficulty=difficulty,
                team_id=team_id,
            )
            self._register_enemy(enemy)

        for _ in range(random.randint(1, 2)):
            self._spawn_powerup()

    def _setup_horde_mode(self) -> None:
        """Setup Horde: Wellen überleben, solo oder co-op."""
        self.mission = "Horde - Überlebt alle Wellen"
        self._spawn_players(team_id="pythons")

        # Start wave 1
        if self.wave_manager:
            self.wave_manager.next_wave()

    def _setup_mission_mode(self) -> None:
        """Setup Missionen: drei kurze Tutorial-Questkarten mit eigener Gegnerplatzierung."""
        mission = Config.MISSION_DATA.get(
            self.selected_map, Config.MISSION_DATA["mission_1"]
        )
        # Freigeraeumte Startzone unten links; nie direkt neben Story-Gegnern.
        start_y = Config.HEIGHT - Config.GRID_SIZE * 5 + 5
        self._player_spawn_preferred = [
            (Config.GRID_SIZE * 2 + 5, start_y),
            (Config.GRID_SIZE * 2 + 5, start_y - Config.GRID_SIZE),
        ]
        self._player_spawn_avoid = [(x + 20, y + 20) for x, y, *_ in mission["enemies"]]
        self._spawn_players(team_id="pythons")
        self._player_spawn_preferred = []
        self._player_spawn_avoid = []
        self.mission = f"{mission['title']} ({mission['difficulty']})"
        self.mission_intro_text = mission["intro"].format(player=self.player_name)
        self.mission_victory_text = mission["victory"].format(player=self.player_name)
        self.mission_intro_frames = 8 * Config.FPS

        for _i, (x, y, enemy_type, difficulty) in enumerate(mission["enemies"]):
            # Feste Story-Positionen duerfen weder Wand noch bereits gesetzten
            # Spieler/Gegner schneiden; andernfalls wird fair ausgewichen.
            test_rect = pygame.Rect(x, y, Config.GRID_SIZE - 10, Config.GRID_SIZE - 10)
            occupied = [player.rect for player in self.players]
            occupied.extend(enemy.rect for enemy in self.enemies)
            blocked = any(
                test_rect.colliderect(wall.rect) for wall in self.walls
            ) or any(test_rect.colliderect(rect) for rect in occupied)
            if blocked:
                positions = self._find_free_positions(self.walls, 1, 80)
                if positions:
                    x, y = positions[0]
            enemy = Enemy(
                x,
                y,
                self._enemy_type_from_string(enemy_type),
                ai_difficulty=difficulty,
                team_id="rust",
            )
            self._register_enemy(enemy)

        for _ in range(1 if self.selected_map == "mission_1" else 2):
            self._spawn_powerup()

    def handle_events(self) -> None:
        """Behandelt Eingabe-Events für Tastatur, Maus und Touch."""
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                self.running = False
                continue

            if event.type == getattr(pygame, "WINDOWFOCUSLOST", -1):
                if self.game_state == GameState.PLAYING:
                    self.overlay_button_index = 0
                    self.game_state = GameState.PAUSED
                continue

            # SDL erzeugt fuer Touch oft zusaetzliche Maus-Events. Diese wuerden
            # sonst denselben Tap in zwei aufeinanderfolgenden Menues ausloesen.
            if event.type in (
                pygame.MOUSEBUTTONDOWN,
                pygame.MOUSEBUTTONUP,
                pygame.MOUSEMOTION,
            ) and getattr(event, "touch", False):
                continue

            # Maus: Button-Down reicht als Bestätigung, damit Linksklick zuverlässig funktioniert.
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self.game_state == GameState.PLAYING:
                    if self.mission_intro_frames > 0:
                        self.mission_intro_frames = 0
                    else:
                        self._handle_volume_slider_click(event.pos)
                elif self.game_state in [GameState.MAIN_MENU, GameState.LEVEL_SELECT]:
                    self._handle_menu_mouse_click(event.pos)
                elif self.game_state in [
                    GameState.PAUSED,
                    GameState.GAME_OVER,
                    GameState.VICTORY,
                ]:
                    self._handle_overlay_click(event.pos)
                continue

            # MOUSEBUTTONUP absichtlich NICHT als Klick werten: sonst wuerde ein Klick
            # doppelt verarbeitet (z.B. Overlay-Button schliesst und der Release trifft
            # direkt einen Button im dahinterliegenden Menue).
            if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
                continue

            if event.type == pygame.MOUSEMOTION:
                if self.game_state == GameState.PLAYING:
                    self._handle_volume_slider_drag(event.pos)
                elif self.game_state in [GameState.MAIN_MENU, GameState.LEVEL_SELECT]:
                    self._handle_menu_pointer_motion(event.pos)
                elif self.game_state in [
                    GameState.PAUSED,
                    GameState.GAME_OVER,
                    GameState.VICTORY,
                ]:
                    self._handle_overlay_mouse_motion(event.pos)
                continue

            # Touch-Events nutzen normalisierte Koordinaten (0..1).
            if event.type in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
                touch_pos = self._touch_to_screen(event)
                if event.type in (pygame.FINGERDOWN, pygame.FINGERMOTION):
                    if self.game_state in [GameState.MAIN_MENU, GameState.LEVEL_SELECT]:
                        self._handle_menu_pointer_motion(touch_pos)
                    elif self.game_state in [
                        GameState.PAUSED,
                        GameState.GAME_OVER,
                        GameState.VICTORY,
                    ]:
                        self._handle_overlay_mouse_motion(touch_pos)
                    elif self.game_state == GameState.PLAYING:
                        if self.mission_intro_frames > 0:
                            self.mission_intro_frames = 0
                        else:
                            self._handle_volume_slider_click(touch_pos)
                elif event.type == pygame.FINGERUP:
                    if self.game_state in [GameState.MAIN_MENU, GameState.LEVEL_SELECT]:
                        self._handle_menu_mouse_click(touch_pos)
                    elif self.game_state in [
                        GameState.PAUSED,
                        GameState.GAME_OVER,
                        GameState.VICTORY,
                    ]:
                        self._handle_overlay_click(touch_pos)
                continue

            if event.type != pygame.KEYDOWN:
                continue

            fullscreen_keys = (
                (pygame.K_F11,)
                if self.game_state == GameState.PLAYING
                else (pygame.K_f, pygame.K_F11)
            )
            if event.key in fullscreen_keys or (
                event.key in (pygame.K_RETURN, pygame.K_KP_ENTER)
                and getattr(event, "mod", 0) & pygame.KMOD_ALT
            ):
                self._toggle_fullscreen()
                continue
            if event.key == pygame.K_m:
                self.sound_manager.toggle_mute()
                continue

            if self.game_state == GameState.MAIN_MENU:
                if event.key in (pygame.K_ESCAPE, pygame.K_q):
                    self.running = False
                elif event.key == pygame.K_c:
                    self.coop_enabled = not self.coop_enabled
                elif event.key == pygame.K_d:
                    self._cycle_difficulty()
                elif event.key in (pygame.K_UP, pygame.K_w, pygame.K_LEFT, pygame.K_a):
                    self.main_menu_index = (self.main_menu_index - 1) % 3
                elif event.key in (pygame.K_DOWN, pygame.K_s, pygame.K_RIGHT):
                    self.main_menu_index = (self.main_menu_index + 1) % 3
                elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                    self._activate_main_menu_index(self.main_menu_index)
                elif event.key in (pygame.K_1, pygame.K_KP1):
                    self._activate_main_menu_index(0)
                elif event.key in (pygame.K_2, pygame.K_KP2):
                    self._activate_main_menu_index(1)
                elif event.key in (pygame.K_3, pygame.K_KP3):
                    self._activate_main_menu_index(2)

            elif self.game_state == GameState.LEVEL_SELECT:
                self._ensure_selected_map_for_mode()
                maps = self._selectable_map_keys()
                idx = maps.index(self.selected_map)
                number_keys = [
                    pygame.K_1,
                    pygame.K_2,
                    pygame.K_3,
                    pygame.K_4,
                    pygame.K_5,
                    pygame.K_6,
                    pygame.K_7,
                    pygame.K_8,
                ]
                keypad_keys = [
                    pygame.K_KP1,
                    pygame.K_KP2,
                    pygame.K_KP3,
                    pygame.K_KP4,
                    pygame.K_KP5,
                    pygame.K_KP6,
                    pygame.K_KP7,
                    pygame.K_KP8,
                ]

                if event.key == pygame.K_c:
                    self.coop_enabled = not self.coop_enabled
                elif event.key == pygame.K_d and self.game_mode != GameMode.MISSIONS:
                    self._cycle_difficulty()
                elif event.key in number_keys[: len(maps)]:
                    self.selected_map = maps[number_keys.index(event.key)]
                elif event.key in keypad_keys[: len(maps)]:
                    self.selected_map = maps[keypad_keys.index(event.key)]
                elif event.key in (pygame.K_LEFT, pygame.K_a):
                    self.selected_map = maps[(idx - 1) % len(maps)]
                elif event.key == pygame.K_RIGHT:
                    # D ist dokumentiert = Schwierigkeit; Rechts nur per Pfeiltaste.
                    self.selected_map = maps[(idx + 1) % len(maps)]
                elif event.key in (pygame.K_UP, pygame.K_w):
                    self.selected_map = maps[idx - 2 if idx >= 2 else idx]
                elif event.key in (pygame.K_DOWN, pygame.K_s):
                    self.selected_map = maps[idx + 2 if idx + 2 < len(maps) else idx]
                elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                    self._start_game()
                elif event.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                    self.game_state = GameState.MAIN_MENU

            elif self.game_state == GameState.PLAYING:
                if self.mission_intro_frames > 0 and event.key in (
                    pygame.K_RETURN,
                    pygame.K_KP_ENTER,
                    pygame.K_SPACE,
                ):
                    self.mission_intro_frames = 0
                elif event.key in (pygame.K_ESCAPE, pygame.K_p):
                    self.overlay_button_index = 0
                    self.game_state = GameState.PAUSED
                elif event.key == pygame.K_v:
                    self.sound_manager.set_music_volume(
                        self.sound_manager.get_music_volume() - 0.1
                    )
                elif event.key == pygame.K_c:
                    self.sound_manager.set_music_volume(
                        self.sound_manager.get_music_volume() + 0.1
                    )
                elif event.key == pygame.K_b:
                    self.sound_manager.set_sfx_volume(
                        self.sound_manager.get_sfx_volume() - 0.1
                    )
                elif event.key == pygame.K_n:
                    self.sound_manager.set_sfx_volume(
                        self.sound_manager.get_sfx_volume() + 0.1
                    )

            elif self.game_state == GameState.PAUSED:
                if event.key in (pygame.K_UP, pygame.K_w, pygame.K_LEFT, pygame.K_a):
                    self.overlay_button_index = (self.overlay_button_index - 1) % len(
                        self._overlay_buttons_for_state()
                    )
                elif event.key in (
                    pygame.K_DOWN,
                    pygame.K_s,
                    pygame.K_RIGHT,
                    pygame.K_d,
                ):
                    self.overlay_button_index = (self.overlay_button_index + 1) % len(
                        self._overlay_buttons_for_state()
                    )
                elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                    self._activate_overlay_button(self.overlay_button_index)
                elif event.key in (pygame.K_ESCAPE, pygame.K_p):
                    self.game_state = GameState.PLAYING
                elif event.key == pygame.K_r:
                    self._activate_overlay_button(1)
                elif event.key == pygame.K_q:
                    self._activate_overlay_button(2)

            elif self.game_state in (GameState.GAME_OVER, GameState.VICTORY):
                buttons = self._overlay_buttons_for_state()
                if self._end_screen_locked() and event.key in (
                    pygame.K_RETURN,
                    pygame.K_KP_ENTER,
                    pygame.K_SPACE,
                ):
                    continue
                if event.key in (pygame.K_UP, pygame.K_w, pygame.K_LEFT, pygame.K_a):
                    self.overlay_button_index = (self.overlay_button_index - 1) % len(
                        buttons
                    )
                elif event.key in (
                    pygame.K_DOWN,
                    pygame.K_s,
                    pygame.K_RIGHT,
                    pygame.K_d,
                ):
                    self.overlay_button_index = (self.overlay_button_index + 1) % len(
                        buttons
                    )
                elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                    self._activate_overlay_button(self.overlay_button_index)
                elif event.key in (pygame.K_ESCAPE, pygame.K_q):
                    self._activate_overlay_button(0)
                elif event.key in (pygame.K_1, pygame.K_KP1):
                    self._activate_overlay_button(1)
                elif event.key in (pygame.K_2, pygame.K_KP2):
                    self._activate_overlay_button(2)

    def _spawn_powerup(self) -> None:
        """Spawnt ein zufälliges Powerup auf einer wirklich freien Fläche."""
        powerup_types = [Powerup.SHIELD, Powerup.DOUBLE_SHOT, Powerup.REPAIR]
        powerup_type = random.choice(powerup_types)
        screen_rect = pygame.Rect(0, 0, Config.WIDTH, Config.HEIGHT)

        def valid_position(x, y) -> bool:
            rect = pygame.Rect(x, y, 20, 20)
            hitbox = rect.inflate(30, 30)
            if not screen_rect.contains(hitbox):
                return False
            if any(hitbox.colliderect(wall.rect) for wall in self.walls):
                return False
            actors = [player for player in self.players if player.alive]
            actors.extend(self.enemies)
            for actor in actors:
                if (
                    math.hypot(
                        rect.centerx - actor.rect.centerx,
                        rect.centery - actor.rect.centery,
                    )
                    < Config.GRID_SIZE * 2
                ):
                    return False
            if any(hitbox.colliderect(powerup.hitbox) for powerup in self.powerups):
                return False
            if (
                self.eagle
                and math.hypot(
                    rect.centerx - self.eagle.rect.centerx,
                    rect.centery - self.eagle.rect.centery,
                )
                < Config.GRID_SIZE * 2
            ):
                return False
            return True

        # Erst zufällig versuchen, dann deterministisch scannen. Nie bewusst in Wände spawnen.
        for _ in range(80):
            x = random.randint(Config.GRID_SIZE, Config.WIDTH - Config.GRID_SIZE - 20)
            y = random.randint(260, Config.HEIGHT - 210)
            if valid_position(x, y):
                self.powerups.append(Powerup(x, y, powerup_type))
                return

        for y in range(260, Config.HEIGHT - 210, 10):
            for x in range(Config.GRID_SIZE, Config.WIDTH - Config.GRID_SIZE - 20, 10):
                if valid_position(x, y):
                    self.powerups.append(Powerup(x, y, powerup_type))
                    return

    def _start_game(self) -> None:
        """Startet das Spiel"""
        self._ensure_selected_map_for_mode()
        self.reset_game(self.game_mode, self.selected_map)
        self.game_state = GameState.PLAYING
        # Hintergrundmusik starten (laeuft als Daemon-Thread, mehrfacher Aufruf ist no-op)
        self.sound_manager.play_music()

    def _toggle_fullscreen(self) -> None:
        """Schaltet auf SDL-Skalierung um und faellt robust auf Fenster zurueck."""
        requested = not self.fullscreen
        try:
            self.screen = self._open_display(requested)
            self.fullscreen = bool(self.screen.get_flags() & pygame.FULLSCREEN)
            pygame.display.set_caption(f"PyTank - Tank Battle v{VERSION}")
            self._set_icon()
        except RuntimeError:
            self.fullscreen = False
            self.screen = self._open_display(False)

    def _touch_to_screen(self, event) -> tuple[int, int]:
        """Wandelt Touch-Koordinaten inklusive Letterbox-Rand korrekt um."""
        return normalized_touch_to_logical(
            event.x,
            event.y,
            (Config.WIDTH, Config.HEIGHT),
            pygame.display.get_window_size(),
        )

    def _activate_main_menu_index(self, index: int) -> None:
        """Startet die gewählte Spielmodus-Karte und wechselt zur Map-/Missionsauswahl."""
        modes = [GameMode.FFA, GameMode.HORDE, GameMode.MISSIONS]
        self.main_menu_index = max(0, min(index, len(modes) - 1))
        self.game_mode = modes[self.main_menu_index]
        self._ensure_selected_map_for_mode()
        self.game_state = GameState.LEVEL_SELECT

    def _player_from_owner(self, owner):
        """Gibt Player-Objekt für Bullet-Owner wie 'player1' zurück."""
        if not isinstance(owner, str) or not owner.startswith("player"):
            return None
        try:
            player_id = int(owner.replace("player", ""))
        except ValueError:
            return None
        return next((p for p in self.players if p.player_id == player_id), None)

    def _award_score(self, owner, amount) -> None:
        """Vergibt Score sauber playerbezogen und hält Legacy-Dict synchron."""
        player = self._player_from_owner(owner)
        if not player:
            return
        player.score += amount
        self.score[player.player_id] = player.score

    def _award_wave_bonus(self) -> None:
        """Wellenbonus fair auf aktive Spieler aufteilen."""
        active_players = [player for player in self.players if player.alive]
        if not active_players:
            return
        share = max(1, Config.WAVE_SCORE // len(active_players))
        for player in active_players:
            player.score += share
            self.score[player.player_id] = player.score

    def _score_summary(self) -> str:
        if not self.players:
            return "Endstand: 0"
        return "  |  ".join(f"P{p.player_id}: {p.score}" for p in self.players)

    def _enter_game_over(self) -> None:
        self.sound_manager.stop_music()
        self.overlay_button_index = 0
        self.game_state = GameState.GAME_OVER
        self._end_screen_ticks = pygame.time.get_ticks()

    def _enter_victory(self) -> None:
        self.sound_manager.stop_music()
        self.overlay_button_index = 0
        self.game_state = GameState.VICTORY
        self._end_screen_ticks = pygame.time.get_ticks()

    def _end_screen_locked(self) -> bool:
        """Feuertasten duerfen den Endscreen nicht sofort wegklicken."""
        return (
            pygame.time.get_ticks() - self._end_screen_ticks
            < Config.END_SCREEN_INPUT_LOCK_MS
        )

    def update(self) -> None:
        """Update Game-Logik"""
        if self.game_state != GameState.PLAYING:
            return

        # Musik-Ducking aktualisieren. Missionskarten bleiben waehrend des
        # Intros eingefroren, damit der Spieler den Text wirklich lesen kann.
        self.sound_manager._update_music_ducking()
        if self.mission_intro_frames > 0:
            self.mission_intro_frames -= 1
            return
        if self.eagle:
            self.eagle.update()

        keys = pygame.key.get_pressed()

        # Time Limit
        self.game_time += 1
        if self.time_limit and self.game_time >= self.time_limit * Config.FPS:
            self._enter_game_over()
            return

        # Update Players
        active_players = [player for player in self.players if player.alive]
        if self.players and not active_players:
            self._enter_game_over()
            return

        for player in active_players:
            player.update(self.walls)
            if player.respawn_timer > 0:
                continue

            dx, dy = player.handle_input(keys)
            blockers = [other for other in active_players if other is not player]
            blockers.extend(self.enemies)
            if self.eagle and self.eagle.state == EagleState.PROTECTED:
                blockers.append(self.eagle)
            player.move(dx, dy, self.walls, blockers=blockers)

            if (
                len(self.bullets) < Config.MAX_BULLETS
                and keys[player.controls["shoot"]]
            ):
                bullet = player.shoot()
                if bullet:
                    new_bullets = bullet if isinstance(bullet, list) else [bullet]
                    room = Config.MAX_BULLETS - len(self.bullets)
                    self.bullets.extend(new_bullets[:room])
                    for fired in new_bullets[:room]:
                        self._muzzle_flash(fired)
                    self.stats[player.player_id]["shots"] += len(new_bullets[:room])
                    self.sound_manager.play_shoot()

        # Update Enemies
        eagle_pos = (
            self.eagle.rect.center
            if self.eagle
            else (Config.WIDTH // 2, Config.HEIGHT // 2)
        )
        for enemy in self.enemies:
            if enemy.game is None:
                enemy.game = self
            new_bullet = enemy.update_ai(active_players, self.walls, eagle_pos)
            if new_bullet and len(self.bullets) < Config.MAX_BULLETS:
                self.bullets.append(new_bullet)
                self._muzzle_flash(new_bullet)

        # Modus-spezifische Siegbedingungen.
        if self.game_mode == GameMode.FFA:
            alive_teams = {p.team_id for p in active_players}
            alive_teams.update(e.team_id for e in self.enemies)
            player_teams = {p.team_id for p in active_players}
            if len(alive_teams) <= 1:
                if alive_teams & player_teams:
                    self._enter_victory()
                else:
                    self._enter_game_over()
                return
        elif (
            self.game_mode == GameMode.MISSIONS and not self.enemies and active_players
        ) or (not self.wave_manager and not self.enemies and active_players):
            self._enter_victory()
            return

        # Update Wave Manager (Horde Mode)
        if self.wave_manager:
            self.wave_manager.update(
                self.enemies, active_players, self.walls, self.eagle, self
            )
            for enemy in self.enemies:
                if enemy.game is None:
                    enemy.game = self

            # Check for wave completion
            if self.wave_manager.wave_complete:
                # Bonus und Reparatur gibt es auch fuer die letzte Welle.
                self._award_wave_bonus()
                if self.eagle:
                    self.eagle.repair(Config.EAGLE_WAVE_REPAIR)
                if self.wave_manager.current_wave >= self.wave_manager.total_waves:
                    self._enter_victory()
                    return
                self.wave_manager.next_wave()
                self.screen_shake = 10
                wave = self.wave_manager.current_wave
                if self.wave_manager.is_boss_wave:
                    self.mission = "Bosswelle - Adlerbasis verteidigen!"
                    self._announce(
                        "BOSSWELLE",
                        f"{self.wave_manager.enemies_to_spawn} Rust-Panzer rollen an",
                        (255, 90, 90),
                    )
                else:
                    self._announce(
                        f"WELLE {wave}",
                        f"+{Config.WAVE_SCORE} Bonus  •  "
                        f"{self.wave_manager.enemies_to_spawn} Gegner",
                        (255, 200, 80),
                    )

        # Update Particles und Powerups ohne quadratische list.remove-Schleifen.
        for particle in self.particles:
            particle.update()
        self.particles = [particle for particle in self.particles if particle.life > 0]
        for powerup in self.powerups:
            powerup.update()
        self._update_effects()
        if self.announcement_frames > 0:
            self.announcement_frames -= 1

        # Screen Shake dekrementieren
        if self.screen_shake > 0:
            self.screen_shake = max(0, self.screen_shake - 1)

        # Update Bullets. Jede Kugel wird hoechstens einmal entfernt.
        for bullet in tuple(self.bullets):
            if bullet not in self.bullets:
                continue
            result = bullet.update(self.walls)

            if result == "hit_wall":
                self._create_particles(
                    bullet.rect.center,
                    Config.COLOR_SPARK[0],
                    5,
                    "sparks",
                )
                self._add_effect("flash", *bullet.rect.center, 22, (255, 220, 160), 6)
                self.sound_manager.play_bullet_hit()
                self.bullets.remove(bullet)
                continue
            if result == "out_of_bounds":
                self.bullets.remove(bullet)
                continue
            if isinstance(result, Wall):
                if result.destructible and bullet.owner in ("player1", "player2"):
                    self._award_score(bullet.owner, Config.BRICK_SCORE)
                    self.screen_shake = 5
                    self.sound_manager.play_brick_destroy()
                    player = self._player_from_owner(bullet.owner)
                    if player:
                        self.stats[player.player_id]["bricks"] += 1
                if result.destructible and result in self.walls:
                    self._create_wall_debris(result)
                    self.walls.remove(result)
                    self._world_base_dirty = True
                self.bullets.remove(bullet)
                continue
            self._check_bullet_collision(bullet)
            if self.game_state != GameState.PLAYING:
                break

        if self.game_state != GameState.PLAYING:
            return

        # Regelmäßig wenige Powerups nachspawnen, ohne das Feld zu überladen.
        self.powerup_spawn_timer += 1
        if self.powerup_spawn_timer >= 10 * Config.FPS:
            self.powerup_spawn_timer = 0
            if len(self.powerups) < 3 and random.random() < Config.POWERUP_SPAWN_CHANCE:
                self._spawn_powerup()

        # Check Powerup collision with players. Die Liste stammt vom Frame-Anfang;
        # nach einem Projektiltreffer kann ein Eintrag inzwischen ausgeschieden sein.
        for player in active_players:
            if not player.alive:
                continue
            for powerup in self.powerups[:]:
                if player.rect.colliderect(powerup.hitbox):
                    # Apply powerup effect
                    if powerup.powerup_type == Powerup.SHIELD:
                        player.shield_charges = Config.SHIELD_MAX_CHARGES
                        self.screen_shake = 5
                    elif powerup.powerup_type == Powerup.DOUBLE_SHOT:
                        player.double_shot_active = True
                        player.double_shot_timer = (
                            Config.DOUBLE_SHOOT_DURATION * Config.FPS
                        )  # In Frames
                        self.screen_shake = 5
                    elif powerup.powerup_type == Powerup.REPAIR:
                        player.health = min(
                            player.health + Config.REPAIR_AMOUNT, Config.MAX_LIVES * 2
                        )
                        self.screen_shake = 5
                    if powerup in self.powerups:
                        self.powerups.remove(powerup)
                    labels = {
                        Powerup.SHIELD: "SCHILD",
                        Powerup.DOUBLE_SHOT: "2x SCHUSS",
                        Powerup.REPAIR: "REPARATUR",
                    }
                    px, py = powerup.rect.center
                    self._add_effect("ring", px, py, 60, powerup.color, 20)
                    self._add_effect("flash", px, py, 60, powerup.color, 14)
                    self._add_popup(
                        labels.get(powerup.powerup_type, "POWERUP"),
                        px,
                        py - 30,
                        lighten(powerup.color, 60),
                    )
                    self.stats[player.player_id]["powerups"] += 1
                    self.sound_manager.play_powerup()
                    break

    def _check_bullet_collision(self, bullet) -> None:
        """Checkt Kollision von Bullet mit Entitäten"""
        if bullet not in self.bullets:
            return

        # Check eagle collision (Enemy-Bullets beschädigen die Basis schrittweise)
        if (
            self.eagle
            and bullet.owner == "enemy"
            and self.eagle.state == EagleState.PROTECTED
            and bullet.rect.colliderect(self.eagle.rect)
        ):
            damage_result = self.eagle.take_damage(1)
            if damage_result == "destroyed":
                self.screen_shake = 20
                self._create_explosion(bullet.rect.center)
                self._enter_game_over()
            elif damage_result == "damaged":
                self.screen_shake = 10
                self._create_small_explosion(bullet.rect.center)
                self.sound_manager.play_eagle_alert()
            else:
                self.screen_shake = max(self.screen_shake, 4)
            self.bullets.remove(bullet)
            return

        # Check player collision (Team-Schutz für Co-op und FFA-Teams)
        for player in self.players:
            if not player.alive:
                continue
            if bullet.rect.colliderect(player.rect):
                friendly = bullet.owner == f"player{player.player_id}" or (
                    bullet.team_id is not None and bullet.team_id == player.team_id
                )
                if friendly:
                    continue
                if player.health > 0:
                    if player.take_damage(1):
                        self.screen_shake = 5
                        player.visual.hit_flash = 10
                        self._create_small_explosion(bullet.rect.center)
                        self.sound_manager.play_impact_light()
                        if player.health <= 0:
                            self._create_explosion(player.rect.center)
                            self.screen_shake = 14
                            player.lives -= 1
                            if player.lives <= 0:
                                player.lives = 0
                                if not any(other.alive for other in self.players):
                                    self._enter_game_over()
                                    self.sound_manager.play_lose()
                                    self._lose_played = True
                            else:
                                # Respawn player mit Unverwundbarkeit
                                free_pos = self._find_free_positions(self.walls, 1, 50)
                                if free_pos:
                                    px, py = free_pos[0]
                                else:
                                    px, py = 80, 80  # Fallback
                                player.rect.x = px
                                player.rect.y = py
                                player._movement_remainder.update(0, 0)
                                player.health = Config.MAX_LIVES * 2
                                # Kurz einfrieren, danach mit Bewegungsfreiheit
                                # noch einige Sekunden geschuetzt.
                                player.respawn_timer = Config.SPAWN_FREEZE_FRAMES
                                player.spawn_protection = Config.SPAWN_PROTECTION_FRAMES
                                player.invulnerable = True
                                player._track_anchor = None
                                self._add_effect(
                                    "ring", px + 20, py + 20, 70, player.color, 24
                                )
                    else:
                        self.screen_shake = max(self.screen_shake, 3)
                        self._create_particles(
                            bullet.rect.center,
                            Config.COLOR_SPARK[0],
                            4,
                            "sparks",
                        )
                        self.sound_manager.play_bullet_hit()
                if bullet in self.bullets:
                    self.bullets.remove(bullet)
                break

        if bullet not in self.bullets:
            return

        # Check enemy collision (in FFA können KI-Panzer sich gegenseitig bekämpfen)
        for e in list(self.enemies):
            if bullet.rect.colliderect(e.rect):
                friendly = bullet.source is e or (
                    bullet.team_id is not None and bullet.team_id == e.team_id
                )
                if friendly:
                    continue
                if bullet.owner in ["player1", "player2", "enemy"]:
                    shooter = self._player_from_owner(bullet.owner)
                    if shooter:
                        self.stats[shooter.player_id]["hits"] += 1
                    if e.take_damage():
                        if e in self.enemies:
                            self.enemies.remove(e)
                        if shooter:
                            self._award_score(bullet.owner, e.score)
                            self.stats[shooter.player_id]["kills"] += 1
                            self._add_popup(
                                f"+{e.score}",
                                e.rect.centerx,
                                e.rect.top - 10,
                                lighten(shooter.color, 40),
                            )
                        self.screen_shake = 10
                        self._create_explosion(e.rect.center)
                        self.sound_manager.play_tank_explosion()
                    else:
                        visual = getattr(e, "visual", None)
                        if visual is not None:
                            visual.hit_flash = 10
                        self._create_small_explosion(bullet.rect.center)
                        self.sound_manager.play_impact_heavy()
                    if bullet in self.bullets:
                        self.bullets.remove(bullet)
                break

    @staticmethod
    def _fresh_stats():
        return {"kills": 0, "bricks": 0, "shots": 0, "hits": 0, "powerups": 0}

    # ------------------------------------------------------------------
    # Welt-Ebene: Bodencache, Decals und Waende
    # ------------------------------------------------------------------
    def _rebuild_world_base(self) -> None:
        if self._floor_map != self.selected_map or self._floor_surface is None:
            floor = pygame.Surface((Config.WIDTH, Config.HEIGHT)).convert()
            self.background.draw(floor, self.selected_map)
            self._floor_surface = floor
            self._floor_map = self.selected_map
        base = self._world_base_surface
        base.blit(self._floor_surface, (0, 0))
        for decal in self._decals:
            self._blit_decal(base, decal)
        render_walls(base, self.walls, self.selected_map)
        self._world_base_dirty = False

    @staticmethod
    def _blit_decal(target, decal) -> None:
        kind, x, y, param = decal
        if kind == "track":
            sprite = _track_sprite(param)
        elif kind == "scorch":
            sprite = _scorch_sprite(*param)
        else:
            sprite = _rubble_sprite(*param)
        target.blit(
            sprite,
            (int(x) - sprite.get_width() // 2, int(y) - sprite.get_height() // 2),
        )

    def _add_decal(self, kind, x, y, param) -> None:
        decal = (kind, x, y, param)
        self._decals.append(decal)
        if not self._world_base_dirty:
            self._blit_decal(self._world_base_surface, decal)

    def _update_tracks(self, tank) -> None:
        """Hinterlaesst alle paar Pixel einen Kettenabdruck auf dem Boden."""
        center = tank.rect.center
        anchor = getattr(tank, "_track_anchor", None)
        if anchor is None:
            tank._track_anchor = center
            return
        if math.hypot(center[0] - anchor[0], center[1] - anchor[1]) < 11:
            return
        visual = getattr(tank, "visual", None)
        angle = _snap_angle(visual.hull_angle if visual else 0)
        self._add_decal("track", center[0], center[1], angle)
        tank._track_anchor = center

    # ------------------------------------------------------------------
    # Kurzlebige Effekte
    # ------------------------------------------------------------------
    def _add_effect(self, kind, x, y, radius, color, life, angle=0.0) -> None:
        if len(self.effects) >= Config.MAX_EFFECTS:
            self.effects.pop(0)
        self.effects.append(Effect(kind, x, y, radius, color, life, angle))

    def _add_popup(self, text, x, y, color, size=26) -> None:
        if len(self.popups) >= Config.MAX_POPUPS:
            self.popups.pop(0)
        font = self._get_font(size, True)
        surface = font.render(str(text), True, color)
        outlined = pygame.Surface(
            (surface.get_width() + 4, surface.get_height() + 4), pygame.SRCALPHA
        )
        shadow = font.render(str(text), True, (0, 0, 0))
        for dx, dy in ((0, 2), (2, 0), (4, 2), (2, 4), (3, 3)):
            outlined.blit(shadow, (dx, dy))
        outlined.blit(surface, (2, 2))
        self.popups.append(FloatingText(outlined, x, y))

    def _muzzle_flash(self, bullet) -> None:
        direction = bullet.direction
        angle = math.degrees(math.atan2(direction.y, direction.x))
        x, y = bullet.rect.center
        self._add_effect("muzzle", x, y, 20, (255, 196, 110), 6, angle)
        self._create_particles((x, y), Config.COLOR_SPARK[0], 2, "sparks")

    def _update_effects(self) -> None:
        for effect in self.effects:
            effect.update()
        self.effects = [effect for effect in self.effects if effect.life > 0]
        for popup in self.popups:
            popup.update()
        self.popups = [popup for popup in self.popups if popup.age < popup.frames]

    def _create_particles(self, position, color, count, particle_type="normal") -> None:
        """Erstellt Partikel, ohne die Gameplay-Zufallsfolge zu beeinflussen."""
        multiplier = Config.PARTICLE_COUNT_MULTIPLIER
        room = max(0, Config.MAX_PARTICLES - len(self.particles))
        actual_count = min(count * multiplier, room)
        rng = self._visual_rng

        for _ in range(actual_count):
            angle = rng.uniform(0, 2 * math.pi)
            if particle_type == "explosion":
                speed = rng.uniform(0.8, 5.5)
                size = rng.uniform(3, 7)
            elif particle_type == "smoke":
                speed = rng.uniform(0.4, 2.2)
                size = rng.uniform(4, 8)
            elif particle_type == "sparks":
                speed = rng.uniform(3, 9)
                size = rng.uniform(1, 3)
            elif particle_type == "debris":
                speed = rng.uniform(2, 7)
                size = rng.uniform(2, 5)
            else:
                speed = rng.uniform(2, 6)
                size = 2

            vx = math.cos(angle) * speed
            vy = math.sin(angle) * speed

            if particle_type == "explosion":
                kind, jitter, life = "fire", 6, rng.randint(22, 44)
                particle_color = rng.choice(Config.COLOR_FIRE)
            elif particle_type == "smoke":
                kind, jitter, life = "smoke", 10, rng.randint(45, 85)
                particle_color = rng.choice(Config.COLOR_SMOKE)
                vx *= 0.6
                vy *= 0.6
            elif particle_type == "sparks":
                kind, jitter, life = "spark", 0, rng.randint(12, 26)
                particle_color = rng.choice(Config.COLOR_SPARK)
            elif particle_type == "debris":
                kind, jitter, life = "debris", 4, rng.randint(30, 60)
                particle_color = darken(color, rng.randint(0, 50))
            else:
                kind, jitter, life = "normal", 3, rng.randint(20, 40)
                particle_color = color
            self.particles.append(
                Particle(
                    position[0] + rng.uniform(-jitter, jitter),
                    position[1] + rng.uniform(-jitter, jitter),
                    particle_color,
                    vx,
                    vy,
                    life,
                    size=int(size),
                    particle_type=kind,
                )
            )

    def _create_explosion(self, position) -> None:
        """Vollständige Explosion mit Blitz, Druckwelle, Feuer, Rauch und Trümmern."""
        x, y = position
        self._add_effect("flash", x, y, 96, (255, 184, 90), 16)
        self._add_effect("ring", x, y, 78, (255, 150, 70), 22)
        self._create_particles(position, Config.COLOR_FIRE[0], 15, "explosion")
        self._create_particles(position, Config.COLOR_SMOKE[0], 10, "smoke")
        self._create_particles(position, Config.COLOR_SPARK[0], 12, "sparks")
        self._create_particles(position, (70, 70, 76), 6, "debris")
        self._add_decal("scorch", x, y, (34, self._visual_rng.randrange(4)))

    def _create_small_explosion(self, position) -> None:
        """Kleinere Explosion für Treffer."""
        x, y = position
        self._add_effect("flash", x, y, 38, (255, 170, 80), 9)
        self._create_particles(position, Config.COLOR_BRICK, 6, "explosion")
        self._create_particles(position, Config.COLOR_SMOKE[0], 4, "smoke")

    def _create_wall_debris(self, wall) -> None:
        """Ziegel zerbirst: Staub, Brocken und bleibender Schutt."""
        x, y = wall.rect.center
        brick_color = wall_palette(self.selected_map)[0]
        self._add_effect("flash", x, y, 42, (255, 190, 120), 8)
        self._create_particles((x, y), brick_color, 7, "debris")
        self._create_particles((x, y), Config.COLOR_SMOKE[0], 5, "smoke")
        self._add_decal("rubble", x, y, (brick_color, self._visual_rng.randrange(6)))

    def draw(self) -> None:
        """Zeichnet das Spiel"""
        self.screen.fill(Config.COLOR_BLACK)

        if self.game_state == GameState.MAIN_MENU:
            self._draw_main_menu()
        elif self.game_state == GameState.LEVEL_SELECT:
            self._draw_level_select()
        elif self.game_state == GameState.PLAYING:
            self._draw_game()
        elif self.game_state == GameState.PAUSED:
            self._draw_game()
            self._draw_paused()
        elif self.game_state == GameState.GAME_OVER:
            self._draw_game()
            self._draw_gameover()
        elif self.game_state == GameState.VICTORY:
            self._draw_game()
            self._draw_victory()

        pygame.display.flip()

    def _get_font(self, size=32, bold=False):
        key = (int(size), bool(bold))
        if key not in self._font_cache:
            self._font_cache[key] = pygame.font.SysFont(
                UI_FONT,
                key[0],
                bold=key[1],
            )
        return self._font_cache[key]

    def _render_text(self, text, font, color):
        text = str(text)
        key = (text, id(font), tuple(color))
        if key in self._text_cache:
            self._text_cache.move_to_end(key)
            return self._text_cache[key]
        rendered = font.render(text, True, color)
        self._text_cache[key] = rendered
        if len(self._text_cache) > Config.TEXT_CACHE_MAX:
            self._text_cache.popitem(last=False)
        return rendered

    def _fit_font(
        self, text, max_width, max_height, font_size=32, bold=False, min_size=16
    ):
        """Ermittelt passende Fonts einmal je Text und Zielgroesse."""
        key = (
            str(text),
            int(max_width),
            int(max_height),
            int(font_size),
            bool(bold),
            int(min_size),
        )
        if key in self._fit_font_cache:
            self._fit_font_cache.move_to_end(key)
            return self._fit_font_cache[key]

        text_value = str(text)
        size = int(font_size)
        chosen = self._get_font(size, bold)
        width, height = chosen.size(text_value)
        if width > max_width or height > max_height:
            width_ratio = max_width / max(1, width)
            height_ratio = max_height / max(1, height)
            size = max(
                int(min_size),
                min(size - 1, int(size * min(width_ratio, height_ratio))),
            )
            chosen = self._get_font(size, bold)
            width, height = chosen.size(text_value)
            while size > min_size and (width > max_width or height > max_height):
                size -= 1
                chosen = self._get_font(size, bold)
                width, height = chosen.size(text_value)
        self._fit_font_cache[key] = chosen
        if len(self._fit_font_cache) > Config.TEXT_CACHE_MAX:
            self._fit_font_cache.popitem(last=False)
        return chosen

    def _ellipsize(self, text, font, max_width):
        """Kuerzt Text mit Auslassungszeichen, falls er nicht in die Breite passt."""
        if font.size(text)[0] <= max_width:
            return text
        key = (text, id(font), int(max_width))
        cached = self._ellipsis_cache.get(key)
        if cached is None:
            cached = text
            while len(cached) > 1 and font.size(cached + "…")[0] > max_width:
                cached = cached[:-1]
            cached = cached.rstrip() + "…"
            self._ellipsis_cache[key] = cached
            if len(self._ellipsis_cache) > 128:
                self._ellipsis_cache.popitem(last=False)
        return cached

    def _draw_text_in_rect(
        self,
        text,
        rect,
        font_size=32,
        color=(255, 255, 255),
        bold=False,
        align="center",
        valign="center",
        shadow=True,
        min_size=16,
    ):
        """Zeichnet Text skaliert, gecacht und kollisionsfrei im Zielrechteck."""
        rect = pygame.Rect(rect)
        font = self._fit_font(text, rect.width, rect.height, font_size, bold, min_size)
        text = self._ellipsize(str(text), font, rect.width)
        rendered = self._render_text(text, font, color)
        if align == "left":
            x = rect.x
        elif align == "right":
            x = rect.right - rendered.get_width()
        else:
            x = rect.centerx - rendered.get_width() // 2

        if valign == "top":
            y = rect.y
        elif valign == "bottom":
            y = rect.bottom - rendered.get_height()
        else:
            y = rect.centery - rendered.get_height() // 2

        if shadow:
            shadow_surf = self._render_text(text, font, (0, 0, 0))
            self.screen.blit(shadow_surf, (x + 2, y + 2))
        self.screen.blit(rendered, (x, y))
        return rendered.get_rect(topleft=(x, y))

    # ------------------------------------------------------------------
    # Menue-Hintergrund, Panels und Karten
    # ------------------------------------------------------------------
    MENU_PATH_CENTER = (800, 640)
    MENU_PATH_RADII = (560, 380)

    def _menu_scene(self):
        """Abgedunkelte Arena als Kulisse fuer die Menues (einmal gerendert)."""
        scene = self._menu_background_cache.get("scene")
        if scene is None:
            scene = pygame.Surface((Config.WIDTH, Config.HEIGHT)).convert()
            self.background.draw(scene, "classic")
            cx, cy = self.MENU_PATH_CENTER
            rx, ry = self.MENU_PATH_RADII
            walls = [
                wall
                for wall in MapGenerator("classic", seed=11).generate()
                if abs(
                    ((wall.rect.centerx - cx) / rx) ** 2
                    + ((wall.rect.centery - cy) / ry) ** 2
                    - 1
                )
                > 0.3
            ]
            render_walls(scene, walls, "classic")
            scene.fill((150, 154, 176), special_flags=pygame.BLEND_RGB_MULT)
            self._menu_background_cache.clear()
            self._menu_background_cache["scene"] = scene
        return scene

    def _draw_gradient_background(
        self, tick, base=(8, 12, 26), accent=(28, 36, 70)
    ) -> None:
        """Lebendiger Menuehintergrund: Arena mit patrouillierenden Panzern."""
        self.screen.blit(self._menu_scene(), (0, 0))
        cx, cy = self.MENU_PATH_CENTER
        rx, ry = self.MENU_PATH_RADII
        demo = (
            ("player", Config.COLOR_P1, 0.0),
            ("gunner", (225, 58, 48), 1.6),
            ("scout", (245, 150, 45), 3.1),
            ("brute", (170, 74, 44), 4.6),
        )
        positions = []
        for style, color, phase in demo:
            angle = tick * 0.16 + phase
            positions.append(
                (
                    style,
                    color,
                    cx + math.cos(angle) * rx,
                    cy + math.sin(angle) * ry,
                    math.degrees(
                        math.atan2(math.cos(angle) * ry, -math.sin(angle) * rx)
                    ),
                )
            )
        for index, (style, color, x, y, heading) in enumerate(positions):
            target = positions[(index + 1) % len(positions)]
            aim = math.degrees(math.atan2(target[3] - y, target[2] - x))
            add_glow(self.screen, x, y + 4, 44, color, 0.14)
            draw_tank_sprite(
                self.screen, style, color, (x, y), heading, aim, int(tick * 14) % 4
            )
        self.screen.blit(_world_vignette(), (0, 0))

    def _draw_menu_panel(self, rect, border=(110, 126, 205), radius=20) -> None:
        """Glas-Panel mit weichem Leuchtrand fuer Menues und Overlays."""
        rect = pygame.Rect(rect)
        add_glow(
            self.screen, rect.centerx, rect.top + 10, rect.width // 2, border, 0.12
        )
        panel = _cached_gradient(
            rect.width, rect.height, (24, 30, 58), (10, 12, 26), radius, 236
        )
        self.screen.blit(panel, rect.topleft)
        pygame.draw.rect(self.screen, border, rect, 3, border_radius=radius)
        pygame.draw.line(
            self.screen,
            lighten(border, 60),
            (rect.x + radius, rect.y + 4),
            (rect.right - radius, rect.y + 4),
        )

    def _draw_card_button(
        self, rect, title, subtitle, key, color, selected=False, hovered=False
    ) -> None:
        """Einheitlicher, großer Button für Maus, Touch und Tastatur-Fokus."""
        rect = pygame.Rect(rect)
        if selected:
            add_glow(
                self.screen, rect.centerx, rect.centery, rect.width // 2, color, 0.16
            )
            top, bottom = mix((40, 38, 30), color, 0.18), (18, 18, 24)
        elif hovered:
            top, bottom = (44, 50, 80), (20, 24, 42)
        else:
            top, bottom = (30, 36, 62), (14, 17, 32)
        self.screen.blit(
            _cached_gradient(rect.width, rect.height, top, bottom, 14, 245), rect
        )
        border = color if (selected or hovered) else (82, 91, 132)
        pygame.draw.rect(
            self.screen, border, rect, 3 if selected else 2, border_radius=14
        )
        if selected:
            pygame.draw.line(
                self.screen,
                lighten(color, 80),
                (rect.x + 16, rect.y + 3),
                (rect.right - 16, rect.y + 3),
            )

        key_rect = pygame.Rect(rect.x + 16, rect.y + 15, 54, rect.height - 30)
        pygame.draw.rect(self.screen, (9, 12, 24), key_rect, border_radius=10)
        pygame.draw.rect(self.screen, color, key_rect, 2, border_radius=10)
        self._draw_text_in_rect(
            str(key),
            key_rect.inflate(-8, -8),
            font_size=30,
            color=color,
            bold=True,
            shadow=False,
        )

        compact = rect.height < 72
        title_y = rect.y + (9 if compact else 12)
        subtitle_y = rect.y + (39 if compact else 47)
        self._draw_text_in_rect(
            title,
            (rect.x + 86, title_y, rect.width - 104, 30 if compact else 32),
            font_size=28 if compact else 31,
            color=(255, 255, 255),
            bold=True,
            align="left",
            shadow=True,
            min_size=14,
        )
        self._draw_text_in_rect(
            subtitle,
            (rect.x + 86, subtitle_y, rect.width - 104, 20 if compact else 24),
            font_size=19 if compact else 22,
            color=(196, 203, 230),
            align="left",
            shadow=False,
            min_size=12,
        )

    def _map_preview_surface(self, map_key, width, height):
        """Echte, verkleinerte Karte mit Boden, Waenden und Startmarkern."""
        cache_key = (map_key, width, height)
        if cache_key in self._map_preview_cache:
            return self._map_preview_cache[cache_key]

        full = pygame.Surface((Config.WIDTH, Config.HEIGHT)).convert()
        self.background.draw(full, map_key)
        render_walls(full, MapGenerator(map_key, seed=7).generate(), map_key)
        surf = pygame.transform.smoothscale(full, (width, height))

        scale_x = width / Config.WIDTH
        scale_y = height / Config.HEIGHT
        for sx, sy, color in [
            (90, 90, Config.COLOR_P1),
            (Config.WIDTH - 90, 90, (255, 110, 90)),
            (90, Config.HEIGHT - 90, Config.COLOR_P2),
            (Config.WIDTH - 90, Config.HEIGHT - 90, (255, 110, 90)),
        ]:
            point = (int(sx * scale_x), int(sy * scale_y))
            add_glow(surf, *point, 12, color, 0.6)
            pygame.draw.circle(surf, color, point, 4)
        # Adlerbasis (Horde/Missionen) zur Orientierung.
        eagle_point = (
            int((Config.WIDTH // 2) * scale_x),
            int((Config.HEIGHT - 125) * scale_y),
        )
        add_glow(surf, *eagle_point, 14, Config.COLOR_EAGLE, 0.6)
        pygame.draw.circle(surf, Config.COLOR_EAGLE, eagle_point, 5)
        theme = BackgroundRenderer.THEMES.get(
            map_key, BackgroundRenderer.THEMES["classic"]
        )
        pygame.draw.rect(surf, theme["accent"], surf.get_rect(), 3, border_radius=6)

        if len(self._map_preview_cache) > 16:
            self._map_preview_cache.clear()
        self._map_preview_cache[cache_key] = surf
        return surf

    def _map_trait_chips(self, map_key):
        return {
            "classic": ("Balanced", "City", "Medium Cover"),
            "industrial": ("Wide Lanes", "Steel", "Reactor"),
            "desert": ("Flanks", "Brick Heavy", "Open Sight"),
            "arena": ("Fast", "Low Cover", "Neon"),
            "crossfire": ("4 Bases", "Hotzone", "Tactical"),
            "islands": ("Bridges", "Clusters", "Medium Cover"),
            "depot": ("New", "Containers", "Shortcuts"),
            "citadel": ("New", "Fortress", "Gates"),
            "mission_1": ("Story", "Tutorial", "Easy"),
            "mission_2": ("Story", "Convoy", "Light"),
            "mission_3": ("Story", "Finale", "Medium"),
        }.get(map_key, ("Balanced", "Arena", "Cover"))

    def _draw_trait_chips(self, labels, x, y, color) -> None:
        chip_font = self._get_font(19, True)
        cursor_x = x
        for label in labels:
            rendered = self._render_text(label.upper(), chip_font, color)
            rect = pygame.Rect(cursor_x, y, rendered.get_width() + 22, 26)
            pygame.draw.rect(self.screen, (12, 16, 30), rect, border_radius=12)
            pygame.draw.rect(self.screen, color, rect, 1, border_radius=12)
            self.screen.blit(rendered, (rect.x + 11, rect.y + 6))
            cursor_x += rect.width + 10

    def _main_menu_layout(self):
        box_width = 820
        box_height = 720
        box_x = Config.WIDTH // 2 - box_width // 2
        box_y = Config.HEIGHT // 2 - box_height // 2 - 20
        btn_width = 660
        btn_height = 78
        btn_x = Config.WIDTH // 2 - btn_width // 2
        btn_y = box_y + 205
        buttons = [
            pygame.Rect(btn_x, btn_y + i * 92, btn_width, btn_height) for i in range(3)
        ]
        toggle_y = btn_y + 3 * 92 + 22
        coop_rect = pygame.Rect(btn_x, toggle_y, 315, 66)
        difficulty_rect = pygame.Rect(btn_x + 345, toggle_y, 315, 66)
        return (
            pygame.Rect(box_x, box_y, box_width, box_height),
            buttons,
            coop_rect,
            difficulty_rect,
        )

    def _level_select_layout(self):
        """Zentrale Layoutdaten für Level-Select, damit Zeichnen und Klickflächen synchron sind."""
        box_width = 1120
        box_height = 690
        box_x = Config.WIDTH // 2 - box_width // 2
        box_y = Config.HEIGHT // 2 - box_height // 2 - 10
        preview_rect = pygame.Rect(box_x + 62, box_y + 158, 400, 260)
        cards = []
        card_w, card_h = 260, 82
        start_x = box_x + 520
        start_y = box_y + 158
        self._ensure_selected_map_for_mode()
        for i, map_key in enumerate(self._selectable_map_keys()):
            col = i % 2
            row = i // 2
            rect = pygame.Rect(start_x + col * 292, start_y + row * 104, card_w, card_h)
            cards.append((map_key, rect))
        start_rect = pygame.Rect(
            Config.WIDTH // 2 - 240, box_y + box_height - 86, 480, 62
        )
        return box_x, box_y, box_width, box_height, preview_rect, cards, start_rect

    def _overlay_buttons_for_state(self):
        restart_label = (
            "Mission neu starten"
            if self.game_mode == GameMode.MISSIONS
            else "Runde neu starten"
        )
        if self.game_state == GameState.PAUSED:
            return [
                ("Weiter spielen", "ESC / P", (80, 235, 120)),
                (restart_label, "R", (255, 215, 80)),
                ("Zum Hauptmenü", "Q", (255, 105, 105)),
            ]
        if self.game_state == GameState.GAME_OVER:
            return [
                ("Zum Hauptmenü", "Enter", (210, 215, 230)),
                (restart_label, "1", (80, 235, 120)),
                ("Modus wechseln", "2", (255, 175, 80)),
            ]
        if self.game_state == GameState.VICTORY:
            if (
                self.game_mode == GameMode.MISSIONS
                and self.selected_map != Config.MISSION_ORDER[-1]
            ):
                return [
                    ("Zum Hauptmenü", "Enter", (210, 215, 230)),
                    ("Nächste Mission", "1", (80, 235, 120)),
                    ("Mission wiederholen", "2", (255, 175, 80)),
                ]
            return [
                ("Zum Hauptmenü", "Enter", (210, 215, 230)),
                ("Noch einmal spielen", "1", (80, 235, 120)),
                ("Nächster Modus", "2", (255, 175, 80)),
            ]
        return []

    def _overlay_layout(self, buttons=None):
        buttons = buttons if buttons is not None else self._overlay_buttons_for_state()
        has_stats = self.game_state in (GameState.GAME_OVER, GameState.VICTORY)
        box_width = 700
        if not buttons:
            box_height = 340
        elif has_stats:
            box_height = 640
        else:
            box_height = 520
        box_x = Config.WIDTH // 2 - box_width // 2
        box_y = Config.HEIGHT // 2 - box_height // 2
        btn_width = 440
        btn_height = 58
        btn_x = Config.WIDTH // 2 - btn_width // 2
        btn_y = box_y + (336 if has_stats else 196)
        button_rects = [
            pygame.Rect(btn_x, btn_y + i * 72, btn_width, btn_height)
            for i in range(len(buttons))
        ]
        return pygame.Rect(box_x, box_y, box_width, box_height), button_rects

    def _activate_overlay_button(self, index: int) -> None:
        buttons = self._overlay_buttons_for_state()
        if not buttons:
            return
        index = max(0, min(index, len(buttons) - 1))
        self.overlay_button_index = index

        if self.game_state == GameState.PAUSED:
            if index == 0:
                self.game_state = GameState.PLAYING
            elif index == 1:
                self.reset_game(self.game_mode, self.selected_map)
                self.game_state = GameState.PLAYING
            elif index == 2:
                self.sound_manager.stop_music()
                self.game_state = GameState.MAIN_MENU
            return

        if self.game_state in (GameState.GAME_OVER, GameState.VICTORY):
            if index == 0:
                self.sound_manager.stop_music()
                self.game_state = GameState.MAIN_MENU
            elif index == 1:
                if (
                    self.game_state == GameState.VICTORY
                    and self.game_mode == GameMode.MISSIONS
                    and self.selected_map != Config.MISSION_ORDER[-1]
                ):
                    self.selected_map = Config.MISSION_ORDER[
                        Config.MISSION_ORDER.index(self.selected_map) + 1
                    ]
                self.reset_game(self.game_mode, self.selected_map)
                self.game_state = GameState.PLAYING
            elif index == 2:
                if (
                    self.game_state == GameState.VICTORY
                    and self.game_mode == GameMode.MISSIONS
                    and self.selected_map != Config.MISSION_ORDER[-1]
                ):
                    self.reset_game(self.game_mode, self.selected_map)
                else:
                    modes = [GameMode.FFA, GameMode.HORDE, GameMode.MISSIONS]
                    self.game_mode = modes[
                        (modes.index(self.game_mode) + 1) % len(modes)
                    ]
                    self._ensure_selected_map_for_mode()
                    self.reset_game(self.game_mode, self.selected_map)
                self.game_state = GameState.PLAYING

            if index in (1, 2):
                self.sound_manager.play_music()

    def _handle_overlay_click(self, pos) -> None:
        """Behandelt Maus- und Touch-Klicks in Overlay-Menüs."""
        for i, btn_rect in enumerate(self._overlay_layout()[1]):
            if btn_rect.collidepoint(pos):
                self._activate_overlay_button(i)
                return

    def _handle_menu_mouse_click(self, pos) -> None:
        """Behandelt Maus- und Touch-Klicks im Hauptmenü und in der Levelauswahl."""
        if self.game_state == GameState.MAIN_MENU:
            _, buttons, coop_rect, difficulty_rect = self._main_menu_layout()
            for i, btn_rect in enumerate(buttons):
                if btn_rect.collidepoint(pos):
                    self._activate_main_menu_index(i)
                    return
            if coop_rect.collidepoint(pos):
                self.coop_enabled = not self.coop_enabled
                return
            if difficulty_rect.collidepoint(pos):
                self._cycle_difficulty()
                return

        elif self.game_state == GameState.LEVEL_SELECT:
            _, _, _, _, _, cards, start_rect = self._level_select_layout()
            for map_key, btn_rect in cards:
                if btn_rect.collidepoint(pos):
                    self.selected_map = map_key
                    self._start_game()
                    return
            if start_rect.collidepoint(pos):
                self._start_game()
                return

    def _handle_menu_pointer_motion(self, pos) -> None:
        """Aktualisiert Fokus/Hover für Maus- und Touch-Bewegungen."""
        if self.game_state == GameState.MAIN_MENU:
            _, buttons, _, _ = self._main_menu_layout()
            for i, rect in enumerate(buttons):
                if rect.collidepoint(pos):
                    self.main_menu_index = i
                    return
        elif self.game_state == GameState.LEVEL_SELECT:
            self._handle_level_select_mouse_motion(pos)

    def _handle_overlay_mouse_motion(self, pos) -> None:
        """Aktualisiert den Tastatur-Fokus passend zum Maus-/Touch-Hover."""
        for i, rect in enumerate(self._overlay_layout()[1]):
            if rect.collidepoint(pos):
                self.overlay_button_index = i
                return

    def _handle_level_select_mouse_motion(self, pos) -> None:
        """Aktualisiert selected_map beim Überfahren der Map-Buttons mit Maus oder Touch."""
        for map_key, btn_rect in self._level_select_layout()[5]:
            if btn_rect.collidepoint(pos):
                self.selected_map = map_key
                return

    def _title_surface(self, text, size):
        """Metallisch verlaufender Titel mit dunkler Kontur (gecacht)."""
        key = (text, size)
        cached = self._title_cache.get(key)
        if cached is not None:
            return cached
        font = self._get_font(size, True)
        base = font.render(text, True, (255, 255, 255))
        width, height = base.get_size()
        tinted = _cached_gradient(width, height, (255, 240, 150), (255, 138, 36)).copy()
        tinted.blit(base, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        outline = font.render(text, True, (48, 26, 8))
        result = pygame.Surface((width + 10, height + 12), pygame.SRCALPHA)
        for dx, dy in (
            (0, 0),
            (5, 0),
            (10, 0),
            (0, 5),
            (10, 5),
            (0, 10),
            (5, 10),
            (10, 10),
        ):
            result.blit(outline, (dx, dy + 1))
        result.blit(tinted, (5, 5))
        self._title_cache[key] = result
        return result

    def _draw_main_menu(self) -> None:
        """Hauptmenü nach UI-Best-Practices: klare Hierarchie, großer Fokus, keine Textüberlappung."""
        tick = pygame.time.get_ticks() / 1000
        mouse_pos = pygame.mouse.get_pos()
        panel_rect, buttons_rects, coop_rect, difficulty_rect = self._main_menu_layout()
        self._draw_gradient_background(tick)
        self._draw_menu_panel(panel_rect)

        title = self._title_surface("PYTANK", 92)
        title_rect = title.get_rect(center=(panel_rect.centerx, panel_rect.y + 80))
        add_glow(
            self.screen,
            title_rect.centerx,
            title_rect.centery,
            200,
            (255, 170, 60),
            0.16 + 0.05 * math.sin(tick * 2),
        )
        self.screen.blit(title, title_rect)
        self._draw_text_in_rect(
            f"TANK BATTLE ARENA  •  v{VERSION}",
            (panel_rect.x + 40, panel_rect.y + 136, panel_rect.width - 80, 30),
            font_size=24,
            color=(178, 188, 232),
            bold=True,
            shadow=False,
        )
        self._draw_text_in_rect(
            "Spielmodus wählen",
            (panel_rect.x + 40, panel_rect.y + 170, panel_rect.width - 80, 30),
            font_size=26,
            color=(235, 238, 255),
            bold=True,
            shadow=False,
        )

        mode_buttons = [
            (
                "Free For All",
                "Solo: jeder gegen jeden  •  Co-op: 2er-Teams",
                "1",
                (70, 240, 120),
            ),
            (
                "Horde",
                "Zehn Wellen überleben - solo oder gemeinsam",
                "2",
                (255, 176, 55),
            ),
            (
                "Missionen",
                "3 Comic-Tutorial-Quests mit eigenen Maps",
                "3",
                (75, 205, 255),
            ),
        ]
        for i, (title_text, subtitle, key, color) in enumerate(mode_buttons):
            rect = buttons_rects[i]
            self._draw_card_button(
                rect,
                title_text,
                subtitle,
                key,
                color,
                selected=(i == self.main_menu_index),
                hovered=rect.collidepoint(mouse_pos),
            )

        # Co-op und Schwierigkeit sind bewusste Add-ons, keine eigenen Spielmodi.
        coop_color = (80, 235, 120) if self.coop_enabled else (170, 180, 210)
        self._draw_card_button(
            coop_rect,
            "Co-op Add-on",
            self._coop_label(),
            "C",
            coop_color,
            selected=self.coop_enabled,
            hovered=coop_rect.collidepoint(mouse_pos),
        )
        diff_subtitle = (
            "Missionen nutzen Story-Schwierigkeit"
            if self.main_menu_index == 2
            else Difficulty.LABELS[self.difficulty]
        )
        self._draw_card_button(
            difficulty_rect,
            "KI-Schwierigkeit",
            diff_subtitle,
            "D",
            (255, 210, 85),
            selected=False,
            hovered=difficulty_rect.collidepoint(mouse_pos),
        )

        hint_rect = pygame.Rect(
            panel_rect.x + 50, panel_rect.bottom - 70, panel_rect.width - 100, 40
        )
        self._draw_text_in_rect(
            "↑/↓ oder W/S: Modus  •  C: Co-op  •  D: KI-Stufe  •  Enter: Auswahl",
            hint_rect,
            font_size=23,
            color=(168, 176, 214),
            shadow=False,
        )

        footer_font = self._get_font(20)
        footer = self._render_text(
            "F11 / F = Vollbild  •  ESC = Beenden", footer_font, (182, 190, 222)
        )
        self.screen.blit(
            footer,
            (Config.WIDTH // 2 - footer.get_width() // 2, panel_rect.bottom + 22),
        )

    def _draw_level_select(self) -> None:
        """Map-Auswahl mit großen Touch-Zielen, Tastatur-Fokus und überlappungsfreien Texten."""
        tick = pygame.time.get_ticks() / 1000
        mouse_pos = pygame.mouse.get_pos()
        box_x, box_y, box_width, box_height, preview_rect, cards, start_rect = (
            self._level_select_layout()
        )
        panel_rect = pygame.Rect(box_x, box_y, box_width, box_height)
        self._draw_gradient_background(tick, base=(7, 10, 25), accent=(24, 42, 76))

        self._draw_menu_panel(panel_rect, (105, 125, 205))

        title = (
            "MISSION AUSWÄHLEN"
            if self.game_mode == GameMode.MISSIONS
            else "MAP AUSWÄHLEN"
        )
        self._draw_text_in_rect(
            title,
            (box_x + 50, box_y + 30, box_width - 100, 60),
            font_size=58,
            bold=True,
            color=(255, 220, 55),
        )
        diff_label = (
            "Story"
            if self.game_mode == GameMode.MISSIONS
            else Difficulty.LABELS[self.difficulty]
        )
        header = f"{self._mode_label()}  •  {self._coop_label()}  •  Schwierigkeit: {diff_label}  •  C/D umschalten  •  ESC zurück"
        self._draw_text_in_rect(
            header,
            (box_x + 50, box_y + 92, box_width - 100, 32),
            font_size=24,
            color=(168, 178, 224),
            shadow=False,
        )

        preview_panel = pygame.Rect(
            preview_rect.x - 12,
            preview_rect.y - 36,
            preview_rect.width + 24,
            preview_rect.height + 156,
        )
        pygame.draw.rect(self.screen, (9, 12, 24), preview_panel, border_radius=14)
        pygame.draw.rect(self.screen, (74, 88, 140), preview_panel, 2, border_radius=14)
        self._draw_text_in_rect(
            "Taktische Vorschau",
            (preview_panel.x + 18, preview_panel.y + 6, preview_panel.width - 36, 24),
            font_size=24,
            color=(180, 190, 235),
            bold=True,
            shadow=False,
        )

        map_conf = Config.MAPS[self.selected_map]
        accent = map_conf.get("color", (255, 215, 0))
        self.screen.blit(
            self._map_preview_surface(
                self.selected_map, preview_rect.width, preview_rect.height
            ),
            preview_rect.topleft,
        )
        pygame.draw.rect(self.screen, accent, preview_rect, 4, border_radius=6)
        self._draw_text_in_rect(
            map_conf["name"],
            (
                preview_panel.x + 22,
                preview_rect.bottom + 18,
                preview_panel.width - 44,
                34,
            ),
            font_size=32,
            color=accent,
            bold=True,
            align="left",
        )
        self._draw_text_in_rect(
            map_conf.get("desc", ""),
            (
                preview_panel.x + 22,
                preview_rect.bottom + 54,
                preview_panel.width - 44,
                28,
            ),
            font_size=23,
            color=(205, 210, 236),
            align="left",
            shadow=False,
        )
        self._draw_trait_chips(
            self._map_trait_chips(self.selected_map),
            preview_panel.x + 22,
            preview_rect.bottom + 88,
            accent,
        )

        for i, (map_key, rect) in enumerate(cards):
            conf = Config.MAPS[map_key]
            color = conf.get("color", (180, 180, 220))
            selected = map_key == self.selected_map
            hovered = rect.collidepoint(mouse_pos)
            self._draw_card_button(
                rect,
                conf["name"],
                conf.get("desc", ""),
                str(i + 1),
                color,
                selected=selected,
                hovered=hovered,
            )

        start_hover = start_rect.collidepoint(mouse_pos)
        start_color = (255, 226, 65)
        pygame.draw.rect(
            self.screen,
            (72, 64, 22) if start_hover else (43, 39, 18),
            start_rect,
            border_radius=14,
        )
        pygame.draw.rect(self.screen, start_color, start_rect, 4, border_radius=14)
        start_text = (
            "MISSION STARTEN"
            if self.game_mode == GameMode.MISSIONS
            else "SPIEL STARTEN"
        )
        self._draw_text_in_rect(
            start_text,
            start_rect.inflate(-28, -10),
            font_size=34,
            color=(255, 255, 255),
            bold=True,
        )

        footer_font = self._get_font(20)
        footer = self._render_text(
            "F11 / F Vollbild  •  Hover Vorschau  •  Klick/Tap Start  •  C Co-op",
            footer_font,
            (152, 162, 198),
        )
        self.screen.blit(
            footer,
            (Config.WIDTH // 2 - footer.get_width() // 2, box_y + box_height + 24),
        )

        # Vorschauen vorwaermen (eine pro Frame), damit Hovern nicht ruckelt.
        for map_key in self._selectable_map_keys():
            if (
                map_key,
                preview_rect.width,
                preview_rect.height,
            ) not in self._map_preview_cache:
                self._map_preview_surface(
                    map_key, preview_rect.width, preview_rect.height
                )
                break

    def _draw_game(self) -> None:
        """Zeichnet Gameplay (Welt auf Zwischenfläche, damit Screen-Shake wirkt)"""
        world = self.world_surface

        # Boden, Decals und Waende sind fast immer statisch. Nach einer
        # zerstoerten Wand wird nur neu zusammengesetzt; der Boden selbst ist
        # pro Karte gecacht.
        if self._world_base_dirty:
            self._rebuild_world_base()
        for tank in [p for p in self.players if p.alive] + self.enemies:
            self._update_tracks(tank)
        world.blit(self._world_base_surface, (0, 0))

        if self.eagle:
            self.eagle.draw_adler(world)

        # Spawn-Vorwarnungen (Horde): pulsierende Marker vor dem Gegner-Erscheinen.
        if self.wave_manager:
            self._draw_spawn_markers(world, self.wave_manager.pending_spawns)

        for powerup in self.powerups:
            powerup.draw(world)

        # Eliminierte Co-op-Spieler bleiben nur im HUD sichtbar.
        for player in self.players:
            if player.alive:
                player.draw_tank(world)
        for enemy in self.enemies:
            enemy.draw(world)
        for bullet in self.bullets:
            bullet.draw_with_trail(world)
        for particle in self.particles:
            particle.draw(world)
        for effect in self.effects:
            effect.draw(world)

        # Lebensleisten und Popups liegen ueber allen Effekten.
        for player in self.players:
            if player.alive:
                player.draw_health_bar(world)
        for enemy in self.enemies:
            enemy.draw_health_bar(world)
        for popup in self.popups:
            popup.draw(world)

        if self.screen_shake > 0:
            magnitude = min(12, self.screen_shake)
            offset = (
                self._visual_rng.randint(-magnitude, magnitude),
                self._visual_rng.randint(-magnitude, magnitude),
            )
            self.screen.fill((6, 8, 14))
        else:
            offset = (0, 0)
        self.screen.blit(world, offset)

        self._draw_low_hp_warning()
        self._compose_hud()
        self._draw_announcement()

        if (
            self.game_mode == GameMode.MISSIONS
            and self.mission_intro_frames > 0
            and self.game_state == GameState.PLAYING
        ):
            self._draw_mission_story_panel()

    def _compose_hud(self) -> None:
        """Zeichnet das HUD auf eine eigene Ebene und blendet Panels aus,
        unter denen gerade ein Panzer oder Powerup steht."""
        hud = self._hud_layer
        hud.fill((0, 0, 0, 0))
        screen = self.screen
        self.screen = hud
        self._hud_regions = []
        try:
            self._draw_ui()
        finally:
            self.screen = screen
            regions, self._hud_regions = self._hud_regions, None
        occupants = [player.rect for player in self.players if player.alive]
        occupants.extend(enemy.rect for enemy in self.enemies)
        occupants.extend(powerup.hitbox for powerup in self.powerups)
        for region in regions:
            covered = region.collidelist(occupants) != -1
            hud.set_alpha(80 if covered else None)
            screen.blit(hud, region.topleft, area=region)
        hud.set_alpha(None)

    def _announce(self, title, subtitle, color, frames=150) -> None:
        """Grosse, kurzlebige Einblendung (Welle, Boss, Missionsstart)."""
        self.announcement = (title, subtitle, color)
        self.announcement_frames = frames
        self._announcement_total = frames

    def _draw_announcement(self) -> None:
        if not self.announcement or self.announcement_frames <= 0:
            return
        title, subtitle, color = self.announcement
        total = max(1, getattr(self, "_announcement_total", 150))
        progress = 1 - self.announcement_frames / total
        alpha = min(1.0, progress * 6, self.announcement_frames / 35)
        center_y = 250
        add_glow(
            self.screen,
            Config.WIDTH // 2,
            center_y,
            260,
            color,
            0.22 * alpha,
        )
        title_surface = self._title_surface(title, 72)
        subtitle_font = self._get_font(28, True)
        subtitle_surface = self._render_text(subtitle, subtitle_font, (235, 238, 255))
        slide = int((1 - min(1.0, progress * 5)) * 80)
        for surface, y in (
            (title_surface, center_y - 18),
            (subtitle_surface, center_y + 42),
        ):
            surface.set_alpha(int(255 * alpha))
            self.screen.blit(
                surface, surface.get_rect(center=(Config.WIDTH // 2 + slide, y))
            )
            surface.set_alpha(None)

    def _draw_mission_story_panel(self) -> None:
        """Comic-artige Textbox für Missionsbriefings (Text, kein Ton)."""
        self.screen.fill((145, 145, 145), special_flags=pygame.BLEND_RGB_MULT)
        panel = pygame.Rect(170, Config.HEIGHT - 245, Config.WIDTH - 340, 155)
        shadow = panel.move(6, 6)
        pygame.draw.rect(self.screen, (0, 0, 0), shadow, border_radius=18)
        pygame.draw.rect(self.screen, (248, 238, 200), panel, border_radius=18)
        pygame.draw.rect(self.screen, (35, 28, 22), panel, 4, border_radius=18)

        # Kleines Commander-Portrait im 2D-Comic-Stil.
        portrait = pygame.Rect(panel.x + 22, panel.y + 24, 96, 96)
        pygame.draw.rect(self.screen, (65, 75, 95), portrait, border_radius=12)
        pygame.draw.rect(self.screen, (35, 28, 22), portrait, 3, border_radius=12)
        pygame.draw.circle(self.screen, (255, 220, 120), portrait.center, 30)
        pygame.draw.rect(
            self.screen,
            (85, 120, 190),
            (portrait.x + 24, portrait.y + 62, 48, 30),
            border_radius=8,
        )
        pygame.draw.line(
            self.screen,
            (35, 28, 22),
            (portrait.x + 30, portrait.y + 42),
            (portrait.x + 66, portrait.y + 42),
            3,
        )

        font = self._get_font(28, True)
        text_color = (35, 28, 22)
        words = self.mission_intro_text.split()
        lines = []
        current = ""
        max_width = panel.width - 160
        for word in words:
            candidate = f"{current} {word}".strip()
            if font.size(candidate)[0] <= max_width:
                current = candidate
            else:
                if current:
                    lines.append(current)
                current = word
        if current:
            lines.append(current)

        y = panel.y + 22
        for line in lines[:3]:
            rendered = self._render_text(line, font, text_color)
            self.screen.blit(rendered, (panel.x + 140, y))
            y += 30
        self._draw_text_in_rect(
            "ENTER / LEERTASTE / KLICK / TOUCH: Briefing schließen",
            (panel.x + 140, panel.bottom - 34, panel.width - 166, 22),
            font_size=17,
            color=(92, 70, 42),
            bold=True,
            align="left",
            shadow=False,
        )

    def _draw_glass_panel(
        self, rect, border_color=(92, 112, 180), fill=(8, 12, 24, 158), radius=14
    ) -> None:
        """Sauberes HUD-Panel mit transparenter Füllung, Rand und Top-Highlight."""
        rect = pygame.Rect(rect)
        panel = cached_panel_sprite(
            rect.width,
            rect.height,
            tuple(border_color),
            tuple(fill),
            radius,
        )
        self.screen.blit(panel, rect.topleft)
        regions = getattr(self, "_hud_regions", None)
        if regions is not None:
            regions.append(rect.inflate(4, 4))

    def _draw_meter(self, rect, ratio, color, back=(24, 28, 43), label=None) -> None:
        """Kompakter Progress-/Health-Balken; Labels nur bei ausreichender Hoehe."""
        rect = pygame.Rect(rect)
        ratio = max(0.0, min(1.0, ratio))
        radius = min(5, rect.height // 2)
        pygame.draw.rect(self.screen, back, rect, border_radius=radius)
        fill_rect = pygame.Rect(rect.x, rect.y, int(rect.width * ratio), rect.height)
        if fill_rect.width > 0:
            pygame.draw.rect(self.screen, color, fill_rect, border_radius=radius)
            pygame.draw.line(
                self.screen,
                lighten(color, 80),
                (fill_rect.x + radius, fill_rect.y + 1),
                (fill_rect.right - radius, fill_rect.y + 1),
            )
        pygame.draw.rect(self.screen, (96, 108, 150), rect, 1, border_radius=radius)
        if label and rect.height >= 16:
            font = self._get_font(15, True)
            rendered = self._render_text(label, font, (236, 239, 255))
            self.screen.blit(
                rendered,
                (
                    rect.centerx - rendered.get_width() // 2,
                    rect.centery - rendered.get_height() // 2,
                ),
            )

    def _draw_spawn_markers(self, surface, pending) -> None:
        """Pulsierende Vorwarnung an kommenden Gegner-Spawn-Punkten."""
        if not pending:
            return
        tick = pygame.time.get_ticks() / 1000
        gs = Config.GRID_SIZE
        for ps in pending:
            cx = int(ps["x"]) + (gs - 10) // 2
            cy = int(ps["y"]) + (gs - 10) // 2
            progress = 1.0 - (ps["timer"] / max(1, ps["max_timer"]))
            pulse = 0.5 + 0.5 * math.sin(tick * 14)
            add_glow(surface, cx, cy, 46, (255, 60, 50), 0.2 + 0.25 * progress)
            outer = int(gs * 1.1)
            cur_r = max(6, int(outer * (1.0 - progress) + 6))
            cur_r -= cur_r % 3
            ring = _additive_ring(cur_r, (255, 70, 60), _quantize(0.5 + 0.5 * pulse, 8))
            surface.blit(
                ring,
                ring.get_rect(center=(cx, cy)),
                special_flags=pygame.BLEND_RGB_ADD,
            )
            arm = cur_r + 6
            marker_color = (255, 120, 100)
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                pygame.draw.line(
                    surface,
                    marker_color,
                    (cx + dx * arm, cy + dy * arm),
                    (cx + dx * (arm - 8), cy + dy * (arm - 8)),
                    2,
                )

    def _draw_low_hp_warning(self) -> None:
        """Pulsierender roter Randschleier bei kritischer Panzerung."""
        if not any(
            p.health > 0 and p.health <= 2 and p.lives > 0 for p in self.players
        ):
            return
        tick = pygame.time.get_ticks() / 1000
        pulse = 0.5 + 0.5 * math.sin(tick * 6)
        overlay = _danger_vignette()
        overlay.set_alpha(int(110 + 120 * pulse))
        self.screen.blit(overlay, (0, 0))
        overlay.set_alpha(None)

    def _draw_status_chips(self, chips, x, y, max_width) -> None:
        """Kompakte Status-Chips; was nicht passt, wird weggelassen statt zu ueberlaufen."""
        font = self._get_font(14, True)
        cursor = x
        for text, color in chips:
            rendered = self._render_text(text, font, color)
            width = rendered.get_width() + 14
            if cursor + width > x + max_width:
                break
            chip = pygame.Rect(cursor, y, width, 18)
            pygame.draw.rect(self.screen, (10, 14, 26), chip, border_radius=9)
            pygame.draw.rect(self.screen, darken(color, 40), chip, 1, border_radius=9)
            self.screen.blit(rendered, (chip.x + 7, chip.y + 1))
            cursor += width + 6

    def _draw_player_card(self, card, player) -> None:
        pygame.draw.rect(self.screen, (13, 17, 31), card, border_radius=11)
        pygame.draw.rect(
            self.screen,
            player.color if player.alive else (80, 84, 100),
            card,
            2,
            border_radius=11,
        )
        badge_center = (card.x + 26, card.y + 26)
        pygame.draw.circle(self.screen, darken(player.color, 120), badge_center, 17)
        pygame.draw.circle(self.screen, player.color, badge_center, 17, 2)
        self._draw_text_in_rect(
            f"P{player.player_id}",
            (badge_center[0] - 14, badge_center[1] - 11, 28, 22),
            font_size=19,
            color=lighten(player.color, 40),
            bold=True,
            shadow=False,
        )
        self._draw_text_in_rect(
            player.display_name,
            (card.x + 52, card.y + 7, 118, 20),
            font_size=18,
            color=(236, 239, 255),
            bold=True,
            align="left",
            shadow=False,
        )
        self._draw_text_in_rect(
            f"{player.score:05d}",
            (card.right - 106, card.y + 6, 94, 22),
            font_size=21,
            color=(255, 225, 110),
            bold=True,
            align="right",
            shadow=False,
        )

        hp_ratio = max(0.0, player.health / max(1, Config.MAX_LIVES * 2))
        hp_color = (
            (90, 235, 120)
            if hp_ratio > 0.5
            else (255, 200, 70)
            if hp_ratio > 0.25
            else (255, 80, 80)
        )
        bar = pygame.Rect(card.x + 52, card.y + 32, 138, 11)
        self._draw_meter(bar, hp_ratio, hp_color)
        for index in range(1, Config.MAX_LIVES * 2):
            x = bar.x + bar.width * index // (Config.MAX_LIVES * 2)
            pygame.draw.line(
                self.screen, (13, 17, 31), (x, bar.y + 1), (x, bar.bottom - 2)
            )

        # Leben als kleine Panzer-Silhouetten.
        for index in range(Config.MAX_LIVES):
            icon = pygame.Rect(card.x + 202 + index * 30, card.y + 31, 22, 14)
            filled = index < player.lives
            body = player.color if filled else (54, 58, 76)
            pygame.draw.rect(self.screen, darken(body, 70), icon, border_radius=3)
            pygame.draw.rect(self.screen, body, icon.inflate(-4, -6), border_radius=2)
            pygame.draw.line(
                self.screen,
                body,
                (icon.centerx, icon.centery),
                (icon.right + 5, icon.centery),
                3,
            )

        chips = []
        if not player.alive:
            chips.append(("K.O.", (255, 110, 110)))
        else:
            if player.shield_charges > 0:
                chips.append((f"SCHILD {player.shield_charges}", (120, 235, 255)))
            if player.double_shot_active:
                seconds = math.ceil(player.double_shot_timer / Config.FPS)
                chips.append((f"2x {seconds}s", (255, 205, 90)))
            if player.invulnerable:
                chips.append(("SCHUTZ", (255, 245, 180)))
            if not chips:
                chips.append(("BEREIT", (150, 162, 205)))
        self._draw_status_chips(chips, card.x + 52, card.y + 49, card.width - 64)

    def _draw_ui(self) -> None:
        """Aufgeräumtes Gameplay-HUD: klare Hierarchie, keine Text-Überlappungen."""
        accent = Config.MAPS.get(self.selected_map, Config.MAPS["classic"]).get(
            "color", (255, 220, 60)
        )
        total_score = sum(p.score for p in self.players)
        elapsed = self.game_time // Config.FPS
        if self.time_limit:
            time_remaining = max(0, self.time_limit - elapsed)
            time_label = "Zeit"
            time_value = f"{time_remaining // 60}:{time_remaining % 60:02d}"
            time_ratio = time_remaining / max(1, self.time_limit)
            time_color = (255, 225, 90) if time_remaining > 60 else (255, 95, 95)
        else:
            time_label = "Dauer"
            time_value = f"{elapsed // 60}:{elapsed % 60:02d}"
            time_ratio = 1.0
            time_color = (120, 200, 255)

        # === ZENTRALES OBJECTIVE-RIBBON ===
        objective_panel = pygame.Rect(Config.WIDTH // 2 - 360, 18, 720, 92)
        self._draw_glass_panel(
            objective_panel, border_color=accent, fill=(7, 10, 22, 176), radius=16
        )
        if self.wave_manager:
            objective = "HORDEN-VERTEIDIGUNG"
            if self.wave_manager.is_boss_wave:
                objective = "BOSSWELLE"
            pending = self.wave_manager.enemies_to_spawn + len(
                self.wave_manager.pending_spawns
            )
            detail = (
                f"Welle {self.wave_manager.current_wave}/{self.wave_manager.total_waves}"
                f"   •   Gegner aktiv {len(self.enemies)}   •   im Anmarsch {pending}"
            )
            progress = self.wave_manager.current_wave / max(
                1, self.wave_manager.total_waves
            )
        elif self.game_mode == GameMode.FFA:
            alive = len([p for p in self.players if p.alive]) + len(self.enemies)
            objective = "FREIES GEFECHT"
            detail = f"Letztes Team gewinnt   •   Panzer aktiv {alive}   •   {self._coop_label()}"
            progress = max(
                0.0,
                1.0
                - len(self.enemies)
                / max(1, Config.FFA_TOTAL_TANKS - len(self.players)),
            )
        else:
            mission_data = Config.MISSION_DATA.get(
                self.selected_map, Config.MISSION_DATA["mission_1"]
            )
            total_enemies = max(1, len(mission_data["enemies"]))
            objective = mission_data["title"].upper()
            detail = f"{mission_data['difficulty'].capitalize()}   •   Gegner übrig {len(self.enemies)}   •   {self._coop_label()}"
            progress = max(0.0, 1.0 - len(self.enemies) / total_enemies)

        self._draw_text_in_rect(
            objective,
            (
                objective_panel.x + 24,
                objective_panel.y + 10,
                objective_panel.width - 48,
                30,
            ),
            font_size=30,
            color=(255, 255, 255),
            bold=True,
            shadow=False,
        )
        self._draw_text_in_rect(
            detail,
            (
                objective_panel.x + 24,
                objective_panel.y + 42,
                objective_panel.width - 48,
                22,
            ),
            font_size=20,
            color=(190, 202, 242),
            shadow=False,
        )
        meter = pygame.Rect(
            objective_panel.x + 24,
            objective_panel.bottom - 22,
            objective_panel.width - 110,
            10,
        )
        self._draw_meter(meter, progress, accent)
        self._draw_text_in_rect(
            f"{round(progress * 100)}%",
            (meter.right + 10, meter.y - 6, 62, 22),
            font_size=18,
            color=accent,
            bold=True,
            align="right",
            shadow=False,
        )

        # === LINKES TEAM-PANEL ===
        player_panel = pygame.Rect(18, 18, 318, 50 + max(1, len(self.players)) * 80)
        self._draw_glass_panel(
            player_panel, border_color=(92, 128, 210), fill=(7, 10, 22, 168), radius=14
        )
        header_font = self._get_font(20, True)
        self.screen.blit(
            self._render_text("TEAM", header_font, (190, 202, 245)),
            (player_panel.x + 16, player_panel.y + 12),
        )
        self._draw_text_in_rect(
            f"{total_score:06d}",
            (player_panel.right - 150, player_panel.y + 8, 134, 30),
            font_size=28,
            color=(255, 225, 110),
            bold=True,
            align="right",
            shadow=False,
        )
        card_y = player_panel.y + 44
        for player in self.players:
            self._draw_player_card(
                pygame.Rect(player_panel.x + 10, card_y, player_panel.width - 20, 72),
                player,
            )
            card_y += 80

        # === RECHTES TAKTIK-PANEL ===
        tactical = pygame.Rect(Config.WIDTH - 330, 18, 312, 196)
        self._draw_glass_panel(
            tactical, border_color=accent, fill=(7, 10, 22, 168), radius=14
        )
        self.screen.blit(
            self._render_text("TAKTIK", header_font, (190, 202, 245)),
            (tactical.x + 16, tactical.y + 12),
        )
        row_font = self._get_font(17, True)
        rows = [
            ("KARTE", Config.MAPS[self.selected_map]["name"]),
            ("MODUS", self._mode_label()),
            (
                "KI",
                "Story"
                if self.game_mode == GameMode.MISSIONS
                else Difficulty.LABELS[self.difficulty],
            ),
            ("GEGNER", str(len(self.enemies))),
            (time_label.upper(), time_value),
        ]
        row_y = tactical.y + 44
        for label, value in rows:
            self.screen.blit(
                self._render_text(label, row_font, (128, 142, 188)),
                (tactical.x + 16, row_y + 1),
            )
            self._draw_text_in_rect(
                value,
                (tactical.x + 104, row_y, tactical.width - 120, 22),
                font_size=19,
                min_size=13,
                color=(236, 239, 255),
                bold=True,
                align="right",
                shadow=False,
            )
            row_y += 26
        self._draw_meter(
            (tactical.x + 16, tactical.bottom - 18, tactical.width - 32, 7),
            time_ratio,
            time_color,
        )

        # === BASIS-STATUS ===
        if self.eagle:
            eagle_ok = self.eagle.state == EagleState.PROTECTED
            eagle_ratio = self.eagle.health / max(1, self.eagle.max_health)
            if not eagle_ok:
                eagle_color = Config.COLOR_ENEMY
                eagle_text = "ADLERBASIS ZERSTÖRT"
            elif eagle_ratio <= 0.4:
                eagle_color = (255, 115, 80)
                eagle_text = f"ADLERBASIS BESCHÄDIGT  •  {self.eagle.health}/{self.eagle.max_health}"
            else:
                eagle_color = Config.COLOR_EAGLE
                eagle_text = (
                    f"ADLERBASIS SICHER  •  {self.eagle.health}/{self.eagle.max_health}"
                )
            eagle_rect = pygame.Rect(18, Config.HEIGHT - 76, 440, 52)
            self._draw_glass_panel(
                eagle_rect, border_color=eagle_color, fill=(8, 10, 18, 168), radius=13
            )
            self.screen.blit(
                _eagle_icon(eagle_color), (eagle_rect.x + 10, eagle_rect.y + 6)
            )
            self._draw_text_in_rect(
                eagle_text,
                (eagle_rect.x + 60, eagle_rect.y + 6, eagle_rect.width - 76, 22),
                font_size=20,
                color=eagle_color,
                bold=True,
                align="left",
                shadow=False,
            )
            self._draw_meter(
                (eagle_rect.x + 60, eagle_rect.bottom - 17, eagle_rect.width - 78, 8),
                eagle_ratio,
                eagle_color,
            )

        strip = pygame.Rect(Config.WIDTH // 2 - 470, Config.HEIGHT - 42, 940, 30)
        self._draw_glass_panel(
            strip, border_color=(76, 86, 130), fill=(4, 6, 13, 150), radius=10
        )
        controls = "ESC/P Pause   •   WASD + Leertaste (P2: Pfeile + Enter)   •   V/C Musik   •   B/N SFX   •   M Stumm   •   F11 Vollbild"
        self._draw_text_in_rect(
            controls,
            strip.inflate(-18, -4),
            font_size=18,
            color=(154, 166, 210),
            shadow=False,
            min_size=12,
        )

        self._draw_volume_sliders()

    def _volume_slider_geometry(self):
        panel = pygame.Rect(Config.WIDTH - 286, Config.HEIGHT - 148, 268, 96)
        music_bar = pygame.Rect(panel.x + 82, panel.y + 34, 132, 10)
        sfx_bar = pygame.Rect(panel.x + 82, panel.y + 66, 132, 10)
        return panel, music_bar, sfx_bar

    def _draw_volume_bar(self, label, rect, value, color) -> None:
        font = self._get_font(17, True)
        pct_font = self._get_font(16)
        label_rendered = self._render_text(label, font, (190, 202, 245))
        self.screen.blit(label_rendered, (rect.x - 66, rect.y - 3))
        pygame.draw.rect(self.screen, (25, 29, 45), rect, border_radius=5)
        fill = pygame.Rect(rect.x, rect.y, int(rect.width * value), rect.height)
        if fill.width > 0:
            pygame.draw.rect(self.screen, color, fill, border_radius=5)
        pygame.draw.rect(self.screen, (92, 104, 150), rect, 1, border_radius=5)
        pct = self._render_text(f"{round(value * 100)}%", pct_font, (214, 220, 246))
        self.screen.blit(pct, (rect.right + 10, rect.y - 3))

    def _draw_volume_sliders(self) -> None:
        """Kompakte Audio-Controls über der unteren Kommando-Leiste."""
        panel, music_bar, sfx_bar = self._volume_slider_geometry()
        self._draw_glass_panel(
            panel, border_color=(76, 104, 160), fill=(4, 6, 13, 150), radius=12
        )
        title = self._render_text("AUDIO", self._get_font(18, True), (154, 166, 210))
        self.screen.blit(title, (panel.x + 14, panel.y + 8))
        self._draw_volume_bar(
            "MUSIK", music_bar, self.sound_manager.get_music_volume(), (95, 195, 255)
        )
        self._draw_volume_bar(
            "SFX", sfx_bar, self.sound_manager.get_sfx_volume(), (105, 245, 135)
        )

    def _handle_volume_slider_click(self, mouse_pos) -> None:
        """Behandelt Klick auf die Audio-Balken, inklusive rechter/unten Kante."""
        _panel, music_bar, sfx_bar = self._volume_slider_geometry()
        x, y = mouse_pos

        def inside(bar) -> bool:
            return bar.left <= x <= bar.right and bar.top <= y <= bar.bottom

        if inside(music_bar):
            ratio = max(0.0, min(1.0, (x - music_bar.x) / music_bar.width))
            self.sound_manager.set_music_volume(ratio)
        if inside(sfx_bar):
            ratio = max(0.0, min(1.0, (x - sfx_bar.x) / sfx_bar.width))
            self.sound_manager.set_sfx_volume(ratio)

    def _handle_volume_slider_drag(self, mouse_pos) -> None:
        """Behandelt Drag auf die Audio-Balken, inklusive rechter/unten Kante."""
        if not pygame.mouse.get_pressed()[0]:
            return
        _panel, music_bar, sfx_bar = self._volume_slider_geometry()
        x, y = mouse_pos

        def inside(bar) -> bool:
            return bar.left <= x <= bar.right and bar.top <= y <= bar.bottom

        if inside(music_bar):
            ratio = max(0.0, min(1.0, (x - music_bar.x) / music_bar.width))
            self.sound_manager.set_music_volume(ratio)
        if inside(sfx_bar):
            ratio = max(0.0, min(1.0, (x - sfx_bar.x) / sfx_bar.width))
            self.sound_manager.set_sfx_volume(ratio)

    def _draw_overlay(self, title, subtitle=None, buttons=None) -> None:
        """Einheitliches Overlay mit klarer Fokus-Anzeige und großen Touch-Zielen."""
        tick = pygame.time.get_ticks() / 1000
        buttons = buttons if buttons is not None else self._overlay_buttons_for_state()
        if buttons:
            self.overlay_button_index %= len(buttons)

        overlay = cached_fill_sprite(Config.WIDTH, Config.HEIGHT, (2, 4, 10, 176))
        self.screen.blit(overlay, (0, 0))
        if self.game_state == GameState.VICTORY:
            self._draw_confetti(tick)

        panel_rect, button_rects = self._overlay_layout(buttons)
        title_color = (255, 255, 255)
        border = (112, 128, 210)
        if "SIEG" in title:
            title_color, border = (255, 220, 55), (255, 200, 80)
        elif any(word in title for word in ("FEHL", "GESCHEITERT", "VERLOREN")):
            title_color, border = (255, 95, 95), (230, 90, 90)
        self._draw_menu_panel(panel_rect, border)

        if "SIEG" in title:
            title_surface = self._title_surface(title, 70)
            self.screen.blit(
                title_surface,
                title_surface.get_rect(center=(panel_rect.centerx, panel_rect.y + 76)),
            )
        else:
            self._draw_text_in_rect(
                title,
                (panel_rect.x + 46, panel_rect.y + 40, panel_rect.width - 92, 72),
                font_size=62,
                color=title_color,
                bold=True,
            )

        if subtitle:
            self._draw_text_in_rect(
                subtitle,
                (panel_rect.x + 50, panel_rect.y + 120, panel_rect.width - 100, 36),
                font_size=28,
                color=(214, 218, 238),
                bold=True,
                shadow=False,
                min_size=14,
            )

        if self.game_state in (GameState.GAME_OVER, GameState.VICTORY):
            self._draw_match_stats(panel_rect)

        if buttons:
            mouse_pos = pygame.mouse.get_pos()
            for i, (text, key, color) in enumerate(buttons):
                rect = button_rects[i]
                selected = i == self.overlay_button_index
                hovered = rect.collidepoint(mouse_pos)
                if selected:
                    add_glow(
                        self.screen,
                        rect.centerx,
                        rect.centery,
                        rect.width // 2,
                        color,
                        0.14,
                    )
                    top, bottom = mix((44, 42, 32), color, 0.16), (18, 18, 26)
                elif hovered:
                    top, bottom = (46, 52, 80), (22, 26, 44)
                else:
                    top, bottom = (30, 35, 58), (15, 18, 32)
                self.screen.blit(
                    _cached_gradient(rect.width, rect.height, top, bottom, 13, 245),
                    rect,
                )
                pulse = int(16 * math.sin(tick * 3.0 + i)) if selected else 0
                border_color = (
                    tuple(min(255, max(0, c + pulse)) for c in color)
                    if (selected or hovered)
                    else (80, 88, 130)
                )
                pygame.draw.rect(
                    self.screen,
                    border_color,
                    rect,
                    3 if selected else 2,
                    border_radius=13,
                )

                key_rect = pygame.Rect(rect.x + 15, rect.y + 11, 84, rect.height - 22)
                pygame.draw.rect(self.screen, (8, 11, 23), key_rect, border_radius=9)
                pygame.draw.rect(self.screen, color, key_rect, 2, border_radius=9)
                self._draw_text_in_rect(
                    key,
                    key_rect.inflate(-8, -6),
                    font_size=22,
                    color=color,
                    bold=True,
                    shadow=False,
                )
                self._draw_text_in_rect(
                    text,
                    (rect.x + 116, rect.y + 10, rect.width - 136, rect.height - 20),
                    font_size=29,
                    color=(255, 255, 255),
                    bold=True,
                    align="left",
                )

            self._draw_text_in_rect(
                "↑/↓ wählen  •  Enter/Leertaste bestätigen  •  Touch/Klick direkt",
                (panel_rect.x + 40, panel_rect.bottom - 42, panel_rect.width - 80, 26),
                font_size=20,
                color=(150, 160, 202),
                shadow=False,
            )

    def _draw_confetti(self, tick) -> None:
        """Fallendes, rotierendes Konfetti hinter dem Sieges-Panel."""
        colors = [
            (255, 215, 0),
            (255, 90, 90),
            (80, 255, 120),
            (80, 150, 255),
            (255, 255, 255),
        ]
        for index in range(48):
            speed = 60 + (index * 37) % 70
            x = (index * 131 + math.sin(tick * 1.3 + index) * 40) % Config.WIDTH
            y = (index * 97 + tick * speed) % (Config.HEIGHT + 40) - 20
            angle = tick * (2 + index % 4) + index
            half_w = 3 + index % 3
            half_h = 6
            cos_a, sin_a = math.cos(angle), math.sin(angle)
            points = [
                (x + cos_a * dx - sin_a * dy, y + sin_a * dx + cos_a * dy)
                for dx, dy in (
                    (-half_w, -half_h * abs(cos_a) - 1),
                    (half_w, -half_h * abs(cos_a) - 1),
                    (half_w, half_h * abs(cos_a) + 1),
                    (-half_w, half_h * abs(cos_a) + 1),
                )
            ]
            pygame.draw.polygon(self.screen, colors[index % len(colors)], points)

    def _match_summary(self) -> str:
        elapsed = self.game_time // Config.FPS
        duration = f"{elapsed // 60}:{elapsed % 60:02d}"
        if self.wave_manager:
            return f"Welle {self.wave_manager.current_wave}/{self.wave_manager.total_waves}   •   Dauer {duration}"
        return f"{Config.MAPS[self.selected_map]['name']}   •   Dauer {duration}"

    def _draw_match_stats(self, panel_rect) -> None:
        """Kompakte Statistik-Tabelle pro Spieler fuer Endscreens."""
        self._draw_text_in_rect(
            self._match_summary(),
            (panel_rect.x + 50, panel_rect.y + 160, panel_rect.width - 100, 24),
            font_size=20,
            color=(150, 162, 205),
            shadow=False,
        )
        players = self.players or []
        if not players:
            return
        column_width = min(260, (panel_rect.width - 80) // len(players))
        start_x = panel_rect.centerx - column_width * len(players) // 2
        label_font = self._get_font(18)
        for index, player in enumerate(players):
            stats = self.stats.get(player.player_id, self._fresh_stats())
            x = start_x + index * column_width
            box = pygame.Rect(x + 8, panel_rect.y + 192, column_width - 16, 124)
            pygame.draw.rect(self.screen, (12, 16, 30), box, border_radius=12)
            pygame.draw.rect(
                self.screen, darken(player.color, 60), box, 2, border_radius=12
            )
            self._draw_text_in_rect(
                f"SPIELER {player.player_id}",
                (box.x + 12, box.y + 6, box.width - 24, 22),
                font_size=19,
                color=player.color,
                bold=True,
                shadow=False,
            )
            accuracy = (
                f"{round(100 * stats['hits'] / stats['shots'])}%"
                if stats["shots"]
                else "-"
            )
            rows = (
                ("Punkte", str(player.score)),
                ("Abschüsse", str(stats["kills"])),
                ("Präzision", accuracy),
                ("Mauern", str(stats["bricks"])),
            )
            for row, (label, value) in enumerate(rows):
                y = box.y + 32 + row * 22
                self.screen.blit(
                    self._render_text(label, label_font, (140, 150, 190)),
                    (box.x + 14, y),
                )
                self._draw_text_in_rect(
                    value,
                    (box.right - 104, y, 90, 20),
                    font_size=18,
                    color=(236, 239, 255),
                    bold=True,
                    align="right",
                    shadow=False,
                )

    def _draw_paused(self) -> None:
        """Pause-Screen mit Tastatur-, Maus- und Touch-Bedienung."""
        self._draw_overlay(
            title="PAUSE",
            subtitle=f"{self._mode_label()}  •  {Config.MAPS[self.selected_map]['name']}",
            buttons=self._overlay_buttons_for_state(),
        )

    def _draw_gameover(self) -> None:
        """Game-Over-Screen mit modusspezifischem Titel und großen Controls."""
        titles = {
            GameMode.FFA: "GEFECHT VERLOREN",
            GameMode.HORDE: "VERTEIDIGUNG GESCHEITERT",
            GameMode.MISSIONS: "MISSION FEHLGESCHLAGEN",
        }
        subtitle = self._score_summary()
        if self.time_limit and self.game_time >= self.time_limit * Config.FPS:
            subtitle = "Die Zeit ist abgelaufen"
        self._draw_overlay(
            title=titles.get(self.game_mode, "RUN BEENDET"),
            subtitle=subtitle,
            buttons=self._overlay_buttons_for_state(),
        )
        if not self._lose_played:
            self.sound_manager.play_lose()
            self._lose_played = True

    def _draw_victory(self) -> None:
        """Victory-Screen mit Statistik und Konfetti."""
        subtitle = (
            self.mission_victory_text
            if self.game_mode == GameMode.MISSIONS and self.mission_victory_text
            else self._score_summary()
        )
        self._draw_overlay(
            title="SIEG!", subtitle=subtitle, buttons=self._overlay_buttons_for_state()
        )

        if not self._victory_played:
            self.sound_manager.play_win()
            self._victory_played = True

    def run(self) -> None:
        """Hauptschleife mit fixer Simulation und garantierter SDL-Bereinigung."""
        fixed_step = 1.0 / Config.FPS
        accumulator = 0.0
        try:
            while self.running:
                active_gameplay = (
                    self.game_state == GameState.PLAYING
                    and self.mission_intro_frames <= 0
                )
                target_fps = Config.FPS if active_gameplay else Config.IDLE_FPS
                elapsed = min(0.25, self.clock.tick(target_fps) / 1000.0)
                self.handle_events()

                if self.game_state == GameState.PLAYING:
                    accumulator += elapsed
                    updates = 0
                    while (
                        accumulator >= fixed_step
                        and updates < 5
                        and self.game_state == GameState.PLAYING
                    ):
                        self.update()
                        accumulator -= fixed_step
                        updates += 1
                    if updates == 5:
                        accumulator = 0.0
                else:
                    accumulator = 0.0

                self.draw()
        finally:
            self.sound_manager.stop_music()
            pygame.quit()


# ============================================================================
# MAIN
# ============================================================================
def main() -> None:
    game = GameManager()
    game.run()


if __name__ == "__main__":
    main()
