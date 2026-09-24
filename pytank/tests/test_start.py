"""Headless lifecycle and rendering regressions for PyTank."""

from __future__ import annotations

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


class GameLifecycleTests(unittest.TestCase):
    def setUp(self) -> None:
        self.game = pytank.GameManager()
        self.game.sound_manager._sound_available = False

    def tearDown(self) -> None:
        self.game.sound_manager.stop_music()
        pygame.quit()

    def test_version_and_logical_display_size(self) -> None:
        self.assertEqual(pytank.VERSION, "1.2.0")
        self.assertEqual(
            self.game.screen.get_size(),
            (pytank.Config.WIDTH, pytank.Config.HEIGHT),
        )

    def test_all_screens_draw_headlessly(self) -> None:
        self.game.draw()

        self.game.game_mode = pytank.GameMode.HORDE
        self.game.game_state = pytank.GameState.LEVEL_SELECT
        self.game.draw()

        self.game.reset_game(pytank.GameMode.MISSIONS, "mission_1")
        for state in (
            pytank.GameState.PLAYING,
            pytank.GameState.PAUSED,
            pytank.GameState.GAME_OVER,
            pytank.GameState.VICTORY,
        ):
            self.game.game_state = state
            self.game.draw()

        self.assertLessEqual(len(self.game._font_cache), 64)
        self.assertLessEqual(len(self.game._text_cache), pytank.Config.TEXT_CACHE_MAX)
        self.assertLessEqual(len(self.game._menu_background_cache), 1)

    def test_run_cleans_up_pygame_after_render_error(self) -> None:
        def broken_draw() -> None:
            raise RuntimeError("render failed")

        self.game.draw = broken_draw
        with self.assertRaisesRegex(RuntimeError, "render failed"):  # noqa: PT027
            self.game.run()

        self.assertFalse(pygame.get_init())
        self.assertFalse(pygame.display.get_init())

    def test_warm_render_does_not_create_more_fonts(self) -> None:
        self.game.draw()
        font_count = len(self.game._font_cache)
        fit_count = len(self.game._fit_font_cache)

        for _ in range(8):
            self.game.draw()

        self.assertEqual(len(self.game._font_cache), font_count)
        self.assertEqual(len(self.game._fit_font_cache), fit_count)

    @unittest.skipUnless(
        hasattr(pygame, "WINDOWFOCUSLOST"),
        "SDL build has no focus event",
    )
    def test_focus_loss_pauses_active_game(self) -> None:
        self.game.reset_game(pytank.GameMode.HORDE, "classic")
        self.game.game_state = pytank.GameState.PLAYING
        pygame.event.post(pygame.event.Event(pygame.WINDOWFOCUSLOST))

        self.game.handle_events()

        self.assertEqual(self.game.game_state, pytank.GameState.PAUSED)


if __name__ == "__main__":
    unittest.main()
