"""Headless audio-format and volume regressions for PyTank."""

from __future__ import annotations

import os
import random
import sys
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")

PROJECT_DIR = Path(__file__).resolve().parents[1]
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

import pygame  # noqa: E402

import pytank  # noqa: E402


class SoundManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        pygame.mixer.quit()
        self.sound = pytank.SoundManager(
            frequency=22_050,
            channels=7,
            buffer=256,
        )
        if not self.sound._sound_available:
            self.skipTest("SDL dummy audio device is unavailable")

    def tearDown(self) -> None:
        self.sound.stop_music()
        pygame.mixer.quit()

    def test_mixer_uses_stereo_format_and_requested_playback_channels(self) -> None:
        self.assertEqual(pygame.mixer.get_init(), (22_050, -16, 2))
        self.assertEqual(pygame.mixer.get_num_channels(), 7)

    def test_wave_buffer_contains_complete_stereo_frames(self) -> None:
        generated = self.sound._synthesize_wave(
            "sine",
            440,
            100,
            0.25,
        )
        raw = generated.get_raw()
        expected_samples = int(22_050 * 0.1)

        self.assertEqual(len(raw), expected_samples * 4)
        self.assertAlmostEqual(generated.get_length(), 0.1, places=2)
        for offset in range(0, min(len(raw), 400), 4):
            self.assertEqual(raw[offset : offset + 2], raw[offset + 2 : offset + 4])

    def test_noise_buffer_contains_complete_stereo_frames(self) -> None:
        generated = self.sound._synthesize_noise(50, 0.2)
        raw = generated.get_raw()

        self.assertEqual(len(raw) % 4, 0)
        for offset in range(0, min(len(raw), 400), 4):
            self.assertEqual(raw[offset : offset + 2], raw[offset + 2 : offset + 4])

    def test_noise_synthesis_does_not_advance_gameplay_rng(self) -> None:
        random.seed(8128)
        expected = random.random()
        random.seed(8128)

        self.sound._synthesize_noise(20, 0.1)

        self.assertEqual(random.random(), expected)

    def test_mute_restores_exact_user_volumes(self) -> None:
        self.sound.set_music_volume(0.37)
        self.sound.set_sfx_volume(0.81)

        self.assertTrue(self.sound.toggle_mute())
        self.assertEqual(self.sound.get_music_volume(), 0.0)
        self.assertEqual(self.sound.get_sfx_volume(), 0.0)

        self.assertFalse(self.sound.toggle_mute())
        self.assertAlmostEqual(self.sound.get_music_volume(), 0.37)
        self.assertAlmostEqual(self.sound.get_sfx_volume(), 0.81)

    def test_volume_changes_do_not_mutate_configuration_defaults(self) -> None:
        defaults = (pytank.Config.MUSIC_VOLUME, pytank.Config.SFX_VOLUME)

        self.sound.set_music_volume(0.11)
        self.sound.set_sfx_volume(0.22)

        self.assertEqual(
            (pytank.Config.MUSIC_VOLUME, pytank.Config.SFX_VOLUME),
            defaults,
        )

    def test_sound_cache_is_bounded_lru(self) -> None:
        for index in range(self.sound.CACHE_MAX + 5):
            self.sound._cache_get_or_create(f"test-{index}", object)

        self.assertEqual(len(self.sound._sound_cache), self.sound.CACHE_MAX)
        self.assertNotIn("test-0", self.sound._sound_cache)
        self.assertIn(f"test-{self.sound.CACHE_MAX + 4}", self.sound._sound_cache)

    def test_concurrent_cache_misses_share_one_result(self) -> None:
        barrier = threading.Barrier(2)

        def factory():
            value = object()
            barrier.wait(timeout=2)
            return value

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(self.sound._cache_get_or_create, "shared", factory)
                for _ in range(2)
            ]
            results = [future.result(timeout=3) for future in futures]

        self.assertIs(results[0], results[1])
        self.assertEqual(len(self.sound._sound_cache), 1)

        def churn(offset):
            for index in range(600):
                key = f"concurrent-{(index + offset) % 150}"
                self.sound._cache_get_or_create(key, object)

        with ThreadPoolExecutor(max_workers=8) as executor:
            futures = [executor.submit(churn, offset) for offset in range(8)]
            for future in futures:
                future.result(timeout=5)

        self.assertLessEqual(len(self.sound._sound_cache), self.sound.CACHE_MAX)

    def test_music_thread_stops_without_waiting_for_a_full_beat(self) -> None:
        self.sound.play_music()
        start = time.perf_counter()

        self.sound.stop_music()

        self.assertLess(time.perf_counter() - start, 0.5)
        self.assertFalse(self.sound._music_playing)
        self.assertIsNone(self.sound._music_thread)


if __name__ == "__main__":
    unittest.main()
