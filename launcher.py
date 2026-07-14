#!/usr/bin/env python3
"""Python Games Collection – Launcher.

Ein kleines Übermenü zum Starten der Spiele der Sammlung.
Jedes Spiel läuft als eigener Prozess; nach dem Beenden kehrt
man automatisch zum Menü zurück.

Steuerung: ↑/↓ oder W/S wählen · Enter/Klick starten · Esc beenden
"""

from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent

try:
    import pygame
except ImportError:  # --list funktioniert auch ohne pygame
    pygame = None


@dataclass(frozen=True)
class Game:
    title: str
    description: str
    script: Path  # relativ zum Repo-Root


GAMES: list[Game] = [
    Game(
        title="Psykanoid",
        description="Breakout mit Singleplayer- und kompetitivem 2-Spieler-Modus",
        script=Path("psykanoid") / "psykanoid.py",
    ),
    Game(
        title="PyTank",
        description="2D-Tank-Arena: FFA, Horde & Missionen, Co-op, State-Machine-KI",
        script=Path("pytank") / "pytank.py",
    ),
]

# ---------------------------------------------------------------------------

WIDTH, HEIGHT = 820, 520
BG = (10, 10, 26)
CARD = (20, 20, 43)
CARD_SELECTED = (28, 28, 58)
BORDER = (42, 42, 74)
ACCENT = (0, 255, 255)
TEXT = (232, 232, 240)
MUTED = (154, 154, 176)

CARD_X, CARD_W, CARD_H, CARD_GAP, CARD_Y0 = 60, WIDTH - 120, 96, 22, 150


def run_game(game: Game) -> None:
    """Startet ein Spiel blockierend in dessen Ordner."""
    script = ROOT / game.script
    subprocess.run([sys.executable, script.name], cwd=script.parent, check=False)


def card_rect(index: int) -> "pygame.Rect":
    return pygame.Rect(CARD_X, CARD_Y0 + index * (CARD_H + CARD_GAP), CARD_W, CARD_H)


def draw_menu(screen: "pygame.Surface", fonts: dict, selected: int) -> None:
    screen.fill(BG)

    title = fonts["title"].render("Python Games Collection", True, TEXT)
    screen.blit(title, title.get_rect(centerx=WIDTH // 2, y=38))
    subtitle = fonts["small"].render(
        "↑/↓ wählen  ·  Enter starten  ·  Esc beenden", True, MUTED
    )
    screen.blit(subtitle, subtitle.get_rect(centerx=WIDTH // 2, y=92))

    for i, game in enumerate(GAMES):
        rect = card_rect(i)
        is_sel = i == selected
        pygame.draw.rect(screen, CARD_SELECTED if is_sel else CARD, rect, border_radius=14)
        pygame.draw.rect(screen, ACCENT if is_sel else BORDER, rect, width=2, border_radius=14)

        name = fonts["game"].render(game.title, True, ACCENT if is_sel else TEXT)
        screen.blit(name, (rect.x + 28, rect.y + 16))
        desc = fonts["small"].render(game.description, True, MUTED)
        screen.blit(desc, (rect.x + 28, rect.y + 54))

        if is_sel:
            marker = fonts["game"].render("▶", True, ACCENT)
            screen.blit(marker, marker.get_rect(centery=rect.centery, right=rect.right - 26))

    pygame.display.flip()


def main() -> int:
    if "--list" in sys.argv:  # Smoke-Test / CI: nur Spiele auflisten
        for game in GAMES:
            status = "ok" if (ROOT / game.script).is_file() else "FEHLT"
            print(f"{game.title}: {game.script} [{status}]")
        return 0

    if pygame is None:
        print("pygame fehlt – bitte zuerst installieren:  pip install -r requirements.txt")
        return 1

    pygame.init()
    fonts = {
        "title": pygame.font.SysFont("segoeui,dejavusans,arial", 40, bold=True),
        "game": pygame.font.SysFont("segoeui,dejavusans,arial", 30, bold=True),
        "small": pygame.font.SysFont("segoeui,dejavusans,arial", 19),
    }
    screen = pygame.display.set_mode((WIDTH, HEIGHT))
    pygame.display.set_caption("Python Games Collection")
    clock = pygame.time.Clock()
    selected = 0

    def launch(index: int) -> "pygame.Surface":
        # Menüfenster schließen, Spiel blockierend laufen lassen, Menü wiederherstellen
        pygame.display.quit()
        run_game(GAMES[index])
        pygame.display.init()
        win = pygame.display.set_mode((WIDTH, HEIGHT))
        pygame.display.set_caption("Python Games Collection")
        return win

    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False
            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    running = False
                elif event.key in (pygame.K_UP, pygame.K_w):
                    selected = (selected - 1) % len(GAMES)
                elif event.key in (pygame.K_DOWN, pygame.K_s):
                    selected = (selected + 1) % len(GAMES)
                elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    screen = launch(selected)
            elif event.type == pygame.MOUSEMOTION:
                for i in range(len(GAMES)):
                    if card_rect(i).collidepoint(event.pos):
                        selected = i
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for i in range(len(GAMES)):
                    if card_rect(i).collidepoint(event.pos):
                        screen = launch(i)
                        break

        draw_menu(screen, fonts, selected)
        clock.tick(60)

    pygame.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
