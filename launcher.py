#!/usr/bin/env python3
"""Moderner, ressourcenschonender Launcher für die Python Games Collection."""

from __future__ import annotations

import os
import subprocess
import sys
import warnings
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VERSION = "1.1.0"

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
try:
    import pygame
except ImportError:  # ``--list`` funktioniert bewusst auch ohne Pygame.
    pygame = None


@dataclass(frozen=True)
class Game:
    title: str
    description: str
    script: Path


GAMES: tuple[Game, ...] = (
    Game(
        title="Psykanoid",
        description="Modernes Breakout für ein oder zwei Spieler",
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
CARD_X, CARD_W, CARD_H, CARD_GAP, CARD_Y0 = 60, WIDTH - 120, 96, 22, 150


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


def draw_menu(
    screen: pygame.Surface,
    fonts: dict,
    selected: int,
    status: tuple[str, bool] | None,
) -> None:
    screen.fill(BG)

    title = fonts["title"].render("Python Games Collection", True, TEXT)
    screen.blit(title, title.get_rect(centerx=WIDTH // 2, y=34))
    version = fonts["tiny"].render(f"v{VERSION}", True, ACCENT)
    screen.blit(
        version,
        version.get_rect(left=title.get_rect(centerx=WIDTH // 2).right + 12, y=50),
    )
    subtitle = fonts["small"].render(
        "↑/↓ oder W/S wählen  ·  Enter/Klick starten  ·  Esc beenden",
        True,
        MUTED,
    )
    screen.blit(subtitle, subtitle.get_rect(centerx=WIDTH // 2, y=92))

    for index, game in enumerate(GAMES):
        rect = card_rect(index)
        selected_card = index == selected
        pygame.draw.rect(
            screen,
            CARD_SELECTED if selected_card else CARD,
            rect,
            border_radius=14,
        )
        pygame.draw.rect(
            screen,
            ACCENT if selected_card else BORDER,
            rect,
            width=3 if selected_card else 2,
            border_radius=14,
        )

        name = fonts["game"].render(
            game.title,
            True,
            ACCENT if selected_card else TEXT,
        )
        screen.blit(name, (rect.x + 28, rect.y + 14))
        description = fonts["small"].render(game.description, True, MUTED)
        screen.blit(description, (rect.x + 28, rect.y + 55))

        if selected_card:
            marker_x = rect.right - 34
            pygame.draw.polygon(
                screen,
                ACCENT,
                (
                    (marker_x - 6, rect.centery - 10),
                    (marker_x + 8, rect.centery),
                    (marker_x - 6, rect.centery + 10),
                ),
            )

    if status:
        message, successful = status
        rendered = fonts["small"].render(
            message,
            True,
            SUCCESS if successful else ERROR,
        )
        screen.blit(rendered, rendered.get_rect(centerx=WIDTH // 2, y=404))

    footer = fonts["tiny"].render(
        "Jedes Spiel läuft separat - danach kehrst du hierher zurück.",
        True,
        MUTED,
    )
    screen.blit(footer, footer.get_rect(centerx=WIDTH // 2, y=466))
    pygame.display.flip()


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
    dirty = True
    running = True

    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == getattr(pygame, "WINDOWEXPOSED", -1):
                dirty = True
            elif event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_ESCAPE, pygame.K_q):
                    running = False
                elif event.key in (pygame.K_UP, pygame.K_w):
                    selected = (selected - 1) % len(GAMES)
                    dirty = True
                elif event.key in (pygame.K_DOWN, pygame.K_s):
                    selected = (selected + 1) % len(GAMES)
                    dirty = True
                elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                    # SDL und Font-Flaechen waehrend des Child-Prozesses
                    # freigeben; der wartende Launcher bleibt klein.
                    pygame.display.quit()
                    pygame.font.quit()
                    screen = None
                    fonts = None
                    exit_code = run_game(GAMES[selected])
                    pygame.display.init()
                    pygame.font.init()
                    try:
                        screen = open_display()
                    except RuntimeError as error:
                        print(error, file=sys.stderr)
                        running = False
                        break
                    pygame.display.set_caption(f"Python Games Collection v{VERSION}")
                    set_icon()
                    fonts = create_fonts()
                    pygame.event.clear()
                    status = (
                        f"{GAMES[selected].title} beendet"
                        if exit_code == 0
                        else f"{GAMES[selected].title}: Fehlercode {exit_code}",
                        exit_code == 0,
                    )
                    dirty = True
            elif event.type in (
                pygame.MOUSEBUTTONDOWN,
                pygame.MOUSEMOTION,
            ) and getattr(event, "touch", False):
                continue
            elif event.type == pygame.MOUSEMOTION:
                for index in range(len(GAMES)):
                    if card_rect(index).collidepoint(event.pos) and selected != index:
                        selected = index
                        dirty = True
                        break
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for index in range(len(GAMES)):
                    if card_rect(index).collidepoint(event.pos):
                        selected = index
                        pygame.event.post(
                            pygame.event.Event(
                                pygame.KEYDOWN,
                                key=pygame.K_RETURN,
                                mod=0,
                            )
                        )
                        break
            elif event.type == pygame.FINGERMOTION:
                touch = touch_to_logical(event.x, event.y)
                for index in range(len(GAMES)):
                    if card_rect(index).collidepoint(touch) and selected != index:
                        selected = index
                        dirty = True
                        break
            elif event.type == pygame.FINGERUP:
                touch = touch_to_logical(event.x, event.y)
                for index in range(len(GAMES)):
                    if card_rect(index).collidepoint(touch):
                        selected = index
                        pygame.event.post(
                            pygame.event.Event(
                                pygame.KEYDOWN,
                                key=pygame.K_RETURN,
                                mod=0,
                            )
                        )
                        break

        if dirty and running:
            draw_menu(screen, fonts, selected, status)
            dirty = False
        clock.tick(30)

    pygame.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
