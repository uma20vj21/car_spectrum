"""910MD acceptance checks: official stills, controls, PCM and independent layers."""

import json
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame

from car_dsp_lab.audio.reference_audio import ReferenceClip, tone
from car_dsp_lab.controllers.backend import dispatch
from car_dsp_lab.controllers.dpx910_controller import Controller910
from car_dsp_lab.controllers.dpx910_input import Input910
from car_dsp_lab.models.dpx910 import ASSETS, MODES, PAGES, Profile910
from car_dsp_lab.processing.dpx910_modes import (
    ManualExampleProvider,
    ObservedVideoProvider,
    ProceduralAnalyzerProvider,
)
from car_dsp_lab.processing.dpx910_text import Text910
from car_dsp_lab.views.dpx910_skin import Skin910
from car_dsp_lab.views.dpx910_view import View910


class Dpx910Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.profile = Profile910()
        pygame.font.init()

    def setUp(self):
        self.now = [0.0]
        self.output = Mock()
        self.c = Controller910(
            self.profile, no_audio=True, clock=lambda: self.now[0], output=self.output
        )
        self.addCleanup(self.c.close)

    def advance(self, seconds):
        self.now[0] += seconds
        return self.c.tick()

    def test_profile_has_separate_468_cells_and_34_side_segments(self):
        cells = np.array(self.profile.cells)
        self.assertEqual(len(cells), 468)
        for row in range(26):
            selected = cells[cells[:, 0] == row]
            self.assertEqual(len(selected), 18)
            self.assertGreater(np.diff(selected[:, 2]).min(), 40)
        for side in ("left", "right"):
            self.assertEqual(
                sum(k.startswith(f"side_{side}_") for k in self.profile.data["symbols"]), 17
            )
        self.assertIsNone(self.profile.data["opening_sequence"])

    def test_corrupt_profile_fails_before_window_creation(self):
        original = json.loads((ASSETS / "profile.json").read_text(encoding="utf-8"))
        for mutation in (
            lambda d: d.update(columns=16),
            lambda d: d["cells"].pop(),
            lambda d: d["cells"][0].__setitem__(2, -1),
            lambda d: d["approximation"].update(attack_s=float("nan")),
            lambda d: d.update(opening_duration_s=1),
        ):
            data = json.loads(json.dumps(original))
            mutation(data)
            with tempfile.TemporaryDirectory() as folder:
                path = Path(folder) / "profile.json"
                path.write_text(json.dumps(data), encoding="utf-8")
                with self.assertRaises(ValueError):
                    Profile910(path)

    def test_all_official_examples_are_exact_and_not_mutable_through_provider(self):
        source = json.loads((ASSETS / "mode_examples.json").read_text(encoding="utf-8"))
        provider = ManualExampleProvider(self.profile)
        for index, mode in enumerate(MODES):
            expected = np.array(
                [[int(v) for v in row] for row in source["modes"][mode]["rows_top_to_bottom"]]
            )
            actual = provider.frame(index)
            np.testing.assert_array_equal(actual, expected)
            actual.fill(0)
            self.assertEqual(provider.frame(index).sum(), expected.sum())

    def test_motion_modes_are_distinct_bounded_and_clear_after_silence(self):
        signatures = set()
        for mode in range(9):
            p = ProceduralAnalyzerProvider(self.profile)
            result = p.frame(mode, np.linspace(0.15, 0.9, 9), 0.05, 0.37, [0] * 9)
            signatures.add(result.tobytes())
            self.assertEqual(result.shape, (26, 18))
            self.assertTrue(np.isfinite(result).all())
            for i in range(100):
                result = p.frame(mode, np.zeros(9), 0.05, 0.4 + i * 0.05, [0] * 9)
            self.assertEqual(result.sum(), 0, MODES[mode])
        self.assertEqual(len(signatures), 9)

    def test_eq_has_13_distinct_positions_and_is_independent_of_fft(self):
        p = ProceduralAnalyzerProvider(self.profile)
        rows = []
        for level in range(-6, 7):
            a = p.frame(9, np.zeros(9), 0.01, 0, [level] * 9)
            b = p.frame(9, np.ones(9), 0.01, 50, [level] * 9)
            np.testing.assert_array_equal(a, b)
            rows.append(np.nonzero(a[:, 0])[0].item())
        self.assertEqual(len(set(rows)), 13)

    def test_disp_context_timeout_and_traffic_block(self):
        s = self.c.state
        self.c.handle("disp")
        self.assertEqual(s.page, "SNPS")
        self.assertEqual(s.analyzer_mode, 0)
        self.c.handle("eq")
        for _ in range(10):
            self.c.handle("disp")
        self.assertEqual(s.analyzer_mode, 0)
        self.assertEqual(s.page, "SNPS")
        self.advance(9.99)
        self.assertTrue(s.eq_adjust_active)
        self.advance(0.01)
        self.assertFalse(s.eq_adjust_active)
        self.c.handle("traffic")
        self.c.handle("eq")
        self.assertFalse(s.eq_adjust_active)
        self.c.handle("eq_more")
        self.assertEqual(s.eq_levels, [0] * 9)

    def test_source_page_cycles_and_missing_title_text(self):
        for source, pages in PAGES.items():
            self.c.handle("source_" + source)
            actual = []
            for _ in pages:
                actual.append(self.c.state.page)
                self.c.handle("disp")
            self.assertEqual(tuple(actual), pages)
        for source, page, expected in (
            ("CD", 2, "No Name"),
            ("CD", 3, "No Text"),
            ("CD", 4, "No Text"),
            ("MD", 1, "No Title"),
            ("MD", 2, "No Title"),
            ("TUNER", 1, "No Name"),
        ):
            self.c.handle("source_" + source)
            self.c.state.source_info_page = page
            self.assertEqual(self.c.tick().info_text, expected)

    def test_pause_stops_elapsed_but_blinks_only_time(self):
        self.c.handle("source_CD")
        self.c.handle("info_pause")
        elapsed = self.c.state.elapsed_s
        a = self.c.tick().info_text
        b = self.advance(0.51).info_text
        self.assertIn("0:55", a)
        self.assertNotIn("0:55", b)
        self.assertIn("CD -07", b)
        self.assertEqual(self.c.state.elapsed_s, elapsed)
        self.c.handle("info_pause")
        self.advance(2)
        self.assertEqual(self.c.state.elapsed_s, elapsed + 2)

    def test_demo_hold_restore_and_each_prohibition(self):
        s = self.c.state
        s.analyzer_mode = 3
        self.c.handle("demo", 0.99)
        self.assertIsNone(s.demo_started)
        self.c.handle("demo", 1)
        self.advance(4.1)
        self.assertEqual(s.analyzer_mode, 4)
        self.c.handle("eq")
        self.assertEqual(s.analyzer_mode, 3)
        self.assertFalse(s.eq_adjust_active)
        for source, traffic, fm in (
            ("ALL_OFF", False, False),
            ("CD", True, False),
            ("TUNER", False, True),
        ):
            s.source, s.traffic_info, s.fm_multi = source, traffic, fm
            self.c.handle("demo", 2)
            self.assertIsNone(s.demo_started)

    def test_power_restores_source_without_invented_opening(self):
        self.c.handle("source_MD")
        self.c.handle("power")
        self.assertEqual(self.c.state.source, "ALL_OFF")
        self.c.handle("power")
        self.assertEqual(self.c.state.source, "MD")
        self.assertFalse(self.c.state.brand)
        self.c.state.source_info_page = 3
        self.c.handle("loading")
        self.assertIn("Loading", self.c.tick().info_text)

    def test_md_title_scrolls_once_even_when_auto_is_disabled(self):
        self.c.handle("source_MD")
        self.c.handle("auto_scroll")
        self.c.handle("info_sample")
        self.c.handle("disp")
        self.c.handle("disp")
        self.assertTrue(self.c.state.scroll_once)
        a = self.c.tick().info_pixels.copy()
        b = self.advance(2).info_pixels.copy()
        self.assertFalse(np.array_equal(a, b))
        self.c.handle("source_CD")
        self.c.handle("disp")
        self.assertFalse(self.c.state.scroll_once)

    def test_side_masks_are_independent_of_sound_and_each_other(self):
        a = self.c.tick().side_left.copy()
        self.c.handle("tone_1000")
        np.testing.assert_array_equal(self.advance(0.1).side_left, a)
        self.c.state.side_left_override = (False,) * 17
        frame = self.c.tick()
        self.assertEqual(frame.side_left.sum(), 0)
        self.assertEqual(frame.side_right.sum(), 17)
        self.c.state.side_left_override = None
        self.c.state.panel_position = 1
        self.assertEqual(self.c.tick().side_left.sum(), 0)

    def test_arc_layers_cannot_leave_outer_bar_tips_lit_when_panel_opens(self):
        skin = Skin910(self.profile, appearance="photo")
        self.c.state.panel_position = 1
        off = pygame.surfarray.array3d(skin.render(self.c.tick())).transpose(1, 0, 2)
        for side in ("left", "right"):
            for i in range(17):
                sprite, (x, y) = skin.symbols[f"side_{side}_{i}"]
                footprint = pygame.surfarray.array3d(sprite).transpose(1, 0, 2).max(2) > 120
                h, w = footprint.shape
                self.assertGreater(footprint.sum(), 5)
                self.assertLess(off[y : y + h, x : x + w][footprint].max(), 50, f"{side}/{i}")

    def test_pcm_tones_activate_different_frequency_groups(self):
        peaks = []
        for name in ("tone_100", "tone_1000", "tone_8000"):
            self.c.handle(name)
            frame = self.advance(0.2)
            self.assertGreater(frame.main_cells.sum(), 0)
            peaks.append(int(self.c.spectrum.values.argmax()))
        self.assertEqual(len(set(peaks)), 3)
        self.c.handle("silence")
        for _ in range(80):
            frame = self.advance(0.1)
        self.assertEqual(frame.main_cells.sum(), 0)

    def test_live_pcm_not_reoutput_and_provider_switch_stops_capture(self):
        live = Mock()
        live.window.return_value = tone("tone_1000").samples[:4096]
        c = Controller910(
            self.profile, clock=lambda: self.now[0], output=self.output, live_input=live
        )
        self.addCleanup(c.close)
        c.select_input("system")
        self.now[0] = 0.2
        self.assertGreater(c.tick().main_cells.sum(), 0)
        live.start.assert_called_once()
        self.output.play.assert_not_called()
        c.handle("provider_observed")
        self.assertIn("不調", c.notice)
        c.handle("provider_procedural")
        self.assertEqual(live.start.call_count, 2)

    def test_capture_and_play_failure_leave_safe_silent_input(self):
        self.output.play.side_effect = RuntimeError("output unavailable")
        with self.assertRaisesRegex(RuntimeError, "unavailable"):
            self.c.select_input("tone_1000")
        self.assertEqual(self.c.input_mode, "silence")
        self.assertIsNone(self.c.clip)
        live = Mock()
        live.start.side_effect = RuntimeError("capture unavailable")
        self.c.live_input, self.c.no_audio = live, False
        with self.assertRaisesRegex(RuntimeError, "capture"):
            self.c.select_input("system")
        self.assertEqual(self.c.input_mode, "silence")
        live.stop.assert_called()

    def test_wav_eof_and_visual_pause_do_not_restart_playback(self):
        self.c.wav = ReferenceClip(np.ones((4800, 1), np.float32) * 0.1, "fixture")
        self.c.select_input("wav")
        first = self.advance(0.04)
        self.c.handle("display_pause")
        self.assertIs(self.advance(0.3), first)
        self.output.play.assert_called_once()
        self.c.handle("display_pause")
        for _ in range(80):
            frame = self.advance(0.1)
        self.assertEqual(frame.main_cells.sum(), 0)

    def test_observed_time_mapping_and_bounded_decode_cache(self):
        observed = ObservedVideoProvider()
        self.assertEqual(observed.index(5.9), 59)
        self.assertEqual(observed.index(6), 0)
        self.c.handle("provider_observed")
        skin = Skin910(self.profile)
        for _ in range(8):
            skin.render(self.advance(0.15))
        self.assertLessEqual(len(skin.observed), 3)

    def test_text_clears_and_generic_glyphs_share_the_fm_typeface(self):
        text = Text910(self.profile)
        self.assertGreater(text.raster("Peak Hold").sum(), 0)
        np.testing.assert_array_equal(text.glyphs["H"], text.photo_glyphs["H"])
        skin = Skin910(self.profile)
        a = pygame.surfarray.array3d(skin.info(text.render("Loading")))
        b = pygame.surfarray.array3d(skin.info(np.zeros((21, 256))))
        self.assertGreater(a.max(), 0)
        self.assertEqual(b.max(), 0)

    def test_frame_rejects_wrong_shapes_nan_and_observed_index(self):
        frame = self.c.tick()
        frame.main_cells = np.full((26, 18), np.nan)
        with self.assertRaises(ValueError):
            frame.validate()
        frame.main_cells = np.zeros((26, 18))
        frame.side_left = np.zeros(18)
        with self.assertRaises(ValueError):
            frame.validate()
        frame.side_left = np.zeros(17)
        frame.observed_index = 60
        with self.assertRaises(ValueError):
            frame.validate()

    def test_resize_keeps_every_control_inside_and_letterbox_black(self):
        view = View910(Skin910(self.profile))
        for size in ((800, 600), (1280, 850), (1600, 1000)):
            surface = pygame.Surface(size)
            view.draw(surface, self.c)
            self.assertTrue(all(surface.get_rect().contains(rect) for rect, _ in view.buttons))
            self.assertEqual(tuple(surface.get_at((0, 0)))[:3], (0, 0, 0))

    def test_launcher_tracks_both_models_and_closes_via_eof(self):
        from car_dsp_lab.windows import reference_launcher as launcher

        child = Mock()
        child.poll.return_value = None
        with (
            patch.object(launcher, "_child_910", None),
            patch.object(launcher, "_child", None),
            patch.object(launcher.subprocess, "Popen", return_value=child) as start,
        ):
            self.assertIn("開きました", launcher.open_reference_910())
            self.assertIn("--reference-910", start.call_args.args[0])
            self.assertIn("既に", launcher.open_reference_910())
            self.assertEqual(start.call_count, 1)
            launcher.close_reference()
            child.stdin.close.assert_called_once()
            child.kill.assert_not_called()

    def test_backend_dispatch_only_opens_window(self):
        c = types.SimpleNamespace(
            changed=Mock(), selection=types.SimpleNamespace(dsp_enabled=False), reference=False
        )
        with patch(
            "car_dsp_lab.windows.reference_launcher.open_reference_910", return_value="opened"
        ) as start:
            dispatch(c, "reference_910", {})
        start.assert_called_once_with(dsp_enabled=False)
        c.changed.assert_called_once_with("opened")

    def test_shortcuts_ignore_duplicate_down_until_release_and_accept_first_repeat_flag(self):
        inputs = Input910()
        view = Mock()
        event = pygame.event.Event(pygame.KEYDOWN, key=pygame.K_r, repeat=True)
        self.assertEqual(inputs.handle(event, view, 1), ("calibrate", 0))
        self.assertEqual(inputs.handle(event, view, 2), (None, 0))
        inputs.handle(pygame.event.Event(pygame.KEYUP, key=pygame.K_r), view, 3)
        self.assertEqual(inputs.handle(event, view, 4), ("calibrate", 0))
        inputs.handle(pygame.event.Event(pygame.WINDOWFOCUSLOST), view, 5)
        self.assertFalse(inputs.down)

    def test_demo_key_hold_and_mouse_release_are_separate(self):
        inputs = Input910()
        view = Mock()
        view.action_at.return_value = "eq"
        inputs.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_b), view, 1)
        inputs.handle(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(5, 5)), view, 1.2)
        action, hold = inputs.handle(pygame.event.Event(pygame.KEYUP, key=pygame.K_b), view, 2.2)
        self.assertEqual(action, "demo")
        self.assertAlmostEqual(hold, 1.2)
        action, hold = inputs.handle(
            pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=(5, 5)), view, 2.5
        )
        self.assertEqual(action, "eq")
        self.assertAlmostEqual(hold, 1.3)

    def test_unicode_only_shortcut_and_physical_key_text_do_not_double_fire(self):
        inputs = Input910()
        view = Mock()
        text = pygame.event.Event(pygame.TEXTINPUT, text="r")
        self.assertEqual(inputs.handle(text, view, 1), ("calibrate", 0))
        inputs.handle(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_r), view, 2)
        self.assertEqual(inputs.handle(text, view, 2.01), (None, 0))
        self.assertEqual(inputs.handle(text, view, 3), (None, 0))
        inputs.handle(pygame.event.Event(pygame.KEYUP, key=pygame.K_r), view, 4)
        self.assertEqual(inputs.handle(text, view, 4.01), (None, 0))
        self.assertEqual(inputs.handle(text, view, 4.2), ("calibrate", 0))
        self.assertEqual(
            inputs.handle(pygame.event.Event(pygame.TEXTINPUT, text="random text"), view, 5),
            (None, 0),
        )


if __name__ == "__main__":
    unittest.main()
