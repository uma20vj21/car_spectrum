"""Regressions for atomic AUX metadata, fixed text fields and offscreen decks."""

import base64
import json
import os
import time
import unittest
from dataclasses import asdict, replace
from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock, patch

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
import numpy as np
import pygame

from car_dsp_lab.audio.display_pcm import DisplayPcm
from car_dsp_lab.common.paths import PROJECT_ROOT
from car_dsp_lab.controllers.character_clock import CharacterClock
from car_dsp_lab.controllers.embedded_engine import EmbeddedEngine, MemoryInput
from car_dsp_lab.models.aux_media import AuxMedia, clean_title
from car_dsp_lab.models.display_settings import DisplaySettings
from car_dsp_lab.models.dpx910 import Profile910
from car_dsp_lab.models.dpx9000 import Info9000
from car_dsp_lab.models.dpx9000_opening import RETURN_TIME
from car_dsp_lab.processing.dpx910_text import Text910
from car_dsp_lab.processing.japanese_text import JapaneseText
from car_dsp_lab.views.dpx910_skin import Skin910
from car_dsp_lab.views.dpx9000_text import Text9000


class MediaTests(unittest.TestCase):
    """A title and a timeline must always belong to one fresh player sample."""

    def sample(self, **patch):
        """Create a deterministic player sample without launching any player."""
        return AuxMedia.read(
            {
                "available": True,
                "title": "夜のドライブ",
                "timeline_available": True,
                "position": 59.4,
                "duration": 120,
                "playing": True,
                **patch,
            },
            10,
        )

    def test_play_pause_and_exact_second_boundary(self):
        self.assertAlmostEqual(self.sample().elapsed(11), 60.4)
        self.assertAlmostEqual(self.sample(playing=False).elapsed(11), 59.4)

    def test_duration_seek_and_expiry(self):
        self.assertEqual(self.sample(position=119.9).elapsed(11), 120)
        self.assertEqual(self.sample(position=4, playing=False).elapsed(11), 4)
        self.assertIsNone(self.sample().elapsed(13.01))
        self.assertEqual(self.sample().visible_title(13.01), "")

    def test_title_and_time_availability_are_independent(self):
        self.assertEqual(self.sample(timeline_available=False).visible_title(11), "夜のドライブ")
        self.assertIsNone(self.sample(timeline_available=False).elapsed(11))
        self.assertEqual(self.sample(title="", available=False).elapsed(11), 60.4)

    def test_invalid_time_is_never_interpolated(self):
        for value in (-1, float("nan"), float("inf"), True, "30"):
            with self.subTest(value=value):
                self.assertIsNone(self.sample(position=value).elapsed(11))

    def test_unicode_normalization_and_length(self):
        self.assertEqual(clean_title("か\u3099\n夜\x00の歌"), "が 夜の歌")
        self.assertEqual(len(clean_title("漢" * 1000)), 512)
        self.assertEqual(AuxMedia.from_wire(self.sample().wire()), self.sample())

    def test_already_interpolated_position_has_only_one_age(self):
        value = AuxMedia.read(
            {"position": 60, "timeline_available": True, "playing": True}, 10.5, sampled_at=10
        )
        self.assertEqual(value.elapsed(11), 61)

    def test_artist_is_normalized_atomic_optional_and_expires_with_title(self):
        sample = self.sample(artist="か\u3099く\n団\x00")
        self.assertEqual(sample.visible_artist(11), "がく 団")
        self.assertEqual(sample.display_title(11), "夜のドライブ / がく 団")
        self.assertEqual(sample.display_title(11, show_artist=False), "夜のドライブ")
        self.assertEqual(sample.display_title(13.01), "")
        self.assertEqual(AuxMedia.from_wire(sample.wire()), sample)
        self.assertEqual(self.sample(artist="").display_title(11), "夜のドライブ")
        self.assertEqual(self.sample(title="", artist="歌手").display_title(11), "No Info / 歌手")
        self.assertEqual(self.sample(artist="古い歌手", available=False).display_title(11), "")
        self.assertEqual(self.sample(artist={}).visible_artist(11), "")

    def test_old_wire_without_artist_remains_compatible(self):
        wire = self.sample(artist="歌手").wire()
        wire.pop("artist")
        wire.pop("artist_known")
        self.assertEqual(AuxMedia.from_wire(wire).display_title(11), "夜のドライブ")


class SettingsTests(unittest.TestCase):
    """Image changes persist independently of the original 770 pattern fields."""

    def test_round_trip_preserves_all_three_decks(self):
        original = DisplaySettings().update(
            {
                "model": "dpx9000",
                "analyzer_9000": 12,
                "analyzer_910": 7,
                "mode": "plasma",
                "top_9000": "clock",
                "opening_on_switch": False,
                "beat_sync_9000": True,
            }
        )
        restored = DisplaySettings.load(asdict(original))
        self.assertEqual(restored, original)
        self.assertEqual(restored.update({"model": "dpx910"}).mode, "plasma")
        self.assertEqual(restored.update({"model": "dpx770"}).analyzer_9000, 12)
        self.assertFalse(DisplaySettings.load({"model": "dpx9000"}).beat_sync_9000)

    def test_invalid_indices_and_types_are_rejected(self):
        for changes in (
            {"model": "other"},
            {"analyzer_9000": 13},
            {"analyzer_910": -1},
            {"red_9000": True},
            {"opening_on_switch": 1},
            {"beat_sync_9000": 1},
            {"top_910": "character"},
        ):
            with self.subTest(changes=changes), self.assertRaises((ValueError, TypeError)):
                DisplaySettings().update(changes)

    def test_delayed_failure_cannot_close_a_newer_image(self):
        from car_dsp_lab.controllers.backend import dispatch

        controller = SimpleNamespace(
            embedded=SimpleNamespace(generation=3, fail=Mock()),
            display=DisplaySettings(model="dpx9000"),
            changed=Mock(),
        )
        dispatch(controller, "display_failed", {"model": "dpx9000", "epoch": 2})
        dispatch(controller, "display_failed", {"model": "dpx910", "epoch": 3})
        controller.embedded.fail.assert_not_called()
        dispatch(controller, "display_failed", {"model": "dpx9000", "epoch": 3})
        controller.embedded.fail.assert_called_once()
        controller.changed.assert_called_once()


class DisplayTests(unittest.TestCase):
    """Use the actual approved fonts and renderers without audio devices."""

    @classmethod
    def setUpClass(cls):
        pygame.display.init()
        pygame.display.set_mode((1, 1))
        pygame.font.init()

    def test_native_japanese_keeps_approved_five_glyphs(self):
        font = JapaneseText()
        approved = json.loads(
            (PROJECT_ROOT / "src/car_dsp_lab/assets/dpx9000/japanese.json").read_text("utf-8")
        )
        for char in "調整モード":
            self.assertEqual(list(font.glyph(char)), approved["glyphs"][char])
        for char in "夜空漢字かなカナ":
            self.assertIsNotNone(font.glyph(char))
        self.assertIsNone(font.glyph("🪐"))

    def test_uncovered_character_is_exactly_underscore_on_both_decks(self):
        font = Text9000()
        self.assertEqual(
            pygame.image.tobytes(font.glyph("🪐"), "RGB"),
            pygame.image.tobytes(font.glyph("_"), "RGB"),
        )
        text = Text910(Profile910())
        np.testing.assert_array_equal(text.raster("🪐"), text.raster("_"))

    def test_9000_title_scroll_never_moves_or_overwrites_time(self):
        font = Text9000()
        info = Info9000("aux", "日本語の長い曲名 Midnight 0123456789" * 2, value="12:59")
        first = pygame.surfarray.array3d(font.render(info))
        second = pygame.surfarray.array3d(font.render(replace(info, offset=110)))
        np.testing.assert_array_equal(
            first[round(174 * 1560 / 256) :], second[round(174 * 1560 / 256) :]
        )
        self.assertFalse(np.array_equal(first[320:950], second[320:950]))

    def test_910_numeric_title_is_clipped_before_fixed_time(self):
        profile = Profile910()
        text, skin = Text910(profile), Skin910(profile)
        pixels = text.aux("0123456789" * 10, 779, 0)
        first = pygame.surfarray.array3d(skin.info(pixels, tuple(text.numbers)))
        pixels = text.aux("0123456789" * 10, 779, 7)
        second = pygame.surfarray.array3d(skin.info(pixels, tuple(text.numbers)))
        start = round(174 * first.shape[0] / 256)
        np.testing.assert_array_equal(first[start:], second[start:])

    def test_pcm_is_bounded_and_format_change_discards_old_samples(self):
        history = DisplayPcm()
        for _ in range(40):
            history.push(np.ones((2048, 2)), 48000)
        self.assertLessEqual(history.count, 32768)
        self.assertEqual(history.snapshot()[0].shape, (4096, 2))
        history.push(np.zeros((2048, 2)), 96000)
        self.assertEqual(history.count, 2048)
        data, rate = history.snapshot()
        self.assertEqual(rate, 96000)
        self.assertEqual(np.max(data), 0)

    def test_native_rate_conversion_keeps_tone_frequency(self):
        source = MemoryInput()
        x = np.sin(np.arange(8192) * 2 * np.pi * 1000 / 96000).astype("<f4")
        source.accept(base64.b64encode(np.column_stack((x, x)).tobytes()), 96000)
        spectrum = np.abs(np.fft.rfft(source.window(4096)[:, 0]))
        frequency = np.argmax(spectrum) * 48000 / 4096
        self.assertLess(abs(frequency - 1000), 12)

    def packet(self, model, **patch):
        """Build real worker input with a known test song and no audio output."""
        now = time.monotonic()
        return {
            "model": model,
            "epoch": 1,
            "display": asdict(DisplaySettings()),
            "pcm": base64.b64encode(np.zeros((4096, 2), "<f4").tobytes()).decode(),
            "pcm_rate": 48000,
            "play_opening": False,
            "source": "AUX",
            "media": AuxMedia.read(
                {
                    "title": "かな漢字 Song",
                    "available": True,
                    "position": 65,
                    "timeline_available": True,
                },
                now,
            ).wire(),
            "parent": {
                "dsp_enabled": False,
                "sound_field": "k_bypass",
                "eq": {"name": "Flat", "gains": [0.0] * 9, "enabled": False},
            },
            **patch,
        }

    def test_changed_response_reaches_live_9000_and_910_without_resetting_levels(self):
        """An old packet defaults to four; changing speed preserves the current signal."""
        for model in ("dpx9000", "dpx910"):
            packet = self.packet(model)
            del packet["display"]["spectrum_response"]
            engine = EmbeddedEngine(packet)
            self.addCleanup(engine.controller.close)
            meter = engine.controller.analyzer if model == "dpx9000" else engine.controller.spectrum
            self.assertEqual(meter.response, 4)
            meter.values.fill(.6)
            for step in (1, 5):
                packet["display"]["spectrum_response"] = step
                engine.apply(packet)
                self.assertEqual(meter.response, step)
                np.testing.assert_array_equal(meter.values, np.full_like(meter.values, .6))
                if model == "dpx9000":
                    self.assertIs(meter.window, engine.controller.motion.window)
            packet["display"]["spectrum_response"] = True
            with self.assertRaises(ValueError):
                engine.apply(packet)

    def test_both_engines_render_aux_with_no_audio_and_hold_paused_time(self):
        for model in ("dpx9000", "dpx910"):
            with self.subTest(model=model):
                packet = self.packet(model)
                engine = EmbeddedEngine(packet)
                image = engine.render((756, 378))
                self.assertEqual(image.get_size(), (756, 378))
                self.assertTrue(engine.controller.output.no_audio)
                if model == "dpx9000":
                    self.assertEqual(engine.controller.visual.info.value, "1:05")
                    self.assertEqual(engine.controller.visual.info.kind, "aux")
                else:
                    self.assertIn("1:05", engine.controller.frame.info_text)
                    self.assertFalse(engine.controller.frame.indicators["dsp"])

    def test_refresh_does_not_restart_opening_or_title_scroll(self):
        packet = self.packet("dpx9000", play_opening=True)
        engine = EmbeddedEngine(packet)
        display = engine.controller.display
        started, title_started = display.effect_started, display.aux_started
        engine.apply(packet)
        self.assertEqual(display.effect, "opening")
        self.assertEqual(display.effect_started, started)
        self.assertEqual(display.aux_started, title_started)

    def test_9000_att_notice_covers_the_title_without_restarting_volume_feedback(self):
        packet = self.packet("dpx9000")
        engine = EmbeddedEngine(packet)
        controller = engine.controller
        display = controller.display
        origin = time.monotonic()
        now = [origin]
        controller.clock = controller.character_clock.clock = lambda: now[0]
        controller.last_time = controller.character_clock.origin = origin

        def apply_and_render():
            """Advance the actual inline renderer without accessing a Windows endpoint."""
            with patch("car_dsp_lab.controllers.embedded_engine.time.monotonic",
                       return_value=now[0]):
                engine.apply(packet)
                engine.render((756, 378))
            return controller.visual

        packet["volume_feedback"] = {
            "serial": 3, "volume": 0.6, "action": "volume_up", "confirmed_at": origin,
        }
        up = apply_and_render()
        self.assertEqual((up.info.kind, up.info.text, up.info.value), ("volume", "Volume", "21"))
        self.assertIsNotNone(engine.renderer.text_9000)
        now[0] += 0.25
        apply_and_render()
        self.assertEqual(len(display.volume_pulses), 1)

        packet["volume_feedback"] = {
            "serial": 4, "volume": 0.55, "action": "volume_down", "confirmed_at": now[0],
        }
        down = apply_and_render()
        self.assertEqual(down.info.value, "19")
        self.assertLess(down.white.sum(), up.white.sum())
        self.assertEqual(len(display.volume_pulses), 2)

        packet["attenuated"] = True
        packet["volume_feedback"] = {
            "serial": 5, "volume": 0.2, "action": "att", "confirmed_at": now[0],
            "text": "ATT ON",
        }
        att = apply_and_render()
        self.assertEqual((att.info.text, att.effect), ("ATT ON", "volume"))
        self.assertEqual(len(display.volume_pulses), 2)
        now[0] = origin + 3.5
        self.assertEqual(apply_and_render().info.value, "19")
        now[0] = origin + 5.5
        restored = apply_and_render()
        self.assertEqual(restored.info.kind, "aux")
        self.assertTrue(restored.attenuated)
        packet["attenuated"] = False
        packet["volume_feedback"] = {
            "serial": 6, "volume": 0.55, "action": "volume_down", "confirmed_at": origin,
        }
        restored = apply_and_render()
        self.assertEqual(restored.info.kind, "aux")
        self.assertFalse(restored.attenuated)

    def test_9000_att_lamp_invalidates_the_fitted_cache_in_its_own_region(self):
        engine = EmbeddedEngine(self.packet("dpx9000"))
        renderer = engine.renderer
        size = renderer.background.get_size()
        engine.render(size)
        frame = engine.controller.visual
        heights = engine.controller.analyzer.heights

        def pixels(attenuated):
            fitted = renderer.fitted(heights, size, visual=replace(frame, attenuated=attenuated))
            return pygame.surfarray.array3d(fitted)

        off, on = pixels(False), pixels(True)
        x, y, w, h = renderer.att_roi
        self.assertLess(off[x : x + w, y : y + h, 0].max(), 100)
        self.assertGreater(on[x : x + w, y : y + h, 0].max(), 200)
        changed = np.any(on != off, axis=2)
        changed[x : x + w, y : y + h] = False
        self.assertFalse(changed.any())
        np.testing.assert_array_equal(pixels(False), off)

    def test_9000_opening_clock_starts_after_initial_pcm_conversion(self):
        packet = self.packet("dpx9000", play_opening=True, pcm_rate=44100)
        elapsed = 0.0
        accept = MemoryInput.accept

        def slow_conversion(source, encoded, rate):
            """Simulate a first import that finishes after the initial dark frame."""
            nonlocal elapsed
            accept(source, encoded, rate)
            elapsed = 2.0

        with (
            patch.object(CharacterClock, "elapsed", new_callable=PropertyMock) as clock,
            patch.object(MemoryInput, "accept", slow_conversion),
        ):
            clock.side_effect = lambda: elapsed
            engine = EmbeddedEngine(packet)
            self.assertEqual(engine.controller.display.effect, "opening")
            self.assertEqual(engine.controller.display.effect_started, elapsed)

    def test_9000_first_title_after_opening_starts_at_its_leading_edge(self):
        engine = EmbeddedEngine(self.packet("dpx9000", play_opening=True))
        engine.render((756, 378))
        display = engine.controller.display
        later = time.monotonic() + 30
        media = AuxMedia.read(
            {
                "available": True,
                "title": "かな漢字 Song",
                "position": 95,
                "timeline_available": True,
            },
            later,
        )
        display.receive_media(media, later)
        display.aux_started = later - 30
        display.effect_started = display.elapsed - RETURN_TIME - 0.1
        engine.render((756, 378))
        self.assertEqual(engine.controller.visual.info.kind, "aux")
        self.assertEqual(engine.controller.visual.info.offset, 0)
        self.assertEqual(display.aux_started, later)

    def test_910_title_restarts_after_clock_without_moving_elapsed_time(self):
        engine = EmbeddedEngine(self.packet("dpx910"))
        engine.render((756, 351))
        controller = engine.controller
        controller.state.source_info_page = 1
        engine.render((756, 351))
        controller.aux_started = time.monotonic() - 30
        controller.state.source_info_page = 0
        engine.render((756, 351))
        self.assertLess(time.monotonic() - controller.aux_started, 0.5)
        self.assertIn("1:05", controller.frame.info_text)

    def test_both_engines_join_artist_and_reset_only_changed_visible_text(self):
        for model in ("dpx9000", "dpx910"):
            packet = self.packet(model)
            media = AuxMedia.read({"title": "夜の歌", "artist": "歌手 Artist",
                                   "position": 65, "timeline_available": True}, time.monotonic())
            packet["media"] = media.wire()
            engine = EmbeddedEngine(packet)
            engine.render((756, 378))
            display = engine.controller.display if model == "dpx9000" else engine.controller
            title = (display.normal_info().text if model == "dpx9000"
                     else engine.controller.frame.info_text)
            self.assertIn("夜の歌 / 歌手 Artist", title)
            started = display.aux_started
            packet["media"] = replace(media, position_s=66).wire()
            engine.apply(packet)
            self.assertEqual(display.aux_started, started)
            display.aux_started -= 10
            packet["media"] = replace(media, artist="別の歌手").wire()
            engine.apply(packet)
            self.assertGreater(display.aux_started, started - 0.01)
            self.assertIn("別の歌手", display.aux_identity[2])
            packet["display"]["show_artist"] = False
            engine.apply(packet)
            engine.render((756, 378))
            title = (display.normal_info().text if model == "dpx9000"
                     else engine.controller.frame.info_text)
            self.assertNotIn("歌手", title)
            self.assertIn("夜の歌", title)


if __name__ == "__main__":
    unittest.main()
