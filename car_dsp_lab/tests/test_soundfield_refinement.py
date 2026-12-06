"""Spatial-program separation and confirmation tones through the actual VST."""

import ctypes
import io
import shutil
import struct
import tempfile
import time
import unittest
import wave
from pathlib import Path
from unittest.mock import patch

import numpy as np

from car_dsp_lab.audio.button_sound import ButtonSound
from car_dsp_lab.common.atomic_files import atomic_write
from car_dsp_lab.common.paths import LIVE_DLL, PROJECT_ROOT
from car_dsp_lab.models.audio_selection import DSP_CYCLE
from car_dsp_lab.models.sound_presets import PRESETS, Settings
from car_dsp_lab.processing.effect_impulse import _effect_ir
from car_dsp_lab.processing.live_filters import snapshot
from car_dsp_lab.processing.live_processor import LiveProcessor
from car_dsp_lab.processing.bass_boost import bass_impulse
from car_dsp_lab.processing.windows_filter_graph import matrix_impulse


class SoundfieldRefinementTests(unittest.TestCase):
    def test_catalog_contains_only_the_documented_kenwood_programs(self):
        self.assertEqual(len(PRESETS), 11)
        self.assertEqual(tuple(PRESETS), DSP_CYCLE)
        self.assertTrue(all(key.startswith("k_") for key in PRESETS))

    def test_large_and_small_spaces_have_distinct_onsets_and_decay(self):
        impulses = {key: _effect_ir(Settings(preset_key=key), 48000) for key in PRESETS}

        def energy_after(key, seconds):
            h = impulses[key]
            return np.linalg.norm(h[int(seconds * 48000) :]) / max(np.linalg.norm(h), 1e-9)

        self.assertGreater(energy_after("k_church", 0.8), energy_after("k_live", 0.8) * 8)
        self.assertGreater(energy_after("k_hall", 0.5), energy_after("k_jazz", 0.5) * 8)
        self.assertLess(energy_after("k_studio", 0.2), 1e-7)
        self.assertLess(energy_after("k_club", 0.4), energy_after("k_disco", 0.4) * 0.3)
        onsets = {
            key: np.flatnonzero(np.max(abs(h), axis=1) > 1e-6)[0]
            for key, h in impulses.items()
            if key != "k_bypass"
        }
        self.assertGreater(onsets["k_stadium"], onsets["k_live"] * 3)
        # Room colour and diffusion vary as well as delay/decay; no common tail seed.
        self.assertEqual(len({p.seed for key, p in PRESETS.items() if key != "k_bypass"}), 10)

    def test_all_programs_preserve_the_original_attack_at_unity_and_eq_independent(self):
        for key in PRESETS:
            h, gain = matrix_impulse(Settings(preset_key=key), 48000)
            expected = gain * (1 + (bass_impulse(2, 48000)[0] if key != "k_bypass" else 0))
            np.testing.assert_allclose(h[0], [expected, expected, 0, 0], atol=5e-8)
            self.assertEqual(gain, 1)

    def test_beep_is_identical_after_every_sfc_and_extreme_eq_compression(self):
        report = PROJECT_ROOT / "reports/soundfield_refinement"
        report.mkdir(parents=True, exist_ok=True)
        reference = None
        with tempfile.TemporaryDirectory(dir=report) as directory:
            for i, key in enumerate(PRESETS):
                settings = Settings(preset_key=key, compression=3, eq_gains=(9,) * 9)
                path = Path(directory) / "fixture.bin"
                path.write_bytes(snapshot(settings, 48000, True, i + 1))
                with LiveProcessor() as processor:
                    self.assertTrue(processor.load(path))
                    processor.process(np.zeros((24576, 2), np.float32))
                    processor.beep()
                    actual = processor.process(np.zeros((24000, 2), np.float32))
                if reference is None:
                    reference = actual
                else:
                    np.testing.assert_array_equal(actual, reference)
                self.assertGreater(float(np.max(abs(actual))), 0.06)
                self.assertLess(float(np.max(abs(actual))), 0.064)
                self.assertLess(float(np.max(abs(actual[6000:]))), 1e-9)

    def test_button_uses_silence_to_wake_endpoint_and_never_submits_wet_beep(self):
        report = PROJECT_ROOT / "reports/soundfield_refinement"
        report.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=report) as directory:
            button = ButtonSound(directory)
            with patch("winsound.PlaySound") as play:
                button.play(post_dsp=True)
            self.assertEqual(play.call_args.args[0], str(button.silence_path))
            magic, tick = struct.unpack("<8sQ", (Path(directory) / "button.bin").read_bytes())
            self.assertEqual(magic, b"CDLBEEP1")
            self.assertGreater(tick, 0)
            with wave.open(io.BytesIO(button.silence_path.read_bytes())) as wav:
                self.assertEqual(wav.getnframes(), 14400)
                self.assertFalse(any(wav.readframes(wav.getnframes())))

    def test_background_request_is_consumed_once_and_expired_requests_are_ignored(self):
        report = PROJECT_ROOT / "reports/soundfield_refinement"
        report.mkdir(parents=True, exist_ok=True)
        tick = ctypes.windll.kernel32.GetTickCount64
        tick.restype = ctypes.c_ulonglong
        with tempfile.TemporaryDirectory(dir=report) as directory:
            root = Path(directory)
            dll = root / LIVE_DLL.name
            shutil.copyfile(LIVE_DLL, dll)
            with LiveProcessor(library=dll) as processor:
                processor.effect.dispatcher(processor.pointer, 12, 0, 1, None, 0)
                atomic_write(root / "button.bin", struct.pack("<8sQ", b"CDLBEEP1", tick() - 2000))
                time.sleep(0.12)
                np.testing.assert_array_equal(processor.process(np.zeros((12000, 2))), 0)
                atomic_write(root / "button.bin", struct.pack("<8sQ", b"CDLBEEP1", tick()))
                deadline = time.monotonic() + 1
                chunks = []
                while time.monotonic() < deadline:
                    chunks.append(processor.process(np.zeros((1024, 2))))
                    time.sleep(0.01)
                actual = np.concatenate(chunks)
                self.assertGreater(float(np.max(abs(actual))), 0.06)
                audible = np.flatnonzero(np.max(abs(actual), axis=1) > 0.0001)
                self.assertGreater(len(audible), 2400)
                self.assertLessEqual(audible[-1] - audible[0] + 1, 2880)
                np.testing.assert_array_equal(processor.process(np.zeros((12000, 2))), 0)


if __name__ == "__main__":
    unittest.main()
