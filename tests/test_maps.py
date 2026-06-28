"""Headless-Verifikation der Karten und der Horde-Spawn-Logik.

Prüft:
- Alle Arena- und Missions-Maps generieren ohne Fehler.
- Spawn-Ecken und Eagle-Zelle sind nicht von Wänden blockiert.
- Das freie Spielfeld ist (nahezu) vollständig verbunden.
- Im Horde-Modus erscheinen Gegner über die Telegraph-Warteschlange.
"""
import os
import sys

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pygame

pygame.init()

import pytank  # noqa: E402
from pytank import Config, GameManager, GameMode, MapGenerator  # noqa: E402

GRID_W = Config.WIDTH // Config.GRID_SIZE
GRID_H = Config.HEIGHT // Config.GRID_SIZE
KEY_CELLS = [
    ("spawn_tl", 2, 2),
    ("spawn_tr", GRID_W - 3, 2),
    ("spawn_bl", 2, GRID_H - 3),
    ("spawn_br", GRID_W - 3, GRID_H - 3),
    ("eagle", GRID_W // 2, GRID_H - 2),
]


def _blocked_grid(walls):
    blocked = [[False] * GRID_W for _ in range(GRID_H)]
    for gy in range(GRID_H):
        for gx in range(GRID_W):
            cell = pygame.Rect(gx * Config.GRID_SIZE, gy * Config.GRID_SIZE,
                               Config.GRID_SIZE, Config.GRID_SIZE)
            for wall in walls:
                if cell.colliderect(wall.rect):
                    blocked[gy][gx] = True
                    break
    return blocked


def _connected_ratio(blocked):
    total_open = sum(1 for y in range(GRID_H) for x in range(GRID_W) if not blocked[y][x])
    if total_open == 0:
        return 0.0, False
    start = (GRID_W // 2, GRID_H // 2)
    if blocked[start[1]][start[0]]:
        # Nächste offene Zelle zur Mitte suchen.
        found = None
        for y in range(GRID_H):
            for x in range(GRID_W):
                if not blocked[y][x]:
                    found = (x, y)
                    break
            if found:
                break
        if not found:
            return 0.0, False
        start = found
    seen = {start}
    stack = [start]
    while stack:
        x, y = stack.pop()
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if 0 <= nx < GRID_W and 0 <= ny < GRID_H and not blocked[ny][nx] and (nx, ny) not in seen:
                seen.add((nx, ny))
                stack.append((nx, ny))
    return len(seen) / total_open, True


def test_maps_generate_and_playable():
    all_maps = list(Config.MAP_ORDER) + list(Config.MISSION_ORDER)
    problems = []
    for map_key in all_maps:
        for seed in (1, 7, 42):
            walls = MapGenerator(map_key, seed=seed).generate()
            assert walls is not None, f"{map_key}: generate() lieferte None"
            blocked = _blocked_grid(walls)
            for label, gx, gy in KEY_CELLS:
                if blocked[gy][gx]:
                    problems.append(f"{map_key} seed={seed}: {label} ({gx},{gy}) blockiert")
            ratio, has_open = _connected_ratio(blocked)
            if not has_open or ratio < 0.95:
                problems.append(f"{map_key} seed={seed}: verbunden {ratio:.0%} (<95%)")
    assert not problems, "Karten-Probleme:\n  " + "\n  ".join(problems)
    print(f"OK: {len(all_maps)} Maps generiert, Spawns/Eagle frei, Feld verbunden.")


def test_horde_telegraph_spawning():
    game = GameManager()
    game.difficulty = pytank.Difficulty.EASY
    game.reset_game(GameMode.HORDE, "classic")
    game.game_state = pytank.GameState.PLAYING
    # Welle 1 anstoßen (next_wave setzt enemies_to_spawn).
    game.wave_manager.next_wave()

    seen_enemy_or_pending = False
    for _ in range(200):
        game.update()
        if game.enemies or (game.wave_manager and game.wave_manager.pending_spawns):
            seen_enemy_or_pending = True
        if game.game_state != pytank.GameState.PLAYING:
            break
    assert seen_enemy_or_pending, "Horde: kein Gegner/Telegraph nach 200 Frames"
    print(f"OK: Horde-Spawn funktioniert (Eagle HP {game.eagle.health}, "
          f" Gegner {len(game.enemies)}, wartend {len(game.wave_manager.pending_spawns)}.")

    # Welle abschließen: alle Gegner + Telegraph leeren und enemies_to_spawn=0.
    game.enemies.clear()
    game.wave_manager.pending_spawns.clear()
    game.wave_manager.enemies_to_spawn = 0
    game.update()
    assert game.wave_manager.current_wave >= 2, "Horde: Welle ist nicht fortgeschritten"
    print(f"OK: Welle nach Clear auf {game.wave_manager.current_wave} fortgeschritten.")
    pygame.quit()


if __name__ == "__main__":
    test_maps_generate_and_playable()
    pygame.init()
    test_horde_telegraph_spawning()
    print("Alle Karten-/Horde-Tests erfolgreich!")
