"""Drive the DPX-770MD's interleaved blue and white phosphors from live bands."""

from dataclasses import dataclass
from math import exp, pi, sin

import numpy as np

from car_dsp_lab.models.display_settings import MODES
from car_dsp_lab.models.dpx770 import BANDS, BLUE_SITES, COLUMN, ROW, ROWS, WHITE_SITES, motion
from car_dsp_lab.models.spectrum_response import STANDARD_RESPONSE, envelope_times

BLUE_SCAN, WHITE_SCAN = 6, 5
SCAN_SECONDS = 10.7
OPENING_SECONDS = 2.35
PEAK_HOLD_SECONDS = 0.35
PEAK_FALL_PER_SECOND = 0.65
VISIBLE_LEVEL = 0.008

# Three wing columns on either side of the main nine band pairs.
_PAIR = (COLUMN - 3) // 2
_BAND = np.clip(_PAIR[0], 0, BANDS - 1)
_X = (COLUMN - 3.5) / 2
_DEPTH = (ROWS - 0.5 - ROW) / ROWS
_BLUE_STEP = np.cumsum(BLUE_SITES[::-1], axis=0)[::-1]
_BLUE_COUNT = BLUE_SITES.sum(axis=0)
_EMPTY = np.zeros_like(BLUE_SITES)
_EMPTY.flags.writeable = False


@dataclass(frozen=True)
class CrosslightFrame:
    blue: np.ndarray
    white: np.ndarray


class Spectrum770:
    def __init__(self, now):
        self.levels = np.zeros(BANDS)
        self.peaks = np.zeros(BANDS)
        self.held_until = np.zeros(BANDS)
        self.blocks = np.zeros(BANDS)
        self.patterns = None
        self.started = self.updated = now
        self.response = STANDARD_RESPONSE
        self.attack, self.release = envelope_times(self.response, 0.018, 0.12)
        self.curtain = motion("curtain")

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
        if opening is not None:
            if opening < 0.85:
                fill = np.clip((opening - 0.35 - abs(_X - 4) * 0.044) / 0.32, 0, 1)
                return CrosslightFrame(BLUE_SITES & (_DEPTH < fill), _EMPTY)
            if opening < 2.05:
                return CrosslightFrame(BLUE_SITES, WHITE_SITES)
            return CrosslightFrame(_EMPTY, _EMPTY)

        blue, white = self.patterns
        elapsed = max(0.0, now - self.started)
        scan_index, scan_time = divmod(elapsed, SCAN_SECONDS)
        scan_blue, scan_white = blue == BLUE_SCAN, white == WHITE_SCAN
        levels = self.levels[_BAND]
        power = float(self.levels.max())
        blue_mask = self._blue(
            int(scan_index) % 5 if scan_blue else blue,
            scan_time if scan_blue else elapsed,
            levels,
            power,
        )
        white_mask = self._white(int(scan_index) % 5 if scan_white else white, levels, power)
        remaining = SCAN_SECONDS - scan_time
        if (scan_blue or scan_white) and remaining <= 0.52 and self.peaks.max() > VISIBLE_LEVEL:
            transition = _EMPTY
            if remaining > 0.36:
                transition = True
            elif remaining > 0.22:
                transition = ((COLUMN < 12) & (ROW < 16)) | ((COLUMN >= 12) & (ROW >= 16))
            if scan_blue:
                blue_mask = transition
            if scan_white:
                white_mask = transition
        return CrosslightFrame(BLUE_SITES & blue_mask, WHITE_SITES & white_mask)

    def _blue(self, pattern, elapsed, levels, power):
        if pattern == 2:  # Two blue rungs sit above each independent white bar.
            peaks = self.peaks[_BAND]
            first = 1 + np.rint(peaks * np.maximum(0, _BLUE_COUNT - 2))
            return (
                (COLUMN >= 3)
                & (COLUMN < 21)
                & (peaks > VISIBLE_LEVEL)
                & (_BLUE_STEP >= first)
                & (_BLUE_STEP <= first + 1)
            )
        if power <= VISIBLE_LEVEL:
            return _EMPTY
        if pattern == 0:  # A broad left curtain and a separate, winding pair (p.41, B-1).
            phase = elapsed * 2.4
            edge = 1.4 + 1.2 * np.sin(ROW * 0.21 - phase) + levels
            wave = (_PAIR <= edge) & (ROW >= 3 * (1 + sin(phase)) - 2 * levels)
            crest = np.rint(5.3 + 1.6 * np.sin(ROW * 0.19 + phase))
            return wave | ((_PAIR == crest) & (np.cos(ROW * 0.12 - phase) > -0.65))
        if pattern == 1:
            return self.curtain[int(elapsed * 30) % len(self.curtain)]
        if pattern == 3:  # B-4 has a wide tip at the rear and a second, offset group.
            phase = 2 * pi * elapsed / 4.4
            lead = round(4.5 - 3.6 * np.cos(phase))
            direction = 1 if sin(phase) >= 0 else -1
            rear_row = round(4 + 4 * np.cos(phase * 2) + (1 - power) * 3)
            tip = ((abs(_PAIR - lead) <= 1) & (abs(ROW - rear_row) <= 1)) | (
                (_PAIR == lead) & (ROW > rear_row) & (ROW < rear_row + 6)
            )
            trailing = lead - 2 * direction
            tail = ((_PAIR == trailing) & (ROW >= rear_row + 6) & (ROW <= rear_row + 16)) | (
                (_PAIR == trailing + direction) & (abs(ROW - rear_row - 11) < 2)
            )
            return tip | tail
        if pattern == 4:  # Top rim and stepped wings surround the moving inner band.
            rim = (ROW < 2) | ((abs(COLUMN - 11.5) >= 7.5) & (ROW < 18))
            foot = (ROW >= 22) & (levels > VISIBLE_LEVEL)
            return rim | foot | (abs(ROW - (22 - levels * 16)) <= 2)
        if pattern == 5:
            return _BLUE_STEP <= levels * _BLUE_COUNT + 0.5
        return _EMPTY

    def _white(self, pattern, levels, power):
        active = levels > VISIBLE_LEVEL
        bars = active & (_DEPTH <= levels)
        if pattern == 0:
            peaks = self.peaks[_BAND]
            return bars | ((peaks > VISIBLE_LEVEL) & (abs(_DEPTH - peaks) <= 1 / ROWS))
        if pattern == 1:
            blocks = self.blocks[_BAND]
            return (active & (_DEPTH <= levels * 0.33)) | (
                (blocks > 0.06) & (_DEPTH <= blocks) & (_DEPTH > blocks - 0.14)
            )
        if pattern == 2:
            return bars
        if pattern == 3 and power > VISIBLE_LEVEL:
            height = min(1.0, power * 1.7)
            base = _DEPTH <= min(0.24, power * 0.45)
            for width, depth in ((3.5, 0.34), (2.5, 0.50), (1.5, 0.66)):
                base |= (abs(_X - 4) <= width) & (abs(_DEPTH - depth * height) < 0.06)
            return base
        if pattern == 4:
            return active & (_DEPTH <= levels) & (_DEPTH > levels - 0.24)
        return _EMPTY
