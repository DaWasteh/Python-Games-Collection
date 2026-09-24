"""Headless regression tests for Psykanoid gameplay and startup."""

from __future__ import annotations

import math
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

import psykanoid as game_module  # noqa: E402


class PressedKeys:
    """Small pygame.key.ScancodeWrapper stand-in for movement tests."""

    def __init__(self, *pressed):
        self.pressed = set(pressed)

    def __getitem__(self, key):
        return key in self.pressed


class GeometryTests(unittest.TestCase):
    def test_visual_particles_do_not_advance_gameplay_rng(self):
        random.seed(8128)
        expected = random.random()
        random.seed(8128)

        game_module.Particle(20, 20, game_module.COLOR_P1)

        self.assertEqual(random.random(), expected)

    def test_paddles_are_clamped_to_both_screen_edges(self):
        paddle = game_module.Paddle(2, game_module.COLOR_P1, 1)
        paddle.move(PressedKeys(pygame.K_a))
        self.assertEqual(paddle.rect.left, 0)

        paddle.rect.right = game_module.SCREEN_WIDTH - 2
        paddle.move(PressedKeys(pygame.K_d))
        self.assertEqual(paddle.rect.right, game_module.SCREEN_WIDTH)

    def test_circle_collision_rejects_aabb_corner_false_positive(self):
        rect = pygame.Rect(10, 10, 20, 20)

        # Bounding boxes overlap at the corner, but the circle itself does not.
        self.assertIsNone(game_module.circle_rect_collision(7, 7, 4, rect))
        self.assertIsNotNone(game_module.circle_rect_collision(7, 20, 4, rect))


class GameTests(unittest.TestCase):
    def setUp(self):
        self.game = game_module.Game()
        self.game.sound_manager.muted = True
        pygame.event.clear()

    def tearDown(self):
        pygame.event.clear()

    def test_headless_start_and_draw(self):
        self.game._draw()
        self.assertEqual(
            self.game.screen.get_size(),
            (game_module.SCREEN_WIDTH, game_module.SCREEN_HEIGHT),
        )

        self.game.game_mode = "SINGLEPLAYER"
        self.game._start_run()
        self.game._draw()

        self.assertEqual(self.game.state, "PLAYING")
        self.assertEqual(sum(ball.active for ball in self.game.balls), 1)
        self.assertEqual(
            len(self.game.bricks),
            game_module.GRID_ROWS * game_module.GRID_COLS,
        )

    def test_center_paddle_hit_keeps_horizontal_motion(self):
        self.game.game_mode = "SINGLEPLAYER"
        self.game._start_run()
        paddle = self.game.paddles[0]
        ball = self.game.balls[0]
        ball.launched = True
        ball.x = float(paddle.rect.centerx)
        ball.y = float(paddle.rect.top - ball.radius - 1)
        ball.dx = 0.0
        ball.dy = ball.base_speed

        self.game._update_playing()

        self.assertLess(ball.dy, 0)
        self.assertGreater(abs(ball.dx), 0.5)

    def test_ball_life_owner_cannot_be_stolen_or_deadlock_match(self):
        self.game.game_mode = "2PLAYER"
        self.game._start_run()
        p1_ball, p2_ball = self.game.balls

        # P2 may steal points by returning P1's ball, but never P1's life.
        p1_ball.player_num = 2
        p1_ball.color = game_module.COLOR_P2
        self.game.lives = {1: 1, 2: 3}
        self.game.scores = {1: 40, 2: 100}
        self.game._lose_life(p1_ball)

        self.assertEqual(self.game.lives, {1: 0, 2: 3})
        self.assertEqual(self.game.scores, {1: 0, 2: 100})
        self.assertFalse(p1_ball.active)
        self.assertTrue(p2_ball.active)
        self.assertEqual(self.game.state, "PLAYING")

    def test_brick_collision_resolves_penetration_and_reflects(self):
        self.game.game_mode = "SINGLEPLAYER"
        self.game._start_run()
        ball = self.game.balls[0]
        brick = self.game.bricks[0]
        brick.max_hits = 2
        brick.hits = 0

        ball.launched = True
        ball.x = float(brick.rect.centerx)
        ball.y = float(brick.rect.top - ball.radius + 2)
        ball.dx = 0.0
        ball.dy = 7.0
        self.game._handle_collisions()

        self.assertLess(ball.dy, 0)
        self.assertEqual(brick.hits, 1)
        self.assertIn(brick, self.game.bricks)

    def test_launch_requires_a_new_keydown_after_life_loss(self):
        self.game.game_mode = "SINGLEPLAYER"
        self.game._start_run()
        ball = self.game.balls[0]

        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_w, mod=0))
        self.game._handle_events()
        self.assertTrue(ball.launched)

        self.game._lose_life(ball)
        self.assertFalse(ball.launched)
        self.game._update_playing()
        self.assertFalse(ball.launched)

    def test_pause_and_new_run_reset_transient_state(self):
        self.game.game_mode = "SINGLEPLAYER"
        self.game._start_run()
        self.game.level_flash_frames = 77

        pygame.event.post(
            pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0)
        )
        self.game._handle_events()
        self.assertEqual(self.game.state, "PAUSED")

        self.game._start_run()
        self.assertEqual(self.game.level, 1)
        self.assertEqual(self.game.level_flash_frames, 0)

    def test_synth_sound_matches_mixer_format_and_duration(self):
        self.assertEqual(pygame.mixer.get_init(), (44100, -16, 1))
        sound = self.game.sound_manager.sounds["paddle_hit"]
        self.assertAlmostEqual(sound.get_length(), 0.08, delta=0.015)

    def _solo_ball(self):
        self.game.game_mode = "SINGLEPLAYER"
        self.game._start_run()
        ball = self.game.balls[0]
        ball.launched = True
        return ball

    def test_fast_ball_does_not_tunnel_through_brick_corner(self):
        ball = self._solo_ball()
        target = game_module.Brick(252, 103, game_module.COLOR_P1, max_hits=2)
        spare = game_module.Brick(700, 103, game_module.COLOR_P1, max_hits=2)
        self.game.bricks = [target, spare]
        ball.x, ball.y = 331.2, 138.5
        ball.prev_y = ball.y
        ball.dx, ball.dy = 1.5, -11.91

        for _ in range(4):
            self.game._update_playing()

        self.assertEqual(target.hits, 1)
        self.assertGreater(ball.dy, 0)

    def test_corner_bounce_never_leaves_ball_nearly_horizontal(self):
        ball = self._solo_ball()
        brick = game_module.Brick(400, 235, game_module.COLOR_P1, max_hits=2)
        self.game.bricks = [brick]
        speed = 8.0
        angle = math.radians(0.12 * 60)
        velocity = (speed * math.sin(angle), -speed * math.cos(angle))
        normal = (-speed - velocity[0], -velocity[1])
        length = math.hypot(*normal)
        normal = (normal[0] / length, normal[1] / length)
        ball.x = brick.rect.left + 7 * normal[0]
        ball.y = brick.rect.bottom + 7 * normal[1]
        ball.dx, ball.dy = velocity

        self.game._handle_collisions()

        self.assertGreaterEqual(abs(ball.dy), 0.2 * math.hypot(ball.dx, ball.dy))

    def test_ball_below_paddle_top_is_not_rescued(self):
        ball = self._solo_ball()
        self.game.bricks = [game_module.Brick(700, 103, game_module.COLOR_P1, 2)]
        paddle = self.game.paddles[0]
        ball.x = float(paddle.rect.right + 5)
        ball.y = float(paddle.rect.top + 6)
        ball.prev_y = ball.y
        ball.dx, ball.dy = -2.0, 3.0

        self.game._update_playing()

        self.assertGreater(ball.y, paddle.rect.top)
        self.assertGreater(ball.dy, 0)

    def test_fire_key_cannot_skip_fresh_game_over_screen(self):
        self.game.game_mode = "SINGLEPLAYER"
        self.game._start_run()
        self.game.lives[1] = 0
        self.game._check_game_over()
        self.assertEqual(self.game.state, "GAME_OVER")

        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE, mod=0))
        self.game._handle_events()
        self.assertEqual(self.game.state, "GAME_OVER")

        self.game.game_over_ticks -= game_module.GAME_OVER_INPUT_LOCK_MS
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_SPACE, mod=0))
        self.game._handle_events()
        self.assertEqual(self.game.state, "PLAYING")

    def test_every_level_layout_is_clearable(self):
        for level in range(1, 2 * len(game_module.LEVEL_PATTERNS) + 1):
            bricks = game_module.build_level_bricks(level)
            self.assertTrue(bricks, level)
            self.assertTrue(all(1 <= brick.max_hits <= 3 for brick in bricks))
            self.assertTrue(
                all(
                    brick.rect.top > game_module.TOP_BAR_HEIGHT
                    and brick.rect.bottom < game_module.PADDLE_Y
                    for brick in bricks
                )
            )

    def test_all_scenes_render_with_effects(self):
        ball = self._solo_ball()
        self.game.level = 4
        self.game._build_level()
        ball = self.game.balls[0]
        ball.launch()
        for brick in list(self.game.bricks)[:3]:
            self.game._destroy_brick(brick, ball)
        self.game._lose_life(ball)
        for state in ("PLAYING", "PAUSED", "GAME_OVER", "MENU"):
            self.game.state = state
            self.game._draw()
        self.assertLessEqual(len(self.game.particles), game_module.MAX_PARTICLES)


def tearDownModule():
    pygame.quit()


if __name__ == "__main__":
    unittest.main()
