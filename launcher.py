#!/usr/bin/env python3
"""Moderner, ressourcenschonender Launcher für die Python Games Collection."""

from __future__ import annotations

import math
import os
import subprocess
import sys
import warnings
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VERSION = "1.2.0"

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
try:
    import pygame
except ImportError:  # ``--list`` funktioniert bewusst auch ohne Pygame.
    pygame = None  # type: ignore[assignment]


@dataclass(frozen=True)
class Game:
    title: str
    description: str
    script: Path


GAMES: tuple[Game, ...] = (
    Game(
        title="Psykanoid",
        description="Neon-Breakout für ein oder zwei Spieler",
        script=Path("psykanoid") / "psykanoid.py",
    ),
    Game(
        title="PyTank",
        description="Tank-Arena mit FFA, Horde, Missionen und Co-op",
        script=Path("pytank") / "pytank.py",
    ),
)

WIDTH, HEIGHT = 820, 520
BG = (9, 12, 27)
CARD = (20, 24, 45)
CARD_SELECTED = (31, 38, 62)
BORDER = (57, 68, 104)
ACCENT = (64, 224, 238)
TEXT = (238, 241, 250)
MUTED = (167, 177, 205)
SUCCESS = (100, 235, 145)
ERROR = (255, 110, 110)
CARD_X, CARD_W, CARD_H, CARD_GAP, CARD_Y0 = 60, WIDTH - 120, 104, 20, 146
GAME_ACCENTS = ((0, 255, 240), (255, 205, 60))


def game_path(game: Game) -> Path:
    return ROOT / game.script


def list_games() -> int:
    """Listet Spiele für Menschen/CI und meldet fehlende Skripte per Exitcode."""
    missing = False
    for game in GAMES:
        exists = game_path(game).is_file()
        missing |= not exists
        print(f"{game.title}: {game.script} [{'ok' if exists else 'FEHLT'}]")
    return 1 if missing else 0


def run_game(game: Game) -> int:
    """Startet ein Spiel blockierend in dessen Ordner und gibt den Exitcode zurück."""
    script = game_path(game)
    if not script.is_file():
        print(f"Spielskript fehlt: {script}", file=sys.stderr)
        return 2
    try:
        completed = subprocess.run(
            [sys.executable, script.name],
            cwd=script.parent,
            check=False,
        )
    except OSError as error:
        print(f"{game.title} konnte nicht gestartet werden: {error}", file=sys.stderr)
        return 1
    return completed.returncode


def card_rect(index: int) -> pygame.Rect:
    return pygame.Rect(CARD_X, CARD_Y0 + index * (CARD_H + CARD_GAP), CARD_W, CARD_H)


def touch_to_logical(x: float, y: float, window_size=None) -> tuple[int, int]:
    """Maps normalized finger coordinates through a letterboxed viewport."""
    window_width, window_height = window_size or pygame.display.get_window_size()
    scale = min(window_width / WIDTH, window_height / HEIGHT)
    if scale <= 0:
        return (-1, -1)
    offset_x = (window_width - WIDTH * scale) / 2
    offset_y = (window_height - HEIGHT * scale) / 2
    return (
        round((x * window_width - offset_x) / scale),
        round((y * window_height - offset_y) / scale),
    )


def open_display() -> pygame.Surface:
    """Öffnet eine logisch feste, auf kleinen/großen Displays skalierbare Ansicht."""
    candidates: tuple[tuple[int, int], ...]
    if pygame.display.get_driver() == "dummy":
        candidates = ((0, 0),)
    else:
        candidates = (
            (pygame.SCALED | pygame.RESIZABLE, 1),
            (pygame.RESIZABLE, 0),
            (0, 0),
        )
    for flags, vsync in candidates:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                return pygame.display.set_mode(
                    (WIDTH, HEIGHT),
                    flags,
                    vsync=vsync,
                )
        except (pygame.error, TypeError):
            continue
    raise RuntimeError("Der Launcher konnte kein Anzeigefenster öffnen.")


def create_fonts() -> dict[str, object]:
    """Creates the small shared font set after each SDL initialization."""
    family = "segoeui,dejavusans,arial"
    return {
        "title": pygame.font.SysFont(family, 40, bold=True),
        "game": pygame.font.SysFont(family, 30, bold=True),
        "small": pygame.font.SysFont(family, 19),
        "tiny": pygame.font.SysFont(family, 16),
    }


def set_icon() -> None:
    icon = pygame.Surface((32, 32), pygame.SRCALPHA)
    pygame.draw.rect(icon, (26, 34, 59), (2, 2, 28, 28), border_radius=8)
    pygame.draw.circle(icon, ACCENT, (11, 16), 6, 2)
    pygame.draw.rect(icon, (255, 208, 70), (18, 10, 8, 12), border_radius=2)
    pygame.display.set_icon(icon)


# ============================================================================
# ZEICHENHELFER
# ============================================================================
def _mix(color_a, color_b, factor):
    factor = max(0.0, min(1.0, factor))
    return tuple(int(color_a[i] + (color_b[i] - color_a[i]) * factor) for i in range(3))


@lru_cache(maxsize=48)
def _glow_sprite(radius: int, color: tuple, strength: float) -> pygame.Surface:
    """Weicher additiver Lichtfleck (Schwarz addiert nichts)."""
    sprite = pygame.Surface((radius * 2 + 1, radius * 2 + 1))
    sprite.fill((0, 0, 0))
    for r in range(radius, 0, -1):
        falloff = (1.0 - r / radius) ** 2 * strength
        pygame.draw.circle(
            sprite,
            tuple(min(255, int(c * falloff)) for c in color),
            (radius, radius),
            r,
        )
    return sprite


def _add_glow(surface, center, radius, color, strength=1.0) -> None:
    sprite = _glow_sprite(int(radius), tuple(color), round(strength, 2))
    surface.blit(
        sprite,
        (int(center[0]) - radius, int(center[1]) - radius),
        special_flags=pygame.BLEND_RGB_ADD,
    )


@lru_cache(maxsize=2)
def _background() -> pygame.Surface:
    """Statischer Verlauf mit feinem Raster und Farbnebel."""
    surface = pygame.Surface((WIDTH, HEIGHT))
    for y in range(HEIGHT):
        pygame.draw.line(
            surface, _mix((7, 9, 22), (16, 14, 38), y / HEIGHT), (0, y), (WIDTH, y)
        )
    for x in range(0, WIDTH, 32):
        pygame.draw.line(surface, (17, 21, 42), (x, 0), (x, HEIGHT))
    for y in range(0, HEIGHT, 32):
        pygame.draw.line(surface, (17, 21, 42), (0, y), (WIDTH, y))
    nebula = pygame.Surface((82, 52))
    nebula.fill((0, 0, 0))
    _add_glow(nebula, (8, 44), 34, GAME_ACCENTS[0], 0.16)
    _add_glow(nebula, (76, 10), 32, (255, 90, 170), 0.14)
    _add_glow(nebula, (60, 48), 26, GAME_ACCENTS[1], 0.1)
    surface.blit(
        pygame.transform.smoothscale(nebula, (WIDTH, HEIGHT)),
        (0, 0),
        special_flags=pygame.BLEND_RGB_ADD,
    )
    return surface


def _draw_psykanoid_thumb(surface, rect, tick) -> None:
    """Kleine Breakout-Szene: Neon-Steine, Paddle und springender Ball."""
    pygame.draw.rect(surface, (8, 7, 22), rect, border_radius=10)
    for index in range(1, 5):
        y = rect.bottom - index * index * 3
        pygame.draw.line(surface, (54, 26, 84), (rect.x, y), (rect.right - 1, y))
    colors = ((255, 50, 80), (255, 170, 40), (80, 255, 120), (80, 120, 255))
    for row, color in enumerate(colors[:3]):
        for col in range(6):
            brick = pygame.Rect(rect.x + 8 + col * 18, rect.y + 8 + row * 9, 16, 7)
            pygame.draw.rect(surface, color, brick, border_radius=2)
            pygame.draw.line(
                surface,
                _mix(color, (255, 255, 255), 0.5),
                brick.topleft,
                (brick.right - 1, brick.top),
            )
    paddle_x = rect.centerx + int(math.sin(tick * 1.8) * 30)
    paddle = pygame.Rect(0, 0, 30, 5)
    paddle.center = (paddle_x, rect.bottom - 10)
    _add_glow(surface, paddle.center, 16, GAME_ACCENTS[0], 0.5)
    pygame.draw.rect(surface, GAME_ACCENTS[0], paddle, border_radius=3)
    phase = tick * 1.6
    ball = (
        rect.centerx + int(math.sin(phase * 1.3) * 42),
        rect.y + 42 + int(abs(math.sin(phase * 2.2)) * 16),
    )
    _add_glow(surface, ball, 12, (255, 80, 180), 0.8)
    pygame.draw.circle(surface, (255, 255, 255), ball, 3)


def _draw_pytank_thumb(surface, rect, tick) -> None:
    """Kleine Arena: Bodenplatten, Waende und ein Panzer mit drehendem Turm."""
    pygame.draw.rect(surface, (26, 30, 42), rect, border_radius=10)
    for x in range(rect.x + 2, rect.right, 14):
        pygame.draw.line(surface, (34, 39, 54), (x, rect.y + 2), (x, rect.bottom - 3))
    for y in range(rect.y + 2, rect.bottom, 14):
        pygame.draw.line(surface, (34, 39, 54), (rect.x + 2, y), (rect.right - 3, y))
    for wx, wy, steel in (
        (12, 10, False),
        (26, 10, False),
        (88, 48, True),
        (88, 34, True),
    ):
        block = pygame.Rect(rect.x + wx, rect.y + wy, 14, 14)
        color = (150, 156, 170) if steel else (164, 82, 48)
        pygame.draw.rect(surface, (0, 0, 0), block.move(2, 3))
        pygame.draw.rect(surface, color, block)
        pygame.draw.line(
            surface, _mix(color, (255, 255, 255), 0.4), block.topleft, block.topright
        )
    center = (rect.x + 50, rect.y + 44)
    _add_glow(surface, center, 24, GAME_ACCENTS[1], 0.3)
    for dy in (-10, 7):
        pygame.draw.rect(
            surface,
            (40, 42, 48),
            (center[0] - 12, center[1] + dy, 24, 5),
            border_radius=2,
        )
    pygame.draw.rect(
        surface,
        (214, 184, 54),
        (center[0] - 10, center[1] - 6, 20, 13),
        border_radius=3,
    )
    angle = tick * 0.9
    tip = (center[0] + math.cos(angle) * 17, center[1] + math.sin(angle) * 17)
    pygame.draw.line(surface, (70, 74, 84), center, tip, 4)
    pygame.draw.circle(surface, (236, 206, 80), center, 6)
    shot = (tick * 70) % 60
    bullet = (
        center[0] + math.cos(angle) * (20 + shot),
        center[1] + math.sin(angle) * (20 + shot),
    )
    if rect.collidepoint(bullet):
        _add_glow(surface, bullet, 9, (255, 220, 110), 0.9)


THUMBNAILS = (_draw_psykanoid_thumb, _draw_pytank_thumb)


def draw_menu(
    screen: pygame.Surface,
    fonts: dict,
    selected: int,
    status: tuple[str, bool] | None,
    tick: float = 0.0,
) -> None:
    screen.blit(_background(), (0, 0))

    title = fonts["title"].render("Python Games Collection", True, TEXT)
    version = fonts["tiny"].render(f"v{VERSION}", True, ACCENT)
    # Titel und Versions-Chip gemeinsam zentrieren.
    group_width = title.get_width() + 24 + version.get_width()
    title_rect = title.get_rect(x=(WIDTH - group_width) // 2, y=30)
    _add_glow(screen, title_rect.center, 150, (90, 110, 255), 0.12)
    shadow = fonts["title"].render("Python Games Collection", True, (4, 6, 14))
    screen.blit(shadow, title_rect.move(2, 3))
    screen.blit(title, title_rect)
    chip = version.get_rect(left=title_rect.right + 24, centery=title_rect.centery + 4)
    pygame.draw.rect(screen, (14, 30, 44), chip.inflate(14, 6), border_radius=10)
    pygame.draw.rect(screen, (40, 110, 130), chip.inflate(14, 6), 1, border_radius=10)
    screen.blit(version, chip)
    subtitle = fonts["small"].render(
        "↑/↓ oder W/S wählen  ·  Enter/Klick starten  ·  Esc beenden",
        True,
        MUTED,
    )
    screen.blit(subtitle, subtitle.get_rect(centerx=WIDTH // 2, y=90))

    pulse = 0.5 + 0.5 * math.sin(tick * 3)
    for index, game in enumerate(GAMES):
        rect = card_rect(index)
        selected_card = index == selected
        accent = GAME_ACCENTS[index % len(GAME_ACCENTS)]
        if selected_card:
            _add_glow(screen, rect.center, rect.width // 2, accent, 0.1 + 0.05 * pulse)
        pygame.draw.rect(
            screen,
            CARD_SELECTED if selected_card else CARD,
            rect,
            border_radius=16,
        )
        pygame.draw.rect(
            screen,
            accent if selected_card else BORDER,
            rect,
            width=3 if selected_card else 2,
            border_radius=16,
        )

        thumb = pygame.Rect(rect.x + 14, rect.y + 14, 120, rect.height - 28)
        THUMBNAILS[index % len(THUMBNAILS)](screen, thumb, tick if selected_card else 0)
        pygame.draw.rect(
            screen, accent if selected_card else BORDER, thumb, 1, border_radius=10
        )

        name = fonts["game"].render(game.title, True, accent if selected_card else TEXT)
        screen.blit(name, (thumb.right + 22, rect.y + 16))
        description = fonts["small"].render(game.description, True, MUTED)
        screen.blit(description, (thumb.right + 22, rect.y + 58))

        if selected_card:
            # Play-Dreieck selbst zeichnen: nicht jede Systemschrift hat "▶".
            enter = fonts["tiny"].render("ENTER", True, accent)
            play = fonts["tiny"].render("SPIELEN", True, accent)
            width = enter.get_width() + play.get_width() + 28
            chip = pygame.Rect(0, 0, width + 18, max(enter.get_height(), 16) + 10)
            chip.midright = (rect.right - 16, rect.y + 32)
            pygame.draw.rect(screen, (10, 14, 28), chip, border_radius=12)
            pygame.draw.rect(screen, accent, chip, 1, border_radius=12)
            x = chip.x + 9
            screen.blit(enter, enter.get_rect(midleft=(x, chip.centery)))
            x += enter.get_width() + 8
            pygame.draw.polygon(
                screen,
                accent,
                ((x, chip.centery - 5), (x + 8, chip.centery), (x, chip.centery + 5)),
            )
            screen.blit(play, play.get_rect(midleft=(x + 16, chip.centery)))

    if status:
        message, successful = status
        rendered = fonts["small"].render(
            message,
            True,
            SUCCESS if successful else ERROR,
        )
        screen.blit(rendered, rendered.get_rect(centerx=WIDTH // 2, y=412))

    footer = fonts["tiny"].render(
        "Jedes Spiel läuft separat - danach kehrst du hierher zurück.",
        True,
        MUTED,
    )
    screen.blit(footer, footer.get_rect(centerx=WIDTH // 2, y=470))
    pygame.display.flip()


def _reopen_launcher_window():
    """Initialisiert Anzeige und Fonts nach einem Spiel erneut."""
    pygame.display.init()
    pygame.font.init()
    screen = open_display()
    pygame.display.set_caption(f"Python Games Collection v{VERSION}")
    set_icon()
    return screen, create_fonts()


def main() -> int:
    if "--list" in sys.argv:
        return list_games()

    if pygame is None:
        print("pygame fehlt - bitte installieren:  pip install -r requirements.txt")
        return 1

    # Der Launcher belegt absichtlich kein Audiogerät; das gestartete Spiel
    # erhält Mixer und Controller vollständig für sich.
    pygame.display.init()
    pygame.font.init()
    try:
        screen = open_display()
    except RuntimeError as error:
        print(error, file=sys.stderr)
        pygame.quit()
        return 1

    pygame.display.set_caption(f"Python Games Collection v{VERSION}")
    set_icon()
    fonts = create_fonts()
    clock = pygame.time.Clock()
    selected = 0
    status = None
    exit_status = 0
    running = True

    while running:
        launch_requested = False
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_ESCAPE, pygame.K_q):
                    running = False
                elif event.key in (pygame.K_UP, pygame.K_w):
                    selected = (selected - 1) % len(GAMES)
                elif event.key in (pygame.K_DOWN, pygame.K_s):
                    selected = (selected + 1) % len(GAMES)
                elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                    launch_requested = True
            elif event.type in (
                pygame.MOUSEBUTTONDOWN,
                pygame.MOUSEMOTION,
            ) and getattr(event, "touch", False):
                continue
            elif event.type == pygame.MOUSEMOTION:
                for index in range(len(GAMES)):
                    if card_rect(index).collidepoint(event.pos):
                        selected = index
                        break
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for index in range(len(GAMES)):
                    if card_rect(index).collidepoint(event.pos):
                        selected = index
                        launch_requested = True
                        break
            elif event.type in (pygame.FINGERMOTION, pygame.FINGERUP):
                touch = touch_to_logical(event.x, event.y)
                for index in range(len(GAMES)):
                    if card_rect(index).collidepoint(touch):
                        selected = index
                        launch_requested |= event.type == pygame.FINGERUP
                        break
            if launch_requested:
                # Restliche Events dieses Frames verwerfen: ein zweites Enter
                # im selben Frame darf das Spiel nicht erneut starten.
                break

        if launch_requested and running:
            # SDL und Font-Flaechen waehrend des Child-Prozesses freigeben;
            # der wartende Launcher bleibt klein.
            pygame.display.quit()
            pygame.font.quit()
            exit_code = run_game(GAMES[selected])
            try:
                screen, fonts = _reopen_launcher_window()
            except RuntimeError as error:
                print(error, file=sys.stderr)
                exit_status = 1
                break
            pygame.event.clear()
            status = (
                f"{GAMES[selected].title} beendet"
                if exit_code == 0
                else f"{GAMES[selected].title}: Fehlercode {exit_code}",
                exit_code == 0,
            )

        if running:
            draw_menu(screen, fonts, selected, status, pygame.time.get_ticks() / 1000)
        clock.tick(30)

    pygame.quit()
    return exit_status


if __name__ == "__main__":
    raise SystemExit(main())
