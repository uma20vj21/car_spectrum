"""Bass-driven red-frame envelope, inferred from video rather than a known device circuit."""

import math

import numpy as np

from car_dsp_lab.models.spectrum_response import STANDARD_RESPONSE, analysis_window, envelope_times


class ReferenceMotion:
    def __init__(self, config, *, response=STANDARD_RESPONSE):
        self.config = config
        self.set_response(response)
        f = np.fft.rfftfreq(config.fft_size, 1 / config.sample_rate)
        self.bins = (f >= 30) & (f <= 300)
        self.peak = self.value = 0.0
        self.step = 0

    def set_response(self, step):
        """Apply the same audio setting to the low-frequency red-frame meter."""
        self.window = analysis_window(self.config.fft_size, step)
        self.attack, self.release = envelope_times(step, 0.02, 0.3)
        self.power_scale = 2 / (self.config.fft_size * np.sum(self.window**2))

    def reset_source(self):
        self.peak = 0.0

    def measure(self, pcm):
        pcm = np.asarray(pcm, dtype=float)
        if pcm.ndim == 1:
            pcm = pcm[:, None]
        n = self.config.fft_size
        frame = np.zeros((n, pcm.shape[1]))
        count = min(n, len(pcm))
        if count:
            frame[-count:] = pcm[-count:]
        power = np.abs(np.fft.rfft(frame * self.window[:, None], axis=0)) ** 2
        return float(np.sqrt(power[self.bins].sum(axis=0).mean() * self.power_scale))

    def follow(self, rms, dt):
        if not math.isfinite(rms) or rms < 0 or not math.isfinite(dt):
            raise ValueError("赤枠の音量・経過時間は有限の非負値にしてください。")
        dt = min(0.1, max(0.0, dt))
        self.peak = max(rms, self.peak * math.exp(-dt / 4))
        # Relative low-band level makes the visual useful at different recording levels.
        target = (
            np.clip((rms / max(self.peak, 1e-9) - 0.6) / 0.4, 0, 1)
            if rms > 10 ** (-50 / 20)
            else 0.0
        )
        tau = self.attack if target > self.value else self.release
        self.value += -math.expm1(-dt / tau) * (target - self.value)
        self.step = min(8, max(0, math.floor(self.value * 8 + 0.5)))
        return self.step
