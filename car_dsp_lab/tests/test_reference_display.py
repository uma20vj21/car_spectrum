"""Acceptance tests for the supplied 9000MJ reference, independent of audio hardware."""

import hashlib
import json
import os
import tempfile
import types
import unittest
import wave
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import numpy as np
import pygame

from car_dsp_lab.audio.reference_audio import ReferenceClip, ReferenceOutput, read_wav, tone
from car_dsp_lab.controllers.backend import dispatch
from car_dsp_lab.controllers.reference_controller import ReferenceController
from car_dsp_lab.models.reference_config import (
    DEFAULT_CONFIG,
    FRAME_HASH,
    FRAME_SIZE,
    load_reference,
)
from car_dsp_lab.processing.reference_spectrum import ReferenceSpectrum
from car_dsp_lab.views.reference_view import ReferenceRenderer, fit_rect


class ReferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config, cls.image = load_reference()

    def test_source_identity_and_missing_or_replaced_image_fail(self):
        self.assertEqual(hashlib.sha256(self.image.read_bytes()).hexdigest(), FRAME_HASH)
        self.assertEqual(pygame.image.load(str(self.image)).get_size(), FRAME_SIZE)
        with tempfile.TemporaryDirectory() as directory:
            p = Path(directory) / "reference.json"
            p.write_bytes(DEFAULT_CONFIG.read_bytes())
            with self.assertRaisesRegex(ValueError, "読み込めません"):
                load_reference(p)
            (p.parent / self.config.source_image).write_bytes(b"wrong image")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                load_reference(p)

    def test_configuration_rejects_invalid_bounds_types_and_nonfinite_values(self):
        for patch_values in (
            {"center_roi": (1600, 0, 342, 176)},
            {"bar_grid_x0": 58},
            {"band_count": 40},
            {"band_count": True},
            {"dots_per_band": 0},
            {"freq_min": 0},
            {"freq_max": 25000},
            {"sync_offset_ms": float("nan")},
            {"release_s": -1},
            {"hop": 5000},
            {"color_red": (255, 0, 256)},
            {"red_mask": ((67, 1),)},
            {"draw_peak_marker": True},
        ):
            with self.subTest(patch_values=patch_values), self.assertRaises(ValueError):
                replace(self.config, **patch_values).validate()
        for values in (
            {"render_scale": float("nan")},
            {"softness_px": -1},
            {"edge_fade_px": 500},
            {"staggered_lights": 1},
            {"bar_width_cols": 100},
            {"unlit_color": (256, 0, 0)},
        ):
            with self.subTest(appearance=values), self.assertRaises(ValueError):
                replace(
                    self.config, appearance=replace(self.config.appearance, **values)
                ).validate()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.json"
            path.write_text(json.dumps({"unknown": True}))
            with self.assertRaisesRegex(ValueError, "項目"):
                load_reference(path)

    def test_tones_move_from_low_to_high_expected_bin_bands(self):
        analyzer = ReferenceSpectrum(self.config)
        maxima = []
        for mode, frequency in (("tone_100", 100), ("tone_1000", 1000), ("tone_8000", 8000)):
            amplitude = analyzer.amplitudes(tone(mode).window(48000, 4096))
            bin_center = analyzer.frequencies[np.argmin(abs(analyzer.frequencies - frequency))]
            expected = np.searchsorted(analyzer.edges, bin_center, side="right") - 1
            self.assertEqual(np.argmax(amplitude), expected)
            self.assertGreater(amplitude[expected], 0.4)
            maxima.append(int(np.argmax(amplitude)))
        self.assertEqual(maxima, sorted(set(maxima)))

    def test_stereo_antiphase_uses_power_and_matches_mono(self):
        analyzer = ReferenceSpectrum(self.config)
        mono = tone("tone_1000").samples[:4096]
        stereo = np.column_stack((mono[:, 0], -mono[:, 0]))
        np.testing.assert_allclose(
            analyzer.amplitudes(mono), analyzer.amplitudes(stereo), atol=1e-12
        )
        self.assertGreater(analyzer.targets(stereo).max(), 0.85)

    def test_attack_release_exact_time_constants_dt_clamp_and_silence(self):
        analyzer = ReferenceSpectrum(self.config, response=1)
        ones, zeros = np.ones(self.config.band_count), np.zeros(self.config.band_count)
        analyzer.follow(ones, 0.02)
        expected = 1 - np.exp(-0.02 / 0.08)
        np.testing.assert_allclose(analyzer.values, expected, atol=1e-6)
        analyzer.follow(zeros, 0.02)
        np.testing.assert_allclose(analyzer.values, expected * np.exp(-0.02 / 0.35), atol=1e-6)
        before = analyzer.values.copy()
        analyzer.follow(ones, -1)
        np.testing.assert_array_equal(analyzer.values, before)
        analyzer.follow(ones, 1)
        np.testing.assert_allclose(
            analyzer.values, before + (1 - np.exp(-0.1 / 0.08)) * (ones - before), atol=1e-6
        )
        for _ in range(200):
            analyzer.follow(zeros, 0.02)
        self.assertTrue(np.all(analyzer.heights == 0))

    def test_removes_original_bars_preserves_photo_and_keeps_unlit_texture(self):
        renderer = ReferenceRenderer(self.config, self.image)
        silent = pygame.surfarray.array3d(renderer.canvas(np.zeros(self.config.band_count, int)))
        original = pygame.surfarray.array3d(renderer.photo)
        x, y, w, h = self.config.center_roi
        outside = np.ones(original.shape[:2], bool)
        outside[x : x + w, y : y + h] = False
        np.testing.assert_array_equal(silent[outside], original[outside])
        # Photographed bars are removed; the gray unlit lattice and red frame remain.
        inside = silent[x : x + w, y : y + h].reshape(-1, 3)
        # Exclude the feathered seam, which intentionally retains the photo's baseline glow.
        bars = silent[x + 20 : x + w - 20, y + 20 : y + h - 20]
        self.assertEqual(np.count_nonzero((bars[..., 1] > 150) & (bars[..., 2] > 150)), 0)
        self.assertGreater(np.unique(inside, axis=0).shape[0], 100)
        self.assertGreater(np.count_nonzero(inside[:, 0] > 150), 1000)
        full = pygame.surfarray.array3d(renderer.canvas(np.full(self.config.band_count, 26)))
        lit = full[x : x + w, y : y + h]
        self.assertGreater(np.count_nonzero((lit[..., 1] > 150) & (lit[..., 2] > 150)), 10000)
        np.testing.assert_array_equal(full[outside], original[outside])

    def test_fade_is_black_at_edges_and_leaves_display_details_unchanged(self):
        renderer = ReferenceRenderer(self.config, self.image)
        raw = pygame.surfarray.array3d(renderer.background)
        faded = pygame.surfarray.array3d(renderer.photo)
        for edge in (faded[0], faded[-1], faded[:, 0], faded[:, -1]):
            self.assertFalse(np.any(edge))
        # Upper scene, both side indicators and frequency legend are photographic.
        for rectangle in (
            (55, 30, 1650, 130),
            (30, 220, 270, 610),
            (1500, 220, 240, 610),
            (342, 778, 1132, 69),
        ):
            x, y, w, h = rectangle
            np.testing.assert_array_equal(faded[x : x + w, y : y + h], raw[x : x + w, y : y + h])
        from car_dsp_lab.views.reference_dots import feather_mask

        ramp = feather_mask((100, 100), 20)[0:21, 50]
        self.assertEqual(ramp[0], 0)
        self.assertEqual(ramp[-1], 1)
        self.assertTrue(np.all(np.diff(ramp) > 0))

    def test_eleven_four_dot_bars_are_centered_without_edge_bars(self):
        renderer = ReferenceRenderer(self.config, self.image)
        silent = pygame.surfarray.array3d(
            renderer.canvas(np.zeros(self.config.band_count, int))
        ).astype(int)
        single = np.zeros(self.config.band_count, int)
        single[self.config.band_count // 2] = self.config.steps
        lit = pygame.surfarray.array3d(renderer.canvas(single)).astype(int)
        changed = (lit[..., 1] - silent[..., 1] > 100) & (lit[..., 2] > 150)
        xs, _ = np.nonzero(changed)
        self.assertTrue(60 <= xs.max() - xs.min() + 1 <= 75)
        full = pygame.surfarray.array3d(
            renderer.canvas(np.full(self.config.band_count, self.config.steps))
        ).astype(int)
        xs, _ = np.nonzero((full[..., 1] - silent[..., 1] > 100) & (full[..., 2] > 150))
        self.assertTrue(430 <= xs.min() <= 445)
        self.assertTrue(1370 <= xs.max() <= 1390)
        x, y, w, h = self.config.center_roi
        profile = []
        for col in range(self.config.grid_cols):
            px = x + round((col + 0.5) * w / self.config.grid_cols)
            top, bottom = (
                y + round(6 * h / self.config.grid_rows),
                y + round(23 * h / self.config.grid_rows),
            )
            added = full[px - 1 : px + 2, top:bottom, 1] - silent[px - 1 : px + 2, top:bottom, 1]
            profile.append(int(added.max()) > 100)
        changes = np.diff(np.r_[0, np.array(profile, int), 0])
        starts = np.flatnonzero(changes == 1)
        ends = np.flatnonzero(changes == -1)
        self.assertEqual(self.config.band_count, 11)
        np.testing.assert_array_equal(starts, np.arange(5, 60, 5))
        np.testing.assert_array_equal(ends - starts, np.full(11, 4))
        self.assertFalse(any(profile[:5]))
        self.assertFalse(any(profile[59:]))

    def test_three_tones_have_the_same_four_dot_width(self):
        renderer = ReferenceRenderer(self.config, self.image)
        silent = pygame.surfarray.array3d(
            renderer.canvas(np.zeros(self.config.band_count, int))
        ).astype(int)
        widths = []
        for mode in ("tone_100", "tone_1000", "tone_8000"):
            analyzer = ReferenceSpectrum(self.config)
            target = analyzer.targets(tone(mode).window(48000, 4096))
            for _ in range(120):
                analyzer.follow(target, 1 / 60)
            self.assertEqual(np.count_nonzero(target > 0.6), 1)
            rgb = pygame.surfarray.array3d(renderer.canvas(analyzer.heights)).astype(int)
            active = (rgb[..., 1] - silent[..., 1] > 100) & (rgb[..., 2] > 150)
            _, ys = np.nonzero(active)
            high = active[:, : int(np.quantile(ys, 0.2)) + 1].any(axis=1)
            xs = np.flatnonzero(high)
            widths.append(xs.max() - xs.min() + 1)
        self.assertLessEqual(max(widths) - min(widths), 2)
        self.assertTrue(all(60 <= w <= 75 for w in widths))

    def test_all_eleven_analysis_bands_respond_across_the_frequency_range(self):
        analyzer = ReferenceSpectrum(self.config)
        self.assertEqual(len(analyzer.values), 11)
        self.assertEqual(analyzer.edges[0], self.config.freq_min)
        self.assertEqual(analyzer.edges[-1], self.config.freq_max)
        time = np.arange(self.config.fft_size) / self.config.sample_rate
        for index, frequency in enumerate(np.sqrt(analyzer.edges[:-1] * analyzer.edges[1:])):
            with self.subTest(band=index, frequency=frequency):
                target = analyzer.targets(0.5 * np.sin(2 * np.pi * frequency * time))
                self.assertEqual(int(target.argmax()), index)
                self.assertGreater(target[index], 0.85)
                self.assertEqual(np.count_nonzero(target > 0.6), 1)

    def test_adjacent_bars_leave_one_unlit_dot_column_at_full_height(self):
        c = self.config
        self.assertEqual(c.appearance.bar_width_cols, 4)
        renderer = ReferenceRenderer(c, self.image)
        x, y, w, h = c.center_roi
        for frame_step in (0, 8):
            silent = pygame.surfarray.array3d(
                renderer.canvas([0] * self.config.band_count, frame_step=frame_step)
            ).astype(int)
            full = pygame.surfarray.array3d(
                renderer.canvas([c.steps] * c.band_count, frame_step=frame_step)
            ).astype(int)
            for band in range(c.band_count - 1):
                col0 = c.band_column(band) + (c.dots_per_band - c.appearance.bar_width_cols) // 2
                gap = col0 + c.appearance.bar_width_cols
                next_start = (
                    c.band_column(band + 1) + (c.dots_per_band - c.appearance.bar_width_cols) // 2
                )
                self.assertEqual(next_start - gap, 1)
                px = x + round((gap + 0.5) * w / c.grid_cols)
                top, bottom = y + round(6 * h / c.grid_rows), y + round(23 * h / c.grid_rows)
                # Inspect the rendered gap, including glow and down/up-sampling.
                added_light = (
                    full[px - 2 : px + 3, top:bottom, 1] - silent[px - 2 : px + 3, top:bottom, 1]
                )
                self.assertLess(int(added_light.max()), 20)

    def test_measured_frame_endpoints_and_intermediate_contours(self):
        from scipy.ndimage import label

        from car_dsp_lab.models.reference_frame import FrameProfile

        profile = FrameProfile()
        thin, thick = profile.at(0), profile.at(8)
        self.assertEqual(thin.shape, (32, 64))
        self.assertGreater(thick.sum(), thin.sum())
        self.assertFalse(thin[1, 7])  # Visible diagonal separation in the top-left corner.
        for step in range(9):
            mask = profile.at(step)
            self.assertEqual(mask.dtype, np.bool_)
            self.assertEqual(label(mask)[1], 4)
            # Source bloom must not reintroduce dents, holes or asymmetric edges.
            np.testing.assert_array_equal(mask, mask[:, ::-1])
            np.testing.assert_array_equal(mask[:, 16:48], np.repeat(mask[:, 32:33], 32, axis=1))
            np.testing.assert_array_equal(mask[10:22], np.repeat(mask[15:16], 12, axis=0))
            if step:
                self.assertFalse(np.any(profile.at(step - 1) & ~mask))
        renderer = ReferenceRenderer(self.config, self.image)
        a = pygame.surfarray.array3d(renderer.canvas([0] * self.config.band_count, frame_step=0))
        b = pygame.surfarray.array3d(renderer.canvas([0] * self.config.band_count, frame_step=8))
        self.assertGreater(np.count_nonzero(a != b), 1000)

    def test_red_frame_follows_bass_not_a_timer_or_high_tones(self):
        from car_dsp_lab.processing.reference_motion import ReferenceMotion

        responses = []
        for mode in ("tone_100", "tone_1000", "tone_8000"):
            motion = ReferenceMotion(self.config)
            pcm = tone(mode).window(48000, 4096)
            rms = motion.measure(pcm)
            for _ in range(60):
                motion.follow(rms, 1 / 60)
            responses.append(motion.step)
            mono = pcm[:, 0]
            np.testing.assert_allclose(
                motion.measure(np.column_stack((mono, -mono))), rms, atol=1e-12
            )
            for _ in range(180):
                motion.follow(0.0, 1 / 60)
            self.assertEqual(motion.step, 0)
        self.assertEqual(responses, [8, 0, 0])

    def test_letterboxing_and_drawing_are_deterministic(self):
        self.assertEqual(tuple(fit_rect((1280, 720), (1280, 720))), (0, 0, 1280, 720))
        self.assertEqual(tuple(fit_rect((1280, 720), (960, 720))), (0, 90, 960, 540))
        self.assertEqual(tuple(fit_rect(FRAME_SIZE, (960, 720))), (0, 120, 960, 480))
        renderer = ReferenceRenderer(self.config, self.image)
        sequences = []
        for _ in range(2):
            a = ReferenceSpectrum(self.config)
            target = a.targets(tone("tone_1000").window(48000, 4096))
            series = [
                a.follow(target if i < 40 else np.zeros(self.config.band_count), 0.02).copy()
                for i in range(120)
            ]
            image_hash = hashlib.sha256(
                pygame.image.tobytes(renderer.fitted(series[39], (960, 720)), "RGB")
            ).hexdigest()
            sequences.append((series, image_hash))
        np.testing.assert_array_equal(sequences[0][0], sequences[1][0])
        self.assertEqual(sequences[0][1], sequences[1][1])

    def test_wav_validations_check_contents_not_extension(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.data"
            samples = np.array([-32768, 0, 16384, 32767], dtype="<i2")
            for channels in (1, 2):
                with wave.open(str(path), "wb") as f:
                    f.setparams((channels, 2, 48000, 4, "NONE", "not compressed"))
                    f.writeframes(np.repeat(samples[:, None], channels, axis=1).tobytes())
                clip = read_wav(path)
                np.testing.assert_array_equal(
                    clip.samples[:, 0], samples.astype(np.float32) / 32768
                )
                self.assertEqual(clip.samples.shape, (4, channels))
            for channels, width, rate in ((1, 2, 44100), (2, 3, 48000), (3, 2, 48000)):
                with wave.open(str(path), "wb") as f:
                    f.setparams((channels, width, rate, 4, "NONE", "not compressed"))
                    f.writeframes(bytes(channels * width * 4))
                with self.assertRaisesRegex(ValueError, "48 kHz"):
                    read_wav(path)
            path.write_bytes(b"not a WAV")
            with self.assertRaisesRegex(ValueError, "読み込めません"):
                read_wav(path)
            with self.assertRaises(ValueError):
                read_wav(path.with_name("missing.wav"))

    def test_display_pause_keeps_audio_clock_and_sync_offset_delays_analysis(self):
        now = [0.0]
        output = Mock(no_audio=True)
        c = ReferenceController(self.config, clock=lambda: now[0], output=output)
        x = np.zeros((48000, 1), np.float32)
        x[12000:24000] = tone("tone_1000").samples[:12000]
        c.wav = ReferenceClip(x, "test")
        c.select("wav")
        c.paused = True
        now[0] = 0.4
        np.testing.assert_array_equal(c.tick(), 0)
        output.stop.assert_not_called()
        c.paused = False
        now[0] = 0.42
        self.assertGreater(c.tick().max(), 0)
        c.adjust_sync(300)
        now[0] = 0.43
        c.tick()
        self.assertEqual(c.target.max(), 0)
        now[0] = 2
        c.tick()
        self.assertTrue(c.finished)
        self.assertEqual(c.target.max(), 0)
        c.close()
        output.close.assert_called_once()

    def test_no_audio_never_initializes_mixer_and_device_failure_is_explicit(self):
        with patch("pygame.mixer.init") as init:
            output = ReferenceOutput(no_audio=True)
            output.play(tone("tone_100"))
            init.assert_not_called()
        c = ReferenceController(self.config)
        with (
            patch("pygame.mixer.init", side_effect=pygame.error("no audio device")),
            self.assertRaisesRegex(RuntimeError, "100 Hz.*no audio device"),
        ):
            c.select("tone_100")
        self.assertEqual(c.mode, "silence")

    def test_wav_output_fades_to_zero_and_matches_analysis_end_envelope(self):
        clip = ReferenceClip(np.full((960, 1), 0.5, np.float32), "short WAV")
        output = ReferenceOutput()
        with (
            patch("pygame.mixer.get_init", return_value=(48000, -16, 2)),
            patch("pygame.mixer.Channel") as channel,
            patch("pygame.sndarray.make_sound") as make_sound,
        ):
            output.play(clip)
        pcm = make_sound.call_args.args[0]
        # No jump at natural EOF, even when playback is shorter than the FFT window.
        self.assertEqual(pcm[-1, 0], 0)
        np.testing.assert_array_equal(pcm[:, 0], pcm[:, 1])
        expected = clip.window(960, 240)[:, 0]
        np.testing.assert_allclose(pcm[-240:, 0] / 32768, expected, atol=1 / 32768)
        channel.return_value.play.assert_called_once_with(
            make_sound.return_value, loops=0, fade_ms=5
        )

    def test_launcher_reuses_window_and_parent_close_requests_graceful_shutdown(self):
        from car_dsp_lab.windows import reference_launcher

        child = Mock()
        child.poll.return_value = None
        with (
            patch.object(reference_launcher, "_child", child),
            patch.object(reference_launcher.subprocess, "Popen") as popen,
        ):
            self.assertIn("既に開いています", reference_launcher.open_reference())
            popen.assert_not_called()
            reference_launcher.close_reference()
            child.stdin.close.assert_called_once()
            child.terminate.assert_not_called()
            child.kill.assert_not_called()
            self.assertIsNone(reference_launcher._child)

    def test_opening_reference_dispatch_does_not_change_dsp(self):
        c = types.SimpleNamespace(changed=Mock())
        with patch(
            "car_dsp_lab.windows.reference_launcher.open_reference", return_value="opened"
        ) as start:
            dispatch(c, "reference_9000", {})
        start.assert_called_once_with()
        c.changed.assert_called_once_with("opened")


if __name__ == "__main__":
    unittest.main()
