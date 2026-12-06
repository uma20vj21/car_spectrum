"""Convert actual playback samples into compact display levels."""

from itertools import pairwise

import numpy as np

from car_dsp_lab.models.spectrum_response import STANDARD_RESPONSE, analysis_window


class Spectrum:
    def __init__(self, bands=7, size=2048, mirrored=True, paired=False):
        self.bands, self.size = bands, size
        self.mirrored = mirrored
        self.paired = paired

    def levels(self, samples, rate, *, gain_db=0, response=STANDARD_RESPONSE):
        """Measure original PCM; apply sensitivity only to the displayed dB value."""
        if not np.isfinite(gain_db) or not -12 <= gain_db <= 30:
            raise ValueError("スペアナ感度の範囲が不正です。")
        data = np.asarray(samples, dtype=np.float32)
        if data.ndim == 1:
            data = np.column_stack((data, data))
        if not len(data) or not np.isfinite(data).all():
            return [0.0] * (self.bands * 2 if self.mirrored or self.paired else self.bands), 0.0
        data = data[-self.size :, :2]
        if data.shape[1] == 1:
            data = np.repeat(data, 2, axis=1)
        peak = float(np.max(np.abs(data)))
        if peak < 1e-5:
            return [0.0] * (self.bands * 2 if self.mirrored or self.paired else self.bands), peak
        data = np.pad(data, ((self.size - len(data), 0), (0, 0)))
        window = analysis_window(self.size, response)
        magnitude = np.abs(np.fft.rfft(data * window[:, None], axis=0))
        magnitude *= 2 / window.sum()
        if not self.mirrored or self.paired:
            # Combine channel power, preserving anti-phase stereo information.
            magnitude = np.sqrt(np.mean(magnitude**2, axis=1, keepdims=True))
        edges = np.geomspace(40, min(16000, rate * 0.48), self.bands + 1)
        if self.paired and self.bands == 9:
            centres = np.array((60, 120, 250, 500, 1000, 2000, 4000, 8000, 16000))
            edges = np.r_[
                centres[0] / np.sqrt(2),
                np.sqrt(centres[:-1] * centres[1:]),
                min(centres[-1] * np.sqrt(2), rate * 0.48),
            ]
        freq = np.fft.rfftfreq(self.size, 1 / rate)
        values = []
        for channel in range(2 if self.mirrored and not self.paired else 1):
            bank = []
            for lo, hi in pairwise(edges):
                mask = (freq >= lo) & (freq < hi)
                value = float(np.max(magnitude[mask, channel])) if mask.any() else 0
                db = 20 * np.log10(max(value, 1e-12))
                bank.append(float(np.clip((db + gain_db + 66) / 60, 0, 1)))
            # Symmetric frequency layout. This is a display convention, not a
            # claim that the undocumented head-unit channel mapping is known.
            values.extend(bank if channel == 0 or self.paired else bank[::-1])
        if self.paired:
            values = [value for value in values for _ in range(2)]
        return values, peak
