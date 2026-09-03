"""Gameplay, collision, resource-bound, and co-op regressions for PyTank."""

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

CONTROLS = {
    "up": pygame.K_w,
    "down": pygame.K_s,
    "left": pygame.K_a,
    "right": pygame.K_d,
    "shoot": pygame.K_SPACE,
}


class MovementTests(unittest.TestCase):
    def test_letterboxed_touch_coordinates_map_to_logical_viewport(self) -> None:
        window_size = (1920, 1080)
        logical_size = (pytank.Config.WIDTH, pytank.Config.HEIGHT)

        self.assertEqual(
            pytank.normalized_touch_to_logical(
                240 / window_size[0],
                0.5,
                logical_size,
                window_size,
            ),
            (0, pytank.Config.HEIGHT // 2),
        )
        self.assertLess(
            pytank.normalized_touch_to_logical(
                0.0,
                0.5,
                logical_size,
                window_size,
            )[0],
            0,
        )

    def test_fractional_enemy_speed_is_not_lost(self) -> None:
        enemy = pytank.Enemy(100, 100, pytank.EnemyType.BRUTE)
        start_x = enemy.rect.x

        enemy.move(0.5, 0, [])
        enemy.move(0.5, 0, [])

        self.assertEqual(enemy.rect.x, start_x + 1)

    def test_diagonal_bullet_keeps_fractional_position(self) -> None:
        direction = pygame.Vector2(1, 1).normalize()
        bullet = pytank.Bullet(100, 100, direction, (255, 255, 0), "player1")

        bullet.update([])
        bullet.update([])

        expected = round(100 + direction.x * pytank.Config.BULLET_SPEED * 2)
        self.assertEqual(bullet.rect.x, expected)
        self.assertEqual(bullet.rect.y, expected)

    def test_screen_shake_never_changes_world_coordinates(self) -> None:
        entity = pytank.Entity(120, 130, 20, 20, (255, 255, 255))
        original = entity.rect.copy()

        for _ in range(20):
            entity.move(0, 0, [], screen_shake=12)

        self.assertEqual(entity.rect, original)

    def test_tanks_cannot_move_through_each_other(self) -> None:
        first = pytank.Player(1, 100, 100, (255, 255, 0), CONTROLS)
        second = pytank.Player(2, 140, 100, (0, 255, 0), CONTROLS)

        first.move(4, 0, [], blockers=[second])

        self.assertFalse(first.rect.colliderect(second.rect))
        self.assertEqual(first.rect.x, 100)

    def test_tank_cannot_move_through_eagle(self) -> None:
        player = pytank.Player(1, 100, 100, (255, 255, 0), CONTROLS)
        eagle = pytank.Eagle(140, 110)

        player.move(4, 0, [], blockers=[eagle])

        self.assertFalse(player.rect.colliderect(eagle.rect))
        self.assertEqual(player.rect.x, 100)

    def test_player_shot_starts_beyond_own_hitbox(self) -> None:
        player = pytank.Player(1, 100, 100, (255, 255, 0), CONTROLS)
        player.direction = pygame.Vector2(1, 0)

        bullet = player.shoot()

        self.assertIsNotNone(bullet)
        self.assertFalse(player.rect.colliderect(bullet.rect))


class GameRulesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.game = pytank.GameManager()
        self.game.sound_manager._sound_available = False
        self.game.game_state = pytank.GameState.PLAYING
        self.game.walls = []
        self.game.enemies = []
        self.game.bullets = []
        self.game.particles = []
        self.game.powerups = []
        self.game.eagle = None
        self.game.wave_manager = None

    def tearDown(self) -> None:
        self.game.sound_manager.stop_music()
        pygame.quit()

    @staticmethod
    def player(player_id, x, team="pythons"):
        color = (255, 255, 0) if player_id == 1 else (0, 255, 0)
        return pytank.Player(
            player_id,
            x,
            100,
            color,
            CONTROLS,
            team_id=team,
        )

    def enemy_bullet_on(self, player):
        bullet = pytank.Bullet(
            player.rect.x,
            player.rect.y,
            pygame.Vector2(0, 1),
            (255, 0, 0),
            "enemy",
            team_id="rust",
        )
        self.game.bullets.append(bullet)
        return bullet

    def test_coop_continues_until_every_player_is_eliminated(self) -> None:
        first = self.player(1, 100)
        second = self.player(2, 300)
        first.health = 1
        first.lives = 1
        second.health = 1
        second.lives = 1
        self.game.players = [first, second]

        self.game._check_bullet_collision(self.enemy_bullet_on(first))

        self.assertFalse(first.alive)
        self.assertTrue(second.alive)
        self.assertEqual(self.game.game_state, pytank.GameState.PLAYING)

        self.game._check_bullet_collision(self.enemy_bullet_on(second))

        self.assertFalse(second.alive)
        self.assertEqual(self.game.game_state, pytank.GameState.GAME_OVER)

    def test_friendly_projectile_passes_through_teammate(self) -> None:
        first = self.player(1, 100)
        second = self.player(2, 300)
        self.game.players = [first, second]
        bullet = pytank.Bullet(
            second.rect.x,
            second.rect.y,
            pygame.Vector2(1, 0),
            first.color,
            "player1",
            team_id="pythons",
            source=first,
        )
        self.game.bullets.append(bullet)
        old_health = second.health

        self.game._check_bullet_collision(bullet)

        self.assertEqual(second.health, old_health)
        self.assertIn(bullet, self.game.bullets)

    def test_mission_intro_freezes_simulation_and_can_be_skipped(self) -> None:
        self.game.reset_game(pytank.GameMode.MISSIONS, "mission_1")
        self.game.game_state = pytank.GameState.PLAYING
        old_time = self.game.game_time
        old_positions = [enemy.rect.copy() for enemy in self.game.enemies]

        self.game.update()

        self.assertEqual(self.game.game_time, old_time)
        self.assertEqual([enemy.rect for enemy in self.game.enemies], old_positions)
        self.assertGreater(self.game.mission_intro_frames, 0)

        self.game.mission_intro_frames = 0
        self.game.update()
        self.assertEqual(self.game.game_time, old_time + 1)

    def test_particle_effects_respect_global_cap(self) -> None:
        for _ in range(20):
            self.game._create_explosion((500, 500))

        self.assertEqual(len(self.game.particles), pytank.Config.MAX_PARTICLES)

    def test_visual_effects_do_not_advance_gameplay_rng(self) -> None:
        random.seed(8128)
        expected = random.random()
        random.seed(8128)

        self.game._create_explosion((500, 500))

        self.assertEqual(random.random(), expected)

    def test_mission_enemy_avoids_player_on_story_spawn(self) -> None:
        def forced_spawn(team_id="pythons") -> None:
            self.game.players = [self.player(1, 1280, team_id)]

        self.game._spawn_players = forced_spawn
        self.game.reset_game(pytank.GameMode.MISSIONS, "mission_2")

        self.assertFalse(
            any(
                player.rect.colliderect(enemy.rect)
                for player in self.game.players
                for enemy in self.game.enemies
            )
        )

    def test_defense_ai_considers_eagle_a_target(self) -> None:
        self.game.reset_game(pytank.GameMode.HORDE, "classic")
        self.game.walls = []
        player = self.game.players[0]
        player.rect.topleft = (100, 300)
        eagle = self.game.eagle
        enemy = pytank.Enemy(
            eagle.rect.x,
            eagle.rect.y - 120,
            pytank.EnemyType.GUNNER,
        )
        self.game._register_enemy(enemy)

        enemy.update_ai([player], [], eagle.rect.center)

        self.assertIs(enemy.ai.target, eagle)

    def test_player_eliminated_this_frame_cannot_collect_powerup(self) -> None:
        player = self.player(1, 100)
        player.health = 1
        player.lives = 1
        self.game.players = [player]
        self.game.enemies = [pytank.Enemy(1000, 700, pytank.EnemyType.SCOUT)]
        self.game.powerups = [
            pytank.Powerup(player.rect.x, player.rect.y, pytank.Powerup.SHIELD)
        ]
        self.enemy_bullet_on(player)

        self.game.update()

        self.assertFalse(player.alive)
        self.assertEqual(len(self.game.powerups), 1)

    def test_dead_player_is_not_a_projectile_shield(self) -> None:
        dead = self.player(1, 100)
        living = self.player(2, 100)
        dead.lives = 0
        dead.health = 0
        living.rect.x = dead.rect.x
        living.rect.y = dead.rect.y
        self.game.players = [dead, living]
        bullet = self.enemy_bullet_on(living)
        old_health = living.health

        self.game._check_bullet_collision(bullet)

        self.assertEqual(living.health, old_health - 1)


if __name__ == "__main__":
    unittest.main()
