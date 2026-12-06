import threading
import time
import unittest

import numpy as np

from car_dsp_lab.audio.clock_sync import ClockMatcher
from car_dsp_lab.audio.frame_buffer import FrameRing
from car_dsp_lab.audio.output_buffer import BufferedOutput
from car_dsp_lab.audio.peak_limiter import LookaheadLimiter
from car_dsp_lab.common.audio_constants import BLOCK, TARGET_RATE
from car_dsp_lab.models.sound_presets import Settings
from car_dsp_lab.processing.streaming_processor import StreamingDSP


class BufferTests(unittest.TestCase):
    def test_wraparound_order_and_never_overwrite_unread_audio(self):
        ring = FrameRing(17)
        a = np.repeat(np.arange(12, dtype=np.float32)[:, None], 2, axis=1)
        ring.write(a)
        first = np.empty((9, 2), np.float32)
        self.assertEqual(ring.take(first), 9)
        np.testing.assert_array_equal(first, a[:9])
        b = np.repeat(np.arange(12, 31, dtype=np.float32)[:, None], 2, axis=1)
        self.assertEqual(ring.write(b), 14)
        self.assertEqual(ring.dropped, 5)
        remaining = np.empty((17, 2), np.float32)
        self.assertEqual(ring.take(remaining), 17)
        np.testing.assert_array_equal(remaining[:, 0], np.arange(9, 26))
        self.assertEqual(ring.available, 0)

    def test_concurrent_producer_consumer_preserve_pcm_sequence(self):
        ring = FrameRing(4096)
        n = 60000
        source = np.repeat(np.arange(n, dtype=np.float32)[:, None], 2, axis=1)
        output = np.empty_like(source)
        errors = []

        def produce():
            try:
                at = 0
                while at < n:
                    count = min(173, n - at)
                    if ring.free >= count:
                        at += ring.write(source[at : at + count])
                    else:
                        time.sleep(0.0001)
            except Exception as error:
                errors.append(error)

        def consume():
            try:
                at = 0
                while at < n:
                    count = ring.take(output[at : at + min(257, n - at)])
                    at += count
                    if not count:
                        time.sleep(0.0001)
            except Exception as error:
                errors.append(error)

        workers = [threading.Thread(target=produce), threading.Thread(target=consume)]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=5)
        self.assertTrue(all(not worker.is_alive() for worker in workers))
        self.assertEqual(errors, [])
        np.testing.assert_array_equal(output, source)
        self.assertEqual(ring.dropped, 0)

    def test_output_prefill_shortage_and_recovery_initialize_entire_buffer(self):
        ring = FrameRing(2048)
        renderer = BufferedOutput(ring, 512)
        out = np.full((256, 2), np.nan, np.float32)
        renderer.render(out)
        self.assertTrue(np.all(out == 0))
        ring.write(np.full((512, 2), 0.3, np.float32))
        renderer.render(out)
        self.assertEqual(out[0, 0], 0)
        self.assertAlmostEqual(out[-1, 0], 0.3, places=6)
        renderer.render(out)
        self.assertTrue(np.all(out == np.float32(0.3)))
        renderer.render(out)
        self.assertTrue(np.isfinite(out).all())
        self.assertEqual(out[-1, 0], 0)
        self.assertEqual(renderer.underruns, 1)
        renderer.render(out)
        self.assertTrue(np.all(out == 0))
        ring.write(np.full((512, 2), 0.3, np.float32))
        renderer.render(out)
        self.assertEqual(out[0, 0], 0)
        self.assertAlmostEqual(out[-1, 0], 0.3, places=6)

    def test_tiny_variable_callbacks_keep_fades_continuous(self):
        ring = FrameRing(2048)
        renderer = BufferedOutput(ring, 200)
        ring.write(np.ones((256, 2), np.float32) * 0.5)
        chunks = []
        for size in [16] * 40:
            out = np.full((size, 2), np.nan, np.float32)
            renderer.render(out)
            chunks.append(out)
        wave = np.concatenate(chunks)[:, 0]
        self.assertLess(float(np.max(abs(np.diff(wave)))), 0.005)
        self.assertEqual(renderer.underruns, 1)
        self.assertEqual(wave[-1], 0)

    def test_jittered_output_blocks_do_not_cause_underruns_with_reserve(self):
        ring = FrameRing(48000)
        renderer = BufferedOutput(ring, 4096)
        ring.write(np.full((10000, 2), 0.2, np.float32))
        rng = np.random.default_rng(15)
        for i in range(400):
            size = int(rng.integers(64, 2048))
            out = np.full((size, 2), np.nan, np.float32)
            renderer.render(out)
            # A delayed worker catches up every third callback.
            if i % 3 == 2:
                ring.write(np.full((10000 - ring.available, 2), 0.2, np.float32))
            self.assertTrue(np.isfinite(out).all())
        self.assertEqual(renderer.underruns, 0)
        self.assertEqual(ring.dropped, 0)


class ClockTests(unittest.TestCase):
    def test_moving_audio_into_output_fifo_is_not_clock_drift(self):
        raw, ready = FrameRing(24000), FrameRing(24000)
        matcher = ClockMatcher(BLOCK, target=12288)
        raw.write(np.full((12288, 2), 0.1, np.float32))
        rng = np.random.default_rng(22)
        for _ in range(200):
            while ready.available < 8192:
                chunk = matcher.pull(raw, buffered_frames=ready.available)
                self.assertIsNotNone(chunk)
                ready.write(chunk)
            count = int(rng.integers(128, 1800))
            ready.take(np.empty((count, 2), np.float32))
            raw.write(np.full((count, 2), 0.1, np.float32))
            self.assertAlmostEqual(matcher.ratio, 1, places=8)
            self.assertEqual(raw.available + ready.available, 12288)
        self.assertEqual(raw.dropped + ready.dropped, 0)

    def test_fractional_clock_correction_preserves_tone_and_stereo(self):
        ring = FrameRing(12000)
        matcher = ClockMatcher(BLOCK, 4096)
        matcher.ratio = 1.002
        matcher.integral = 0.002

        def signal(at, count):
            t = np.arange(at, at + count) / 48000
            left = 0.5 * np.sin(2 * np.pi * 1000 * t)
            return np.column_stack((left, left * -0.7)).astype(np.float32)

        ring.write(signal(0, 4096))
        at = 4096
        chunks = []
        for _ in range(400):
            read_before = ring.read
            chunks.append(matcher.pull(ring))
            consumed = ring.read - read_before
            ring.write(signal(at, consumed))
            at += consumed
        output = np.concatenate(chunks)
        t = np.arange(len(output)) * 1.002 / 48000
        expected = 0.5 * np.sin(2 * np.pi * 1000 * t)
        relative_error = np.linalg.norm(output[32:, 0] - expected[32:]) / np.linalg.norm(
            expected[32:]
        )
        self.assertLess(relative_error, 0.002)
        np.testing.assert_allclose(output[:, 1], output[:, 0] * -0.7, atol=2e-7)

    def test_equal_clocks_keep_sine_samples_and_channels(self):
        ring = FrameRing(12000)
        matcher = ClockMatcher(BLOCK, 4096)
        n = 4096 + BLOCK * 100
        signal = np.sin(2 * np.pi * 1000 * np.arange(n) / 48000).astype(np.float32) * 0.6
        source = np.column_stack((signal, signal * -0.7))
        ring.write(source[:4096])
        chunks = []
        for i in range(100):
            chunks.append(matcher.pull(ring))
            ring.write(source[4096 + i * BLOCK : 4096 + (i + 1) * BLOCK])
        np.testing.assert_allclose(np.concatenate(chunks), source[: BLOCK * 100], atol=1e-6)
        self.assertAlmostEqual(matcher.ratio, 1, places=8)

    def test_two_clocks_plus_and_minus_1000ppm_for_three_virtual_minutes(self):
        for drift in (-0.001, 0.001):
            with self.subTest(drift=drift):
                ring = FrameRing(24000)
                matcher = ClockMatcher(BLOCK, 4096)
                ring.write(np.full((4096, 2), 0.1, np.float32))
                fractional = 0.0
                levels = []
                for i in range(int(180 * 48000 / BLOCK)):
                    audio = matcher.pull(ring)
                    self.assertIsNotNone(audio, msg=f"starved at block {i}")
                    self.assertTrue(np.isfinite(audio).all())
                    fractional += BLOCK * (1 + drift)
                    count = int(fractional)
                    fractional -= count
                    ring.write(np.full((count, 2), 0.1, np.float32))
                    levels.append(ring.available)
                self.assertEqual(ring.dropped, 0)
                self.assertGreater(min(levels), 1000)
                self.assertLess(max(levels), 8000)
                self.assertLess(abs(np.mean(levels[-2000:]) - 4096), 100)
                self.assertLess(abs(matcher.ratio - (1 + drift)), 0.00005)

    def test_missing_input_does_not_consume_or_advance_resampler(self):
        matcher = ClockMatcher(BLOCK, 4096)
        ring = FrameRing(10000)
        ring.write(np.zeros((200, 2), np.float32))
        self.assertIsNone(matcher.pull(ring))
        self.assertEqual(ring.read, 0)
        self.assertEqual(matcher.ratio, 1)
        self.assertEqual(matcher.phase, 0)
        self.assertEqual(matcher.integral, 0)
        self.assertEqual(matcher.filtered_error, 0)

    def test_two_fifo_clock_control_tracks_both_clock_directions(self):
        for drift in (-0.001, 0.001):
            with self.subTest(drift=drift):
                raw, ready = FrameRing(24000), FrameRing(24000)
                matcher = ClockMatcher(BLOCK, target=12288, control_frames=4096)
                raw.write(np.full((12288, 2), 0.1, np.float32))
                fractional = 0.0
                for _ in range(int(180 * TARGET_RATE / BLOCK)):
                    while ready.available < 8192:
                        audio = matcher.pull(raw, buffered_frames=ready.available)
                        self.assertIsNotNone(audio)
                        ready.write(audio)
                    self.assertEqual(ready.take(np.empty((BLOCK, 2), np.float32)), BLOCK)
                    fractional += BLOCK * (1 + drift)
                    count = int(fractional)
                    fractional -= count
                    raw.write(np.full((count, 2), 0.1, np.float32))
                self.assertEqual(raw.dropped + ready.dropped, 0)
                self.assertLess(abs(matcher.ratio - (1 + drift)), 0.00005)
                self.assertLess(abs(raw.available + ready.available - 12288), 100)


class PeakAndDistortionTests(unittest.TestCase):
    def test_limiter_is_unity_for_normal_signal_with_one_block_delay(self):
        limiter = LookaheadLimiter(BLOCK, TARGET_RATE)
        rng = np.random.default_rng(7)
        previous = np.zeros((BLOCK, 2), np.float32)
        for _ in range(30):
            block = rng.uniform(-0.7, 0.7, (BLOCK, 2)).astype(np.float32)
            np.testing.assert_array_equal(limiter.process(block), previous)
            previous = block

    def test_limiter_bounds_bursts_without_hard_clip_and_links_channels(self):
        limiter = LookaheadLimiter(BLOCK, TARGET_RATE)
        rng = np.random.default_rng(4)
        for i in range(300):
            amplitude = [0, 0.1, 0.9, 3, 30, 0.2][i % 6]
            left = rng.normal(size=BLOCK).astype(np.float32) * amplitude
            output = limiter.process(np.column_stack((left, left * 0.5)))
            self.assertTrue(np.isfinite(output).all())
            self.assertLessEqual(float(np.max(abs(output))), 0.940001)
            np.testing.assert_array_equal(output[:, 1], output[:, 0] * 0.5)

    def test_limiter_rejects_invalid_values(self):
        limiter = LookaheadLimiter(BLOCK, TARGET_RATE)
        with self.assertRaises(ValueError):
            limiter.process(np.zeros((5, 2), np.float32))
        with self.assertRaises(ValueError):
            limiter.process(np.full((BLOCK, 2), np.inf, np.float32))

    def test_hall_high_loud_sines_do_not_clip_or_add_harmonics(self):
        # The former implementation clipped ~34% of a 0.9 sine at some pitches.
        for frequency in (110, 440, 1000, 4000):
            with self.subTest(frequency=frequency):
                dsp = StreamingDSP(Settings(preset_key="k_hall", nuance="High"))
                limiter = LookaheadLimiter(BLOCK, TARGET_RATE)
                n = BLOCK * 600
                wave = 0.9 * np.sin(2 * np.pi * frequency * np.arange(n) / 48000)
                x = np.repeat(wave.astype(np.float32)[:, None], 2, axis=1)
                y = np.concatenate(
                    [limiter.process(dsp.process(x[i : i + BLOCK])[1]) for i in range(0, n, BLOCK)]
                )
                self.assertLess(float(np.max(abs(y))), 0.940001)
                self.assertEqual(np.count_nonzero(abs(y) >= 0.98), 0)
                # After the FIR fills, a linear DSP must preserve a pure sine.
                segment = y[-48000:, 0].astype(np.float64)
                timebase = np.arange(len(segment)) / 48000
                basis = np.column_stack(
                    (
                        np.sin(2 * np.pi * frequency * timebase),
                        np.cos(2 * np.pi * frequency * timebase),
                        np.ones(len(segment)),
                    )
                )
                fit = basis @ np.linalg.lstsq(basis, segment, rcond=None)[0]
                residual = np.linalg.norm(segment - fit) / max(np.linalg.norm(fit), 1e-9)
                self.assertLess(residual, 1e-4)

    def test_extreme_eq_reverb_and_compression_safe_after_final_mix(self):
        for key in ("k_church", "k_stadium", "k_disco", "k_jazz", "k_bypass"):
            with self.subTest(key=key):
                dsp = StreamingDSP(
                    Settings(
                        preset_key=key,
                        room="Large",
                        nuance="High",
                        early_pct=200,
                        late_pct=200,
                        echo_pct=200,
                        rear_pct=200,
                        bass_db=6,
                        treble_db=6,
                        compression=3,
                    )
                )
                limiter = LookaheadLimiter(BLOCK, TARGET_RATE)
                rng = np.random.default_rng(100)
                for _ in range(100):
                    audio = rng.uniform(-1, 1, (BLOCK, 2)).astype(np.float32)
                    dry, wet = dsp.process(audio)
                    out = limiter.process(dry * 0.4 + wet * 0.6)
                    self.assertTrue(np.isfinite(out).all())
                    self.assertLessEqual(float(np.max(abs(out))), 0.940001)


if __name__ == "__main__":
    unittest.main()
