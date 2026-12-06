"""Process blocks through EQ, direct sound and room effects."""

import numpy as np
from scipy.signal import butter, sosfilt, sosfreqz

from car_dsp_lab.common.audio_constants import BLOCK, TARGET_RATE
from car_dsp_lab.models.sound_presets import PRESETS, Settings
from car_dsp_lab.processing.convolution import PartitionedConvolver
from car_dsp_lab.processing.effect_impulse import _effect_ir, _reference_wet_gain


class StreamingDSP:
    def __init__(self, settings: Settings, block: int = BLOCK, sample_rate: int = TARGET_RATE):
        if settings.preset_key not in PRESETS:
            raise ValueError("不明な音場プリセットです。")
        self.settings, self.block, self.sample_rate = settings, block, sample_rate
        p = PRESETS[settings.preset_key]
        self.bypass = p.name == "Bypass"
        impulse = None if self.bypass else _effect_ir(settings, sample_rate)
        if impulse is not None:
            impulse *= _reference_wet_gain(settings.preset_key, settings.room, sample_rate)
        self.convolver = None if self.bypass else PartitionedConvolver(impulse, block)
        self.low_sos = butter(2, 190, fs=sample_rate, output="sos")
        self.high_sos = butter(2, 3600, fs=sample_rate, output="sos")
        self.low_state = np.zeros((len(self.low_sos), 2, 2))
        self.high_state = np.zeros((len(self.high_sos), 2, 2))
        self.bass_db = settings.bass_db
        self.treble_db = settings.treble_db
        delays = {
            "All": (0, 0),
            "Front": (0, 0),
            "Front Right": (0.0015, 0),
            "Front Left": (0, 0.0015),
            "Rear": (0.001, 0.001),
        }.get(settings.position, (0, 0))
        self.direct_delays = tuple(int(t * sample_rate) for t in delays)
        self.direct_levels = (
            (0.95, 1)
            if settings.position == "Front Right"
            else (
                (1, 0.95)
                if settings.position == "Front Left"
                else ((0.89, 0.89) if settings.position == "Rear" else (1, 1))
            )
        )
        self.previous = np.zeros((max(self.direct_delays) + 1, 2), dtype=np.float32)
        self.wet_amount = 0.35 * (0.19 + 0.81 * settings.rear_pct / 100)
        self.output_gain = 1.0
        if impulse is not None:
            # Bound each row of the stereo transfer matrix on a dense frequency
            # grid, including EQ, direct delay and both mono-fed effect paths.
            size = max(16384, 1 << (len(impulse) - 1).bit_length())
            omega = np.arange(size // 2 + 1) * (2 * np.pi / size)
            _, low_response = sosfreqz(self.low_sos, worN=omega)
            _, high_response = sosfreqz(self.high_sos, worN=omega)
            tone = (
                1
                + low_response * (10 ** (self.bass_db / 20) - 1)
                + (1 - high_response) * (10 ** (self.treble_db / 20) - 1)
            )
            rear = np.fft.rfft(impulse, n=size, axis=0) * self.wet_amount / 2
            worst = 0.0
            for ch in range(2):
                front = 0.65 * self.direct_levels[ch] * np.exp(-1j * omega * self.direct_delays[ch])
                row_gain = np.abs(tone) * (np.abs(front + rear[:, ch]) + np.abs(rear[:, ch]))
                worst = max(worst, float(np.max(row_gain)))
            self.output_gain = min(1.0, 0.88 / max(worst, 1e-9))

    def process(self, source: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        x = np.asarray(source, dtype=np.float32)
        if x.shape != (self.block, 2) or not np.isfinite(x).all():
            raise ValueError("PC音声は48 kHzのステレオブロックで入力してください。")
        dry = x * (0.65 * self.output_gain)
        if self.bypass:
            return dry, dry.copy()
        low, self.low_state = sosfilt(self.low_sos, x, axis=0, zi=self.low_state)
        high_low, self.high_state = sosfilt(self.high_sos, x, axis=0, zi=self.high_state)
        toned = (
            x
            + low * (10 ** (self.bass_db / 20) - 1)
            + (x - high_low) * (10 ** (self.treble_db / 20) - 1)
        )
        mono = toned.mean(axis=1).astype(np.float32)
        wet_bus = self.convolver.process(mono)
        joined = np.concatenate((self.previous, toned.astype(np.float32)))
        direct = np.empty_like(x)
        history = len(self.previous)
        for ch, delay in enumerate(self.direct_delays):
            direct[:, ch] = (
                joined[history - delay : history - delay + self.block, ch] * self.direct_levels[ch]
            )
        self.previous = joined[-history:].copy()
        effected = (direct * 0.65 + wet_bus * self.wet_amount) * self.output_gain
        if self.settings.compression:
            drive = 1 + self.settings.compression * 0.28
            effected = np.tanh(effected * drive) / np.tanh(drive)
        # The final linked lookahead limiter lives after A/B mixing in PC audio.
        # Do not hide overload with sample clipping: that was a distortion bug.
        return dry, effected.astype(np.float32)
