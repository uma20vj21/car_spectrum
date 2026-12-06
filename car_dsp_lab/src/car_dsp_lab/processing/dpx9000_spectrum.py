"""Frequency responses for the 9000MJ's white contours and bars, using its shared FFT."""

import numpy as np


class DimensionRoomBars:
    """Keep each WHT-10 bar connected to the sound in its own frequency band."""

    def __init__(self, bins):
        """Average power within each band, including bins with a peak just across the edge."""
        members = np.asarray(bins)[:, 1:]  # Input powers omit the DC bin.
        self.weights = members / np.maximum(1, members.sum(axis=1, keepdims=True))
        self.band_levels = np.zeros(len(bins))
        self.levels = np.zeros(len(bins))
        self.quiet_s = 0.0

    def measure(self, bin_power):
        """Read remaining sound in each band on the same −60 to 0 dB scale as the peaks."""
        power = np.einsum("ij,j->i", self.weights, bin_power)
        self.band_levels[:] = np.clip((10 * np.log10(np.maximum(power, 1e-12)) + 60) / 60, 0, 1)

    def follow(self, peaks, dt, attack, release):
        """Respond to each attack immediately and traverse the visible rows on the way down."""
        target = np.maximum(peaks, self.band_levels)
        self.quiet_s = 0.0 if np.any(target > 0.01) else self.quiet_s + dt
        tau = np.where(target > self.levels, attack, release)
        change = -np.expm1(-dt / tau) * (target - self.levels)
        # Full scale in 0.25 s. Even after a late drawing tick, show an intermediate height.
        max_fall = 4.0 * min(dt, 1 / 30)
        self.levels += np.maximum(change, -max_fall)


class DragonBands:
    """Keep adjacent spectral centres related without storing previous heights.

    The response width is a reproduction choice, not a measured factory filter.
    A narrow FFT notch should not detach one white column from the contour.
    Broad quiet frequency ranges remain quiet; no image or line is repaired.
    """

    width_octaves = 1 / 3  # Full width at half amplitude, along log frequency.

    def __init__(self, frequencies, low, high):
        """Prepare 64 stationary responses once, excluding the zero-Hz FFT bin."""
        centres = np.geomspace(low, high, 64)
        positive = np.asarray(frequencies, float)[1:]
        sigma = self.width_octaves / (2 * np.sqrt(2 * np.log(2)))
        distance = np.log2(positive[None, :] / centres[:, None])
        self.weights = np.exp(-.5 * (distance / sigma) ** 2)

    def targets(self, amplitude):
        """Return this frame's 60Hz–16kHz heights without any peak memory.

        Take the strongest current component through each fixed response. This
        keeps narrow tones visible at high frequencies without adding gain or
        averaging old frames. Display sensitivity is already applied to PCM.
        """
        levels = (self.weights * amplitude[None, 1:]).max(axis=1)
        return np.clip((20 * np.log10(np.maximum(levels, 1e-12)) + 60) / 60, 0, 1)
