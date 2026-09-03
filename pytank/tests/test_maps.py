"""Map generation and horde-spawn regressions for PyTank."""

from __future__ import annotations

import os
import random
import sys
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

import pygame  # noqa: E402

import pytank  # noqa: E402

GRID_W = pytank.Config.WIDTH // pytank.Config.GRID_SIZE
GRID_H = pytank.Config.HEIGHT // pytank.Config.GRID_SIZE
KEY_CELLS = (
    (2, 2),
    (GRID_W - 3, 2),
    (2, GRID_H - 3),
    (GRID_W - 3, GRID_H - 3),
    (GRID_W // 2, GRID_H - 2),
)


def blocked_grid(walls):
    blocked = [[False] * GRID_W for _ in range(GRID_H)]
    for grid_y in range(GRID_H):
        for grid_x in range(GRID_W):
            cell = pygame.Rect(
                grid_x * pytank.Config.GRID_SIZE,
                grid_y * pytank.Config.GRID_SIZE,
                pytank.Config.GRID_SIZE,
                pytank.Config.GRID_SIZE,
            )
            blocked[grid_y][grid_x] = any(cell.colliderect(wall.rect) for wall in walls)
    return blocked


def connected_ratio(blocked):
    open_cells = {
        (x, y) for y in range(GRID_H) for x in range(GRID_W) if not blocked[y][x]
    }
    if not open_cells:
        return 0.0

    start = min(
        open_cells,
        key=lambda point: abs(point[0] - GRID_W // 2) + abs(point[1] - GRID_H // 2),
    )
    seen = {start}
    stack = [start]
    while stack:
        x, y = stack.pop()
        for neighbor in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if neighbor in open_cells and neighbor not in seen:
                seen.add(neighbor)
                stack.append(neighbor)
    return len(seen) / len(open_cells)


class MapTests(unittest.TestCase):
    def tearDown(self) -> None:
        pygame.quit()

    def test_all_maps_are_connected_and_keep_key_cells_open(self) -> None:
        map_keys = (*pytank.Config.MAP_ORDER, *pytank.Config.MISSION_ORDER)
        for map_key in map_keys:
            for seed in (1, 7, 42):
                with self.subTest(map=map_key, seed=seed):
                    walls = pytank.MapGenerator(map_key, seed=seed).generate()
                    blocked = blocked_grid(walls)
                    self.assertTrue(
                        all(not blocked[y][x] for x, y in KEY_CELLS),
                    )
                    self.assertGreaterEqual(connected_ratio(blocked), 0.95)

    def test_initial_spawns_are_collision_free_and_outside_hud(self) -> None:
        game = pytank.GameManager()
        game.sound_manager._sound_available = False
        random.seed(2026)
        modes_and_maps = (
            (pytank.GameMode.FFA, pytank.Config.MAP_ORDER),
            (pytank.GameMode.HORDE, pytank.Config.MAP_ORDER),
            (pytank.GameMode.MISSIONS, pytank.Config.MISSION_ORDER),
        )

        for mode, map_keys in modes_and_maps:
            for coop in (False, True):
                for map_key in map_keys:
                    with self.subTest(mode=mode, coop=coop, map=map_key):
                        game.coop_enabled = coop
                        game.reset_game(mode, map_key)
                        entities = game.players + game.enemies
                        self.assertEqual(len(game.players), 2 if coop else 1)
                        self.assertFalse(
                            any(
                                first.rect.colliderect(second.rect)
                                for index, first in enumerate(entities)
                                for second in entities[index + 1 :]
                            )
                        )
                        self.assertFalse(
                            any(
                                entity.rect.colliderect(wall.rect)
                                for entity in entities
                                for wall in game.walls
                            )
                        )
                        self.assertTrue(
                            all(260 <= player.rect.y < 1000 for player in game.players)
                        )

        game.sound_manager.stop_music()

    def test_seeded_generation_is_deterministic(self) -> None:
        first = pytank.MapGenerator("industrial", seed=23).generate()
        second = pytank.MapGenerator("industrial", seed=23).generate()
        first_layout = [(wall.rect.copy(), wall.wall_type) for wall in first]
        second_layout = [(wall.rect.copy(), wall.wall_type) for wall in second]
        self.assertEqual(first_layout, second_layout)

    def test_seeded_preview_generation_does_not_reseed_gameplay_rng(self) -> None:
        random.seed(193)
        expected = random.random()
        random.seed(193)

        pytank.MapGenerator("desert", seed=7).generate()

        self.assertEqual(random.random(), expected)

    def test_horde_telegraph_spawns_and_wave_advances(self) -> None:
        game = pytank.GameManager()
        game.sound_manager._sound_available = False
        game.difficulty = pytank.Difficulty.EASY
        game.reset_game(pytank.GameMode.HORDE, "classic")
        game.game_state = pytank.GameState.PLAYING

        appeared = False
        for _ in range(240):
            game.update()
            if game.enemies or game.wave_manager.pending_spawns:
                appeared = True
                break
        self.assertTrue(appeared)

        game.enemies.clear()
        game.wave_manager.pending_spawns.clear()
        game.wave_manager.enemies_to_spawn = 0
        previous_wave = game.wave_manager.current_wave
        game.update()
        self.assertEqual(game.wave_manager.current_wave, previous_wave + 1)
        game.sound_manager.stop_music()


if __name__ == "__main__":
    unittest.main()
