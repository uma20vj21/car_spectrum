"""Configured-band analysis; stereo power combines without phase cancellation."""

from itertools import pairwise

import numpy as np

from car_dsp_lab.models.reference_config import ReferenceConfig
from car_dsp_lab.models.spectrum_response import STANDARD_RESPONSE, analysis_window, envelope_times
from car_dsp_lab.processing.dpx9000_peak_hold import BANDS as PEAK_HOLD_BANDS
from car_dsp_lab.processing.dpx9000_peak_hold import peak_hold_weights
from car_dsp_lab.processing.dpx9000_spectrum import DimensionRoomBars, DragonBands


class ReferenceSpectrum:
    def __init__(self, config, *, response=STANDARD_RESPONSE):
        self.config = config
        self.set_response(response)
        self.edges = np.geomspace(config.freq_min, config.freq_max, config.band_count + 1)
        self.frequencies = np.fft.rfftfreq(config.fft_size, 1 / config.sample_rate)
        self.dragon_bands = DragonBands(self.frequencies, config.freq_min, config.freq_max)
        self.dragon_target = np.zeros(64)
        self.bins = [
            (self.frequencies >= lo) & (self.frequencies < hi)
            for lo, hi in zip(self.edges[:-1], self.edges[1:])
        ]
        self.room_bars = DimensionRoomBars(self.bins) if isinstance(config, ReferenceConfig) else None
        self.values = np.zeros(config.band_count)
        self.surface_frequencies = np.geomspace(config.freq_min, config.freq_max, 64)
        surface_edges = np.geomspace(config.freq_min, config.freq_max, 65)
        self.surface_bins = [
            np.flatnonzero((self.frequencies >= lo) & (self.frequencies < hi))
            for lo, hi in pairwise(surface_edges)
        ]
        self.surface_target = np.zeros(64)
        self.surface_values = np.zeros(64)
        self.peak_hold_weights = peak_hold_weights(self.frequencies, config.freq_min, config.freq_max)
        self.peak_hold_target = np.zeros(PEAK_HOLD_BANDS)
        # Share this FFT with Atlas; do not analyse PCM a second time.
        self.atlas_bins = [
            (self.frequencies >= lo) & (self.frequencies < hi)
            for lo, hi in ((40, 180), (180, 600), (600, 2500), (2500, 12000))
        ]
        self.atlas_target = np.zeros(4)
        # The Atlas positions distinguish low and upper bass, in frequency order.
        self.atlas_bass_bins = [
            (self.frequencies >= lo) & (self.frequencies < hi)
            for lo, hi in ((40, 95), (95, 180))
        ]
        self.atlas_motion_target = np.zeros(5)

    def set_response(self, step):
        """Update input weighting and bar timing without resetting any ongoing animation."""
        self.window = analysis_window(self.config.fft_size, step)
        self.response = step
        self.attack, self.release = envelope_times(step, self.config.attack_s, self.config.release_s)
        self.window_gain = 2 / self.window.sum()

    def amplitudes(self, pcm):
        x = np.asarray(pcm, dtype=np.float64)
        if x.ndim == 1:
            x = x[:, None]
        if x.ndim != 2 or x.shape[1] not in (1, 2) or not np.isfinite(x).all():
            raise ValueError("解析入力は有限のモノラル／ステレオPCMにしてください。")
        frame = np.zeros((self.config.fft_size, x.shape[1]))
        n = min(len(x), len(frame))
        if n:
            frame[-n:] = x[-n:]
        weighted = frame * self.window[:, None]
        spectrum = np.abs(np.fft.rfft(weighted, axis=0)) * self.window_gain
        amplitude = np.sqrt(np.mean(spectrum * spectrum, axis=1))
        bin_power = amplitude[1:] ** 2
        if self.room_bars is not None:
            self.room_bars.measure(bin_power)
        power = np.einsum("ij,j->i", self.peak_hold_weights, bin_power)
        db = 10 * np.log10(np.maximum(power, 1e-12))
        self.peak_hold_target = np.clip((db + 60) / 60, 0, 1)
        # Dragon shares the FFT but uses overlapping frequency responses, not
        # the narrow surface bins or the temporal smoothing used by other modes.
        self.dragon_target = self.dragon_bands.targets(amplitude)
        atlas = np.array([amplitude[bins].max(initial=0) for bins in self.atlas_bins])
        # Atlas must visibly move at ordinary programme levels despite its
        # one-emitter position quantisation. This display-only -55..-20dB
        # calibration leaves spectrum bars, audio samples and DSP untouched.
        self.atlas_target = np.clip((20 * np.log10(np.maximum(atlas, 1e-12)) + 55) / 35, 0, 1)
        bass = [amplitude[bins].max(initial=0) for bins in self.atlas_bass_bins]
        motion = np.concatenate((bass, atlas[1:]))
        self.atlas_motion_target = np.maximum(0, (20 * np.log10(np.maximum(motion, 1e-12)) + 55) / 35)
        # Keep the 64-column surface and the isolated-peak assignment below
        # available to the other contours and eleven-bar displays.
        levels = np.interp(
            np.log(self.surface_frequencies), np.log(self.frequencies[1:]), amplitude[1:]
        )
        # At high frequencies a centre sample can skip a narrow tone entirely.
        # Pool each log interval; interpolate only low bands narrower than an
        # FFT bin, where an interval contains no measured centre at all.
        for col, indices in enumerate(self.surface_bins):
            if len(indices):
                levels[col] = amplitude[indices].max()
        self.surface_target = np.clip((20 * np.log10(np.maximum(levels, 1e-12)) + 60) / 60, 0, 1)
        # Assign each Hann main lobe once. Otherwise a 100 Hz tone lights two bands,
        # while a high tone fits one band, making identical signals look half as wide.
        peaks = (
            np.flatnonzero((amplitude[1:-1] >= amplitude[:-2]) & (amplitude[1:-1] > amplitude[2:]))
            + 1
        )
        result = np.zeros(self.config.band_count)
        if len(peaks):
            a, b, c = np.log(
                np.maximum(
                    np.stack((amplitude[peaks - 1], amplitude[peaks], amplitude[peaks + 1])), 1e-15
                )
            )
            denominator = a - 2 * b + c
            delta = np.clip(
                np.divide(
                    0.5 * (a - c),
                    denominator,
                    out=np.zeros_like(a),
                    where=np.abs(denominator) > 1e-12,
                ),
                -0.5,
                0.5,
            )
            frequencies = (peaks + delta) * self.config.sample_rate / self.config.fft_size
            magnitudes = np.exp(b - 0.25 * (a - c) * delta)
            bands = np.searchsorted(self.edges, frequencies, side="right") - 1
            selected_bands, selected_frequencies = [], []
            for band in range(len(result)):
                candidates = np.flatnonzero(bands == band)
                if len(candidates):
                    winner = candidates[np.argmax(magnitudes[candidates])]
                    selected_bands.append(band)
                    selected_frequencies.append(frequencies[winner])
            # Re-evaluate amplitude at the estimated frequency. Parabolic amplitude
            # estimates otherwise overstate a low tone between FFT bins.
            if selected_bands:
                phase = np.exp(
                    -2j
                    * np.pi
                    * np.outer(selected_frequencies, np.arange(self.config.fft_size))
                    / self.config.sample_rate
                )
                projection = phase @ weighted * self.window_gain
                result[selected_bands] = np.sqrt(np.mean(np.abs(projection) ** 2, axis=1))
        return result

    def targets(self, pcm):
        db = 20 * np.log10(np.maximum(self.amplitudes(pcm), 1e-12))
        return np.clip((db + 60) / 60, 0, 1)

    def follow(self, target, dt):
        if not np.isfinite(dt):
            raise ValueError("表示の経過秒が不正です。")
        dt = min(0.1, max(0.0, dt))
        tau = np.where(target > self.values, self.attack, self.release)
        self.values += -np.expm1(-dt / tau) * (target - self.values)
        if self.room_bars is not None:
            self.room_bars.follow(target, dt, self.attack, self.release)
        surface_tau = np.where(
            self.surface_target > self.surface_values, self.attack, self.release
        )
        self.surface_values += -np.expm1(-dt / surface_tau) * (
            self.surface_target - self.surface_values
        )
        return self.heights

    @property
    def white_bar_heights(self):
        """Quantize the WHT-10 meter once, after its continuous rise and fall."""
        levels = self.room_bars.levels if self.room_bars is not None else self.values
        unit = 1 if self.response == 1 else 2
        return (unit * np.floor(np.clip(levels, 0, 1) * self.config.steps / unit + 0.5)).astype(int)

    @property
    def surface(self):
        """Continuous 64-column heights, sharing the physical display's vertical scale."""
        return np.clip(self.surface_values, 0, 1) * self.config.steps

    @property
    def heights(self):
        return np.floor(np.clip(self.values, 0, 1) * self.config.steps + 0.5).astype(int)
