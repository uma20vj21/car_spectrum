"""The red passages and the 16-band white peaks of DPX-9000MJ Peak Hold."""

import numpy as np

from car_dsp_lab.processing.dpx9000_geometry import WHITE, YY

BANDS = 16
LEVELS = 16
_BAND_INDEX = np.arange(64) // (64 // BANDS)
_RISE_SECONDS = 0.018
_FALL_SECONDS = 0.038
_PEAK_HOLD_SECONDS = 0.05
_PEAK_STEPS_PER_SECOND = 5.5
_PEAK_GAP = 2

# Filter width (half-power) and centre offset in octaves, from bass to treble.
_BAND_RESPONSE = np.array(
    (
        (0.66, -0.15),
        (0.66, -0.15),
        (0.60, -0.07),
        (0.66, -0.07),
        (0.62, -0.21),
        (0.75, -0.23),
        (0.57, -0.19),
        (0.66, -0.19),
        (0.70, -0.07),
        (0.70, -0.13),
        (0.58, -0.23),
        (0.65, -0.23),
        (0.57, -0.19),
        (0.76, -0.15),
        (0.66, -0.15),
        (0.66, -0.15),
    )
)
_HEIGHT_TRIM = np.array((-1.6, -1.35, 0, 0.3, -0.1, 0, 0, 0, 0, 0, 0, 0, 0, -0.27, -1.08, -1.5))
_MID_HEIGHT_WEIGHT = np.array((0, 0, 0, 0, 0.12, 0.58, 0.85, 1, 1, 0.9, 0.68, 0.4, 0.12, 0, 0, 0))


def peak_hold_weights(frequencies, low, high):
    """Build the calibrated WHT-2 responses for the positive bins of the shared FFT."""
    edges = np.geomspace(low, high, BANDS + 1)
    centres = np.sqrt(edges[:-1] * edges[1:])
    width, offset = _BAND_RESPONSE.T
    distance = np.log2(frequencies[None, 1:] / centres[:, None]) - offset[:, None]
    sigma = width[:, None] / 2.355
    return np.exp(-0.5 * (distance / sigma) ** 2)


def white_dots(body, peaks):
    """Draw four columns per band and two even-row lamps per peak."""
    body_rows = 2 * (LEVELS - np.floor(body + 0.5))[_BAND_INDEX]
    peak_rows = 2 * (LEVELS - np.floor(peaks + 0.5))[_BAND_INDEX]
    return (((YY >= body_rows) | (YY == peak_rows)) & WHITE).astype(np.float32)


class PeakHoldRed:
    """Hold the photographed red poses and repeat the lower crossing separately."""

    def __init__(self, cycle, crossing):
        """Use the measured clocks for the main rails and lower pair."""
        self.sequence = cycle
        self.crossing = crossing

    def at(self, elapsed, bit):
        """Draw complete pairs on the red grid at each change of pose."""
        cells = self.sequence.at(elapsed) | self.crossing.at(elapsed)
        return ((cells & bit) > 0).astype(np.float32)


class PeakHoldWhite:
    """Follow the current band heights and retain each higher peak briefly."""

    def __init__(self):
        """Start with an empty surface and no retained peaks."""
        self.body = np.zeros(BANDS)
        self.peaks = np.zeros(BANDS)
        self.hold = np.zeros(BANDS)

    def clear(self):
        """Release previously displayed peaks when WHT-2 is deselected."""
        self.body.fill(0)
        self.peaks.fill(0)
        self.hold.fill(0)

    def advance(self, targets, elapsed):
        """Raise the mountain from the current audio and step the peaks down."""
        band = np.asarray(targets, float)
        if band.shape != (BANDS,) or not np.isfinite(band).all():
            raise ValueError("Peak Holdの16帯域の入力が不正です。")
        band = np.clip(band, 0, 1)
        target = 11 * band**0.75 + 5 * band**5
        # The measured midrange opens up under a strong 1–2 kHz signal. Fade
        # corrections towards silence and loud inputs to keep the full range.
        mid = np.clip((target[8:11].mean() - 4.4) / 2.25, 0, 1)
        correction = _HEIGHT_TRIM + (2.1 * mid**2 - 0.4) * _MID_HEIGHT_WEIGHT
        strength = np.clip(np.minimum(target / 3, (11 - target) / 4), 0, 1)
        target += strength * correction
        tau = np.where(target > self.body, _RISE_SECONDS, _FALL_SECONDS)
        self.body += -np.expm1(-elapsed / tau) * (target - self.body)
        self.advance_peaks(elapsed)

    def advance_peaks(self, elapsed):
        """Update the detached line independently of the contour's input filter."""
        steps = np.floor(self.body + 0.5)
        cap = np.where(steps > 0, np.minimum(LEVELS, steps + _PEAK_GAP), 0.0)
        higher = cap >= self.peaks
        falling_time = elapsed - np.minimum(elapsed, self.hold)
        self.hold = np.where(higher, _PEAK_HOLD_SECONDS, np.maximum(0, self.hold - elapsed))
        self.peaks = np.maximum(cap, self.peaks - _PEAK_STEPS_PER_SECOND * falling_time)

    def render(self):
        """Render sharp dot pairs with no fractional height or brightness."""
        return white_dots(self.body, self.peaks)
