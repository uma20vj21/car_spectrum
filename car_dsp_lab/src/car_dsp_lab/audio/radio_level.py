"""Stereo radio loudness leveling before device volume, EQ, DSP and ATT."""

import math
from collections import deque

import numpy as np
from scipy.signal import lfilter, resample_poly


class RadioLeveler:
    """48 kHz K-weighted level tracking, silence gating and linked peak protection."""

    rate = 48000
    target_lufs = -18.0
    gate_lufs = -50.0
    max_gain_db = 24.0
    ceiling = 0.85
    hop = 4800
    startup_frames = 38400
    lookahead = 240

    def __init__(self):
        self.shelf_state = np.zeros((2, 2))
        self.highpass_state = np.zeros((2, 2))
        self.energies = deque(maxlen=30)
        self.hop_frames = 0
        self.hop_energy = 0.0
        self.active = False
        self.input_lufs = None
        self.gain_db = 0.0
        self.startup = []
        self.startup_count = 0
        self.ready = False
        self.pending = np.empty((0, 2), np.float32)
        self.history = np.zeros((16, 2), np.float32)
        self.limit_gain = 1.0
        self.release = math.exp(-1 / (self.rate * .2))

    def _measure(self, data):
        # ITU-R BS.1770's 48 kHz K-weighting coefficients. The measured filter
        # does not alter the audio: both stereo channels share one gain below.
        weighted, self.shelf_state = lfilter(
            [1.53512485958697, -2.69169618940638, 1.19839281085285],
            [1, -1.69065929318241, .73248077421585], data, axis=0,
            zi=self.shelf_state,
        )
        weighted, self.highpass_state = lfilter(
            [1, -2, 1], [1, -1.99004745483398, .99007225036621],
            weighted, axis=0, zi=self.highpass_state,
        )
        energy = np.sum(weighted ** 2, axis=1)
        index = 0
        while index < len(data):
            count = min(self.hop - self.hop_frames, len(data) - index)
            self.hop_energy += float(energy[index:index + count].sum())
            self.hop_frames += count
            index += count
            if self.hop_frames == self.hop:
                power = self.hop_energy / self.hop
                self.active = power > 10 ** ((self.gate_lufs + .691) / 10)
                self.energies.append(power if self.active else 0)
                self.hop_frames, self.hop_energy = 0, 0.0
        audible = [e for e in self.energies if e > 0]
        if audible:
            gate = float(np.mean(audible)) * .1
            power = float(np.mean([e for e in audible if e >= gate]))
            self.input_lufs = -.691 + 10 * math.log10(power)

    def _desired_gain(self):
        if self.input_lufs is None or not self.active:
            return self.gain_db
        return float(np.clip(self.target_lufs - self.input_lufs,
                             -self.max_gain_db, self.max_gain_db))

    def process(self, data):
        if data.ndim != 2 or data.shape[1] != 2 or not np.isfinite(data).all():
            raise ValueError('Radio leveler requires finite stereo PCM')
        if not len(data):
            return np.empty((0, 2), np.float32)
        self._measure(data)
        if not self.ready:
            self.startup.append(data.copy())
            self.startup_count += len(data)
            if self.startup_count < self.startup_frames:
                return np.empty((0, 2), np.float32)
            data = np.concatenate(self.startup)
            self.startup.clear()
            self.gain_db = self._desired_gain()
            self.ready = True
        desired = self._desired_gain()
        seconds = len(data) / self.rate
        change = np.clip(desired - self.gain_db, -12 * seconds, 3 * seconds)
        next_gain = self.gain_db + float(change)
        gains = np.exp(np.linspace(self.gain_db, next_gain, len(data)) * math.log(10) / 20)
        self.gain_db = next_gain
        scaled = np.asarray(data * gains[:, None], np.float32)
        return self._limit(scaled)

    def _limit(self, data):
        combined = np.concatenate((self.pending, data))
        count = len(combined) - self.lookahead
        if count <= 0:
            self.pending = combined
            return np.empty((0, 2), np.float32)
        # Fourfold interpolation detects inter-sample peaks. Keep past context
        # and future samples at block boundaries; no limiter reset on each write.
        probe = resample_poly(np.concatenate((self.history, combined)), 4, 1, axis=0)
        peaks = np.max(abs(probe).reshape(-1, 4, 2), axis=(1, 2))[len(self.history):]
        future = np.lib.stride_tricks.sliding_window_view(
            peaks, self.lookahead + 1,
        ).max(axis=1)
        targets = np.minimum(1.0, self.ceiling / np.maximum(future, 1e-12))
        envelope = np.empty(count, np.float32)
        for i, target in enumerate(targets):
            self.limit_gain = min(float(target),
                                  self.limit_gain * self.release + (1 - self.release))
            envelope[i] = self.limit_gain
        self.history = np.concatenate((self.history, combined[:count]))[-16:].copy()
        self.pending = combined[count:].copy()
        return np.asarray(combined[:count] * envelope[:, None], np.float32)

    def state(self):
        return {
            'target_lufs': self.target_lufs,
            'input_lufs': round(self.input_lufs, 2) if self.input_lufs is not None else None,
            'normalization_gain_db': round(self.gain_db, 2),
            'peak_reduction_db': round(-20 * math.log10(max(self.limit_gain, 1e-12)), 2),
        }
