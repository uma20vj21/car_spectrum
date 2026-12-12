"""Drive the DPX-770MD's interleaved blue and white phosphors from live bands."""

from bisect import bisect_right
from dataclasses import dataclass
from math import exp

import numpy as np

from car_dsp_lab.models.display_settings import MODES
from car_dsp_lab.models.dpx770 import BANDS, BLUE_SITES, COLUMN, ROW, ROWS, WHITE_SITES, motion
from car_dsp_lab.models.spectrum_response import STANDARD_RESPONSE, envelope_times

BLUE_SCAN, WHITE_SCAN = 6, 5
SCAN_SECONDS = 10.7
OPENING_SECONDS = 2.35
# Fitted to the white heights and blue marker positions at 30 fps. A
# descending marker moves one pair (four grid rows) in about eight frames.
PEAK_HOLD_SECONDS = 3 / 30
PEAK_FALL_PER_SECOND = (4 / ROWS) * (30 / 8)
_PEAK_HEIGHTS = (8, 10, 14, 18, 22, 26)
VISIBLE_LEVEL = 0.008
BLOCK_SECONDS = 14.3 / 30
STAIR_SECONDS = 110 / (7 * 30)

# Three wing columns on either side of the main nine band pairs.
_PAIR = (COLUMN - 3) // 2
_BAND = np.clip(_PAIR[0], 0, BANDS - 1)
_X = (COLUMN - 3.5) / 2
_DEPTH = (ROWS - 0.5 - ROW) / ROWS
_BLUE_STEP = np.cumsum(BLUE_SITES[::-1], axis=0)[::-1]
_BLUE_COUNT = BLUE_SITES.sum(axis=0)
# B-1, B-4 and B-5 move two blue strips at a time, including the close
# pair at the back. The front seven white strips form two wider steps.
_BLUE_RUNG = np.minimum(6, (ROW + 2) // 4)
_BLOCK_RUNG = np.maximum(0, (27 - ROW) // 2)
_STAIR_RUNG = np.minimum(10, (ROW - 7) // 2)
_STAIRS = (ROW >= 7) & (abs(_PAIR - 4) <= 1 + _STAIR_RUNG // 3)
_EMPTY = np.zeros_like(BLUE_SITES)
_EMPTY.flags.writeable = False


# The two turning T shapes follow the same diagonal route, four poses apart.
# Each waypoint gives a 30 fps frame offset, a band and a blue row pair.
# The short intervals in the middle capture the faster crossing in clip 2.
# fmt: off
_TURN_PATH = (
    ( 0, 2, 5), ( 1, 1, 4), ( 6, 0, 3), ( 11, 1, 2),
    (16, 2, 3), (20, 3, 4), (24, 4, 5), ( 27, 5, 6),
    (30, 6, 5), (32, 7, 4), (35, 8, 3), ( 36, 7, 2),
    (38, 6, 1), (39, 5, 0), (40, 4, 1), ( 41, 3, 2),
    (42, 2, 3), (43, 1, 4), (46, 0, 5), ( 48, 1, 6),
    (51, 2, 5), (54, 3, 4), (58, 4, 3), ( 62, 5, 2),
    (67, 6, 1), (72, 7, 0), (77, 8, 1), ( 83, 7, 2),
    (88, 6, 3), (94, 5, 4), (99, 4, 5), (104, 3, 6),
)
# fmt: on
_TURN_FRAMES = tuple(frame for frame, _, _ in _TURN_PATH)


def _turning_shape(index):
    _, x, y = _TURN_PATH[index % len(_TURN_PATH)]
    dx, dy = ((-1, 0), (0, 1), (1, 0), (0, -1))[index % 4]
    u, v = _PAIR - x, _BLUE_RUNG - y
    arm = (u == 0) & (abs(v) <= 1) if dx else (v == 0) & (abs(u) <= 1)
    return (arm | ((u == dx) & (v == dy))) & (_PAIR >= 0) & (_PAIR < BANDS)


_TURNS = tuple(_turning_shape(i) | _turning_shape(i + 4) for i in range(len(_TURN_PATH)))


def _advance_crest(previous, edge, distance, limit):
    """Once detached, a Cross Wave dot travels to the far edge and restarts."""
    tip = np.maximum(previous + distance, edge)
    return np.where((tip > limit) | (edge <= VISIBLE_LEVEL), edge, tip)


@dataclass(frozen=True)
class CrosslightFrame:
    blue: np.ndarray
    white: np.ndarray


class Spectrum770:
    def __init__(self, now):
        self.levels = np.zeros(BANDS)
        self.peaks = np.zeros(BANDS)
        self.held_until = np.zeros(BANDS)
        self.block_age = np.full(BANDS, BLOCK_SECONDS)
        self.white_crests = np.zeros(BANDS)
        self.blue_edges = np.zeros(7)
        self.blue_crests = np.zeros(7)
        self.patterns = None
        self.started = self.updated = now
        self.response = STANDARD_RESPONSE
        self.attack, self.release = envelope_times(self.response, 0.018, 0.12)
        self.curtain = motion("curtain")

    def _reset_motion(self):
        self.block_age.fill(BLOCK_SECONDS)
        self.white_crests.fill(0)
        self.blue_edges.fill(0)
        self.blue_crests.fill(0)

    def configure(self, settings, now):
        mode = settings["mode"]
        if mode == "custom":
            patterns = settings["blue_pattern"], settings["white_pattern"]
        else:
            patterns = (MODES.index(mode),) * 2
        if patterns != self.patterns:
            self.patterns = patterns
            self.started = now
            self._reset_motion()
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
            self._reset_motion()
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

        # WH-2 sends a block from the front to the back. Strong continuous
        # bands can retrigger as soon as their preceding block has exited.
        self.block_age += elapsed
        strike = (targets > VISIBLE_LEVEL) & ((delta > 0.10) | (targets >= 0.75 * np.max(targets)))
        self.block_age[strike & (self.block_age >= BLOCK_SECONDS)] = 0

        self.white_crests = _advance_crest(self.white_crests, self.levels, dt * 15 / ROWS, 0.92)
        self.blue_edges = np.convolve(self.levels, (0.25, 0.5, 0.25), "valid") * 7
        self.blue_crests = _advance_crest(self.blue_crests, self.blue_edges, dt * 6, BANDS)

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
        white_mask = self._white(
            int(scan_index) % 5 if scan_white else white,
            scan_time if scan_white else elapsed,
            levels,
            power,
        )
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
        if pattern == 2:  # Both strips of a peak always move together.
            heights = self.peaks[_BAND] * ROWS
            rung = 6 - np.searchsorted(_PEAK_HEIGHTS, heights)
            return (_PAIR >= 0) & (_PAIR < BANDS) & (heights >= 4) & (_BLUE_RUNG == rung)
        if power <= VISIBLE_LEVEL:
            return _EMPTY
        if pattern == 0:
            wave = _PAIR < np.rint(self.blue_edges[_BLUE_RUNG])
            crest = _PAIR == np.floor(self.blue_crests[_BLUE_RUNG])
            return wave | (crest & (self.blue_crests[_BLUE_RUNG] > VISIBLE_LEVEL))
        if pattern == 1:
            return self.curtain[int(elapsed * 30) % len(self.curtain)]
        if pattern == 3:
            return _TURNS[bisect_right(_TURN_FRAMES, elapsed * 30 % 109) - 1]
        if pattern == 4:  # Top rim and stepped wings surround the moving inner band.
            rim = (_BLUE_RUNG == 0) | (_BLUE_RUNG == 6) | (abs(_PAIR - 4) >= 4)
            return rim | (_BLUE_RUNG == np.rint(5 - levels * 4))
        if pattern == 5:
            return _BLUE_STEP <= levels * _BLUE_COUNT + 0.5
        return _EMPTY

    def _white(self, pattern, elapsed, levels, power):
        active = levels > VISIBLE_LEVEL
        bars = active & (_DEPTH <= levels)
        if pattern == 0:
            crests = self.white_crests[_BAND]
            return bars | (active & (abs(_DEPTH - crests) <= 1 / ROWS))
        if pattern == 1:
            head = np.floor(self.block_age[_BAND] * 17 / BLOCK_SECONDS)
            return (_BLOCK_RUNG <= head) & (_BLOCK_RUNG > head - 5)
        if pattern == 2:
            return bars
        if pattern == 3 and power > VISIBLE_LEVEL:
            # Three lit steps followed by two dark steps advance towards the viewer.
            phase = int((elapsed + 1.25 / 30) * 5 / STAIR_SECONDS)
            return _STAIRS & ((_STAIR_RUNG - phase) % 5 >= 2)
        if pattern == 4:
            return active & (_DEPTH <= levels) & (_DEPTH > levels - 0.24)
        return _EMPTY
