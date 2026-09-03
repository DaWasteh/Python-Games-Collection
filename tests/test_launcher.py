"""Regression tests for the collection launcher."""

from __future__ import annotations

import io
import os
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

import pygame

import launcher


class LauncherTests(unittest.TestCase):
    def tearDown(self) -> None:
        pygame.quit()

    def test_list_reports_all_existing_games(self) -> None:
        output = io.StringIO()
        with redirect_stdout(output):
            status = launcher.list_games()

        self.assertEqual(status, 0)
        self.assertIn("Psykanoid", output.getvalue())
        self.assertIn("PyTank", output.getvalue())
        self.assertNotIn("FEHLT", output.getvalue())

    def test_missing_game_returns_nonzero(self) -> None:
        missing = launcher.Game(
            "Missing",
            "Test",
            Path("does-not-exist") / "missing.py",
        )
        self.assertEqual(launcher.run_game(missing), 2)

    def test_child_exit_code_is_propagated(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            script = Path(temp_dir) / "exit_three.py"
            script.write_text("raise SystemExit(3)\n", encoding="utf-8")
            game = launcher.Game("Exit 3", "Test", script)

            self.assertEqual(launcher.run_game(game), 3)

    def test_letterboxed_touch_coordinates_map_to_logical_viewport(self) -> None:
        window_size = (1920, 1080)
        scale = min(
            window_size[0] / launcher.WIDTH,
            window_size[1] / launcher.HEIGHT,
        )
        left = (window_size[0] - launcher.WIDTH * scale) / 2

        self.assertEqual(
            launcher.touch_to_logical(left / window_size[0], 0.5, window_size),
            (0, launcher.HEIGHT // 2),
        )
        self.assertLess(launcher.touch_to_logical(0.0, 0.5, window_size)[0], 0)

    def test_menu_draws_headlessly(self) -> None:
        pygame.display.init()
        pygame.font.init()
        screen = launcher.open_display()
        self.assertIsNone(pygame.mixer.get_init())
        fonts = {
            "title": pygame.font.Font(None, 40),
            "game": pygame.font.Font(None, 30),
            "small": pygame.font.Font(None, 19),
            "tiny": pygame.font.Font(None, 16),
        }

        launcher.draw_menu(screen, fonts, 0, ("Bereit", True))

        self.assertEqual(screen.get_size(), (launcher.WIDTH, launcher.HEIGHT))


if __name__ == "__main__":
    unittest.main()
