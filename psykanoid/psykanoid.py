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

VERSION = "1.1.0"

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
COLOR_BRICK_DAMAGED = (200, 120, 80)

PADDLE_WIDTH = 120
PADDLE_HEIGHT = 15
PADDLE_SPEED = 8
PADDLE_CORNER_RADIUS = 8

BALL_RADIUS = 8
BASE_BALL_SPEED = 7

GRID_ROWS = 6
GRID_COLS = 10
BRICK_WIDTH = 80
BRICK_HEIGHT = 25
BRICK_PADDING = 8
BRICK_OFFSET_TOP = 70
BRICK_BORDER_RADIUS = 4

MAX_LIVES = 3
MISS_PENALTY = 50
LEVEL_CLEAR_BONUS = 500
MAX_PARTICLES = 240
FX_RANDOM = random.Random()


# ============================================================================
# ZEICHEN- UND KOLLISIONSHILFEN
# ============================================================================
def lighten(color, amount):
    """Hellt eine RGB-Farbe auf."""
    return tuple(min(255, c + amount) for c in color[:3])


def darken(color, amount):
    """Dunkelt eine RGB-Farbe ab."""
    return tuple(max(0, c - amount) for c in color[:3])


@lru_cache(maxsize=160)
def _circle_sprite(radius, color, alpha=255):
    """Gecachter Kreis fuer Glows, Trails und Partikel."""
    radius = max(1, int(radius))
    rgba = (*color[:3], max(0, min(255, int(alpha))))
    surface = pygame.Surface((radius * 2 + 2, radius * 2 + 2), pygame.SRCALPHA)
    pygame.draw.circle(surface, rgba, (radius + 1, radius + 1), radius)
    return surface


@lru_cache(maxsize=8)
def _paddle_sprite(color):
    """Rendert ein komplettes Paddle nur einmal pro Farbe."""
    pad = 14
    width = PADDLE_WIDTH + pad * 2
    height = PADDLE_HEIGHT + pad * 2
    surface = pygame.Surface((width, height), pygame.SRCALPHA)
    body = pygame.Rect(pad, pad, PADDLE_WIDTH, PADDLE_HEIGHT)

    for spread, alpha in ((12, 10), (8, 18), (4, 30)):
        glow = body.inflate(spread * 2, spread * 2)
        pygame.draw.rect(
            surface,
            (*color[:3], alpha),
            glow,
            border_radius=PADDLE_CORNER_RADIUS + spread,
        )

    pygame.draw.rect(
        surface, (*color[:3], 255), body, border_radius=PADDLE_CORNER_RADIUS
    )
    pygame.draw.line(
        surface,
        (*lighten(color, 85), 220),
        (body.left + 8, body.top + 3),
        (body.right - 8, body.top + 3),
        2,
    )
    pygame.draw.line(
        surface,
        (0, 0, 0, 100),
        (body.left + 8, body.bottom - 3),
        (body.right - 8, body.bottom - 3),
        2,
    )
    pygame.draw.rect(
        surface, (*lighten(color, 55), 255), body, 2, border_radius=PADDLE_CORNER_RADIUS
    )
    return surface


@lru_cache(maxsize=8)
def _ball_sprite(color):
    """Rendert Ball und Neon-Glow einmal pro Spielerfarbe."""
    outer = BALL_RADIUS + 16
    surface = pygame.Surface((outer * 2 + 2, outer * 2 + 2), pygame.SRCALPHA)
    center = (outer + 1, outer + 1)
    for radius, alpha in (
        (BALL_RADIUS + 16, 8),
        (BALL_RADIUS + 11, 18),
        (BALL_RADIUS + 6, 38),
        (BALL_RADIUS + 3, 70),
    ):
        pygame.draw.circle(surface, (*color[:3], alpha), center, radius)
    pygame.draw.circle(surface, (*color[:3], 255), center, BALL_RADIUS)
    pygame.draw.circle(surface, WHITE, (center[0] - 3, center[1] - 3), 2)
    return surface


@lru_cache(maxsize=32)
def _brick_sprite(color, durable_marker):
    """Gecachte Grundgrafik eines Steins; individuelle Risse kommen spaeter dazu."""
    surface = pygame.Surface((BRICK_WIDTH + 5, BRICK_HEIGHT + 5), pygame.SRCALPHA)
    rect = pygame.Rect(0, 0, BRICK_WIDTH, BRICK_HEIGHT)
    pygame.draw.rect(
        surface,
        (0, 0, 0, 75),
        rect.move(3, 3),
        border_radius=BRICK_BORDER_RADIUS + 1,
    )
    pygame.draw.rect(
        surface, (*color[:3], 255), rect, border_radius=BRICK_BORDER_RADIUS
    )
    pygame.draw.line(
        surface,
        (*lighten(color, 70), 210),
        (5, 3),
        (BRICK_WIDTH - 6, 3),
        2,
    )
    pygame.draw.line(
        surface,
        (*darken(color, 90), 180),
        (5, BRICK_HEIGHT - 3),
        (BRICK_WIDTH - 6, BRICK_HEIGHT - 3),
        2,
    )
    pygame.draw.rect(
        surface, (*lighten(color, 48), 255), rect, 1, border_radius=BRICK_BORDER_RADIUS
    )
    if durable_marker:
        pygame.draw.circle(surface, WHITE, rect.center, 3)
        pygame.draw.circle(surface, darken(color, 65), rect.center, 3, 1)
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


def create_background_surface():
    """Erstellt Gradient, Sterne und Eck-Glows einmalig."""
    background = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT))
    top = (6, 7, 22)
    mid = (18, 13, 44)
    bottom = (9, 8, 26)
    for y in range(SCREEN_HEIGHT):
        t = y / (SCREEN_HEIGHT - 1)
        if t < 0.55:
            factor = t / 0.55
            color_a, color_b = top, mid
        else:
            factor = (t - 0.55) / 0.45
            color_a, color_b = mid, bottom
        color = tuple(
            int(color_a[i] + (color_b[i] - color_a[i]) * factor) for i in range(3)
        )
        pygame.draw.line(background, color, (0, y), (SCREEN_WIDTH, y))

    rng = random.Random(2000)
    for _ in range(150):
        x = rng.randrange(SCREEN_WIDTH)
        y = rng.randrange(SCREEN_HEIGHT)
        brightness = rng.randint(40, 150)
        size = 2 if rng.random() < 0.07 else 1
        pygame.draw.circle(
            background,
            (brightness, brightness, min(255, brightness + 35)),
            (x, y),
            size,
        )

    glow = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
    for center, color in (
        ((0, SCREEN_HEIGHT), COLOR_P1),
        ((SCREEN_WIDTH, SCREEN_HEIGHT), COLOR_P2),
    ):
        for radius, alpha in ((420, 9), (300, 12), (190, 16)):
            pygame.draw.circle(glow, (*color, alpha), center, radius)
    background.blit(glow, (0, 0))
    return background


# ============================================================================
# PARTIKEL UND SOUND
# ============================================================================
class Particle:
    """Ein leichtgewichtiges Explosionspartikel."""

    def __init__(self, x, y, color):
        self.x = float(x)
        self.y = float(y)
        self.dx = FX_RANDOM.uniform(-3, 3)
        self.dy = FX_RANDOM.uniform(-3, 3)
        self.life = 1.0
        self.decay = FX_RANDOM.uniform(0.02, 0.05)
        self.size = FX_RANDOM.randint(2, 5)
        self.color = color

    def update(self):
        self.x += self.dx
        self.y += self.dy
        self.dy += 0.1
        self.life -= self.decay

    def draw(self, screen):
        if self.life <= 0:
            return
        radius = max(1, int(self.size * self.life))
        alpha = max(16, min(255, int(255 * self.life)))
        alpha = max(16, (alpha // 16) * 16)
        sprite = _circle_sprite(radius, self.color, alpha)
        screen.blit(sprite, (int(self.x - radius - 1), int(self.y - radius - 1)))


class SoundManager:
    """Synthetische, gecachte SFX ohne NumPy oder externe Dateien."""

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
    def _make_beep(freq, duration, volume=0.1):
        sample_rate = pygame.mixer.get_init()[0]
        frame_count = max(1, int(sample_rate * duration))
        attack = max(1, int(sample_rate * 0.004))
        release = max(1, min(frame_count // 2, int(sample_rate * 0.025)))
        samples = array("h")

        for index in range(frame_count):
            envelope = min(1.0, index / attack)
            if index >= frame_count - release:
                envelope *= max(0.0, (frame_count - index - 1) / release)
            phase = 2 * math.pi * freq * index / sample_rate
            value = int(32767 * volume * envelope * math.sin(phase))
            samples.append(value)
        return pygame.mixer.Sound(buffer=samples)

    def _load_synth_sounds(self):
        self.sounds = {
            "paddle_hit": self._make_beep(440, 0.08),
            "brick_hit": self._make_beep(880, 0.07),
            "wall_hit": self._make_beep(220, 0.07),
            "game_over": self._make_beep(110, 0.45, 0.22),
            "life_lost": self._make_beep(150, 0.25, 0.17),
            "level_up": self._make_beep(660, 0.22, 0.14),
        }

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
        self.rect = pygame.Rect(x, SCREEN_HEIGHT - 50, PADDLE_WIDTH, PADDLE_HEIGHT)
        self.color = color
        self.player_num = player_num
        self.speed = PADDLE_SPEED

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

    def draw(self, screen):
        sprite = _paddle_sprite(self.color)
        screen.blit(sprite, (self.rect.x - 14, self.rect.y - 14))


class Ball:
    def __init__(self, x, y, color, player_num):
        self.color = color
        self.player_num = player_num  # letzter Treffer / Score-Zuordnung
        self.life_owner = player_num  # unveraenderlicher Besitzer des Lebens
        self.radius = BALL_RADIUS
        self.trail = deque(maxlen=8)
        self.active = True
        self.base_speed = BASE_BALL_SPEED
        self.reset(x, y)

    def reset(self, x, y):
        self.x = float(x)
        self.y = float(y)
        self.trail.clear()
        self.launched = False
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
        if not self.launched and paddle:
            self.x = float(paddle.rect.centerx)
            self.y = float(paddle.rect.top - self.radius)
            return

        self.trail.append((self.x, self.y))
        self.x += self.dx
        self.y += self.dy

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
            radius = max(1, int(self.radius * 0.55 * ratio))
            alpha = max(16, int(80 * ratio))
            alpha = max(16, (alpha // 16) * 16)
            trail_sprite = _circle_sprite(radius, self.color, alpha)
            screen.blit(
                trail_sprite,
                (int(trail_x - radius - 1), int(trail_y - radius - 1)),
            )

        sprite = _ball_sprite(self.color)
        outer = BALL_RADIUS + 16
        screen.blit(sprite, (int(self.x - outer - 1), int(self.y - outer - 1)))


class Brick:
    def __init__(self, x, y, color):
        self.rect = pygame.Rect(x, y, BRICK_WIDTH, BRICK_HEIGHT)
        self.base_color = color
        self.max_hits = 2 if random.random() < 0.3 else 1
        self.hits = 0

        rng = random.Random(x * 31 + y * 17)
        center = (BRICK_WIDTH // 2, BRICK_HEIGHT // 2)
        self._cracks = []
        for _ in range(3):
            endpoint = (
                rng.randint(8, BRICK_WIDTH - 8),
                rng.randint(3, BRICK_HEIGHT - 3),
            )
            self._cracks.append((center, endpoint))

    def hit(self):
        self.hits += 1
        return self.hits >= self.max_hits

    def draw(self, screen):
        damaged = self.hits > 0 and self.max_hits == 2
        current_color = COLOR_BRICK_DAMAGED if damaged else self.base_color
        screen.blit(
            _brick_sprite(current_color, self.max_hits == 2 and not damaged),
            self.rect.topleft,
        )

        if damaged:
            crack_color = darken(current_color, 100)
            for (start_x, start_y), (end_x, end_y) in self._cracks:
                pygame.draw.line(
                    screen,
                    crack_color,
                    (self.rect.x + start_x, self.rect.y + start_y),
                    (self.rect.x + end_x, self.rect.y + end_y),
                    1,
                )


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
            "title": pygame.font.SysFont(UI_FONT, 66, bold=True),
            "large": pygame.font.SysFont(UI_FONT, 42, bold=True),
            "medium": pygame.font.SysFont(UI_FONT, 28, bold=True),
            "small": pygame.font.SysFont(UI_FONT, 19),
            "tiny": pygame.font.SysFont(UI_FONT, 15, bold=True),
        }
        self._text_cache = OrderedDict()

        self.sound_manager = SoundManager()
        self.running = True
        self.state = "MENU"  # MENU, PLAYING, PAUSED, GAME_OVER
        self.game_mode = "2PLAYER"
        self.level = 1
        self.level_flash_frames = 0

        self.particles = []
        self.bg_surface = create_background_surface()
        self._title_glow = pygame.Surface((560, 155), pygame.SRCALPHA)
        pygame.draw.ellipse(
            self._title_glow, (*COLOR_P1, 255), self._title_glow.get_rect()
        )
        self._menu_panel = pygame.Surface((894, 430), pygame.SRCALPHA)
        pygame.draw.rect(
            self._menu_panel,
            (7, 10, 25, 178),
            self._menu_panel.get_rect(),
            border_radius=22,
        )
        pygame.draw.rect(
            self._menu_panel,
            (80, 94, 140, 155),
            self._menu_panel.get_rect(),
            2,
            border_radius=22,
        )
        pygame.draw.line(self._menu_panel, (255, 255, 255, 28), (24, 4), (870, 4), 1)
        self._top_bar = pygame.Surface((SCREEN_WIDTH, 62), pygame.SRCALPHA)
        self._top_bar.fill((3, 5, 16, 205))
        pygame.draw.line(self._top_bar, (70, 82, 125, 180), (0, 61), (SCREEN_WIDTH, 61))
        self._bottom_bar = pygame.Surface((SCREEN_WIDTH, 42), pygame.SRCALPHA)
        self._bottom_bar.fill((3, 5, 16, 195))
        self._dim_overlay = pygame.Surface(
            (SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA
        )
        self._dim_overlay.fill((2, 3, 12, 195))

        self.scores = {1: 0, 2: 0}
        self.lives = {1: MAX_LIVES, 2: MAX_LIVES}
        self.paddles = []
        self.balls = []
        self.bricks = []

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
        pygame.draw.circle(icon, (*COLOR_P1, 70), (16, 12), 11)
        pygame.draw.circle(icon, COLOR_P1, (16, 12), 6)
        pygame.draw.rect(icon, COLOR_P2, (6, 24, 20, 4), border_radius=2)
        pygame.display.set_icon(icon)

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

    @staticmethod
    def _mode_card_rects():
        return (
            ("SINGLEPLAYER", pygame.Rect(96, 264, 395, 114)),
            ("2PLAYER", pygame.Rect(533, 264, 395, 114)),
        )

    @staticmethod
    def _menu_start_rect():
        return pygame.Rect(322, 432, 380, 78)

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
            pygame.Rect(332, 505, 360, 54),
            pygame.Rect(332, 571, 360, 54),
        )

    # ------------------------------------------------------------------
    # Setup
    # ------------------------------------------------------------------
    def _sync_mode(self):
        global GAME_MODE
        GAME_MODE = self.game_mode

    def _start_run(self):
        """Startet einen vollstaendig sauberen Durchlauf."""
        self._sync_mode()
        self.level = 1
        self.level_flash_frames = 0
        self.scores = {1: 0, 2: 0}
        self.lives = {1: MAX_LIVES, 2: MAX_LIVES}
        if self.game_mode == "SINGLEPLAYER":
            self.lives[2] = 0
        self._build_level()
        self.state = "PLAYING"

    def _next_level(self):
        self.level += 1
        self.level_flash_frames = 120
        self.sound_manager.play("level_up")
        for player in (1, 2):
            if self.lives[player] > 0:
                self.scores[player] += LEVEL_CLEAR_BONUS
        self._build_level()

    def _build_level(self):
        self.particles = []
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

        self.bricks = []
        total_width = GRID_COLS * BRICK_WIDTH + (GRID_COLS - 1) * BRICK_PADDING
        start_x = (SCREEN_WIDTH - total_width) // 2
        for row in range(GRID_ROWS):
            for col in range(GRID_COLS):
                x = start_x + col * (BRICK_WIDTH + BRICK_PADDING)
                y = BRICK_OFFSET_TOP + row * (BRICK_HEIGHT + BRICK_PADDING)
                self.bricks.append(Brick(x, y, BRICK_COLORS[row % len(BRICK_COLORS)]))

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
                if event.key in (
                    pygame.K_SPACE,
                    pygame.K_RETURN,
                    pygame.K_KP_ENTER,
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

        self._handle_collisions()

        for particle in self.particles:
            particle.update()
        self.particles = [particle for particle in self.particles if particle.life > 0]

        if self.level_flash_frames > 0:
            self.level_flash_frames -= 1

        if not self.bricks:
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

    def _handle_collisions(self):
        for ball in self.balls:
            if not ball.active or not ball.launched:
                continue

            if ball.x - ball.radius <= 0:
                ball.x = float(ball.radius)
                ball.dx = abs(ball.dx)
                self.sound_manager.play("wall_hit")
            elif ball.x + ball.radius >= SCREEN_WIDTH:
                ball.x = float(SCREEN_WIDTH - ball.radius)
                ball.dx = -abs(ball.dx)
                self.sound_manager.play("wall_hit")

            if ball.y - ball.radius <= 0:
                ball.y = float(ball.radius)
                ball.dy = abs(ball.dy)
                self.sound_manager.play("wall_hit")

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

                self.sound_manager.play("paddle_hit")
                ball.color = paddle.color
                ball.player_num = paddle.player_num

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
                self.sound_manager.play("brick_hit")

                if brick.hit():
                    self.bricks.remove(brick)
                    self.scores[ball.player_num] += 100
                    available = max(0, MAX_PARTICLES - len(self.particles))
                    for _ in range(min(12, available)):
                        self.particles.append(
                            Particle(
                                brick.rect.centerx,
                                brick.rect.centery,
                                brick.base_color,
                            )
                        )
                else:
                    self.scores[ball.player_num] += 20
                break

    # ------------------------------------------------------------------
    # Zeichnen
    # ------------------------------------------------------------------
    def _draw_menu(self):
        tick = pygame.time.get_ticks() / 1000
        pulse = 0.5 + 0.5 * math.sin(tick * 2.2)
        mouse_pos = pygame.mouse.get_pos()
        self.screen.blit(self.bg_surface, (0, 0))

        badge = pygame.Rect(SCREEN_WIDTH // 2 - 92, 28, 184, 30)
        pygame.draw.rect(self.screen, (15, 25, 42), badge, border_radius=15)
        pygame.draw.rect(self.screen, (72, 105, 145), badge, 1, border_radius=15)
        badge_text = self._text("tiny", f"NEON ARCADE  ·  v{VERSION}", (150, 190, 215))
        self.screen.blit(badge_text, badge_text.get_rect(center=badge.center))

        self._title_glow.set_alpha(int(28 + 24 * pulse))
        self.screen.blit(self._title_glow, (SCREEN_WIDTH // 2 - 280, 55))
        title = self._text("title", "PSYKANOID", WHITE)
        title_shadow = self._text("title", "PSYKANOID", darken(COLOR_P1, 120))
        title_rect = title.get_rect(center=(SCREEN_WIDTH // 2, 120))
        self.screen.blit(title_shadow, title_rect.move(3, 4))
        self.screen.blit(title, title_rect)

        subtitle = self._text(
            "small",
            "Breakout neu geladen: Solo-Run oder lokales Neon-Duell",
            (180, 190, 215),
        )
        self.screen.blit(subtitle, subtitle.get_rect(center=(SCREEN_WIDTH // 2, 177)))

        panel = pygame.Rect(65, 218, 894, 430)
        self.screen.blit(self._menu_panel, panel.topleft)

        heading = self._text("small", "SPIELMODUS WÄHLEN", (185, 196, 226))
        self.screen.blit(heading, heading.get_rect(center=(SCREEN_WIDTH // 2, 242)))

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
            fill = darken(color, 205) if selected else (19, 22, 43)
            if hovered and not selected:
                fill = (27, 31, 55)
            pygame.draw.rect(self.screen, fill, rect, border_radius=16)
            border = color if selected or hovered else (72, 80, 118)
            pygame.draw.rect(
                self.screen,
                border,
                rect,
                4 if selected else 2,
                border_radius=16,
            )
            pygame.draw.line(
                self.screen,
                lighten(border, 35),
                (rect.x + 18, rect.y + 5),
                (rect.right - 18, rect.y + 5),
                1,
            )

            key_rect = pygame.Rect(rect.x + 18, rect.y + 23, 54, 68)
            pygame.draw.rect(self.screen, (6, 9, 20), key_rect, border_radius=11)
            pygame.draw.rect(self.screen, color, key_rect, 2, border_radius=11)
            key_text = self._text("medium", key, color)
            self.screen.blit(key_text, key_text.get_rect(center=key_rect.center))

            name_text = self._text(
                "medium", name, color if selected else (230, 232, 244)
            )
            desc_text = self._text("tiny", description, (165, 174, 205))
            self.screen.blit(name_text, (rect.x + 92, rect.y + 24))
            self.screen.blit(desc_text, (rect.x + 92, rect.y + 67))

            if selected:
                check = self._text("small", "BEREIT", color)
                self.screen.blit(
                    check, (rect.right - check.get_width() - 18, rect.y + 22)
                )

        start_rect = self._menu_start_rect()
        start_hover = start_rect.collidepoint(mouse_pos)
        start_fill = (24, 83, 57) if start_hover else (16, 55, 42)
        pygame.draw.rect(self.screen, start_fill, start_rect, border_radius=17)
        pygame.draw.rect(
            self.screen,
            lighten(COLOR_GOOD, int(10 + 24 * pulse)),
            start_rect,
            4,
            border_radius=17,
        )
        start_text = self._text("medium", "SPIEL STARTEN", WHITE)
        start_hint = self._text(
            "tiny", "ENTER  /  LEERTASTE  /  KLICK", (160, 245, 198)
        )
        self.screen.blit(
            start_text,
            start_text.get_rect(center=(start_rect.centerx, start_rect.centery - 10)),
        )
        self.screen.blit(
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
            tip_rect = pygame.Rect(x, 548, width, 65)
            pygame.draw.rect(self.screen, (12, 16, 32), tip_rect, border_radius=12)
            pygame.draw.rect(self.screen, (56, 66, 101), tip_rect, 1, border_radius=12)
            self.screen.blit(
                key_text, key_text.get_rect(center=(tip_rect.centerx, tip_rect.y + 20))
            )
            self.screen.blit(
                label_text,
                label_text.get_rect(center=(tip_rect.centerx, tip_rect.y + 44)),
            )
            x += width + 18

        footer = self._text(
            "tiny",
            "Keine Assets, kein Tracking, keine Ladezeit — nur Pygame.",
            (80, 96, 130),
        )
        self.screen.blit(footer, footer.get_rect(center=(SCREEN_WIDTH // 2, 706)))

    def _draw_lives(self, x, y, player, color, align_right=False):
        heart_size = 12
        gap = heart_size * 2 + 6
        for index in range(MAX_LIVES):
            heart_x = x - index * gap if align_right else x + index * gap
            filled = index < self.lives[player]
            heart_color = color if filled else (65, 69, 94)
            draw_heart(self.screen, heart_x, y, heart_size, heart_color, filled=filled)

    def _draw_ui(self):
        self.screen.blit(self._top_bar, (0, 0))
        self.screen.blit(self._bottom_bar, (0, SCREEN_HEIGHT - 42))

        score_1 = self._text("medium", f"P1  {self.scores[1]:05d}", COLOR_P1)
        self.screen.blit(score_1, (22, 10))
        self._draw_lives(215, 27, 1, COLOR_P1)

        if self.game_mode == "2PLAYER":
            score_2 = self._text("medium", f"{self.scores[2]:05d}  P2", COLOR_P2)
            self.screen.blit(score_2, (SCREEN_WIDTH - score_2.get_width() - 22, 10))
            self._draw_lives(805, 27, 2, COLOR_P2, align_right=True)

        level_text = self._text("small", f"LEVEL {self.level}", (235, 237, 248))
        bricks_text = self._text("tiny", f"{len(self.bricks)} STEINE", (135, 148, 184))
        self.screen.blit(
            level_text, level_text.get_rect(center=(SCREEN_WIDTH // 2, 20))
        )
        self.screen.blit(
            bricks_text, bricks_text.get_rect(center=(SCREEN_WIDTH // 2, 45))
        )

        if self.game_mode == "SINGLEPLAYER":
            controls = (
                "A / D bewegen   ·   W oder LEER starten   ·   P Pause   ·   M Ton"
            )
        else:
            controls = "P1 A/D + W   ·   P2 Pfeile + O   ·   P/ESC Pause   ·   M Ton"
        control_text = self._text("small", controls, (140, 152, 187))
        self.screen.blit(
            control_text,
            control_text.get_rect(center=(SCREEN_WIDTH // 2, SCREEN_HEIGHT - 21)),
        )

    def _draw_scene(self):
        self.screen.blit(self.bg_surface, (0, 0))

        if self.game_mode == "2PLAYER":
            for y in range(72, SCREEN_HEIGHT - 42, 40):
                pygame.draw.line(
                    self.screen,
                    (55, 61, 91),
                    (SCREEN_WIDTH // 2, y),
                    (SCREEN_WIDTH // 2, y + 10),
                    2,
                )

        for particle in self.particles:
            particle.draw(self.screen)
        for brick in self.bricks:
            brick.draw(self.screen)
        for paddle in self.paddles:
            if paddle.visible:
                paddle.draw(self.screen)
        for ball in self.balls:
            if not ball.active:
                continue
            ball.draw(self.screen)
            if not ball.launched:
                if ball.life_owner == 1 and self.game_mode == "SINGLEPLAYER":
                    key_name = "W / LEER"
                else:
                    key_name = "W" if ball.life_owner == 1 else "O"
                prompt = self._text("tiny", f"{key_name}  ·  BALL STARTEN", WHITE)
                prompt_rect = prompt.get_rect(center=(int(ball.x), int(ball.y - 34)))
                panel = prompt_rect.inflate(18, 8)
                pygame.draw.rect(self.screen, (8, 11, 25), panel, border_radius=9)
                pygame.draw.rect(self.screen, ball.color, panel, 1, border_radius=9)
                self.screen.blit(prompt, prompt_rect)

        self._draw_ui()

        if self.level_flash_frames > 0:
            alpha = min(255, int(255 * self.level_flash_frames / FPS))
            flash = self._text("large", f"LEVEL {self.level}", WHITE)
            flash.set_alpha(alpha)
            self.screen.blit(
                flash, flash.get_rect(center=(SCREEN_WIDTH // 2, SCREEN_HEIGHT // 2))
            )
            flash.set_alpha(255)

    def _draw_action_button(self, rect, text, key, color, hovered=False):
        pygame.draw.rect(
            self.screen,
            (38, 43, 65) if hovered else (24, 28, 48),
            rect,
            border_radius=13,
        )
        pygame.draw.rect(
            self.screen, color, rect, 3 if hovered else 2, border_radius=13
        )
        key_rect = pygame.Rect(rect.x + 12, rect.y + 9, 66, rect.height - 18)
        pygame.draw.rect(self.screen, (7, 10, 21), key_rect, border_radius=9)
        pygame.draw.rect(self.screen, color, key_rect, 1, border_radius=9)
        key_text = self._text("tiny", key, color)
        label = self._text("small", text, WHITE)
        self.screen.blit(key_text, key_text.get_rect(center=key_rect.center))
        self.screen.blit(label, label.get_rect(midleft=(rect.x + 98, rect.centery)))

    def _draw_pause(self):
        self.screen.blit(self._dim_overlay, (0, 0))
        panel = pygame.Rect(282, 195, 460, 420)
        pygame.draw.rect(self.screen, (16, 20, 39), panel, border_radius=22)
        pygame.draw.rect(self.screen, COLOR_P1, panel, 3, border_radius=22)
        title = self._text("large", "PAUSE", WHITE)
        subtitle = self._text("small", "Der Run wartet auf dich.", (165, 178, 213))
        self.screen.blit(title, title.get_rect(center=(panel.centerx, 260)))
        self.screen.blit(subtitle, subtitle.get_rect(center=(panel.centerx, 315)))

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

    def _draw_game_over(self):
        self.screen.blit(self._dim_overlay, (0, 0))
        panel = pygame.Rect(252, 158, 520, 490)
        pygame.draw.rect(self.screen, (16, 20, 39), panel, border_radius=22)
        pygame.draw.rect(self.screen, (105, 119, 182), panel, 3, border_radius=22)

        if self.game_mode == "SINGLEPLAYER":
            title = "RUN BEENDET"
            title_color = COLOR_P1
            result = f"{self.scores[1]} Punkte · Level {self.level}"
        elif self.scores[1] > self.scores[2]:
            title, title_color = "SPIELER 1 GEWINNT", COLOR_P1
            result = f"{self.scores[1]} : {self.scores[2]}  ·  Level {self.level}"
        elif self.scores[2] > self.scores[1]:
            title, title_color = "SPIELER 2 GEWINNT", COLOR_P2
            result = f"{self.scores[1]} : {self.scores[2]}  ·  Level {self.level}"
        else:
            title, title_color = "UNENTSCHIEDEN", WHITE
            result = f"{self.scores[1]} : {self.scores[2]}  ·  Level {self.level}"

        title_text = self._text("medium", title, title_color)
        result_text = self._text("small", result, (220, 224, 242))
        bonus_text = self._text(
            "tiny",
            f"Level-Bonus {LEVEL_CLEAR_BONUS} · Fehlball -{MISS_PENALTY}",
            (130, 143, 180),
        )
        self.screen.blit(title_text, title_text.get_rect(center=(panel.centerx, 235)))
        self.screen.blit(result_text, result_text.get_rect(center=(panel.centerx, 300)))
        self.screen.blit(bonus_text, bonus_text.get_rect(center=(panel.centerx, 346)))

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
                while accumulator >= FIXED_STEP and steps < 6:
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
