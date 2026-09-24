"""Regressions for gameplay, AI, audio and rendering fixes in PyTank 1.2."""

from __future__ import annotations

import math
import os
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

CONTROLS = {
    "up": pygame.K_w,
    "down": pygame.K_s,
    "left": pygame.K_a,
    "right": pygame.K_d,
    "shoot": pygame.K_SPACE,
}


class GameRegressionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.game = pytank.GameManager()
        self.game.sound_manager._sound_available = False
        pygame.event.clear()

    def tearDown(self) -> None:
        self.game.sound_manager.stop_music()
        pygame.quit()

    def test_fire_keys_cannot_skip_fresh_end_screen(self) -> None:
        self.game.reset_game(pytank.GameMode.HORDE, "classic")
        self.game.game_state = pytank.GameState.PLAYING
        self.game._enter_game_over()

        for key in (pygame.K_SPACE, pygame.K_RETURN):
            pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0))
        self.game.handle_events()
        self.assertEqual(self.game.game_state, pytank.GameState.GAME_OVER)

        self.game._end_screen_ticks -= pytank.Config.END_SCREEN_INPUT_LOCK_MS
        pygame.event.post(
            pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0)
        )
        self.game.handle_events()
        self.assertEqual(self.game.game_state, pytank.GameState.MAIN_MENU)

    def test_respawn_protection_outlasts_the_spawn_freeze(self) -> None:
        self.game.reset_game(pytank.GameMode.HORDE, "classic")
        self.game.game_state = pytank.GameState.PLAYING
        self.game.enemies = []
        player = self.game.players[0]
        player.health = 1
        bullet = pytank.Bullet(
            player.rect.x,
            player.rect.y,
            pygame.Vector2(0, 1),
            (255, 0, 0),
            "enemy",
            team_id="rust",
        )
        self.game.bullets = [bullet]

        self.game._check_bullet_collision(bullet)

        self.assertEqual(player.lives, pytank.Config.MAX_LIVES - 1)
        self.assertEqual(player.respawn_timer, pytank.Config.SPAWN_FREEZE_FRAMES)
        for _ in range(pytank.Config.SPAWN_FREEZE_FRAMES + 1):
            player.update([])
        self.assertEqual(player.respawn_timer, 0)
        self.assertTrue(player.invulnerable)
        for _ in range(pytank.Config.SPAWN_PROTECTION_FRAMES + 1):
            player.update([])
        self.assertFalse(player.invulnerable)

    def test_initial_turret_points_where_the_first_shot_flies(self) -> None:
        player = pytank.Player(1, 200, 400, (255, 255, 0), CONTROLS)

        bullet = player.shoot()

        self.assertEqual(player.rotation_angle % 360, 270)
        self.assertEqual(tuple(bullet.direction), (0.0, -1.0))

    def test_patrol_waypoints_are_never_inside_walls(self) -> None:
        self.game.reset_game(pytank.GameMode.FFA, "industrial")
        size = pytank.Config.GRID_SIZE - 10
        probe = pygame.Rect(0, 0, size, size)
        for enemy in self.game.enemies:
            route = enemy.ai._build_patrol_route(self.game.walls)
            self.assertGreaterEqual(len(route), 3)
            for point in route:
                probe.center = point
                if any(probe.colliderect(wall.rect) for wall in self.game.walls):
                    # Nur akzeptabel, wenn wirklich kein freier Punkt existierte.
                    self.fail(f"Wegpunkt {point} liegt in einer Wand")

    def test_blocked_patrol_discards_route_instead_of_waiting(self) -> None:
        self.game.reset_game(pytank.GameMode.FFA, "classic")
        enemy = self.game.enemies[0]
        enemy.rect.topleft = (400, 400)
        gs = pytank.Config.GRID_SIZE
        cage = [
            pytank.Wall(x, y, gs, gs, pytank.WallType.STEEL)
            for x, y in ((350, 400), (450, 400), (400, 350), (400, 450))
        ]
        enemy.ai.patrol_points = [(900, 900)]
        enemy.ai.current_patrol_index = 0

        for _ in range(120):
            enemy.ai._patrol(cage)

        self.assertLessEqual(enemy.ai.stuck_timer, 31)
        self.assertNotEqual(enemy.ai.patrol_points, [(900, 900)])

    def test_final_horde_wave_still_pays_bonus(self) -> None:
        self.game.reset_game(pytank.GameMode.HORDE, "classic")
        self.game.game_state = pytank.GameState.PLAYING
        waves = self.game.wave_manager
        waves.current_wave = waves.total_waves
        waves.enemies_to_spawn = 0
        waves.pending_spawns.clear()
        self.game.enemies = []
        player = self.game.players[0]
        before = player.score

        self.game.update()

        self.assertEqual(self.game.game_state, pytank.GameState.VICTORY)
        self.assertEqual(player.score, before + pytank.Config.WAVE_SCORE)

    def test_horde_is_not_lost_by_a_timer(self) -> None:
        self.game.reset_game(pytank.GameMode.HORDE, "classic")
        self.game.game_state = pytank.GameState.PLAYING
        self.game.game_time = 60 * 60 * pytank.Config.FPS

        self.game.update()

        self.assertEqual(self.game.time_limit, 0)
        self.assertNotEqual(self.game.game_state, pytank.GameState.GAME_OVER)

    def test_mission_start_keeps_distance_from_story_enemies(self) -> None:
        for coop in (False, True):
            self.game.coop_enabled = coop
            for mission in pytank.Config.MISSION_ORDER:
                self.game.reset_game(pytank.GameMode.MISSIONS, mission)
                closest = min(
                    math.dist(player.rect.center, enemy.rect.center)
                    for player in self.game.players
                    for enemy in self.game.enemies
                )
                self.assertGreaterEqual(closest, 300, (mission, coop))

    def test_long_hud_text_is_shortened_to_fit(self) -> None:
        font = self.game._get_font(16, True)
        text = self.game._ellipsize("Ausgeschieden - Partner spielt weiter", font, 120)

        self.assertTrue(text.endswith("…"))
        self.assertLessEqual(font.size(text)[0], 120)

    def test_effects_and_decals_render_and_stay_bounded(self) -> None:
        self.game.reset_game(pytank.GameMode.HORDE, "classic")
        self.game.game_state = pytank.GameState.PLAYING
        self.game.draw()
        wall = next(wall for wall in self.game.walls if wall.destructible)
        for _ in range(60):
            self.game._create_explosion((600, 600))
            self.game._create_wall_debris(wall)
            self.game._add_popup("+100", 600, 600, (255, 255, 255))
        self.game.draw()

        self.assertLessEqual(len(self.game.effects), pytank.Config.MAX_EFFECTS)
        self.assertLessEqual(len(self.game.popups), pytank.Config.MAX_POPUPS)
        self.assertLessEqual(len(self.game._decals), pytank.Config.MAX_DECALS)
        self.assertGreater(len(self.game._decals), 0)


class SoundRegressionTests(unittest.TestCase):
    def setUp(self) -> None:
        pygame.mixer.quit()
        self.sound = pytank.SoundManager(frequency=22_050, channels=8, buffer=256)
        if not self.sound._sound_available:
            self.skipTest("SDL dummy audio device is unavailable")

    def tearDown(self) -> None:
        self.sound.stop_music()
        pygame.mixer.quit()

    def test_volume_changes_do_not_trigger_new_synthesis(self) -> None:
        for _ in range(8):
            self.sound.play_shoot()
        cached = len(self.sound._sound_cache)

        for volume in (0.1, 0.33, 0.9):
            self.sound.set_sfx_volume(volume)
            for _ in range(8):
                self.sound.play_shoot()

        self.assertEqual(len(self.sound._sound_cache), cached)


if __name__ == "__main__":
    unittest.main()
