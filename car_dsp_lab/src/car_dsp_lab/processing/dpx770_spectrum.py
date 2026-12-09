"""Audio-driven blue and white display patterns for the DPX-770MD trial."""

from dataclasses import dataclass
from math import exp, pi, sin

import numpy as np

from car_dsp_lab.models.display_settings import MODES
from car_dsp_lab.models.spectrum_response import STANDARD_RESPONSE, envelope_times

FREQUENCIES = ("60", "120", "250", "500", "1k", "2k", "4k", "8k", "16k")
SEGMENTS = 24
BANDS = len(FREQUENCIES)
BLUE_SCAN, WHITE_SCAN = 6, 5
# The CARTUNE captures show the curtain repeating after 107 frames at 30 fps.
# The measured 10.6–10.8 s cycle informs the trial's SCAN timing.
SCAN_SECONDS = 10.7
CURTAIN_SECONDS = 107 / 30
OPENING_SECONDS = 2.35

# Use the existing 770MD hold/decay estimates until they can be measured on the unit.
PEAK_HOLD_SECONDS = 0.35
PEAK_FALL_PER_SECOND = 0.65
VISIBLE_LEVEL = 0.008
_ROWS = np.arange(SEGMENTS)[None, :]
_DEPTH = (_ROWS + 0.5) / SEGMENTS
_BAND = np.arange(BANDS)[:, None]
_CENTER = abs(_BAND - (BANDS - 1) / 2)
_EMPTY = np.zeros((BANDS, SEGMENTS), dtype=bool)
_EMPTY.flags.writeable = False


@dataclass(frozen=True)
class CrosslightFrame:
    blue: np.ndarray
    white: np.ndarray
    back_rail: bool = False


class Spectrum770:
    """Keep short-lived motion state over the same band levels used by Flutter."""

    def __init__(self, now):
        self.levels = np.zeros(BANDS)
        self.peaks = np.zeros(BANDS)
        self.held_until = np.zeros(BANDS)
        self.blocks = np.zeros(BANDS)
        self.patterns = None
        self.started = now
        self.updated = now
        self.response = STANDARD_RESPONSE
        self.attack, self.release = envelope_times(self.response, 0.018, 0.12)

    def configure(self, settings, now):
        mode = settings["mode"]
        if mode == "custom":
            patterns = settings["blue_pattern"], settings["white_pattern"]
        else:
            patterns = (MODES.index(mode),) * 2
        if patterns != self.patterns:
            self.patterns = patterns
            self.started = now
            self.blocks.fill(0)
        response = settings.get("spectrum_response", STANDARD_RESPONSE)
        if response != self.response:
            self.attack, self.release = envelope_times(response, 0.018, 0.12)
            self.response = response

    def advance(self, targets, now):
        elapsed = max(0.0, now - self.updated)
        self.updated = now
        if elapsed > 0.30:
            self.levels.fill(0)
            self.peaks.fill(0)
            self.held_until.fill(0)
            self.blocks.fill(0)
        dt = min(elapsed, 0.05)
        delta = targets - self.levels
        rise = 1 - exp(-dt / self.attack)
        fall = 1 - exp(-dt / self.release)
        self.levels += delta * np.where(delta > 0, rise, fall)
        self.levels[self.levels < 0.0001] = 0

        rising = (self.levels >= self.peaks) & (self.levels > 0)
        self.held_until[rising] = now + PEAK_HOLD_SECONDS
        self.peaks[rising] = self.levels[rising]
        dropping = (now >= self.held_until) & ~rising
        self.peaks[dropping] = np.maximum(
            self.levels[dropping], self.peaks[dropping] - dt * PEAK_FALL_PER_SECOND
        )

        self.blocks = np.maximum(0, self.blocks - dt * 0.8)
        strike = (delta > 0.10) & (self.blocks == 0)
        self.blocks[strike] = np.minimum(1, targets[strike] + 0.18)

    def frame(self, now, opening):
        """Render the independent layers, with a local transition on each scan."""
        if opening is not None:
            return self._opening(opening)
        blue, white = self.patterns
        elapsed = max(0.0, now - self.started)
        scan_index, scan_time = divmod(elapsed, SCAN_SECONDS)
        scan_blue, scan_white = blue == BLUE_SCAN, white == WHITE_SCAN
        phase = scan_time if scan_blue else elapsed
        blue_index = int(scan_index) % 5 if scan_blue else blue
        white_index = int(scan_index) % 5 if scan_white else white
        power = float(self.levels.max())
        visible = power > VISIBLE_LEVEL
        upper = np.any(self.peaks > VISIBLE_LEVEL)
        levels = self.levels[:, None]
        bars = (levels > VISIBLE_LEVEL) & (_DEPTH <= levels * 0.91)
        cap_row = np.minimum(SEGMENTS - 2, np.floor(self.peaks[:, None] * (SEGMENTS - 1)))
        caps = (self.peaks[:, None] > VISIBLE_LEVEL) & (_ROWS >= cap_row) & (_ROWS <= cap_row + 1)
        blue_mask, rail = self._blue(blue_index, phase, visible, bars, caps)
        white_mask = self._white(white_index, power, bars, cap_row)

        remaining = SCAN_SECONDS - scan_time
        if (scan_blue or scan_white) and remaining <= 0.52 and (visible or upper):
            transition = self._transition(remaining)
            if scan_blue:
                blue_mask, rail = transition, False
            if scan_white:
                white_mask = transition
        return CrosslightFrame(blue_mask, white_mask, rail)

    @staticmethod
    def _transition(remaining):
        if remaining > 0.36:
            return np.ones_like(_EMPTY)
        if remaining > 0.22:
            left_back = (_BAND <= 3) & (_DEPTH >= 0.52)
            right_front = (_BAND >= 5) & (_DEPTH <= 0.48)
            return left_back | right_front
        return _EMPTY

    @staticmethod
    def _opening(age):
        if age >= 2.05:
            return CrosslightFrame(_EMPTY, _EMPTY)
        if age >= 0.85:
            return CrosslightFrame(_EMPTY, np.ones_like(_EMPTY), True)
        fill = np.clip((age - 0.35 - _CENTER * 0.044) / 0.32, 0, 1)
        return CrosslightFrame(_DEPTH < fill, _EMPTY)

    def _blue(self, pattern, elapsed, visible, bars, caps):
        if pattern == 2:
            return caps, False
        if not visible:
            return _EMPTY, False
        if pattern == 0:  # Cross Wave
            wave = 0.63 + 0.22 * np.sin(_BAND * 0.7 - elapsed * 2.4)
            lead = (_BAND <= 3) & (_DEPTH > wave - 0.23) & (_DEPTH < wave + 0.23)
            intersection = 0.61 + 0.25 * np.sin(_BAND * 0.94 + elapsed * 2.5)
            detached = (
                (_BAND > 1)
                & (abs(_DEPTH - intersection) < 0.055 + self.levels[:, None] * 0.09)
                & (np.sin(_BAND * 1.12 - elapsed * 2.2) > -0.25)
            )
            return lead | detached, False
        if pattern == 1:  # Blue Curtain, repeating right-to-left sweep
            progress = (elapsed % CURTAIN_SECONDS) / CURTAIN_SECONDS
            center = BANDS + 2.8 - progress * (BANDS + 5.6)
            distance = abs(_BAND - center)
            edge = distance > 2.15
            return (
                (distance < 3.25)
                & (_DEPTH > np.where(edge, 0.46, 0.18))
                & (_DEPTH < np.where(edge, 0.99, 0.80))
            ), False
        if pattern == 3:  # Boomerang
            progress = (elapsed % 2.9) / 2.9
            x = -1 + progress * (BANDS + 1)
            y = 0.54 + 0.38 * sin(pi * progress)
            return (abs(_BAND - x) < 1.2) & (abs(_DEPTH - y) < 0.10), False
        if pattern == 4:  # Plasma
            edge = np.minimum(_BAND, BANDS - 1 - _BAND)
            sides = (_DEPTH > 0.54 + edge * 0.23) & (edge < 2)
            lower = abs(_DEPTH - (0.22 + self.levels[:, None] * 0.45)) < 0.055
            return sides | lower, True
        if pattern == 5:
            return bars, bool(self.levels.max() >= 0.94)
        return _EMPTY, False

    def _white(self, pattern, power, bars, cap_row):
        levels = self.levels[:, None]
        if pattern == 0:
            floating = (_ROWS == cap_row) & (self.peaks[:, None] > VISIBLE_LEVEL)
            return bars | floating
        if pattern == 1:
            foot = (levels > VISIBLE_LEVEL) & (_DEPTH <= levels * 0.33)
            blocks = self.blocks[:, None]
            return foot | ((blocks > 0.06) & (_DEPTH <= blocks) & (_DEPTH > blocks - 0.16))
        if pattern == 2:
            return bars
        if pattern == 3 and power > VISIBLE_LEVEL:
            height = min(1.0, power * 1.7)
            base = np.broadcast_to(_DEPTH <= min(0.27, power * 0.45), _EMPTY.shape).copy()
            for width, depth in ((3, 0.39), (2, 0.55), (1, 0.72)):
                base |= (_CENTER <= width) & (abs(_DEPTH - depth * height) < 0.047)
            return base
        if pattern == 4:
            tops = levels * 0.87
            return (levels > VISIBLE_LEVEL) & (_DEPTH <= tops) & (_DEPTH > tops - 0.25)
        return _EMPTY
